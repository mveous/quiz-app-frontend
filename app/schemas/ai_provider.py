from pydantic import BaseModel, ConfigDict, Field, field_validator


class AIProviderConfigurationOut(BaseModel):
    """Deliberately excludes API secrets -- only a non-secret masking hint is exposed."""

    provider: str
    display_name: str
    category: str
    model: str
    base_url: str | None
    enabled: bool
    priority: int
    api_key_configured: bool
    api_key_last_four: str | None
    supports_embeddings: bool

    model_config = ConfigDict(from_attributes=True)


class SaveAIProviderConfigurationIn(BaseModel):
    model: str = Field(min_length=1, max_length=255)
    base_url: str | None = None
    api_key: str | None = None
    enabled: bool = True
    priority: int = Field(default=1, ge=1, le=100)

    @field_validator("model")
    @classmethod
    def _model_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("model must not be blank")
        return stripped


class AIProviderTestResultOut(BaseModel):
    provider: str
    valid_configuration: bool
    reachable: bool
    message: str


class AIUsageSummaryOut(BaseModel):
    provider: str
    model: str
    request_count: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
