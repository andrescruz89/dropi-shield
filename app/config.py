"""Configuración centralizada y gestión de API keys en memoria/entorno."""

import os
from pathlib import Path
from threading import Lock

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
STATIC_DIR = Path(__file__).resolve().parent / "static"

DROPI_MCP_URL = os.getenv("DROPI_MCP_URL", "https://mcp.dropi.co/mcp")
REDIRECT_URI = os.getenv("DROPI_REDIRECT_URI", "http://localhost:8765/callback")
TOKEN_FILE = os.getenv("DROPI_TOKEN_FILE", str(BASE_DIR / "dropi_tokens.json"))

# Regla #3: DRY_RUN=true por defecto bloquea escrituras reales en Dropi
DRY_RUN = os.getenv("DRY_RUN", "true").strip().lower() not in ("false", "0", "no")
DEMO_ENABLED = os.getenv("DEMO_ENABLED", "true").strip().lower() not in ("false", "0", "no")
NEW_BUYER_MAX_ORDERS = int(os.getenv("NEW_BUYER_MAX_ORDERS", "2"))
MCP_TIMEOUT_SECONDS = float(os.getenv("MCP_TIMEOUT_SECONDS", "25.0"))
MCP_CACHE_TTL_SECONDS = int(os.getenv("MCP_CACHE_TTL_SECONDS", "45"))


class AIProviderConfig(BaseModel):
    provider: str = Field(..., description="'gemini' o 'anthropic'")
    api_key: str = Field(..., description="API key del proveedor de IA (solo memoria)")
    model: str = Field(default="", description="Modelo opcional")


_user_configs: dict[str, AIProviderConfig] = {}
_configs_lock = Lock()


def set_ai_config(provider: str, api_key: str, model: str = "") -> None:
    """Guarda la API key en memoria de sesión (nunca en JSON)."""
    with _configs_lock:
        _user_configs[provider.lower().strip()] = AIProviderConfig(
            provider=provider.lower().strip(),
            api_key=api_key.strip(),
            model=model.strip(),
        )


def get_ai_config(provider: str) -> AIProviderConfig | None:
    with _configs_lock:
        return _user_configs.get(provider.lower().strip())


def list_configured_providers() -> list[str]:
    with _configs_lock:
        return [k for k, v in _user_configs.items() if v.api_key]


def resolve_api_key(provider: str, request_key: str | None = None) -> str | None:
    if request_key and request_key.strip():
        return request_key.strip()
    cfg = get_ai_config(provider)
    if cfg and cfg.api_key:
        return cfg.api_key
    p = provider.lower().strip()
    if p == "gemini":
        return os.getenv("GEMINI_API_KEY")
    if p == "anthropic":
        return os.getenv("ANTHROPIC_API_KEY")
    return None


def resolve_model(provider: str, request_model: str | None = None) -> str:
    if request_model and request_model.strip():
        return request_model.strip()
    cfg = get_ai_config(provider)
    if cfg and cfg.model:
        return cfg.model
    p = provider.lower().strip()
    if p == "gemini":
        return "gemini-2.5-flash"
    if p == "anthropic":
        return "claude-sonnet-4-20250514"
    return ""
