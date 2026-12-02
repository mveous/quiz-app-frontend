"""One-time setup: bootstrap the admin-managed AI provider table from .env.

Equivalent to entering each provider's key by hand in the admin panel
(/admin/ai-providers), just scriptable -- useful when you'd rather paste keys
into .env than through a browser form. Fill in whichever keys you have under
"Admin AI provider bootstrap" in .env, then run once from the backend/
directory:

    python scripts/seed_ai_providers.py

Safe to re-run: it upserts (updates existing rows, never duplicates), so
editing .env and re-running picks up new/changed keys. Every provider it
touches is enabled; each gets a distinct default priority so the fallback
order is deterministic out of the box -- adjust priorities afterward in the
admin panel if you want a different order. Providers with no key set in .env
are left untouched (not disabled, not deleted) so this never undoes something
configured by hand in the panel.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.core.security import encrypt_secret, mask_secret  # noqa: E402
from app.database.session import AsyncSessionLocal  # noqa: E402
from app.repositories.ai_provider_config_repository import AIProviderConfigRepository  # noqa: E402
from app.services.ai.provider_registry import get_provider_definition  # noqa: E402

# (provider key, .env-sourced api key, priority, base_url)
_BOOTSTRAP_PROVIDERS: list[tuple[str, str | None, int, str | None]] = [
    ("gemini", settings.gemini_api_key, 1, None),
    ("openai", settings.openai_api_key, 2, None),
    ("anthropic", settings.anthropic_api_key, 3, None),
    ("groq", settings.groq_api_key, 4, None),
    ("cerebras", settings.cerebras_api_key, 5, None),
    ("mistral", settings.mistral_api_key, 6, None),
    ("openrouter", settings.admin_openrouter_api_key, 7, None),
    ("cloudflare", settings.cloudflare_api_key, 8, settings.cloudflare_base_url),
    ("bedrock", settings.aws_bearer_token_bedrock, 9, None),
]


async def main() -> None:
    seeded = 0
    async with AsyncSessionLocal() as session:
        repo = AIProviderConfigRepository(session)
        for provider_key, api_key, priority, base_url in _BOOTSTRAP_PROVIDERS:
            if not api_key:
                continue
            if provider_key == "cloudflare" and not base_url:
                print("[skip] cloudflare: CLOUDFLARE_API_KEY is set but CLOUDFLARE_BASE_URL is empty")
                continue
            definition = get_provider_definition(provider_key)
            if definition is None:
                print(f"[skip] {provider_key}: not a recognized provider")
                continue

            await repo.upsert(
                provider=provider_key,
                category=definition.category,
                model=definition.default_model,
                base_url=base_url,
                enabled=True,
                priority=priority,
                encrypted_api_key=encrypt_secret(api_key),
                api_key_last_four=mask_secret(api_key)[-4:],
                clear_api_key=False,
            )
            print(f"[done] {definition.display_name}: enabled, priority {priority}, key ...{mask_secret(api_key)[-4:]}")
            seeded += 1
        await session.commit()

    if seeded == 0:
        print("Nothing to seed -- no provider keys are set under 'Admin AI provider bootstrap' in .env.")
    else:
        print(f"\nSeeded {seeded} provider(s). Review/adjust in the admin panel under AI Providers.")


if __name__ == "__main__":
    asyncio.run(main())
