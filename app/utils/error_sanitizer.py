import httpx


def sanitize_task_error(exc: Exception) -> str:
    """Reduces an exception to a message safe to persist and return via the API.

    Third-party HTTP client exceptions (httpx) can embed the full request --
    including query-string credentials or internal URLs -- in their string
    representation. Only their status code (if any) is safe to surface;
    everything else is collapsed to a fixed, generic message. Exceptions raised
    by our own code (e.g. "Provider returned no content") are trusted as-is.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        return f"Upstream provider returned HTTP {exc.response.status_code}."
    if isinstance(exc, httpx.RequestError):
        return "Upstream provider request failed (network error)."
    return str(exc)[:1000]
