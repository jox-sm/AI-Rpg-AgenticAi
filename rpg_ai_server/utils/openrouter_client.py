from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..config.settings import settings
from ..utils.logger import logger
from .llm_provider import ChatProvider


class OpenRouterDirectClient:
    def __init__(self):
        self.primary = ChatProvider(
            settings.app.openrouter_api_key,
            settings.app.openrouter_base_url,
            "primary",
        )
        fb = settings.fallback
        self.fallback: Optional[ChatProvider] = (
            ChatProvider(fb.api_key, fb.base_url, "fallback") if fb.enabled else None
        )
        self._fallback_models = {
            "image": fb.image_model,
            "redescription": fb.redescription_model,
            "context_injector": fb.context_injector_model,
            "story": fb.story_model,
            "classifier": fb.classifier_model,
            "jev": fb.jev_model,
        }

    async def chat_completion(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        response_format: Optional[Dict[str, str]] = None,
        temperature: float = 0.0,
        max_tokens: int = 4096,
        slot: Optional[str] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            body["response_format"] = response_format
        # Probed on NIM 2026-11-18: reasoning models burn most of their token budget
        # thinking before writing (kimi: 15.8s → 3.8s with identical prose).
        # Applied to kimi only — minimax's switch probed *slower* with it.
        if "kimi" in model:
            body["chat_template_kwargs"] = {"thinking": False}

        try:
            return await self.primary.post(body)
        except Exception as e:
            if self.fallback is None:
                raise
            logger.warning(f"[LLM] primary failed ({e}); switching to fallback provider")
            fallback_model = self._fallback_models.get(slot or "", model)
            return await self.fallback.post({**body, "model": fallback_model})

    async def close(self) -> None:
        await self.primary.close()
        if self.fallback is not None:
            await self.fallback.close()


_openrouter_client: Optional[OpenRouterDirectClient] = None


def get_openrouter_direct() -> OpenRouterDirectClient:
    global _openrouter_client
    if _openrouter_client is None:
        _openrouter_client = OpenRouterDirectClient()
    return _openrouter_client


def _payload_text(payload: Any) -> str:
    """Render a payload as readable TEXT for the user message (never raw JSON)."""
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        return "\n".join(f"{key}: {_payload_text(value)}" for key, value in payload.items())
    if isinstance(payload, (list, tuple)):
        return ", ".join(_payload_text(entry) for entry in payload)
    return str(payload)


def _parse_json_content(content: Any) -> Dict[str, Any]:
    """Tolerate list envelopes, code fences and trailing prose around the JSON."""
    import json
    if isinstance(content, list):
        content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    text = str(content).strip().strip("`")
    if text.startswith("json"):
        text = text[4:].strip()
    return json.loads(text[text.index("{"): text.rindex("}") + 1])


async def chat_json(model: str, system: str, payload: Any, temperature: float = 0.2,
                    max_tokens: int = 512, timeout: float = 30.0,
                    slot: Optional[str] = None) -> Dict[str, Any]:
    """One strict-JSON call: envelope quirks, fences and timeouts handled here."""
    import asyncio
    client = get_openrouter_direct()
    raw = await asyncio.wait_for(client.chat_completion(
        model=model,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": _payload_text(payload)}],
        response_format={"type": "json_object"},
        temperature=temperature,
        max_tokens=max_tokens,
        slot=slot,
    ), timeout=timeout)
    return _parse_json_content(raw["choices"][0]["message"]["content"])
