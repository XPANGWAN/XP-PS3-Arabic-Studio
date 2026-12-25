import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from urllib.parse import quote
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .sfo import SFOFormatError, decode_sfo_base64, parse_sfo
from .iso_inspect import DiscImageError, extract_disc_file, inspect_disc_image as inspect_disc_image_stream

MAX_REQUEST_BODY = 6 * 1024 * 1024
MAX_SFO_BASE64_LENGTH = ((4 * 1024 * 1024 + 2) // 3) * 4
MAX_DISC_IMAGE_BYTES = 64 * 1024 * 1024 * 1024
MAX_DISC_IMAGE_REQUEST = MAX_DISC_IMAGE_BYTES + 1024 * 1024


class RequestBodyTooLarge(Exception):
    pass


class MaxBodySizeMiddleware:
    """Bound request memory before JSON parsing, including chunked requests."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        if scope.get("path") in {"/api/v1/inspect-disc-image", "/api/v1/extract-disc-file"} and scope.get("method") == "POST":
            content_length = next(
                (value for key, value in scope.get("headers", []) if key.lower() == b"content-length"),
                None,
            )
            if content_length:
                try:
                    if int(content_length) > MAX_DISC_IMAGE_REQUEST:
                        await self._disc_too_large(send)
                        return
                except ValueError:
                    await self._bad_length(send)
                    return
            received = 0

            async def limited_receive():
                nonlocal received
                message = await receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > MAX_DISC_IMAGE_REQUEST:
                        raise RequestBodyTooLarge()
                return message

            try:
                await self.app(scope, limited_receive, send)
            except RequestBodyTooLarge:
                await self._disc_too_large(send)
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
    async def _disc_too_large(send):
        payload = b'{"detail":"Disc image upload exceeds the 64 GiB safety limit"}'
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
    Capability(id="ps3-iso-udf", status="experimental-extraction", description="Bounded UDF Type 1 regular-file extraction for recorded and embedded extents; no ISO rewriting"),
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

 
@app.post("/api/v1/inspect-disc-image")
async def inspect_disc_image_endpoint(file: UploadFile = File(...)):
    try:
        file.file.seek(0, 2)
        upload_size = file.file.tell()
        if upload_size > MAX_DISC_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Disc image upload exceeds the 64 GiB safety limit")
        file.file.seek(0)
        return {"format": "ISO-9660/UDF", **inspect_disc_image_stream(file.file)}
    except DiscImageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()



@app.post("/api/v1/extract-disc-file")
async def extract_disc_file_endpoint(
    file: UploadFile = File(...),
    path: str = Form(..., max_length=1024),
):
    try:
        file.file.seek(0, 2)
        upload_size = file.file.tell()
        if upload_size > MAX_DISC_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Disc image upload exceeds the 64 GiB safety limit")
        file.file.seek(0)
        payload, filename = await run_in_threadpool(extract_disc_file, file.file, path)
        encoded_name = quote(filename, safe="")
        return Response(
            content=payload,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
        )
    except DiscImageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()
