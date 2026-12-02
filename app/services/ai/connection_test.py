import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.core.exceptions import ValidationFailedError
from app.services.ai.provider_registry import ProviderDefinition

logger = logging.getLogger("mveousquiz")

_GENERIC_FAILURE_MESSAGE = "Connection test failed. Check the URL, model, and credentials."
_TIMEOUT = httpx.Timeout(5.0, connect=5.0)


def _resolved_addresses_are_safe(host: str, *, allow_loopback_only: bool) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False

    for info in infos:
        raw_ip = info[4][0]
        try:
            ip = ipaddress.ip_address(raw_ip.split("%")[0])
        except ValueError:
            return False
        if allow_loopback_only:
            if not ip.is_loopback:
                return False
        else:
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_reserved
                or ip.is_multicast
                or ip.is_unspecified
            ):
                return False
    return True


def validate_outbound_url(url: str, *, category: str, local_allowlist: set[str]) -> None:
    """Raises ValidationFailedError if `url` is unsafe to connect to for a test call.

    Local-category providers may only target loopback (or an explicit admin
    allowlist entry). Pro-category providers with an admin-supplied URL ("custom")
    must use HTTPS and must not resolve to a private/loopback/reserved address --
    this is the SSRF boundary for arbitrary admin-entered endpoints.
    """
    parts = urlsplit(url)

    if parts.username or parts.password:
        raise ValidationFailedError("Provider URL must not contain embedded credentials")

    host = parts.hostname
    if not host:
        raise ValidationFailedError("Provider URL is invalid")

    is_allowlisted_local_host = host.lower() in local_allowlist

    if category == "local":
        if parts.scheme not in ("http", "https"):
            raise ValidationFailedError("Provider URL must use http or https")
        if is_allowlisted_local_host:
            return
        if not _resolved_addresses_are_safe(host, allow_loopback_only=True):
            raise ValidationFailedError(
                "Local provider URLs must resolve to localhost/127.0.0.1/::1"
            )
        return

    # "pro" category with an admin-supplied URL (i.e. the "custom" provider).
    if parts.scheme != "https":
        raise ValidationFailedError("Provider URL must use https")
    if not _resolved_addresses_are_safe(host, allow_loopback_only=False):
        raise ValidationFailedError("Provider URL resolves to a disallowed address")


async def run_connection_test(
    definition: ProviderDefinition,
    *,
    base_url: str | None,
    api_key: str | None,
    model: str,
) -> tuple[bool, str]:
    """Runs a minimal, no-content health check. Never sends quiz/user content.

    Returns (reachable, message). Message is always a fixed, generic string --
    it never echoes provider response bodies or exception internals, which could
    otherwise leak credentials or infrastructure details.
    """
    if definition.test_kind == "bedrock":
        return await asyncio.to_thread(_probe_bedrock, model, api_key)

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=False) as client:
            response = await _probe(client, definition, base_url=base_url, api_key=api_key)
        if response.status_code < 500:
            return True, "Connection succeeded."
        return False, _GENERIC_FAILURE_MESSAGE
    except ValidationFailedError:
        raise
    except Exception:
        logger.warning("AI provider connection test failed for %s", definition.key)
        return False, _GENERIC_FAILURE_MESSAGE


def _probe_bedrock(model: str, api_key: str | None) -> tuple[bool, str]:
    import os

    import boto3

    if api_key:
        os.environ["AWS_BEARER_TOKEN_BEDROCK"] = api_key
    client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
    try:
        client.converse(
            modelId=model,
            messages=[{"role": "user", "content": [{"text": "ping"}]}],
            inferenceConfig={"maxTokens": 1, "temperature": 0},
        )
        return True, "Connection succeeded."
    except Exception:
        logger.warning("Bedrock connection test failed")
        return False, _GENERIC_FAILURE_MESSAGE


async def _probe(
    client: httpx.AsyncClient,
    definition: ProviderDefinition,
    *,
    base_url: str | None,
    api_key: str | None,
) -> httpx.Response:
    # "bedrock" is handled separately by `_probe_bedrock` before `_probe` is
    # ever called, so only "gemini", "anthropic", and "openai_compatible"
    # (OpenAI, Groq, Cerebras, Mistral, OpenRouter, Cloudflare) reach here.
    kind = definition.test_kind
    url = definition.fixed_base_url or base_url or definition.default_base_url

    if kind == "gemini":
        return await client.get(f"{url}/models", headers={"x-goog-api-key": api_key or ""})

    if kind == "anthropic":
        headers = {"x-api-key": api_key or "", "anthropic-version": "2023-06-01"}
        return await client.get(f"{url}/models", headers=headers)

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    return await client.get(f"{url}/models", headers=headers)
