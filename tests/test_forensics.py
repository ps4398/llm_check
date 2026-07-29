"""Unit tests for the Forensics Module."""

from __future__ import annotations

import pytest

from llm_fingerprint.forensics import (
    PROMPT_PADDING_RATIO,
    UNIQ_RATIO_CACHE_THRESHOLD,
    SampleRecord,
    compute_forensics,
    detect_caching,
    detect_prompt_padding,
    uniq_ratio,
)


def _rec(canonical: str | None, *, prompt_tokens: int = 10, completion_tokens: int = 3, latency_s: float = 0.4) -> SampleRecord:
    return SampleRecord(
        raw=canonical or "x", canonical=canonical,
        completion_tokens=completion_tokens, prompt_tokens=prompt_tokens,
        latency_s=latency_s,
    )


class TestUniqRatio:
    def test_all_unique(self):
        samples = [_rec(c) for c in "abcdefghij"]
        assert uniq_ratio(samples) == pytest.approx(1.0)

    def test_all_same(self):
        # uniq_ratio is bounded below by 1/N — 10 identical -> 0.1, not 0.0.
        samples = [_rec("47") for _ in range(10)]
        assert uniq_ratio(samples) == pytest.approx(0.1)

    def test_half_unique(self):
        samples = [_rec(c) for c in "abcde"] + [_rec("a") for _ in range(5)]
        # 5 unique out of 10 -> 0.5
        assert uniq_ratio(samples) == pytest.approx(0.5)

    def test_empty(self):
        assert uniq_ratio([]) == 0.0


class TestDominanceRatio:
    def test_all_same_dominates(self):
        from llm_fingerprint.forensics import dominance_ratio
        samples = [_rec("47") for _ in range(10)]
        assert dominance_ratio(samples) == pytest.approx(1.0)

    def test_balanced_low_dominance(self):
        from llm_fingerprint.forensics import dominance_ratio
        samples = [_rec(c) for c in "abcdefghij"]
        assert dominance_ratio(samples) == pytest.approx(0.1)


class TestDetectCaching:
    def test_caching_detected(self):
        # One answer dominates (>= 60%) at temp=1.0 -> caching.
        samples = [_rec("47") for _ in range(8)] + [_rec("42") for _ in range(2)]
        assert detect_caching(samples) is True

    def test_no_caching(self):
        samples = [_rec(c) for c in "abcdefghij"]
        assert detect_caching(samples) is False

    def test_too_few_samples_no_flag(self):
        # Even if all identical, <5 samples shouldn't trip caching.
        assert detect_caching([_rec("47")] * 3) is False


class TestPromptPadding:
    def test_padding_detected(self):
        samples = [_rec("x", prompt_tokens=200) for _ in range(10)]
        assert detect_prompt_padding(samples, expected_prompt_tokens=20) is True

    def test_no_padding(self):
        samples = [_rec("x", prompt_tokens=15) for _ in range(10)]
        assert detect_prompt_padding(samples, expected_prompt_tokens=20) is False

    def test_no_reported_tokens(self):
        samples = [_rec("x", prompt_tokens=0) for _ in range(10)]
        assert detect_prompt_padding(samples, expected_prompt_tokens=20) is False


class TestComputeForensics:
    def test_aggregates_basic(self):
        per_probe = {
            "num100": [_rec("47"), _rec("42"), _rec("47"), _rec("73"), _rec("42"),
                       _rec("47"), _rec("42"), _rec("47"), _rec("73"), _rec("47")],
        }
        report = compute_forensics(per_probe, expected_prompt_tokens=20)
        assert report.completion_tokens_mean == pytest.approx(3.0)
        assert report.completion_tokens_max == 3
        assert report.prompt_tokens_mean == pytest.approx(10.0)
        assert report.latency_mean_s == pytest.approx(0.4)
        assert report.flags == []

    def test_flags_caching(self):
        per_probe = {
            "color": [_rec("blue") for _ in range(10)],
        }
        report = compute_forensics(per_probe, expected_prompt_tokens=20)
        assert any("caching" in f for f in report.flags)

    def test_flags_padding(self):
        per_probe = {
            "num100": [_rec("47", prompt_tokens=500) for _ in range(10)],
        }
        report = compute_forensics(per_probe, expected_prompt_tokens=20)
        assert any("hidden system prompt" in f for f in report.flags)

    def test_to_dict_shape(self):
        per_probe = {"num100": [_rec("47"), _rec("42")]}
        d = compute_forensics(per_probe, 20).to_dict()
        for key in ("completion_tokens_mean", "completion_tokens_max",
                    "prompt_tokens_mean", "latency_mean_s", "split_half_jsd",
                    "uniq_ratio_mean", "flags"):
            assert key in d
        assert isinstance(d["flags"], list)

    def test_empty_input(self):
        report = compute_forensics({}, 20)
        assert report.completion_tokens_mean == 0.0
        assert report.flags == []
