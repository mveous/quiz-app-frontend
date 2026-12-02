import httpx

from app.services.ai.provider import AIProvider


class GeminiProvider(AIProvider):
    """Quiz-generation adapter calling Google Gemini directly.

    `embed()` delegates to `embedding_delegate` (the app's normal AI_PROVIDER) so
    switching the generation provider never disturbs the vector space already
    stored in pgvector for RAG search.
    """

    def __init__(self, base_url: str, api_key: str, model: str, embedding_delegate: AIProvider) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._embedding_delegate = embedding_delegate
        # Populated as a side effect of the most recent `generate()` call, for
        # admin-facing usage tracking (see AIUsageLog). None until then, or if
        # the response didn't include usage metadata.
        self.last_usage: dict | None = None

    async def generate(
        self,
        prompt: str,
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
        response_schema: dict | None = None,
    ) -> str:
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self._base_url}/models/{self._model}:generateContent",
                headers={"x-goog-api-key": self._api_key},
                json=payload,
            )
            response.raise_for_status()
            body = response.json()
            content = body["candidates"][0]["content"]["parts"][0]["text"]
            if not content:
                raise ValueError("Provider returned no content")
            usage = body.get("usageMetadata") or {}
            self.last_usage = {
                "model": self._model,
                "prompt_tokens": usage.get("promptTokenCount"),
                "completion_tokens": usage.get("candidatesTokenCount"),
                "total_tokens": usage.get("totalTokenCount"),
            }
            return content

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._embedding_delegate.embed(texts)
