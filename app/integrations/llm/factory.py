"""Fábrica de clientes LLM."""

from app.config import resolve_api_key, resolve_model
from app.integrations.llm.anthropic import AnthropicLLMClient
from app.integrations.llm.base import LLMClient
from app.integrations.llm.gemini import GeminiLLMClient


def create_llm_client(
    provider: str,
    api_key: str | None = None,
    model: str | None = None,
) -> tuple[LLMClient, str, str] | tuple[None, str, str]:
    """Retorna (cliente, provider_normalizado, model_name); cliente=None si no hay API key."""
    norm = (provider or "gemini").lower().strip()
    if norm not in ("gemini", "anthropic"):
        raise ValueError("Proveedor inválido. Selecciona 'gemini' o 'anthropic'.")
    resolved_key = resolve_api_key(norm, api_key)
    resolved_model = resolve_model(norm, model)
    if not resolved_key:
        return None, norm, resolved_model
    if norm == "gemini":
        return GeminiLLMClient(resolved_key, resolved_model), norm, resolved_model
    return AnthropicLLMClient(resolved_key, resolved_model), norm, resolved_model
