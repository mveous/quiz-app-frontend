from functools import lru_cache

from app.core.config import settings
from app.services.ai.provider import AIProvider
from app.services.ai.providers.bedrock_provider import BedrockProvider
from app.services.ai.providers.mock_provider import MockAIProvider
from app.services.ai.providers.ollama_provider import OllamaProvider
from app.services.ai.providers.openai_compatible_provider import OpenAICompatibleProvider
from app.services.ai.providers.shali_provider import ShaliProvider


@lru_cache
def get_ai_provider() -> AIProvider:
    if settings.ai_provider == "mock":
        return MockAIProvider()
    if settings.ai_provider == "shali":
        return ShaliProvider(
            generation_model_path=settings.shali_generation_model_path,
            embedding_model_path=settings.shali_embedding_model_path,
            n_gpu_layers=settings.shali_n_gpu_layers,
            n_ctx=settings.shali_n_ctx,
        )
    if settings.ai_provider == "ollama":
        return OllamaProvider(
            base_url=settings.ollama_base_url,
            generation_model=settings.ollama_generation_model,
            embedding_model=settings.ollama_embedding_model,
        )
    raise ValueError(f"Unknown AI_PROVIDER: {settings.ai_provider}")


@lru_cache
def get_quiz_generation_provider() -> AIProvider:
    """AI provider used specifically for generating quiz questions.

    Defaults to AI_PROVIDER (same as everywhere else). Set
    QUIZ_GENERATION_PROVIDER=bedrock to generate quiz text through Amazon Bedrock
    instead, while RAG embeddings stay on AI_PROVIDER (see BedrockProvider).
    """
    if settings.quiz_generation_provider == "bedrock":
        return BedrockProvider(
            model_id=settings.bedrock_model_id,
            region_name=settings.aws_region,
            embedding_delegate=get_ai_provider(),
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            aws_session_token=settings.aws_session_token,
            aws_bearer_token_bedrock=settings.aws_bearer_token_bedrock,
        )
    if settings.quiz_generation_provider == "openrouter":
        return OpenAICompatibleProvider(
            base_url="https://openrouter.ai/api/v1",
            api_key=settings.openrouter_api_key,
            model=settings.openrouter_model,
            embedding_delegate=get_ai_provider(),
        )
    return get_ai_provider()
