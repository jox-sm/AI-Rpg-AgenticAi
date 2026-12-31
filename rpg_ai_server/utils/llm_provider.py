from __future__ import annotations

from typing import Any, Dict, Optional

import httpx


class ChatProvider:
    """One OpenAI-compatible chat-completions endpoint.

    Owns its own HTTP connection so the caller can compose several providers
    without duplicating headers, envelope checks or connection lifecycle.
    """

    def __init__(self, api_key: Optional[str], base_url: str, name: str) -> None:
        self.api_key = api_key
        self.base_url = base_url
        self.name = name
        self._http: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=120.0,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://rpg-ai-server.local",
                    "X-Title": "RPG AI Server",
                },
            )
        return self._http

    async def post(self, body: Dict[str, Any]) -> Dict[str, Any]:
        client = await self._get_client()
        # No leading slash: httpx drops the base_url path on absolute paths.
        response = await client.post("chat/completions", json=body)
        response.raise_for_status()
        data = response.json()
        # Flaky free tiers return 200 with no usable choice; fail loudly so
        # the caller can try the next provider instead of caching garbage.
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise RuntimeError(f"empty/unparseable LLM envelope: {str(data)[:200]}") from e
        if not content:
            raise RuntimeError("empty LLM content")
        return data

    async def close(self) -> None:
        if self._http and not self._http.is_closed:
            await self._http.aclose()
