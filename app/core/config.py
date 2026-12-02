from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "local"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    frontend_origin: str = "http://localhost:3000"

    database_url: str = "postgresql+asyncpg://mveousquiz:change-me-locally@localhost:5432/mveousquiz"

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    jwt_secret_key: str = "insecure-dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    password_reset_token_expire_minutes: int = 30

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    smtp_from_email: str = "noreply@mveousquiz.local"
    smtp_from_name: str = "MveousQuiz"

    ai_provider: str = "shali"
    shali_generation_model_path: str = "models/Qwen2.5-7B-Instruct-Q4_K_M.gguf"
    shali_embedding_model_path: str = "models/nomic-embed-text-v1.5.Q4_K_M.gguf"
    shali_n_gpu_layers: int = -1
    shali_n_ctx: int = 8192
    ollama_base_url: str = "http://localhost:11434"
    ollama_generation_model: str = "llama3.1:8b"
    ollama_embedding_model: str = "nomic-embed-text"
    ai_embedding_dim: int = 768

    # Quiz generation can be pointed at Amazon Bedrock independently of AI_PROVIDER;
    # embeddings/RAG always stay on AI_PROVIDER since document chunks already stored
    # in pgvector were embedded with that model, not Bedrock's.
    quiz_generation_provider: str = "shali"
    bedrock_model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_session_token: str | None = None
    aws_bearer_token_bedrock: str | None = None

    # Set QUIZ_GENERATION_PROVIDER=openrouter for a free, no-download, cloud-hosted
    # model via OpenRouter (https://openrouter.ai/keys) -- e.g. a ":free"-suffixed
    # model. Embeddings/RAG still stay on AI_PROVIDER above.
    openrouter_api_key: str | None = None
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"

    rate_limit_auth_per_minute: int = 10
    rate_limit_ai_generation_per_minute: int = 5
    rate_limit_document_upload_per_minute: int = 10

    document_max_file_size_mb: int = 5
    document_max_chars: int = 200_000
    rag_top_k: int = 5
    rag_max_context_chars: int = 6000

    web_search_enabled: bool = True
    web_search_max_articles: int = 2
    web_search_max_chars_per_article: int = 1500
    web_search_timeout_seconds: float = 8.0

    # Fernet key encrypting admin-managed AI provider API keys at rest. The default
    # below is a fixed, publicly-known dev value -- every non-local environment must
    # override it, and startup refuses to run in production with it left in place.
    ai_provider_encryption_key: str = "fEnPpuG-RJTDOqpT7SnZgrrW2Lipz-H6hpu4ERpuJBI="
    ai_provider_local_host_allowlist: str = "localhost,127.0.0.1,::1"

    # Default daily quiz-generation quota for a user with no per-user override
    # (an admin can raise or lower it via PATCH /admin/users/{id}/quiz-limits).
    default_daily_quiz_limit: int = 5

    # Read only by scripts/seed_ai_providers.py to bootstrap the admin-managed
    # provider table from .env instead of the admin UI -- never read at
    # request time. See .env.example for how to use these.
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    groq_api_key: str | None = None
    cerebras_api_key: str | None = None
    mistral_api_key: str | None = None
    admin_openrouter_api_key: str | None = None
    cloudflare_api_key: str | None = None
    cloudflare_base_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

_INSECURE_DEFAULT_ENCRYPTION_KEY = "fEnPpuG-RJTDOqpT7SnZgrrW2Lipz-H6hpu4ERpuJBI="

if settings.environment == "production" and (
    not settings.ai_provider_encryption_key
    or settings.ai_provider_encryption_key == _INSECURE_DEFAULT_ENCRYPTION_KEY
):
    raise RuntimeError(
        "AI_PROVIDER_ENCRYPTION_KEY must be set to a unique Fernet key in production "
        "(generate with: python -c \"from cryptography.fernet import Fernet; "
        'print(Fernet.generate_key().decode())"), and must not be left as the '
        "insecure development default."
    )
