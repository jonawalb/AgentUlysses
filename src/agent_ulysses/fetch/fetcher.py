"""HTTP fetcher with retries, rate limiting, user agent config, and error transparency.

Provides a unified HTTP client for all source adapters. Never silently swallows errors.
"""

import asyncio
import logging
import time
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from tenacity import (
    RetryError,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger("agent_ulysses.fetch")


class FetchError(Exception):
    """Raised when a fetch operation fails after all retries."""

    def __init__(self, url: str, message: str, status_code: Optional[int] = None):
        self.url = url
        self.status_code = status_code
        super().__init__(f"FetchError [{status_code}] {url}: {message}")


class FetchResult:
    """Result of a fetch operation with explicit status tracking."""

    def __init__(
        self,
        url: str,
        status_code: int,
        content: str,
        headers: dict,
        elapsed_seconds: float,
        is_success: bool,
        error: Optional[str] = None,
    ):
        self.url = url
        self.status_code = status_code
        self.content = content
        self.headers = headers
        self.elapsed_seconds = elapsed_seconds
        self.is_success = is_success
        self.error = error

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    @property
    def is_json(self) -> bool:
        return "application/json" in self.content_type

    @property
    def is_html(self) -> bool:
        return "text/html" in self.content_type


class Fetcher:
    """HTTP client with retries, rate limiting, and per-domain politeness.

    Args:
        user_agent: User-Agent header string.
        timeout: Request timeout in seconds.
        max_retries: Maximum retry attempts per request.
        retry_backoff: Backoff multiplier between retries.
        rate_limit_delay: Minimum seconds between requests to the same domain.
        verify_ssl: Whether to verify SSL certificates.
    """

    def __init__(
        self,
        user_agent: str = "AgentUlysses/0.1",
        timeout: float = 30.0,
        max_retries: int = 3,
        retry_backoff: float = 2.0,
        rate_limit_delay: float = 1.5,
        verify_ssl: bool = True,
    ):
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self.rate_limit_delay = rate_limit_delay
        self.verify_ssl = verify_ssl

        # Track last request time per domain for rate limiting
        self._domain_last_request: dict[str, float] = {}
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the async HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers={"User-Agent": self.user_agent},
                timeout=httpx.Timeout(self.timeout),
                verify=self.verify_ssl,
                follow_redirects=True,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _extract_domain(self, url: str) -> str:
        """Extract domain from URL for rate limiting."""
        return urlparse(url).netloc

    async def _enforce_rate_limit(self, domain: str, delay: Optional[float] = None) -> None:
        """Wait if needed to respect rate limits for a domain.

        Args:
            domain: The domain being accessed.
            delay: Override delay in seconds. Uses default if None.
        """
        effective_delay = delay if delay is not None else self.rate_limit_delay
        last_request = self._domain_last_request.get(domain, 0.0)
        elapsed = time.monotonic() - last_request
        if elapsed < effective_delay:
            wait_time = effective_delay - elapsed
            logger.debug("Rate limiting %s: waiting %.1fs", domain, wait_time)
            await asyncio.sleep(wait_time)
        self._domain_last_request[domain] = time.monotonic()

    async def get(
        self,
        url: str,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        rate_limit_delay: Optional[float] = None,
    ) -> FetchResult:
        """Perform a GET request with retries and rate limiting.

        Args:
            url: Target URL.
            params: Query parameters.
            headers: Additional headers.
            rate_limit_delay: Override rate limit for this source.

        Returns:
            FetchResult with response data.

        Raises:
            FetchError: If all retries are exhausted.
        """
        domain = self._extract_domain(url)
        client = await self._get_client()

        last_error: Optional[Exception] = None
        last_status: Optional[int] = None

        for attempt in range(1, self.max_retries + 1):
            await self._enforce_rate_limit(domain, rate_limit_delay)
            start_time = time.monotonic()

            try:
                logger.debug("GET %s (attempt %d/%d)", url, attempt, self.max_retries)
                response = await client.get(url, params=params, headers=headers)
                elapsed = time.monotonic() - start_time

                if response.status_code == 200:
                    logger.debug(
                        "GET %s → %d (%.2fs)", url, response.status_code, elapsed
                    )
                    return FetchResult(
                        url=str(response.url),
                        status_code=response.status_code,
                        content=response.text,
                        headers=dict(response.headers),
                        elapsed_seconds=elapsed,
                        is_success=True,
                    )

                # Non-200 but not worth retrying (4xx except 429)
                if 400 <= response.status_code < 500 and response.status_code != 429:
                    logger.warning(
                        "GET %s → %d (not retryable)", url, response.status_code
                    )
                    return FetchResult(
                        url=str(response.url),
                        status_code=response.status_code,
                        content=response.text,
                        headers=dict(response.headers),
                        elapsed_seconds=elapsed,
                        is_success=False,
                        error=f"HTTP {response.status_code}",
                    )

                # 429 or 5xx — retry
                last_status = response.status_code
                last_error = FetchError(
                    url, f"HTTP {response.status_code}", response.status_code
                )
                logger.warning(
                    "GET %s → %d (attempt %d, retrying)",
                    url,
                    response.status_code,
                    attempt,
                )

                if response.status_code == 429:
                    # Respect Retry-After header if present
                    retry_after = response.headers.get("Retry-After", "5")
                    try:
                        wait = float(retry_after)
                    except ValueError:
                        wait = 5.0
                    await asyncio.sleep(min(wait, 60.0))
                else:
                    await asyncio.sleep(self.retry_backoff * attempt)

            except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
                elapsed = time.monotonic() - start_time
                last_error = exc
                logger.warning(
                    "GET %s → %s (attempt %d, %.2fs)",
                    url,
                    type(exc).__name__,
                    attempt,
                    elapsed,
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_backoff * attempt)

        # All retries exhausted
        error_msg = f"All {self.max_retries} attempts failed. Last error: {last_error}"
        logger.error("GET %s FAILED: %s", url, error_msg)
        raise FetchError(url, error_msg, last_status)

    async def head(self, url: str) -> FetchResult:
        """Perform a HEAD request to check URL accessibility.

        Args:
            url: Target URL.

        Returns:
            FetchResult (content will be empty).
        """
        domain = self._extract_domain(url)
        client = await self._get_client()
        await self._enforce_rate_limit(domain)
        start_time = time.monotonic()

        try:
            response = await client.head(url)
            elapsed = time.monotonic() - start_time
            return FetchResult(
                url=str(response.url),
                status_code=response.status_code,
                content="",
                headers=dict(response.headers),
                elapsed_seconds=elapsed,
                is_success=200 <= response.status_code < 400,
            )
        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
            elapsed = time.monotonic() - start_time
            return FetchResult(
                url=url,
                status_code=0,
                content="",
                headers={},
                elapsed_seconds=elapsed,
                is_success=False,
                error=str(exc),
            )

    async def post_json(
        self,
        url: str,
        json_body: dict,
        headers: Optional[dict[str, str]] = None,
        rate_limit_delay: Optional[float] = None,
    ) -> FetchResult:
        """Perform a POST request with JSON body.

        Args:
            url: Target URL.
            json_body: JSON request body.
            headers: Additional headers.
            rate_limit_delay: Override rate limit for this source.

        Returns:
            FetchResult with response data.
        """
        domain = self._extract_domain(url)
        client = await self._get_client()
        await self._enforce_rate_limit(domain, rate_limit_delay)
        start_time = time.monotonic()

        try:
            response = await client.post(url, json=json_body, headers=headers)
            elapsed = time.monotonic() - start_time
            return FetchResult(
                url=str(response.url),
                status_code=response.status_code,
                content=response.text,
                headers=dict(response.headers),
                elapsed_seconds=elapsed,
                is_success=response.status_code == 200,
                error=None if response.status_code == 200 else f"HTTP {response.status_code}",
            )
        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
            elapsed = time.monotonic() - start_time
            logger.error("POST %s FAILED: %s", url, exc)
            raise FetchError(url, str(exc)) from exc
