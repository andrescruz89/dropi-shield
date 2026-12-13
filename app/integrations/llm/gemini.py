"""Adaptador LLM para Google Gemini."""

from typing import Any

from google import genai
from google.genai import types

from app.integrations.llm.base import LLMClient, PROMPT_INJECTION_GUARD, extract_json_dict


class GeminiLLMClient(LLMClient):
    """Cliente Gemini usando google-genai."""

    def __init__(self, api_key: str, model: str = "gemini-4-hydrogen"):
        self.client = genai.Client(api_key=api_key)
        self.model = model

    async def reason_json(self, system: str, prompt: str) -> dict[str, Any]:
        chat = self.client.aio.chats.create(
            model=self.model,
            config=types.GenerateContentConfig(
                system_instruction=system + PROMPT_INJECTION_GUARD,
                temperature=0.1,
            ),
        )
        response = await chat.send_message(prompt)
        return extract_json_dict(response.text or "{}")
