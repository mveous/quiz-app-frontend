from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderDefinition:
    """Server-owned facts about a provider the admin panel can configure.

    The category and test strategy are never trusted from the client -- only
    `model`, `base_url`, `api_key`, `enabled`, and `priority` are admin-editable.
    """

    key: str
    display_name: str
    category: str  # "local" | "pro"
    needs_api_key: bool
    supports_embeddings: bool
    test_kind: str
    default_model: str
    default_base_url: str | None = None
    fixed_base_url: str | None = None  # non-None -> admin cannot override base_url


PROVIDER_REGISTRY: dict[str, ProviderDefinition] = {
    "openai": ProviderDefinition(
        key="openai",
        display_name="OpenAI",
        category="pro",
        needs_api_key=True,
        supports_embeddings=True,
        test_kind="openai_compatible",
        default_model="gpt-4.1-mini",
        fixed_base_url="https://api.openai.com/v1",
    ),
    "anthropic": ProviderDefinition(
        key="anthropic",
        display_name="Anthropic",
        category="pro",
        needs_api_key=True,
        supports_embeddings=False,
        test_kind="anthropic",
        default_model="claude-haiku-4-5",
        fixed_base_url="https://api.anthropic.com/v1",
    ),
    "gemini": ProviderDefinition(
        key="gemini",
        display_name="Google Gemini",
        category="pro",
        needs_api_key=True,
        supports_embeddings=True,
        test_kind="gemini",
        default_model="gemini-2.5-flash",
        fixed_base_url="https://generativelanguage.googleapis.com/v1beta",
    ),
    "groq": ProviderDefinition(
        key="groq",
        display_name="Groq",
        category="pro",
        needs_api_key=True,
        supports_embeddings=False,
        test_kind="openai_compatible",
        default_model="llama-3.3-70b-versatile",
        fixed_base_url="https://api.groq.com/openai/v1",
    ),
    "cerebras": ProviderDefinition(
        key="cerebras",
        display_name="Cerebras",
        category="pro",
        needs_api_key=True,
        supports_embeddings=False,
        test_kind="openai_compatible",
        default_model="llama-3.3-70b",
        fixed_base_url="https://api.cerebras.ai/v1",
    ),
    "mistral": ProviderDefinition(
        key="mistral",
        display_name="Mistral",
        category="pro",
        needs_api_key=True,
        supports_embeddings=True,
        test_kind="openai_compatible",
        default_model="mistral-small-latest",
        fixed_base_url="https://api.mistral.ai/v1",
    ),
    "openrouter": ProviderDefinition(
        key="openrouter",
        display_name="OpenRouter",
        category="pro",
        needs_api_key=True,
        supports_embeddings=False,
        test_kind="openai_compatible",
        default_model="google/gemini-2.5-flash",
        fixed_base_url="https://openrouter.ai/api/v1",
    ),
    "cloudflare": ProviderDefinition(
        key="cloudflare",
        display_name="Cloudflare Workers AI",
        category="pro",
        needs_api_key=True,
        supports_embeddings=False,
        test_kind="openai_compatible",
        default_model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        # Cloudflare's OpenAI-compatible endpoint is account-scoped
        # (.../accounts/{account_id}/ai/v1) -- there is no single fixed URL,
        # so the admin must supply their own account's endpoint. This is the
        # one remaining provider whose base_url is admin-editable, so its
        # real-traffic adapter construction goes through the same SSRF check
        # as the connection-test path (see dynamic_router._build_adapter).
        default_base_url=None,
    ),
    "bedrock": ProviderDefinition(
        key="bedrock",
        display_name="Amazon Bedrock",
        category="pro",
        needs_api_key=True,
        supports_embeddings=False,
        test_kind="bedrock",
        default_model="us.amazon.nova-lite-v1:0",
    ),
}


def get_provider_definition(provider_key: str) -> ProviderDefinition | None:
    return PROVIDER_REGISTRY.get(provider_key)
