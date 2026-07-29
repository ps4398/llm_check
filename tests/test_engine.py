"""End-to-end engine tests against the mock OpenAI-compatible server.

These exercise the full collect -> compare -> forensics -> verdict pipeline
without real API keys, by pointing the ApiClient at the in-process mock.
"""

from __future__ import annotations

import pytest

from llm_fingerprint.api import ApiClient
from llm_fingerprint.engine import (
    Fingerprint,
    collect,
    compare,
    run_verification,
)
from llm_fingerprint.probes import DEFAULT_PROBES


@pytest.fixture
def client_factory(mock_server):
    """Return a callable that builds an ApiClient pointed at the mock."""
    _, base_url = mock_server

    def _make(model_key: str = "claude-like") -> ApiClient:
        client = ApiClient(base_url, "test-key")
        return client

    return _make, base_url


class TestCollect:
    def test_collect_produces_distributions(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, raw = collect(client, "claude-like", probes=DEFAULT_PROBES, samples=30)
        # Every probe should have at least some parsed answers.
        for probe in DEFAULT_PROBES:
            assert probe.id in fp.distributions
            assert len(fp.distributions[probe.id]) >= 1
        assert fp.samples == 30
        assert fp.model == "claude-like"
        assert fp.created_at  # ISO timestamp populated

    def test_collect_records_token_usage(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, raw = collect(client, "claude-like", probes=DEFAULT_PROBES[:2], samples=10)
        # Each sample should carry token counts from the mock.
        for probe_id, samples in raw.items():
            assert all(s.completion_tokens > 0 for s in samples)
            assert all(s.prompt_tokens > 0 for s in samples)


class TestCompare:
    def test_identical_fingerprint_match(self):
        dists = {"num100": {"047": 5, "042": 3, "073": 2}}
        ref = Fingerprint(model="x", distributions=dists)
        per_probe, mean, verdict = compare(dists, ref)
        assert mean == pytest.approx(0.0, abs=1e-9)
        assert verdict == "MATCH"

    def test_disjoint_mismatch(self):
        sample = {"num100": {"099": 5}}
        ref = Fingerprint(model="x", distributions={"num100": {"047": 5}})
        per_probe, mean, verdict = compare(sample, ref)
        assert verdict == "MISMATCH"
        assert mean == pytest.approx(1.0, abs=1e-9)


class TestRunVerification:
    def test_same_model_against_self_match(self, mock_server):
        """Collecting a reference and immediately verifying against it -> MATCH."""
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=30)
        result = run_verification(client, "claude-like", fp, samples=30)
        assert result.verdict == "MATCH"
        assert result.jsd_mean < 0.25
        # JSON shape sanity.
        d = result.to_dict()
        for key in ("model", "base_url", "samples", "jsd_vs_reference",
                    "jsd_mean", "verdict", "forensics", "warnings"):
            assert key in d

    def test_different_model_mismatch(self, mock_server):
        """A claude-like sample against a gpt-like reference -> MISMATCH/UNCERTAIN."""
        _, base_url = mock_server
        # Reference from gpt-like.
        ref_client = ApiClient(base_url, "test-key")
        ref_client.model_key = "gpt-like"
        # The mock selects by the `model` arg in the request, so collecting
        # with model="gpt-like" produces gpt-like answers.
        ref_fp, _ = collect(ref_client, "gpt-like", samples=40)

        # Verify a claude-like endpoint (same mock, different model arg).
        verify_client = ApiClient(base_url, "test-key")
        result = run_verification(verify_client, "claude-like", ref_fp, samples=40)
        assert result.verdict in ("UNCERTAIN", "MISMATCH")
        assert result.jsd_mean > 0.10

    def test_low_samples_warning(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=30)
        result = run_verification(client, "claude-like", fp, samples=5)
        assert any("samples" in w.lower() for w in result.warnings)

    def test_non_unit_temperature_warning(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=20)
        result = run_verification(client, "claude-like", fp, samples=20, temperature=0.7)
        assert any("temperature" in w.lower() for w in result.warnings)


class TestCaptureRaw:
    def test_distributions_always_populated(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=20)
        result = run_verification(client, "claude-like", fp, samples=20)
        assert result.distributions, "distributions should always be populated"
        assert any(result.distributions.values())

    def test_capture_raw_off_omits_samples(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=20)
        result = run_verification(client, "claude-like", fp, samples=20, capture_raw=False)
        assert result.samples_raw == {}

    def test_capture_raw_on_populates_samples(self, mock_server):
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=20)
        result = run_verification(client, "claude-like", fp, samples=20, capture_raw=True)
        assert result.samples_raw, "samples_raw should be populated when capture_raw=True"
        # Each record carries the expected fields.
        for probe_id, records in result.samples_raw.items():
            assert records, f"probe {probe_id} has no samples"
            rec = records[0]
            for key in ("raw", "canonical", "completion_tokens", "prompt_tokens", "latency_s"):
                assert key in rec

    def test_compact_json_excludes_bulky_fields(self, mock_server):
        """render_json must not leak distributions / samples_raw to stdout."""
        from llm_fingerprint.report_json import render_json
        _, base_url = mock_server
        client = ApiClient(base_url, "test-key")
        fp, _ = collect(client, "claude-like", samples=20)
        result = run_verification(client, "claude-like", fp, samples=20, capture_raw=True)
        text = render_json(result)
        assert "distributions" not in text
        assert "samples_raw" not in text
        assert "verdict" in text  # core contract intact
