import httpx

from app.services.ai.provider import AIProvider

_ANTHROPIC_VERSION = "2023-06-01"


class AnthropicProvider(AIProvider):
    """Quiz-generation adapter calling Claude directly through Anthropic's API.

    Only `generate()` talks to Anthropic (no embeddings endpoint). `embed()`
    delegates to `embedding_delegate` (the app's normal AI_PROVIDER) since
    document chunks already stored in pgvector were embedded with that model's
    vector space.
    """

    def __init__(self, base_url: str, api_key: str, model: str, embedding_delegate: AIProvider) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._embedding_delegate = embedding_delegate
        self.last_usage: dict | None = None

    async def generate(
        self,
        prompt: str,
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
        response_schema: dict | None = None,
    ) -> str:
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
        }
        payload = {
            "model": self._model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self._base_url}/messages", headers=headers, json=payload
            )
            response.raise_for_status()
            body = response.json()
            content = body["content"][0]["text"]
            if not content:
                raise ValueError("Provider returned no content")
            usage = body.get("usage") or {}
            input_tokens = usage.get("input_tokens")
            output_tokens = usage.get("output_tokens")
            total_tokens = (
                input_tokens + output_tokens
                if input_tokens is not None and output_tokens is not None
                else None
            )
            self.last_usage = {
                "model": self._model,
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": total_tokens,
            }
            return content

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._embedding_delegate.embed(texts)
