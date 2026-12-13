"""Aplicación principal FastAPI — Dropi Store Copilot."""

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.orders import router as orders_router
from app.api.products import router as products_router
from app.api.system import router as system_router
from app.config import STATIC_DIR
from app.services.stores import ensure_data_files

app = FastAPI(title="Dropi Store Copilot API", version="3.0.0")

ensure_data_files()

app.include_router(system_router)
app.include_router(products_router)
app.include_router(orders_router)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
def serve_home():
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return index_path.read_text(encoding="utf-8")
    return "<h1>Dropi Store Copilot</h1><p>Falta app/static/index.html</p>"
