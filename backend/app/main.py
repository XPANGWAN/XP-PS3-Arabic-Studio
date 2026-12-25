import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .sfo import SFOFormatError, decode_sfo_base64, parse_sfo

MAX_REQUEST_BODY = 6 * 1024 * 1024
MAX_SFO_BASE64_LENGTH = ((4 * 1024 * 1024 + 2) // 3) * 4


class MaxBodySizeMiddleware:
    """Bound request memory before JSON parsing, including chunked requests."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        content_length = next(
            (value for key, value in scope.get("headers", []) if key.lower() == b"content-length"),
            None,
        )
        if content_length:
            try:
                if int(content_length) > self.max_bytes:
                    await self._too_large(send)
                    return
            except ValueError:
                await self._bad_length(send)
                return

        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                await self._too_large(send)
                return
            more_body = message.get("more_body", False)

        replayed = False

        async def replay_body():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay_body, send)

    @staticmethod
    async def _too_large(send):
        payload = b'{"detail":"Request body exceeds the 6 MiB safety limit"}'
        await send({"type": "http.response.start", "status": 413, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())
        ]})
        await send({"type": "http.response.body", "body": payload})

    @staticmethod
    async def _bad_length(send):
        payload = b'{"detail":"Invalid Content-Length header"}'
        await send({"type": "http.response.start", "status": 400, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())
        ]})
        await send({"type": "http.response.body", "body": payload})


app = FastAPI(
    title="XP PS3 Arabic Studio API",
    version="0.2.0",
    description="Read-only processing foundation. Format handlers are enabled only after validation.",
)
app.add_middleware(MaxBodySizeMiddleware, max_bytes=MAX_REQUEST_BODY)


class Capability(BaseModel):
    id: str
    status: str
    description: str


CAPABILITIES = [
    Capability(id="health", status="ready", description="API health endpoint"),
    Capability(id="project-workspace", status="planned", description="Persistent project storage is not configured yet"),
    Capability(id="ps3-iso-udf", status="experimental-read-only", description="Read-only ISO/UDF metadata and bounded directory listing; parser module only, no disc-image upload endpoint or extraction"),
    Capability(id="param-sfo", status="ready-read-only", description="Bounds-checked read-only PARAM.SFO parsing; no writing"),
    Capability(id="psarc-rebuild", status="not-implemented", description="No archive repacker is enabled"),
    Capability(id="pkg-build", status="not-implemented", description="Package building is intentionally unavailable"),
]

allowed_origins = [origin.strip() for origin in os.getenv("XP_ALLOWED_ORIGINS", "").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "xp-ps3-arabic-studio-api", "version": app.version}


@app.get("/api/v1/capabilities", response_model=list[Capability])
def capabilities():
    return CAPABILITIES


class SFOInspectRequest(BaseModel):
    content_base64: str = Field(max_length=MAX_SFO_BASE64_LENGTH)


@app.post("/api/v1/inspect-sfo")
def inspect_sfo(request: SFOInspectRequest):
    try:
        raw = decode_sfo_base64(request.content_base64)
        return {"format": "PARAM.SFO", **parse_sfo(raw)}
    except SFOFormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
