from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationFailedError
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models.ai_provider_config import AIProviderConfig
from app.repositories.ai_provider_config_repository import AIProviderConfigRepository
from app.repositories.ai_usage_log_repository import AIUsageLogRepository
from app.schemas.ai_provider import (
    AIProviderConfigurationOut,
    AIProviderTestResultOut,
    AIUsageSummaryOut,
    SaveAIProviderConfigurationIn,
)
from app.services.ai.connection_test import run_connection_test, validate_outbound_url
from app.services.ai.provider_registry import ProviderDefinition, get_provider_definition


class AIProviderConfigService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = AIProviderConfigRepository(session)
        self._usage_logs = AIUsageLogRepository(session)

    async def list_configurations(self) -> list[AIProviderConfigurationOut]:
        records = await self._repo.list_all()
        return [self._to_out(record) for record in records]

    async def get_usage_summary(self) -> list[AIUsageSummaryOut]:
        rows = await self._usage_logs.summarize_by_provider_and_model()
        return [AIUsageSummaryOut(**row) for row in rows]

    async def save_configuration(
        self, provider_key: str, payload: SaveAIProviderConfigurationIn
    ) -> AIProviderConfigurationOut:
        definition = self._require_definition(provider_key)

        base_url = self._resolve_base_url(definition, payload.base_url)
        if definition.needs_api_key:
            existing = await self._repo.get_by_provider(provider_key)
            has_key = bool(existing and existing.encrypted_api_key) or bool(
                payload.api_key and payload.api_key.strip()
            )
            if not has_key:
                raise ValidationFailedError(f"{definition.display_name} requires an API key")

        encrypted_api_key: str | None = None
        api_key_last_four: str | None = None
        clear_api_key = payload.api_key is not None and payload.api_key.strip() == ""
        if payload.api_key and payload.api_key.strip():
            key = payload.api_key.strip()
            encrypted_api_key = encrypt_secret(key)
            api_key_last_four = mask_secret(key)[-4:]

        record = await self._repo.upsert(
            provider=provider_key,
            category=definition.category,
            model=payload.model.strip(),
            base_url=base_url,
            enabled=payload.enabled,
            priority=payload.priority,
            encrypted_api_key=encrypted_api_key,
            api_key_last_four=api_key_last_four,
            clear_api_key=clear_api_key,
        )
        await self._session.commit()
        return self._to_out(record)

    async def test_configuration(self, provider_key: str) -> AIProviderTestResultOut:
        definition = self._require_definition(provider_key)
        record = await self._repo.get_by_provider(provider_key)
        if record is None:
            raise NotFoundError("Save this provider before testing its connection")

        valid_configuration = bool(record.model) and (
            not definition.needs_api_key or bool(record.encrypted_api_key)
        )
        if not valid_configuration:
            return AIProviderTestResultOut(
                provider=provider_key,
                valid_configuration=False,
                reachable=False,
                message="Provider is missing required configuration.",
            )

        target_url = definition.fixed_base_url or record.base_url or definition.default_base_url
        if target_url:
            local_allowlist = {
                host.strip().lower()
                for host in settings.ai_provider_local_host_allowlist.split(",")
                if host.strip()
            }
            validate_outbound_url(target_url, category=definition.category, local_allowlist=local_allowlist)

        api_key = None
        if record.encrypted_api_key:
            api_key = decrypt_secret(record.encrypted_api_key)

        reachable, message = await run_connection_test(
            definition, base_url=record.base_url, api_key=api_key, model=record.model
        )
        return AIProviderTestResultOut(
            provider=provider_key,
            valid_configuration=True,
            reachable=reachable,
            message=message,
        )

    def _resolve_base_url(self, definition: ProviderDefinition, requested: str | None) -> str | None:
        if definition.fixed_base_url:
            return None  # not admin-editable; runtime always uses the registry value
        return requested.strip() if requested and requested.strip() else definition.default_base_url

    def _require_definition(self, provider_key: str) -> ProviderDefinition:
        definition = get_provider_definition(provider_key)
        if definition is None:
            raise NotFoundError(f"Unknown AI provider: {provider_key}")
        return definition

    def _to_out(self, record: AIProviderConfig) -> AIProviderConfigurationOut:
        definition = get_provider_definition(record.provider)
        display_name = definition.display_name if definition else record.provider
        supports_embeddings = definition.supports_embeddings if definition else False
        return AIProviderConfigurationOut(
            provider=record.provider,
            display_name=display_name,
            category=record.category,
            model=record.model,
            base_url=record.base_url,
            enabled=record.enabled,
            priority=record.priority,
            api_key_configured=bool(record.encrypted_api_key),
            api_key_last_four=record.api_key_last_four,
            supports_embeddings=supports_embeddings,
        )
