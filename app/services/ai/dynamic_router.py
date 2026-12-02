import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ValidationFailedError
from app.core.security import decrypt_secret
from app.models.ai_provider_config import AIProviderConfig
from app.repositories.ai_provider_config_repository import AIProviderConfigRepository
from app.services.ai.connection_test import validate_outbound_url
from app.services.ai.factory import get_ai_provider, get_quiz_generation_provider
from app.services.ai.provider import AIProvider
from app.services.ai.provider_registry import ProviderDefinition, get_provider_definition
from app.services.ai.providers.anthropic_provider import AnthropicProvider
from app.services.ai.providers.bedrock_provider import BedrockProvider
from app.services.ai.providers.gemini_provider import GeminiProvider
from app.services.ai.providers.openai_compatible_provider import OpenAICompatibleProvider

logger = logging.getLogger("mveousquiz")


class ProviderFallbackRouter(AIProvider):
    """Tries admin-configured providers in ascending priority order.

    Any failure (transient or otherwise) moves on to the next enabled provider
    for this request; it never retries the same provider automatically, and
    logs which provider ultimately served the request as non-secret metadata
    (see docs/architecture/ai-provider-management-security.md).
    """

    def __init__(self, providers: list[tuple[str, AIProvider]], embedding_delegate: AIProvider) -> None:
        self._providers = providers
        self._embedding_delegate = embedding_delegate
        # Populated as a side effect of the most recent successful `generate()`
        # call, for admin-facing usage tracking (see AIUsageLog). None until
        # then, or if the serving provider's response had no usage metadata.
        self.last_provider_key: str | None = None
        self.last_usage: dict | None = None

    async def generate(
        self,
        prompt: str,
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
        response_schema: dict | None = None,
    ) -> str:
        last_exc: Exception | None = None
        for provider_key, provider in self._providers:
            try:
                result = await provider.generate(
                    prompt,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_schema=response_schema,
                )
                logger.info("Quiz generation served by AI provider: %s", provider_key)
                self.last_provider_key = provider_key
                self.last_usage = getattr(provider, "last_usage", None)
                return result
            except Exception as exc:  # noqa: BLE001 - deliberately broad: fall through to next provider
                logger.warning("AI provider %s failed, trying next enabled provider", provider_key)
                last_exc = exc
        raise last_exc or RuntimeError("No enabled AI provider is configured")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._embedding_delegate.embed(texts)


async def build_quiz_generation_provider(session: AsyncSession) -> AIProvider:
    """Prefers admin-configured providers (highest priority first); falls back to
    the static AI_PROVIDER/QUIZ_GENERATION_PROVIDER .env configuration when the
    admin hasn't configured any enabled provider yet."""
    records = await AIProviderConfigRepository(session).list_all()
    enabled = [r for r in records if r.enabled]
    if not enabled:
        return get_quiz_generation_provider()

    embedding_delegate = get_ai_provider()
    providers: list[tuple[str, AIProvider]] = []
    for record in enabled:
        definition = get_provider_definition(record.provider)
        if definition is None:
            continue
        try:
            adapter = _build_adapter(record, definition, embedding_delegate)
        except ValidationFailedError:
            logger.warning("AI provider %s has an unsafe base URL, skipping", record.provider)
            continue
        if adapter is not None:
            providers.append((record.provider, adapter))

    if not providers:
        return get_quiz_generation_provider()
    # Always wrap in the router, even for a single provider, so
    # `last_provider_key`/`last_usage` are uniformly available to callers
    # (quiz_generation_service reads them for admin-facing usage tracking)
    # regardless of how many admin-configured providers are enabled.
    return ProviderFallbackRouter(providers, embedding_delegate)


def _build_adapter(
    record: AIProviderConfig,
    definition: ProviderDefinition,
    embedding_delegate: AIProvider,
) -> AIProvider | None:
    api_key = decrypt_secret(record.encrypted_api_key) if record.encrypted_api_key else None
    base_url = definition.fixed_base_url or record.base_url or definition.default_base_url

    if definition.test_kind == "bedrock":
        return BedrockProvider(
            model_id=record.model,
            region_name=settings.aws_region,
            embedding_delegate=embedding_delegate,
            aws_bearer_token_bedrock=api_key,
        )
    if not api_key or not base_url:
        return None
    if definition.fixed_base_url is None:
        # Admin-supplied endpoint (currently only Cloudflare Workers AI, whose
        # OpenAI-compatible URL is account-scoped, e.g. .../accounts/{id}/ai/v1)
        # -- validate on every real request, not just when an admin clicks
        # "Test connection", so a bad/unsafe URL can't reach live traffic.
        validate_outbound_url(base_url, category=definition.category, local_allowlist=set())
    if definition.test_kind == "anthropic":
        return AnthropicProvider(
            base_url=base_url, api_key=api_key, model=record.model, embedding_delegate=embedding_delegate
        )
    if definition.test_kind == "gemini":
        return GeminiProvider(
            base_url=base_url, api_key=api_key, model=record.model, embedding_delegate=embedding_delegate
        )
    # openai_compatible: OpenAI, Groq, Cerebras, Mistral, OpenRouter, Cloudflare.
    return OpenAICompatibleProvider(
        base_url=base_url, api_key=api_key, model=record.model, embedding_delegate=embedding_delegate
    )
