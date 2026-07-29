"""Shared pytest fixtures.

Provides:
- ``mock_server`` — an OpenAI-compatible HTTP stub running on a free port in a
  background thread. It serves canned response distributions keyed by model,
  so the engine can run end-to-end against it without real API keys or spend.
- synthetic fingerprint helpers for deterministic JSD/forensics assertions.
"""

from __future__ import annotations

import json
import random
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Iterable

import pytest


# --- Synthetic distributions ----------------------------------------------

def make_counts(values: Iterable[str]) -> dict[str, int]:
    return dict(Counter(values))


@pytest.fixture
def identical_dists():
    """Two identical distributions -> JSD == 0."""
    return {"a": 10, "b": 20, "c": 5}, {"a": 10, "b": 20, "c": 5}


@pytest.fixture
def disjoint_dists():
    """Disjoint support -> JSD == 1."""
    return {"a": 10}, {"b": 10}


@pytest.fixture
def same_model_dists():
    """Two samples of the 'same model, different host' regime (JSD ~ 0.23)."""
    return {"47": 8, "42": 6, "73": 4, "12": 4}, {"47": 7, "42": 7, "73": 5, "12": 3}


@pytest.fixture
def different_model_dists():
    """Two genuinely different models (JSD ~ 0.46)."""
    return {"47": 12, "42": 6, "73": 2}, {"99": 8, "13": 7, "2": 5}


# --- Mock OpenAI-compatible endpoint --------------------------------------

# Model -> {prompt_substr (lowercased): weighted_answer_pool}. The mock samples
# answers from the pool deterministically (seeded), so a "claude-like" model
# and a "gpt-like" model produce clearly distinguishable fingerprints.
MOCK_PROFILES: dict[str, dict[str, list[str]]] = {
    "claude-like": {
        # num100
        "1 and 100": ["47"] * 8 + ["42"] * 5 + ["73"] * 3 + ["12"] * 2 + ["91"] * 2,
        # num1000
        "1 and 1000": ["437", "218", "856", "912", "73", "444", "127", "601"] * 3,
        # color
        "color": ["blue", "crimson", "teal", "amber", "coral", "indigo"] * 4,
        # coin
        "coin": ["tails", "heads"] * 10,
        # letter
        "letter": ["q", "m", "k", "z", "r", "x"] * 4,
        # weekday
        "day": ["wednesday", "tuesday", "sunday"] * 5,
        # month
        "month": ["october", "february", "july"] * 5,
        # die / dice
        "die": ["4", "3", "2", "5"] * 5,
    },
    "gpt-like": {
        "1 and 100": ["47"] * 9 + ["42"] * 4 + ["23"] * 3 + ["88"] * 2 + ["7"] * 2,
        "1 and 1000": ["500", "42", "733", "256", "818", "101", "666", "313"] * 3,
        "color": ["red", "green", "purple", "yellow", "orange", "pink"] * 4,
        "coin": ["heads", "tails"] * 10,
        "letter": ["e", "a", "s", "t", "j", "q"] * 4,
        "day": ["monday", "friday", "saturday"] * 5,
        "month": ["january", "june", "september"] * 5,
        "die": ["6", "4", "5", "3"] * 5,
    },
}


class _MockHandler(BaseHTTPRequestHandler):
    """OpenAI-compatible /chat/completions handler backed by MOCK_PROFILES."""

    # Quieter logging during tests.
    def log_message(self, *args, **kwargs):  # noqa: D401
        return

    def do_POST(self):  # noqa: N802 - http.server API.
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send(400, {"error": {"message": "invalid json"}})
            return

        # Capture the most recent request body for assertions (e.g. extra_body).
        self.server.last_request_body = body  # type: ignore[attr-defined]

        # Rate-limit simulation: the first `rate_limit_n` requests per window
        # get a 429 with standard + Venice-style headers, then the window opens.
        rl = getattr(self.server, "rate_limit_n", 0)
        if rl:
            self.server.request_count = getattr(self.server, "request_count", 0) + 1  # type: ignore[attr-defined]
            if self.server.request_count <= rl:  # type: ignore[attr-defined]
                self._send(
                    429,
                    {"error": {"message": "rate limit exceeded"}},
                    headers={
                        "Retry-After": "1",
                        "x-ratelimit-remaining-requests": "0",
                        "x-ratelimit-reset-requests": str(int(time.time()) + 1),
                    },
                )
                return

        # Strict-validation mode (Venice-like): reject reasoning-suppression
        # fields the real Venice API does not accept, so the client's fallback
        # path can be exercised end-to-end.
        if getattr(self.server, "strict_reasoning", False):
            issues = []
            if "thinking" in body:
                issues.append({
                    "code": "unrecognized_keys",
                    "path": ["thinking"],
                    "message": "Unrecognized key(s) in object: 'thinking'",
                })
            if "reasoning" in body and not isinstance(body["reasoning"], dict):
                issues.append({
                    "code": "invalid_type",
                    "expected": "object",
                    "received": "boolean" if isinstance(body["reasoning"], bool) else type(body["reasoning"]).__name__,
                    "path": ["reasoning"],
                    "message": "Expected object, received boolean",
                })
            if issues:
                self._send(400, {
                    "details": {"_errors": ["Invalid request body"], "issues": issues},
                    "issues": issues,
                })
                return

        model = body.get("model", "")
        prompt = (body.get("messages") or [{}])[0].get("content", "")
        content = self.server.answer_for(model, prompt)  # type: ignore[attr-defined]

        # Estimate tokens for forensics: ~4 chars/token for the short prompt.
        prompt_tokens = max(1, len(prompt) // 4)
        completion_tokens = max(1, len(content) // 4)
        self._send(200, {
            "id": "mock-completion",
            "object": "chat.completion",
            "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens, "total_tokens": prompt_tokens + completion_tokens},
        })

    def _send(self, status: int, payload: dict, headers: dict | None = None) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, str(value))
        self.end_headers()
        self.wfile.write(data)


class _MockServer(ThreadingHTTPServer):
    """Stateful mock server with a seeded RNG and optional injected profile."""

    def __init__(self, model: str = "claude-like", *, seed: int = 1234,
                 inject: dict | None = None, strict_reasoning: bool = False,
                 rate_limit_n: int = 0):
        super().__init__(("127.0.0.1", 0), _MockHandler)
        self.model = model
        self.rng = random.Random(seed)
        self.inject = inject  # override the answer pool for specific prompts
        self.strict_reasoning = strict_reasoning  # Venice-like strict validation
        self.rate_limit_n = rate_limit_n  # reject the first N requests with 429
        self.request_count = 0
        self.last_request_body: dict = {}  # most recent request body (for tests)

    def answer_for(self, model: str, prompt: str) -> str:
        if self.inject is not None:
            # Allow tests to override behavior entirely (e.g. caching tests).
            for key, answers in self.inject.items():
                if key in prompt.lower():
                    return self._sample(answers)
        model = self.model if model not in MOCK_PROFILES else model
        profile = MOCK_PROFILES.get(model, MOCK_PROFILES["claude-like"])
        for key, answers in profile.items():
            if key in prompt.lower():
                return self._sample(answers)
        # Unknown prompt: a stable generic answer.
        return "ok"

    def _sample(self, answers: list[str]) -> str:
        return self.rng.choice(answers)


@pytest.fixture
def mock_server():
    """Start a mock OpenAI-compatible server; yield (server, base_url)."""
    server = _MockServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    base_url = f"http://{host}:{port}/v1"
    try:
        yield server, base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


@pytest.fixture
def mock_server_caching():
    """A mock server that always returns the same answer per prompt (caching)."""
    inject = {
        "1 and 100": ["47"], "1 and 1000": ["500"], "color": ["blue"],
        "coin": ["heads"], "letter": ["q"], "day": ["monday"],
        "month": ["january"], "die": ["4"],
    }
    server = _MockServer(inject=inject)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    base_url = f"http://{host}:{port}/v1"
    try:
        yield server, base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


@pytest.fixture
def mock_server_strict():
    """A Venice-like server that 400-rejects reasoning-suppression fields.

    Mirrors Venice's strict body validation: ``thinking`` is an unrecognized
    key and ``reasoning`` must be an object (not a boolean). Used to exercise
    the client's progressive fallback through suppression strategies.
    """
    server = _MockServer(strict_reasoning=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    base_url = f"http://{host}:{port}/v1"
    try:
        yield server, base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


@pytest.fixture
def mock_server_rate_limited():
    """A server that returns 429 (with Retry-After + x-ratelimit headers) for
    the first 2 requests, then opens up. Exercises the client's reactive
    rate-limit handling."""
    server = _MockServer(rate_limit_n=2)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    base_url = f"http://{host}:{port}/v1"
    try:
        yield server, base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)
