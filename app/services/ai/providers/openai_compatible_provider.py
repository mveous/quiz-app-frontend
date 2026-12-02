import httpx

from app.services.ai.provider import AIProvider


class OpenAICompatibleProvider(AIProvider):
    """Adapter for any provider speaking the OpenAI chat-completions API shape:
    OpenAI, Groq, Mistral, DeepSeek, OpenRouter, Together, Fireworks, Perplexity,
    xAI, LM Studio, and admin-configured custom/local endpoints.

    Only `generate()` talks to the remote API. `embed()` delegates to
    `embedding_delegate` (the app's normal AI_PROVIDER) since document chunks
    already stored in pgvector were embedded with that model's vector space --
    switching it here per quiz-generation provider would break RAG search.

    Free/budget models on these APIs don't reliably support constrained/structured
    JSON decoding, so response_schema is ignored -- the caller's own parse/
    validate/retry loop covers it (see AIProvider.generate's contract for
    providers that can't enforce it natively).
    """

    def __init__(
        self,
        base_url: str,
        api_key: str | None,
        model: str,
        embedding_delegate: AIProvider,
    ) -> None:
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
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self._base_url}/chat/completions", headers=headers, json=payload
            )
            response.raise_for_status()
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            if not content:
                # Some free/reasoning models emit their entire response into a
                # separate "reasoning" field and leave content null/empty when
                # they run out of max_tokens before answering -- treat that as a
                # failed attempt (rather than returning None) so the caller's
                # retry loop and the provider fallback router both see a failure
                # and try again instead of crashing on a null result downstream.
                raise ValueError("Provider returned no content")
            usage = body.get("usage") or {}
            self.last_usage = {
                "model": self._model,
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            }
            return content

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._embedding_delegate.embed(texts)
