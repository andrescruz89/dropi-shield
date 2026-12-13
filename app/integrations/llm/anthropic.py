"""Adaptador LLM para Anthropic Claude."""

from typing import Any

from anthropic import AsyncAnthropic

from app.integrations.llm.base import LLMClient, PROMPT_INJECTION_GUARD, extract_json_dict


class AnthropicLLMClient(LLMClient):
    """Cliente Anthropic usando AsyncAnthropic."""

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-20250514"):
        self.client = AsyncAnthropic(api_key=api_key)
        self.model = model

    async def reason_json(self, system: str, prompt: str) -> dict[str, Any]:
        response = await self.client.messages.create(
            model=self.model,
            max_tokens=2048,
            system=system + PROMPT_INJECTION_GUARD,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "\n".join(b.text for b in response.content if hasattr(b, "text"))
        return extract_json_dict(text or "{}")
