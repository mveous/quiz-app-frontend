from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_usage_log import AIUsageLog


class AIUsageLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def summarize_by_provider_and_model(self) -> list[dict]:
        result = await self._session.execute(
            select(
                AIUsageLog.provider,
                AIUsageLog.model,
                func.count().label("request_count"),
                func.coalesce(func.sum(AIUsageLog.prompt_tokens), 0).label("prompt_tokens"),
                func.coalesce(func.sum(AIUsageLog.completion_tokens), 0).label("completion_tokens"),
                func.coalesce(func.sum(AIUsageLog.total_tokens), 0).label("total_tokens"),
            )
            .group_by(AIUsageLog.provider, AIUsageLog.model)
            .order_by(AIUsageLog.provider, AIUsageLog.model)
        )
        return [dict(row._mapping) for row in result.all()]
