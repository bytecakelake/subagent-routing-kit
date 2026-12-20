"""Shared HTTP client for the collectors (httpx).

Behavior aligned with urllib where httpx differs:
- Redirects: urllib follows them, httpx does not by default -> follow_redirects=True.
- HTTP errors: urllib raises on 4xx/5xx, httpx returns the response -> get_bytes calls raise_for_status.
- Retries: httpx transport retries cover connection errors only, not 5xx. No retries here.
httpx.Client is thread-safe, so threads share one client and reuse its connections.
"""
import httpx


def new_client(timeout):
    return httpx.Client(timeout=timeout, follow_redirects=True)


def get_bytes(client, url):
    r = client.get(url)
    r.raise_for_status()
    return r.content


def describe(exc):
    """One-line error text. httpx exceptions can have an empty str(), so the type is always included."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {exc}".rstrip(": ")
