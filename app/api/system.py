"""Rutas de configuración, salud MCP/IA y restablecimiento de demo."""

from fastapi import APIRouter, HTTPException

from app.config import (
    AIProviderConfig,
    DEMO_ENABLED,
    DROPI_MCP_URL,
    DRY_RUN,
    list_configured_providers,
    resolve_api_key,
    set_ai_config,
)
from app.domain.models import StoreSettings
from app.services.order_service import clear_supplier_flow_orders, load_settings, save_settings
from app.services.stores import get_gateway, reset_demo_data

router = APIRouter(prefix="/api", tags=["system"])


@router.post("/config")
def save_ai_config(cfg: AIProviderConfig):
    provider = cfg.provider.lower().strip()
    if provider not in ("gemini", "anthropic"):
        raise HTTPException(status_code=400, detail="Proveedor inválido. Usa 'gemini' o 'anthropic'.")
    if not cfg.api_key.strip():
        raise HTTPException(status_code=400, detail="La API Key no puede estar vacía.")
    set_ai_config(provider, cfg.api_key, cfg.model)
    return {"status": "ok", "provider": provider}


@router.get("/config")
def get_config_status():
    return {
        "configured_providers": list_configured_providers(),
        "env_gemini": bool(resolve_api_key("gemini")),
        "env_anthropic": bool(resolve_api_key("anthropic")),
        "dry_run": DRY_RUN,
        "demo_enabled": DEMO_ENABLED,
        "mcp_url": DROPI_MCP_URL,
    }


@router.get("/settings")
def api_get_settings():
    return {"settings": load_settings().model_dump(mode="json")}


@router.put("/settings")
def api_put_settings(settings: StoreSettings):
    saved = save_settings(settings)
    return {"settings": saved.model_dump(mode="json")}


@router.get("/tools")
async def list_dropi_tools():
    gateway = get_gateway("REAL_MCP")
    try:
        tools = await gateway.list_tools()
        return {"connected": True, "tools": tools}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"No se pudo conectar a Dropi MCP: {exc}")


@router.get("/health")
async def api_health():
    return {
        "status": "ok",
        "dry_run": DRY_RUN,
        "demo_enabled": DEMO_ENABLED,
        "mcp_url": DROPI_MCP_URL,
        "ai_configured": bool(list_configured_providers() or resolve_api_key("gemini") or resolve_api_key("anthropic")),
    }


@router.post("/demo/reset")
def api_demo_reset():
    if not DEMO_ENABLED:
        raise HTTPException(status_code=403, detail="El modo demo está desactivado por configuración.")
    reset_demo_data()
    clear_supplier_flow_orders()
    return {"status": "ok", "message": "Datos de demostración restablecidos."}
