from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_provider_config import AIProviderConfig


class AIProviderConfigRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_all(self) -> list[AIProviderConfig]:
        result = await self._session.execute(
            select(AIProviderConfig).order_by(AIProviderConfig.priority.asc())
        )
        return list(result.scalars().all())

    async def get_by_provider(self, provider: str) -> AIProviderConfig | None:
        result = await self._session.execute(
            select(AIProviderConfig).where(AIProviderConfig.provider == provider)
        )
        return result.scalar_one_or_none()

    async def upsert(
        self,
        provider: str,
        category: str,
        model: str,
        base_url: str | None,
        enabled: bool,
        priority: int,
        encrypted_api_key: str | None,
        api_key_last_four: str | None,
        clear_api_key: bool,
    ) -> AIProviderConfig:
        record = await self.get_by_provider(provider)
        is_new = record is None
        if is_new:
            record = AIProviderConfig(provider=provider, category=category)
            self._session.add(record)

        self._apply_fields(
            record,
            category=category,
            model=model,
            base_url=base_url,
            enabled=enabled,
            priority=priority,
            encrypted_api_key=encrypted_api_key,
            api_key_last_four=api_key_last_four,
            clear_api_key=clear_api_key,
        )

        if not is_new:
            await self._session.flush()
            return record

        # Two concurrent first-saves of the same not-yet-configured provider can
        # both observe "not found" above and both attempt an insert; the
        # loser's unique-constraint violation on `provider` is caught here and
        # recovered by re-fetching and updating the winner's row (upsert
        # semantics), rather than surfacing a raw 500 to the admin.
        try:
            async with self._session.begin_nested():
                await self._session.flush()
            return record
        except IntegrityError:
            self._session.expunge(record)
            existing = await self.get_by_provider(provider)
            if existing is None:
                raise
            self._apply_fields(
                existing,
                category=category,
                model=model,
                base_url=base_url,
                enabled=enabled,
                priority=priority,
                encrypted_api_key=encrypted_api_key,
                api_key_last_four=api_key_last_four,
                clear_api_key=clear_api_key,
            )
            await self._session.flush()
            return existing

    @staticmethod
    def _apply_fields(
        record: AIProviderConfig,
        *,
        category: str,
        model: str,
        base_url: str | None,
        enabled: bool,
        priority: int,
        encrypted_api_key: str | None,
        api_key_last_four: str | None,
        clear_api_key: bool,
    ) -> None:
        record.category = category
        record.model = model
        record.base_url = base_url
        record.enabled = enabled
        record.priority = priority
        if clear_api_key:
            record.encrypted_api_key = None
            record.api_key_last_four = None
        elif encrypted_api_key is not None:
            record.encrypted_api_key = encrypted_api_key
            record.api_key_last_four = api_key_last_four
