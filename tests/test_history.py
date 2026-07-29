"""Tests for the run-history persistence module."""

from __future__ import annotations

import json
import time

import pytest

from llm_fingerprint.engine import VerificationResult
from llm_fingerprint.history import (
    History,
    delete_run,
    diff_runs,
    drift_series,
    get_run,
    list_runs,
    record_run,
    redact_samples_raw,
)


@pytest.fixture
def history(tmp_path):
    h = History(str(tmp_path / "history.db"))
    yield h
    h.close()


def _result(
    model="claude-opus-4-8",
    base_url="https://api.a/v1",
    distributions=None,
    *,
    jsd=0.12,
    verdict="MATCH",
    raw=None,
    samples=25,
) -> VerificationResult:
    return VerificationResult(
        model=model, base_url=base_url, samples=samples,
        jsd_mean=jsd, verdict=verdict, forensics={}, warnings=["w"],
        reference_model="ref", reference_source="file:./refs/ref.json",
        distributions=distributions or {"num100": {"047": 8, "042": 4}},
        samples_raw=raw or {},
    )


class TestRecordAndGet:
    def test_record_returns_id_and_get_roundtrips(self, history):
        r = _result()
        run_id = record_run(history, r, api_key_env="A_KEY")
        got = get_run(history, run_id)
        assert got is not None
        assert got["model"] == "claude-opus-4-8"
        assert got["jsd_mean"] == pytest.approx(0.12)
        assert got["verdict"] == "MATCH"
        assert got["distributions"] == r.distributions
        assert got["warnings"] == ["w"]
        # result_json is compact (no samples_raw / no distributions duplicate).
        assert "distributions" not in got["result"]
        assert "samples_raw" not in got["result"]

    def test_api_key_value_never_stored(self, history):
        run_id = record_run(history, _result(), api_key_env="MY_KEY")
        got = get_run(history, run_id)
        # Only the env var NAME is recorded.
        assert got["api_key_env"] == "MY_KEY"
        # And the literal "sk-..." must not appear anywhere in the DB.
        rows = history._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        blob = json.dumps(dict(rows))
        assert "sk-" not in blob

    def test_get_unknown_returns_none(self, history):
        assert get_run(history, "nope") is None


class TestRawCapture:
    def test_capture_raw_writes_samples(self, history):
        raw = {"num100": [
            {"raw": "47", "canonical": "047", "completion_tokens": 2, "prompt_tokens": 10, "latency_s": 0.4},
            {"raw": "42", "canonical": "042", "completion_tokens": 2, "prompt_tokens": 10, "latency_s": 0.5},
        ]}
        run_id = record_run(history, _result(raw=raw), capture_raw_samples=True)
        got = get_run(history, run_id, include_samples=True)
        assert got["raw_captured"] is True
        assert got["samples_raw"]["num100"][0]["raw"] == "47"
        assert got["samples_raw"]["num100"][1]["canonical"] == "042"

    def test_no_capture_raw_no_samples(self, history):
        raw = {"num100": [{"raw": "47", "canonical": "047", "completion_tokens": 2, "prompt_tokens": 10, "latency_s": 0.4}]}
        run_id = record_run(history, _result(raw=raw), capture_raw_samples=False)
        got = get_run(history, run_id, include_samples=True)
        assert got["raw_captured"] is False
        assert "samples_raw" not in got

    def test_redact_raw_masks_text(self, history):
        raw = {"color": [{"raw": "secret answer", "canonical": "blue", "completion_tokens": 3, "prompt_tokens": 8, "latency_s": 0.2}]}
        run_id = record_run(history, _result(raw=raw), capture_raw_samples=True, redact_raw=True)
        got = get_run(history, run_id, include_samples=True)
        assert got["samples_raw"]["color"][0]["raw"] == "<redacted>"
        # Canonical is preserved (needed for forensics/re-comparison).
        assert got["samples_raw"]["color"][0]["canonical"] == "blue"

    def test_redact_samples_raw_helper(self):
        raw = {"x": [{"raw": "hello", "canonical": "c", "completion_tokens": 1, "prompt_tokens": 1, "latency_s": 0.1}]}
        out = redact_samples_raw(raw)
        assert out["x"][0]["raw"] == "<redacted>"
        assert out["x"][0]["canonical"] == "c"


class TestListAndFilter:
    def test_list_newest_first(self, history):
        id1 = record_run(history, _result(jsd=0.1), created_at=1000.0)
        id2 = record_run(history, _result(jsd=0.2), created_at=2000.0)
        rows = list_runs(history)
        assert [r["id"] for r in rows] == [id2, id1]

    def test_filter_by_model(self, history):
        record_run(history, _result(model="a"))
        record_run(history, _result(model="b"))
        assert {r["model"] for r in list_runs(history, model="a")} == {"a"}

    def test_filter_by_base_url(self, history):
        record_run(history, _result(base_url="https://x/v1"))
        record_run(history, _result(base_url="https://y/v1"))
        rows = list_runs(history, base_url="https://y/v1")
        assert len(rows) == 1 and rows[0]["base_url"] == "https://y/v1"

    def test_limit(self, history):
        for i in range(5):
            record_run(history, _result(jsd=0.1 * i), created_at=1000.0 + i)
        assert len(list_runs(history, limit=3)) == 3


class TestDiff:
    def test_diff_identical_runs_low_jsd(self, history):
        dists = {"num100": {"047": 8, "042": 4}}
        a = record_run(history, _result(distributions=dists, jsd=0.1), created_at=1.0)
        b = record_run(history, _result(distributions=dists, jsd=0.1), created_at=2.0)
        out = diff_runs(history, a, b)
        assert out["jsd_mean"] == pytest.approx(0.0, abs=1e-9)
        assert out["verdict"] == "MATCH"

    def test_diff_disjoint_runs_mismatch(self, history):
        a = record_run(history, _result(distributions={"num100": {"047": 10}}, jsd=0.1), created_at=1.0)
        b = record_run(history, _result(distributions={"num100": {"099": 10}}, jsd=0.1), created_at=2.0)
        out = diff_runs(history, a, b)
        assert out["jsd_mean"] == pytest.approx(1.0, abs=1e-9)
        assert out["verdict"] == "MISMATCH"

    def test_diff_probes_only_in_one(self, history):
        a = record_run(history, _result(distributions={"num100": {"047": 5}, "color": {"blue": 5}}, jsd=0.1), created_at=1.0)
        b = record_run(history, _result(distributions={"num100": {"047": 5}, "coin": {"heads": 5}}, jsd=0.1), created_at=2.0)
        out = diff_runs(history, a, b)
        assert out["probes_only_in_a"] == ["color"]
        assert out["probes_only_in_b"] == ["coin"]

    def test_diff_closer_to_reference(self, history):
        a = record_run(history, _result(jsd=0.10), created_at=1.0)
        b = record_run(history, _result(jsd=0.40), created_at=2.0)
        out = diff_runs(history, a, b)
        assert out["closer_to_reference"] == a

    def test_diff_unknown_raises(self, history):
        with pytest.raises(KeyError):
            diff_runs(history, "nope", "alsogone")


class TestDriftSeries:
    def test_oldest_first(self, history):
        for i in range(4):
            record_run(history, _result(jsd=0.1 * i), created_at=1000.0 + i)
        series = drift_series(history)
        assert [s["jsd_mean"] for s in series] == [0.0, 0.1, 0.2, 0.3]
        # timestamps ascending
        assert series == sorted(series, key=lambda s: s["created_at"])


class TestDelete:
    def test_delete_removes_run_and_samples(self, history):
        raw = {"num100": [{"raw": "x", "canonical": "047", "completion_tokens": 1, "prompt_tokens": 1, "latency_s": 0.1}]}
        run_id = record_run(history, _result(raw=raw), capture_raw_samples=True)
        assert delete_run(history, run_id) is True
        assert get_run(history, run_id) is None
        rows = history._conn.execute("SELECT COUNT(*) AS n FROM run_samples WHERE run_id = ?", (run_id,)).fetchone()
        assert rows["n"] == 0

    def test_delete_unknown_returns_false(self, history):
        assert delete_run(history, "nope") is False


class TestVerificationResultRoundTrip:
    def test_to_from_dict_keeps_new_fields(self):
        r = _result(distributions={"x": {"a": 1}}, raw={"x": [{"raw": "r", "canonical": "a", "completion_tokens": 1, "prompt_tokens": 1, "latency_s": 0.1}]})
        d = r.to_dict()
        r2 = VerificationResult.from_dict(d)
        assert r2.distributions == r.distributions
        assert r2.samples_raw == r.samples_raw
        assert r2.temperature == r.temperature
        assert r2.reasoning == r.reasoning
