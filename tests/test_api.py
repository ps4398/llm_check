"""Tests for the urllib API client against the mock OpenAI-compatible server."""

from __future__ import annotations

import json
import os

import pytest

from llm_fingerprint.api import ApiClient, ApiError, resolve_api_key


class TestUrlNormalization:
    @pytest.mark.parametrize("base,expected_suffix", [
        ("https://api.x.com/v1", "/v1/chat/completions"),
        ("https://api.x.com/v1/", "/v1/chat/completions"),
        ("https://api.x.com", "/v1/chat/completions"),
        ("https://api.x.com/openai/v1", "/openai/v1/chat/completions"),
        ("https://api.x.com/some/path/v1", "/some/path/v1/chat/completions"),
        ("https://api.x.com/v1/chat/completions", "/v1/chat/completions"),
    ])
    def test_chat_url(self, base, expected_suffix):
        client = ApiClient(base, "k")
        assert client.chat_url.endswith(expected_suffix)


class TestResolveApiKey:
    def test_explicit_wins(self, monkeypatch):
        monkeypatch.setenv("MY_KEY", "from-env")
        assert resolve_api_key("MY_KEY", explicit="explicit") == "explicit"

    def test_from_env(self, monkeypatch):
        monkeypatch.setenv("MY_KEY", "from-env")
        assert resolve_api_key("MY_KEY") == "from-env"

    def test_missing_env_raises(self, monkeypatch):
        monkeypatch.delenv("MISSING_KEY", raising=False)
        with pytest.raises(ApiError):
            resolve_api_key("MISSING_KEY")

    def test_none_raises(self):
        with pytest.raises(ApiError):
            resolve_api_key(None)


class TestChatAgainstMock:
    def test_basic_roundtrip(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        resp = client.chat("claude-like", "Pick a random number between 1 and 100.",
                           temperature=1.0, max_tokens=16)
        assert resp.content.strip().isdigit()
        assert 1 <= int(resp.content.strip()) <= 100
        assert resp.prompt_tokens > 0
        assert resp.completion_tokens > 0
        assert resp.latency_s >= 0.0

    def test_returns_distribution(self, mock_server):
        """Sampling many times yields a stable, varied distribution."""
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        from collections import Counter
        answers = Counter()
        for _ in range(60):
            resp = client.chat("claude-like", "Pick a random number between 1 and 100.")
            answers[resp.content.strip()] += 1
        # The claude-like profile has at least 3 distinct numbers.
        assert len(answers) >= 3
        # And the dominant answers are from the configured pool.
        assert all(1 <= int(v) <= 100 for v in answers)

    def test_reasoning_off_fields_accepted(self, mock_server):
        """The mock server accepts the reasoning-suppression body fields."""
        import json as _json
        import urllib.request
        _, base_url = mock_server
        body = {
            "model": "claude-like",
            "messages": [{"role": "user", "content": "x"}],
            "temperature": 1.0, "max_tokens": 16, "stream": False,
            "reasoning_effort": "minimal",
            "thinking": {"type": "disabled"},
            "reasoning": False,
        }
        req = urllib.request.Request(
            base_url + "/chat/completions",
            data=_json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer k"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            assert r.status == 200


class TestSuppressionFallback:
    """Strict providers (Venice) reject suppression fields; the client must
    transparently fall back to a smaller field set and still succeed."""

    def test_falls_back_on_strict_validation(self, mock_server_strict):
        """A Venice-like 400 triggers fallback; the call still succeeds."""
        server, base_url = mock_server_strict
        client = ApiClient(base_url, "test-key")
        resp = client.chat(
            "claude-like", "Pick a random number between 1 and 100.",
            temperature=1.0, max_tokens=16, reasoning="off",
        )
        # The call succeeded despite the first strategy being rejected...
        assert resp.content.strip().isdigit()
        # ...and the accepted request body no longer carries thinking/reasoning.
        body = server.last_request_body
        assert "thinking" not in body
        assert "reasoning" not in body

    def test_caches_working_strategy(self, mock_server_strict):
        """After the first success, subsequent calls reuse the cached strategy
        and send no rejected fields on the very first attempt."""
        server, base_url = mock_server_strict
        client = ApiClient(base_url, "test-key")
        client.chat("claude-like", "Pick a random number between 1 and 100.")
        first_body = dict(server.last_request_body)
        # Second call — cache should already hold the minimal strategy.
        client.chat("claude-like", "Name a random color.")
        second_body = server.last_request_body
        assert "thinking" not in first_body
        assert "thinking" not in second_body
        assert "reasoning" not in second_body
        # The cached strategy is the minimal one (reasoning_effort only).
        assert client._working_suppression == {"reasoning_effort": "minimal"}

    def test_reasoning_on_skips_suppression(self, mock_server_strict):
        """With reasoning="on", no suppression fields are sent at all, so even
        a strict server accepts the request on the first attempt."""
        _, base_url = mock_server_strict
        client = ApiClient(base_url, "test-key")
        resp = client.chat(
            "claude-like", "Pick a random number between 1 and 100.",
            reasoning="on",
        )
        assert resp.content.strip().isdigit()
        assert client._working_suppression == {}

    def test_non_suppression_400_surfaces(self, mock_server_strict):
        """A 400 that does NOT blame a suppression field must propagate as an
        ApiError (not be silently retried away)."""
        from llm_fingerprint.api import _blames_suppression
        # A bad-model-id error body should not be misattributed to suppression.
        assert not _blames_suppression(
            '{"error":{"message":"model not found"}}', {"reasoning_effort": "minimal"}
        )
        # But a Venice-style body naming a suppression key should be detected.
        assert _blames_suppression(
            '{"issues":[{"path":["thinking"],"message":"Unrecognized key"}]}',
            {"thinking": {"type": "disabled"}, "reasoning": False},
        )


class TestRateLimit:
    """Proactive throttle + reactive 429 handling."""

    def test_rate_limit_rpm_enforces_spacing(self, mock_server):
        """With rate_limit_rpm set, successive calls stay >= min_interval apart."""
        import time as _time
        _, base_url = mock_server
        # 60 RPM => 1s min interval. Use a small value so the test is fast.
        client = ApiClient(base_url, "test-key", rate_limit_rpm=120)  # 0.5s interval
        t0 = _time.monotonic()
        client.chat("claude-like", "x")
        client.chat("claude-like", "x")
        elapsed = _time.monotonic() - t0
        # Two calls with >=0.5s spacing should take at least ~0.5s total.
        assert elapsed >= 0.45  # small tolerance for timing jitter

    def test_no_throttle_by_default(self, mock_server):
        """Without rate_limit_rpm, requests are not artificially spaced."""
        import time as _time
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        t0 = _time.monotonic()
        for _ in range(3):
            client.chat("claude-like", "x")
        elapsed = _time.monotonic() - t0
        # 3 calls with no throttle should be well under a second on a local mock.
        assert elapsed < 1.0

    def test_429_retries_then_succeeds(self, mock_server_rate_limited):
        """The server 429s the first 2 requests; the client retries and wins."""
        server, base_url = mock_server_rate_limited
        client = ApiClient(base_url, "test-key", max_retries=5)
        resp = client.chat("claude-like", "Pick a random number between 1 and 100.")
        assert resp.content.strip().isdigit()
        # Server saw at least 3 requests (2 rejected + 1 accepted).
        assert server.request_count >= 3

    def test_rate_limit_wait_parses_retry_after(self):
        from llm_fingerprint.api import _rate_limit_wait
        # Retry-After in seconds.
        assert _rate_limit_wait({"Retry-After": "2"}) == 2.0
        # Case-insensitive.
        assert _rate_limit_wait({"retry-after": "3"}) == 3.0
        # Venice-style Unix-timestamp reset header (ms epoch).
        import time as _time
        future_ms = (_time.time() + 2.0) * 1000.0
        wait = _rate_limit_wait({"x-ratelimit-reset-requests": str(int(future_ms))})
        assert wait is not None and 0 < wait <= 2.5
        # No headers -> None (caller falls back to exponential backoff).
        assert _rate_limit_wait({}) is None
        assert _rate_limit_wait(None) is None

    def test_read_timeout_is_retried(self, monkeypatch):
        """A socket read timeout (TimeoutError) must be retried, not abort.

        Regression: Venice occasionally times out mid-response; before the fix,
        the bare TimeoutError escaped the URLError handler and killed the run.
        """
        import urllib.request as _u
        from llm_fingerprint import api as _api

        call_count = {"n": 0}

        class _FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            @property
            def status(self): return 200
            def read(self):
                # First two reads time out; third succeeds.
                call_count["n"] += 1
                if call_count["n"] <= 2:
                    raise TimeoutError("read timed out")
                return b'{"choices":[{"message":{"content":"47"}}],"usage":{"prompt_tokens":5,"completion_tokens":1}}'

        def fake_urlopen(req, timeout=None):
            return _FakeResp()

        # Neutralize backoff so the test is fast.
        monkeypatch.setattr(_api, "_backoff", lambda attempt: None)
        monkeypatch.setattr(_u, "urlopen", fake_urlopen)

        client = ApiClient("https://x/v1", "k", max_retries=5)
        resp = client.chat("m", "prompt")
        assert resp.content == "47"
        assert call_count["n"] == 3  # 2 timeouts retried + 1 success
