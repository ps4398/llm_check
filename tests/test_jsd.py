"""Unit tests for the JSD core and verdict thresholds."""

from __future__ import annotations

import pytest

from llm_fingerprint.jsd import (
    MATCH_THRESHOLD,
    UNCERTAIN_THRESHOLD,
    jsd,
    jsd_mean,
    split_half_jsd,
    to_distribution,
    verdict_from_jsd,
)


class TestJsdBasics:
    def test_identical_is_zero(self, identical_dists):
        p, q = identical_dists
        assert jsd(p, q) == pytest.approx(0.0, abs=1e-12)

    def test_symmetric(self, same_model_dists):
        p, q = same_model_dists
        assert jsd(p, q) == pytest.approx(jsd(q, p), abs=1e-12)

    def test_bounded_unit(self, disjoint_dists):
        p, q = disjoint_dists
        assert jsd(p, q) == pytest.approx(1.0, abs=1e-9)

    def test_bounded_above_one_clamped(self):
        # Even pathological inputs must stay within [0, 1].
        value = jsd({"a": 10**9}, {"b": 10**9})
        assert 0.0 <= value <= 1.0

    def test_both_empty_is_zero(self):
        assert jsd({}, {}) == 0.0

    def test_one_empty_is_one(self):
        assert jsd({"a": 5}, {}) == 1.0
        assert jsd({}, {"a": 5}) == 1.0


class TestJsdScale:
    def test_same_model_low(self, same_model_dists):
        p, q = same_model_dists
        assert jsd(p, q) < MATCH_THRESHOLD  # ~0.02 here

    def test_different_model_high(self, different_model_dists):
        p, q = different_model_dists
        assert jsd(p, q) > 0.3


class TestJsdAcceptsProbabilities:
    def test_accepts_normalized_floats(self):
        p = {"a": 0.5, "b": 0.5}
        q = {"a": 0.5, "b": 0.5}
        assert jsd(p, q) == pytest.approx(0.0, abs=1e-9)

    def test_probabilities_match_counts(self):
        counts = jsd({"a": 4, "b": 4}, {"a": 2, "b": 6})
        probs = jsd({"a": 0.5, "b": 0.5}, {"a": 0.25, "b": 0.75})
        assert counts == pytest.approx(probs, abs=1e-9)


class TestVerdictThresholds:
    @pytest.mark.parametrize("value,expected", [
        (0.0, "MATCH"),
        (0.10, "MATCH"),
        (0.25, "MATCH"),          # boundary inclusive
        (0.251, "UNCERTAIN"),
        (0.30, "UNCERTAIN"),
        (0.35, "UNCERTAIN"),      # boundary inclusive
        (0.351, "MISMATCH"),
        (0.50, "MISMATCH"),
    ])
    def test_thresholds(self, value, expected):
        assert verdict_from_jsd(value) == expected


class TestJsdMean:
    def test_mean(self):
        assert jsd_mean([0.1, 0.2, 0.3]) == pytest.approx(0.2)

    def test_empty_is_zero(self):
        assert jsd_mean([]) == 0.0

    def test_ignores_none(self):
        assert jsd_mean([None, 0.2, None, 0.4]) == pytest.approx(0.3)


class TestSplitHalf:
    def test_uniform_low(self):
        # Identical halves -> ~0.
        assert split_half_jsd(["a"] * 10) == pytest.approx(0.0, abs=1e-9)

    def test_bipartite_high(self):
        # Two disjoint halves -> high self-JSD (a pool-of-backends signal).
        value = split_half_jsd(["a"] * 5 + ["b"] * 5)
        assert value > 0.3

    def test_too_few_samples(self):
        assert split_half_jsd([]) == 0.0
        assert split_half_jsd(["a"]) == 0.0


class TestToDistribution:
    def test_normalizes(self):
        dist = to_distribution({"a": 1, "b": 3})
        assert dist == {"a": 0.25, "b": 0.75}

    def test_empty(self):
        assert to_distribution({}) == {}
        assert to_distribution({"a": 0}) == {}
