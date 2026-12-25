import base64

import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .sfo import SFOFormatError, decode_sfo_base64, parse_sfo

app = FastAPI(
    title="XP PS3 Arabic Studio API",
    version="0.1.0",
    description="Processing service foundation. Format handlers are enabled only after validation.",
)

class Capability(BaseModel):
    id: str
    status: str
    description: str

CAPABILITIES = [
    Capability(id="health", status="ready", description="API health endpoint"),
    Capability(id="project-workspace", status="planned", description="Persistent project storage is not configured yet"),
    Capability(id="ps3-iso-udf", status="not-implemented", description="No full UDF 2.50 parser is enabled"),
    Capability(id="param-sfo", status="ready-read-only", description="Bounds-checked read-only PARAM.SFO parsing; no writing or ISO traversal"),
    Capability(id="psarc-rebuild", status="not-implemented", description="No archive repacker is enabled"),
    Capability(id="pkg-build", status="not-implemented", description="Package building is intentionally unavailable"),
]

allowed_origins = [origin.strip() for origin in os.getenv("XP_ALLOWED_ORIGINS", "").split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

@app.get("/health")
def health():
    return {"status": "ok", "service": "xp-ps3-arabic-studio-api", "version": app.version}

@app.get("/api/v1/capabilities", response_model=list[Capability])
def capabilities():
    return CAPABILITIES


class SFOInspectRequest(BaseModel):
    content_base64: str


@app.post("/api/v1/inspect-sfo")
def inspect_sfo(request: SFOInspectRequest):
    try:
        raw = decode_sfo_base64(request.content_base64)
        return {"format": "PARAM.SFO", **parse_sfo(raw)}
    except SFOFormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
