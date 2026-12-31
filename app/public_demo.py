"""Public deployment has no access to application routes, storage or model clients."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)


@app.get("/api/health")
def health():
    return {"ok": True, "mode": "synthetic offline demonstration"}


@app.get("/")
def home():
    return HTMLResponse(Path(__file__).with_name("offline.html").read_text())
