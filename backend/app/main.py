import os
import secrets
import time
from collections import deque

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from urllib.parse import quote
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .sfo import SFOFormatError, decode_sfo_base64, parse_sfo
from .iso_inspect import DiscImageError, extract_disc_file, inspect_disc_image as inspect_disc_image_stream
from .pkg_builder import MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, PkgBuildError, build_debug_game_data_patch_pkg
from .psarc import MAX_ARCHIVE_BYTES, MAX_ENTRY_BYTES, PsarcError, extract_psarc_file, inspect_psarc, rebuild_psarc

MAX_REQUEST_BODY = 6 * 1024 * 1024
MAX_SFO_BASE64_LENGTH = ((4 * 1024 * 1024 + 2) // 3) * 4
MAX_DISC_IMAGE_BYTES = 64 * 1024 * 1024 * 1024
MAX_DISC_IMAGE_REQUEST = MAX_DISC_IMAGE_BYTES + 1024 * 1024
MAX_PKG_BUILD_REQUEST = MAX_TOTAL_BYTES + 2 * 1024 * 1024
MAX_PSARC_REBUILD_REQUEST = MAX_ARCHIVE_BYTES + 128 * 1024 * 1024 + 2 * 1024 * 1024
XP_API_KEY = os.getenv("XP_API_KEY", "").strip()
XP_ENVIRONMENT = os.getenv("XP_ENVIRONMENT", "development").strip().lower()
XP_ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("XP_ALLOWED_ORIGINS", "").split(",") if origin.strip()]
if XP_ENVIRONMENT == "production":
    if not XP_API_KEY:
        raise RuntimeError("XP_API_KEY must be configured in production")
    if not XP_ALLOWED_ORIGINS:
        raise RuntimeError("XP_ALLOWED_ORIGINS must be configured in production")
    if "*" in XP_ALLOWED_ORIGINS:
        raise RuntimeError("Wildcard CORS origins are not allowed in production")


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

        special_path = scope.get("path")
        if scope.get("method") == "POST" and special_path in {
            "/api/v1/inspect-disc-image", "/api/v1/extract-disc-file", "/api/v1/build-translation-pkg",
            "/api/v1/inspect-psarc", "/api/v1/extract-psarc-file", "/api/v1/rebuild-psarc"
        }:
            is_pkg_build = special_path == "/api/v1/build-translation-pkg"
            is_psarc = special_path in {"/api/v1/inspect-psarc", "/api/v1/extract-psarc-file", "/api/v1/rebuild-psarc"}
            request_limit = MAX_PKG_BUILD_REQUEST if is_pkg_build else (MAX_PSARC_REBUILD_REQUEST if special_path == "/api/v1/rebuild-psarc" else MAX_ARCHIVE_BYTES + 1024 * 1024) if is_psarc else MAX_DISC_IMAGE_REQUEST
            too_large = self._pkg_too_large if is_pkg_build else (self._psarc_too_large if is_psarc else self._disc_too_large)
            content_length = next(
                (value for key, value in scope.get("headers", []) if key.lower() == b"content-length"),
                None,
            )
            if content_length:
                try:
                    if int(content_length) > request_limit:
                        await too_large(send)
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
                    if received > request_limit:
                        raise RequestBodyTooLarge()
                return message

            try:
                await self.app(scope, limited_receive, send)
            except RequestBodyTooLarge:
                await too_large(send)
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
    async def _pkg_too_large(send):
        payload = b'{"detail":"Package input exceeds the 128 MiB safety limit"}'
        await send({"type": "http.response.start", "status": 413, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())
        ]})
        await send({"type": "http.response.body", "body": payload})

    @staticmethod
    async def _psarc_too_large(send):
        payload = b'{"detail":"PSARC input exceeds the configured size limit"}'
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


class ApiKeyMiddleware:
    def __init__(self, app):
        self.app = app
        self.api_key = XP_API_KEY

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") != "/health" and self.api_key:
            authorization = next(
                (value.decode("latin1") for key, value in scope.get("headers", []) if key.lower() == b"authorization"),
                "",
            )
            if not secrets.compare_digest(authorization, "Bearer " + self.api_key):
                payload = b'{"detail":"A valid API key is required"}'
                await send({"type": "http.response.start", "status": 401, "headers": [
                    (b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())
                ]})
                await send({"type": "http.response.body", "body": payload})
                return
        await self.app(scope, receive, send)


class RateLimitMiddleware:
    def __init__(self, app):
        self.app = app
        self.hits: dict[str, deque[float]] = {}

    async def __call__(self, scope, receive, send):
        if XP_ENVIRONMENT == "production" and scope.get("type") == "http" and scope.get("path") != "/health":
            client = scope.get("client") or ("unknown", 0)
            ip = str(client[0])
            now = time.monotonic()
            window = self.hits.setdefault(ip, deque())
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= 60:
                payload = b'{"detail":"Rate limit exceeded; retry in one minute"}'
                await send({"type": "http.response.start", "status": 429, "headers": [
                    (b"content-type", b"application/json"), (b"retry-after", b"60"),
                    (b"content-length", str(len(payload)).encode())
                ]})
                await send({"type": "http.response.body", "body": payload})
                return
            window.append(now)
            if len(self.hits) > 2048:
                self.hits = {key: values for key, values in self.hits.items() if values and now - values[-1] < 60}
        await self.app(scope, receive, send)


app = FastAPI(
    title="XP PS3 Arabic Studio API",
    version="0.2.0",
    description="Bounded PS3 file inspection, limited UDF extraction, and debug GameData patch packaging. No retail PKG signing or ISO rewriting.",
)
app.add_middleware(MaxBodySizeMiddleware, max_bytes=MAX_REQUEST_BODY)
app.add_middleware(ApiKeyMiddleware)
app.add_middleware(RateLimitMiddleware)


class Capability(BaseModel):
    id: str
    status: str
    description: str


CAPABILITIES = [
    Capability(id="health", status="ready", description="API health endpoint"),
    Capability(id="project-workspace", status="planned", description="Persistent project storage is not configured yet"),
    Capability(id="ps3-iso-udf", status="experimental-extraction", description="Bounded UDF Type 1 regular-file extraction for recorded and embedded extents; no ISO rewriting"),
    Capability(id="param-sfo", status="ready-read-only", description="Bounds-checked read-only PARAM.SFO parsing; no writing"),
    Capability(id="psarc-rebuild", status="experimental-zlib", description="Inspect, extract, and rebuild common unencrypted zlib PSARC archives with bounded round-trip validation"),
    Capability(id="pkg-build", status="experimental-debug-patch", description="Builds restricted debug GameData patch PKGs for installed CFW-oriented games; not retail full-game packages"),
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=XP_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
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
        return {"format": "ISO-9660/UDF", **(await run_in_threadpool(inspect_disc_image_stream, file.file))}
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



@app.post("/api/v1/build-translation-pkg")
async def build_translation_pkg_endpoint(
    title_id: str = Form(..., max_length=9),
    paths: list[str] = Form(...),
    files: list[UploadFile] = File(...),
):
    resources: list[tuple[str, bytes]] = []
    total_bytes = 0
    try:
        if len(files) != len(paths) or not files or len(files) > MAX_FILES:
            raise HTTPException(status_code=422, detail=f"Provide matching paths and 1 to {MAX_FILES} files")
        for path, upload in zip(paths, files):
            upload.file.seek(0, 2)
            size = upload.file.tell()
            if size > MAX_FILE_BYTES:
                raise HTTPException(status_code=413, detail="A patch file exceeds the 128 MiB per-file limit")
            total_bytes += size
            if total_bytes > MAX_TOTAL_BYTES:
                raise HTTPException(status_code=413, detail="Combined patch data exceeds the 128 MiB limit")
            await upload.seek(0)
            content = await upload.read(MAX_FILE_BYTES + 1)
            if len(content) != size:
                raise HTTPException(status_code=422, detail="A patch file could not be read completely")
            resources.append((path, content))
        payload = await run_in_threadpool(build_debug_game_data_patch_pkg, title_id, resources)
        return Response(
            content=payload,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{title_id.upper()}-ARABIC-PATCH.pkg"'},
        )
    except PkgBuildError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        for upload in files:
            await upload.close()



@app.post("/api/v1/inspect-psarc")
async def inspect_psarc_endpoint(file: UploadFile = File(...)):
    try:
        file.file.seek(0, 2)
        size = file.file.tell()
        if size > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=413, detail="PSARC archive exceeds the 300 MiB limit")
        file.file.seek(0)
        _, summary = await run_in_threadpool(inspect_psarc, file.file)
        return summary
    except PsarcError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()


@app.post("/api/v1/extract-psarc-file")
async def extract_psarc_file_endpoint(
    file: UploadFile = File(...),
    path: str = Form(..., max_length=1024),
):
    try:
        file.file.seek(0, 2)
        size = file.file.tell()
        if size > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=413, detail="PSARC archive exceeds the 256 MiB limit")
        file.file.seek(0)
        payload, filename = await run_in_threadpool(extract_psarc_file, file.file, path)
        encoded_name = quote(filename, safe="")
        return Response(
            content=payload,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
        )
    except PsarcError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()


@app.post("/api/v1/rebuild-psarc")
async def rebuild_psarc_endpoint(
    archive: UploadFile = File(...),
    paths: list[str] = Form(...),
    files: list[UploadFile] = File(...),
):
    replacements: list[tuple[str, bytes]] = []
    total_bytes = 0
    try:
        archive.file.seek(0, 2)
        archive_size = archive.file.tell()
        if archive_size > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=413, detail="PSARC archive exceeds the 256 MiB limit")
        archive.file.seek(0)
        if len(paths) != len(files) or len(files) > 500:
            raise HTTPException(status_code=422, detail="Replacement paths and files must match (maximum 500)")
        for path, upload in zip(paths, files):
            upload.file.seek(0, 2)
            size = upload.file.tell()
            if size > MAX_ENTRY_BYTES:
                raise HTTPException(status_code=413, detail="A replacement exceeds the 64 MiB per-file limit")
            total_bytes += size
            if total_bytes > 128 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Combined PSARC replacements exceed 128 MiB")
            await upload.seek(0)
            content = await upload.read(MAX_ENTRY_BYTES + 1)
            if len(content) != size:
                raise HTTPException(status_code=422, detail="A replacement file could not be read completely")
            replacements.append((path, content))
        payload = await run_in_threadpool(rebuild_psarc, archive.file, replacements)
        return Response(
            content=payload,
            media_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="rebuilt.psarc"'},
        )
    except PsarcError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await archive.close()
        for upload in files:
            await upload.close()
