from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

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
    Capability(id="param-sfo", status="not-implemented", description="A production SFO adapter is not enabled in this service"),
    Capability(id="psarc-rebuild", status="not-implemented", description="No archive repacker is enabled"),
    Capability(id="pkg-build", status="not-implemented", description="Package building is intentionally unavailable"),
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

@app.get("/health")
def health():
    return {"status": "ok", "service": "xp-ps3-arabic-studio-api", "version": app.version}

@app.get("/api/v1/capabilities", response_model=list[Capability])
def capabilities():
    return CAPABILITIES
