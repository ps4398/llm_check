"""OpenAI-compatible API client built on the standard library only.

Talks to any endpoint implementing the ``/chat/completions`` contract
(OpenAI, Anthropic's OpenAI-compatible surface, GLM/Z.ai, OpenRouter,
local vLLM/Ollama, and the long tail of aggregators the product targets).

Design constraints:
- **Zero dependencies.** Uses :mod:`urllib.request`, :mod:`json`, :mod:`time`.
- Captures ``usage.prompt_tokens`` / ``usage.completion_tokens`` for forensics.
- Measures wall-clock latency per request.
- Retries on ``429`` / ``5xx`` with exponential backoff.
- Supports explicit reasoning-disable flags where the vendor honors them
  (OpenAI ``reasoning_effort``, Anthropic ``thinking``, generic ``reasoning``).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional

__all__ = [
    "ApiResponse",
    "ApiClient",
    "ApiError",
    "resolve_api_key",
]

DEFAULT_TIMEOUT: float = 60.0
DEFAULT_MAX_RETRIES: int = 4


class ApiError(RuntimeError):
    """Raised when the API call fails after all retries."""

    def __init__(self, message: str, status: int = 0, body: str = ""):
        super().__init__(message)
        self.status = status
        self.body = body


@dataclass
class ApiResponse:
    """Decoded response from a single ``/chat/completions`` call."""

    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    raw: Optional[dict] = None


def resolve_api_key(env_var: Optional[str], explicit: Optional[str] = None) -> str:
    """Resolve an API key from an explicit value or an environment variable.

    Parameters
    ----------
    env_var:
        Name of the environment variable to read if ``explicit`` is None.
    explicit:
        If provided, used directly (useful for tests).
    """
    if explicit:
        return explicit
    if env_var:
        value = os.environ.get(env_var)
        if not value:
            raise ApiError(
                f"API key environment variable {env_var!r} is not set or empty."
            )
        return value
    raise ApiError("No API key provided (need --api-key-env or an explicit key).")


class ApiClient:
    """Minimal OpenAI-compatible chat-completions client."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        user_agent: str = "llm-fingerprint-verify/1.0",
        rate_limit_rpm: Optional[int] = None,
    ):
        # Normalize the base URL to end with /chat/completions.
        self.chat_url = self._normalize_chat_url(base_url)
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.user_agent = user_agent
        # Cache of the suppression field set that the endpoint accepted, so we
        # skip the fallback dance after the first successful probe. None until
        # a strategy has been confirmed working.
        self._working_suppression: Optional[dict] = None
        # Optional proactive client-side throttle. When set, the client enforces
        # a minimum spacing between successive requests so we stay under the
        # provider's RPM ceiling instead of hammering it and burning the retry
        # budget on 429s. ``_last_send_monotonic`` records the last successful
        # send for the spacing calculation.
        self.min_interval_s = (60.0 / rate_limit_rpm) if rate_limit_rpm else 0.0
        self._last_send_monotonic: float = 0.0

    @staticmethod
    def _normalize_chat_url(base_url: str) -> str:
        url = base_url.rstrip("/")
        if url.endswith("/chat/completions"):
            return url
        if url.endswith("/v1"):
            return url + "/chat/completions"
        if url.endswith("/openai/v1"):
            return url + "/chat/completions"
        # If the user passed a bare host, append /v1/chat/completions.
        if "/v1" not in url:
            return url + "/v1/chat/completions"
        return url + "/chat/completions"

    def chat(
        self,
        model: str,
        prompt: str,
        *,
        temperature: float = 1.0,
        max_tokens: int = 16,
        reasoning: str = "off",
        extra_body: Optional[dict[str, Any]] = None,
    ) -> ApiResponse:
        """Send a single user prompt and return the decoded response.

        Parameters
        ----------
        model:
            Model id to request (e.g. ``"claude-opus-4-8"``).
        prompt:
            The user message.
        temperature:
            Sampling temperature. Should be ``1.0`` for fingerprinting.
        max_tokens:
            Cap on completion length. 16 is enough for single-token probes.
        reasoning:
            ``"off"`` (default) attempts to disable vendor reasoning fields so
            they don't pollute the answer; ``"on"`` leaves them untouched.
        extra_body:
            Optional dict merged into the request body (vendor extensions).

        Notes
        -----
        Different providers validate the request body with different strictness.
        Lenient endpoints (OpenAI, OpenRouter) ignore unrecognized reasoning-
        suppression fields; strict ones (Venice) reject the whole request with
        HTTP 400. To work across both, suppression is attempted in a shrinking
        sequence and a 400 that names a suppression field triggers an immediate
        retry with the next smaller set — never counting against the 5xx/429
        retry budget. Once a working strategy is found, it is cached on the
        client so subsequent probes skip the probes.
        """
        strategies = self._suppression_strategies(reasoning)
        # Use the cached working strategy if we have one (and it's still valid).
        cached = self._working_suppression
        if cached is not None and cached in strategies:
            strategies = [cached]

        last_error: Optional[ApiError] = None
        for suppression in strategies:
            body = self._build_body(
                model, prompt, temperature, max_tokens, suppression, extra_body
            )
            try:
                return self._post(body)
            except _SuppressionRejected as exc:
                # This 400 blames a suppression field; try a smaller set.
                last_error = exc.api_error
                continue
            except ApiError:
                raise  # Non-suppression errors propagate to the caller.
        # No suppression set was accepted; surface the last 400 we got.
        assert last_error is not None
        raise last_error

    # -- request construction -------------------------------------------------

    @staticmethod
    def _suppression_strategies(reasoning: str) -> list[dict[str, Any]]:
        """Return an ordered list of reasoning-suppression field sets.

        Ordered from richest (works on lenient endpoints) to empty (works on
        strict endpoints). When ``reasoning == "on"`` no suppression is applied
        and a single empty strategy is used.
        """
        if reasoning != "off":
            return [{}]
        # Each strategy is a self-contained set of vendor fields. Endpoints
        # that don't recognize a field ignore it; strict endpoints reject.
        return [
            # 1. Full multi-vendor set (OpenAI + Anthropic-style + generic).
            {
                "reasoning_effort": "minimal",
                "thinking": {"type": "disabled"},
                "reasoning": False,
            },
            # 2. Just the widely-accepted string field.
            {"reasoning_effort": "minimal"},
            # 3. No suppression at all (last resort for strict validators).
            {},
        ]

    @staticmethod
    def _build_body(
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        suppression: dict[str, Any],
        extra_body: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if suppression:
            body.update(suppression)
        if extra_body:
            body.update(extra_body)
        return body

    def _pace(self) -> None:
        """Sleep, if needed, so successive requests respect ``min_interval_s``.

        No-op when no client-side rate limit is configured. The cadence is
        measured from the last *send* (successful or failed) so retries keep a
        steady spacing rather than bursting after a wait.
        """
        if not self.min_interval_s:
            return
        elapsed = time.monotonic() - self._last_send_monotonic
        remaining = self.min_interval_s - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def _post(self, body: dict[str, Any]) -> ApiResponse:
        """Send one request with retry on transient errors; raise on 400/4xx.

        Raises :class:`_SuppressionRejected` (a private signal) when the 400
        response blames a reasoning-suppression field, so :meth:`chat` can fall
        back to a smaller suppression set. All other errors surface as
        :class:`ApiError`.
        """
        payload = json.dumps(body).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }

        last_error: Optional[ApiError] = None
        for attempt in range(self.max_retries + 1):
            # Proactive client-side throttle: keep successive requests at least
            # ``min_interval_s`` apart so we don't blow the RPM ceiling. This
            # runs on every attempt (including retries) for a steady cadence.
            self._pace()
            start = time.monotonic()
            try:
                request = urllib.request.Request(
                    self.chat_url, data=payload, headers=headers, method="POST"
                )
                with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                    raw_bytes = resp.read()
                    status = resp.status
                    # Remember when we sent so the next call can space off it.
                    self._last_send_monotonic = start
            except urllib.error.HTTPError as exc:
                status = exc.code
                raw_bytes = exc.read()
                latency = time.monotonic() - start
                self._last_send_monotonic = start  # the send still happened
                api_error = ApiError(
                    f"HTTP {status} from {self.chat_url}: {_truncate(raw_bytes)}",
                    status=status,
                    body=_safe_decode(raw_bytes),
                )
                if status == 400 and _blames_suppression(api_error.body, body):
                    # Strict provider rejected a reasoning field; let the caller
                    # retry with a smaller suppression set (do not consume the
                    # retry budget reserved for transient errors).
                    raise _SuppressionRejected(api_error)
                if status == 429 and attempt < self.max_retries:
                    # Rate limited: honor the server's wait hint if present
                    # (Retry-After seconds, or Venice's x-ratelimit-reset-*).
                    last_error = api_error
                    wait = _rate_limit_wait(exc.headers)
                    _sleep_or_backoff(wait, attempt)
                    continue
                if status in (500, 502, 503, 504) and attempt < self.max_retries:
                    last_error = api_error
                    _backoff(attempt)
                    continue
                raise api_error
            except urllib.error.URLError as exc:
                # Network-level error; retry with backoff.
                last_error = ApiError(f"Network error contacting {self.chat_url}: {exc.reason}")
                if attempt < self.max_retries:
                    _backoff(attempt)
                    continue
                raise last_error
            except (TimeoutError, OSError) as exc:
                # A read/connect timeout or a low-level socket error that
                # urllib did not wrap in URLError (e.g. socket.timeout, which
                # in Python 3.10+ *is* TimeoutError and is raised directly by
                # resp.read()). Treat it as transient and retry with backoff.
                last_error = ApiError(
                    f"Network error contacting {self.chat_url}: {type(exc).__name__}: {exc}"
                )
                if attempt < self.max_retries:
                    _backoff(attempt)
                    continue
                raise last_error

            latency = time.monotonic() - start
            text = _safe_decode(raw_bytes)
            # Some upstreams append an SSE terminator ("data: [DONE]\n\n") to a
            # non-streaming JSON body, which breaks json.loads. Strip it; the
            # JSON object always precedes the marker when present.
            done_marker = "data: [DONE]"
            if done_marker in text:
                text = text.split(done_marker)[0].rstrip()
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ApiError(
                    f"Non-JSON response (HTTP {status}) from {self.chat_url}: "
                    f"{text[:300]!r}",
                    status=status,
                    body=text,
                ) from exc

            # Success: cache the suppression set that worked so subsequent
            # probes skip the fallback dance.
            self._working_suppression = {
                k: v for k, v in body.items() if k in _SUPPRESSION_KEYS
            }
            return self._extract(data, latency)

        # Exhausted transient retries.
        assert last_error is not None
        raise last_error

    @staticmethod
    def _extract(data: dict, latency: float) -> ApiResponse:
        """Pull the assistant content and usage stats out of the JSON."""
        content = ""
        choices = data.get("choices") or []
        if choices:
            message = choices[0].get("message") or {}
            content = message.get("content") or ""
            # Some vendors stream text under a different key.
            if not content:
                content = message.get("text") or ""
        if isinstance(content, list):
            # OpenAI vision-style content blocks: concatenate text parts.
            content = "".join(
                block.get("text", "") for block in content if isinstance(block, dict)
            )
        usage = data.get("usage") or {}
        return ApiResponse(
            content=content or "",
            prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
            completion_tokens=int(usage.get("completion_tokens", 0) or 0),
            latency_s=latency,
            raw=data,
        )


# Internal helpers -----------------------------------------------------------

def _backoff(attempt: int) -> None:
    """Exponential backoff: 0.5s, 1s, 2s, 4s ... (capped, with jitter)."""
    delay = min(0.5 * (2 ** attempt), 8.0)
    # Deterministic-ish jitter so concurrent runs don't synchronize.
    time.sleep(delay)


# Cap how long we'll honor a single server-asked wait, so a misbehaving or
# adversarial Retry-After cannot stall a run indefinitely.
MAX_RATE_LIMIT_WAIT_S: float = 60.0


def _rate_limit_wait(headers: Any) -> Optional[float]:
    """Extract a wait time (seconds) from a 429 response's headers.

    Tries, in order:
      1. ``Retry-After`` — standard HTTP header; seconds (delta-seconds form).
         (The HTTP-date form is not parsed; we fall through to other hints.)
      2. ``x-ratelimit-reset-requests`` — Venice/LLM-gateway convention. Venice
         documents it as a Unix timestamp; some gateways emit delta-seconds or
         an ISO duration. We treat a large value (>1e9) as a Unix timestamp and
         anything else as seconds.
    Returns None if no usable hint is present; the caller then falls back to
    exponential backoff.
    """
    if headers is None:
        return None
    # Case-insensitive lookup (urllib headers are case-insensitive already,
    # but be defensive for plain dicts).
    def get(name: str) -> Optional[str]:
        try:
            return headers.get(name)  # type: ignore[union-attr]
        except AttributeError:
            if isinstance(headers, dict):
                for k, v in headers.items():
                    if k.lower() == name.lower():
                        return v
            return None

    retry_after = get("Retry-After") or get("retry-after")
    if retry_after:
        try:
            secs = float(retry_after.strip())
            if 0 < secs <= MAX_RATE_LIMIT_WAIT_S:
                return secs
        except (ValueError, AttributeError):
            pass  # HTTP-date form or malformed; fall through.

    reset = get("x-ratelimit-reset-requests")
    if reset:
        try:
            val = float(retry_after.strip()) if False else float(str(reset).strip())
            now = time.time()
            # Heuristic: very large numbers are Unix timestamps (ms or s).
            if val > 1e12:  # milliseconds epoch
                secs = (val / 1000.0) - now
            elif val > 1e9:  # seconds epoch
                secs = val - now
            else:
                secs = val  # delta-seconds
            secs = max(0.0, min(secs, MAX_RATE_LIMIT_WAIT_S))
            return secs if secs > 0 else None
        except (ValueError, AttributeError):
            pass
    return None


def _sleep_or_backoff(server_wait: Optional[float], attempt: int) -> None:
    """Sleep ``server_wait`` if a server hint was parsed, else exponential backoff.

    Adds a small jitter to the server wait so concurrent runs don't all wake
    on the same tick and re-trip the limiter.
    """
    if server_wait and server_wait > 0:
        import random as _r
        jitter = _r.uniform(0.0, min(0.5, server_wait * 0.1))
        time.sleep(server_wait + jitter)
    else:
        _backoff(attempt)


def _truncate(b: bytes, limit: int = 300) -> str:
    s = _safe_decode(b)
    return s if len(s) <= limit else s[:limit] + "…"


def _safe_decode(b: bytes) -> str:
    if not b:
        return ""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("utf-8", errors="replace")


# Reasoning-suppression field names the client may inject (see chat()).
_SUPPRESSION_KEYS: frozenset = frozenset({"reasoning_effort", "thinking", "reasoning"})


class _SuppressionRejected(Exception):
    """Internal signal: the endpoint's 400 blames a reasoning-suppression field.

    Wraps the original :class:`ApiError` so :meth:`ApiClient.chat` can fall back
    to a smaller suppression set and then re-raise the error if all sets fail.
    """

    def __init__(self, api_error: ApiError):
        super().__init__(str(api_error))
        self.api_error = api_error


def _blames_suppression(error_body: str, body: dict[str, Any]) -> bool:
    """Heuristically detect whether a 400 body complains about suppression fields.

    Strict validators (Venice uses Zod-style errors) mention the offending key
    names and phrases like "Unrecognized key" / "Expected object, received
    boolean". We match on any suppression field name appearing in the body.
    Returns True only if the body references at least one suppression key we
    actually sent, so unrelated 400s (bad model id, malformed messages) are not
    misattributed and surface to the caller.
    """
    if not error_body:
        return False
    lowered = error_body.lower()
    sent = {k for k in _SUPPRESSION_KEYS if k in body}
    return any(key in lowered for key in sent)
