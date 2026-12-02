import pytest

from app.database.session import AsyncSessionLocal
from app.repositories.ai_provider_config_repository import AIProviderConfigRepository
from app.services.ai.dynamic_router import ProviderFallbackRouter, build_quiz_generation_provider
from app.services.ai.provider import AIProvider
from app.services.ai.providers.bedrock_provider import BedrockProvider
from app.services.ai.providers.mock_provider import MockAIProvider

pytestmark = pytest.mark.asyncio


class _StubProvider(AIProvider):
    def __init__(self, name: str, *, fails: bool = False) -> None:
        self.name = name
        self.fails = fails
        self.calls = 0

    async def generate(self, prompt, *, max_tokens=2048, temperature=0.4, response_schema=None):
        self.calls += 1
        if self.fails:
            raise RuntimeError(f"{self.name} is down")
        return f"generated-by-{self.name}"

    async def embed(self, texts):
        return [[0.0] for _ in texts]


async def test_falls_back_to_static_provider_when_nothing_configured():
    async with AsyncSessionLocal() as session:
        provider = await build_quiz_generation_provider(session)
    assert isinstance(provider, MockAIProvider)


async def test_builds_bedrock_adapter_for_enabled_provider():
    async with AsyncSessionLocal() as session:
        await AIProviderConfigRepository(session).upsert(
            provider="bedrock",
            category="pro",
            model="us.amazon.nova-lite-v1:0",
            base_url=None,
            enabled=True,
            priority=1,
            encrypted_api_key=None,
            api_key_last_four=None,
            clear_api_key=False,
        )
        await session.commit()

        provider = await build_quiz_generation_provider(session)
    assert isinstance(provider, ProviderFallbackRouter)
    # Introspect rather than call generate(): that would hit the real AWS API.
    [(provider_key, adapter)] = provider._providers  # noqa: SLF001 - test-only introspection
    assert provider_key == "bedrock"
    assert isinstance(adapter, BedrockProvider)


async def test_disabled_provider_is_ignored():
    async with AsyncSessionLocal() as session:
        await AIProviderConfigRepository(session).upsert(
            provider="bedrock",
            category="pro",
            model="us.amazon.nova-lite-v1:0",
            base_url=None,
            enabled=False,
            priority=1,
            encrypted_api_key=None,
            api_key_last_four=None,
            clear_api_key=False,
        )
        await session.commit()

        provider = await build_quiz_generation_provider(session)
    assert isinstance(provider, MockAIProvider)


async def test_fallback_router_tries_next_provider_on_failure():
    primary = _StubProvider("primary", fails=True)
    secondary = _StubProvider("secondary")
    router = ProviderFallbackRouter(
        [("primary", primary), ("secondary", secondary)], embedding_delegate=secondary
    )

    result = await router.generate("prompt")

    assert result == "generated-by-secondary"
    assert primary.calls == 1
    assert secondary.calls == 1


async def test_fallback_router_raises_when_all_providers_fail():
    primary = _StubProvider("primary", fails=True)
    secondary = _StubProvider("secondary", fails=True)
    router = ProviderFallbackRouter(
        [("primary", primary), ("secondary", secondary)], embedding_delegate=secondary
    )

    with pytest.raises(RuntimeError, match="secondary is down"):
        await router.generate("prompt")
