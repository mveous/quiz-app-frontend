import httpx
import pytest

from app.services.ai.providers.openai_compatible_provider import OpenAICompatibleProvider

pytestmark = pytest.mark.asyncio


class _StubEmbeddingDelegate:
    async def embed(self, texts):
        return [[0.0] for _ in texts]


def _fake_response(content: str | None) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content, "reasoning": "thinking..."}}]},
        request=httpx.Request("POST", "https://example.test/chat/completions"),
    )


async def test_raises_when_provider_returns_null_content(monkeypatch):
    async def fake_post(self, url, headers=None, json=None):
        return _fake_response(None)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    provider = OpenAICompatibleProvider(
        base_url="https://example.test",
        api_key="k",
        model="m",
        embedding_delegate=_StubEmbeddingDelegate(),
    )

    with pytest.raises(ValueError, match="no content"):
        await provider.generate("prompt")


async def test_returns_content_when_present(monkeypatch):
    async def fake_post(self, url, headers=None, json=None):
        return _fake_response("hello world")

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    provider = OpenAICompatibleProvider(
        base_url="https://example.test",
        api_key="k",
        model="m",
        embedding_delegate=_StubEmbeddingDelegate(),
    )

    result = await provider.generate("prompt")

    assert result == "hello world"
