"""Tests for cost estimation (pricing.py) and the collect --dry-run path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_fingerprint.pricing import (
    DEFAULT_NUM_PROBES,
    DEFAULT_PROMPT_TOKENS,
    ModelPricing,
    UNKNOWN_PRICING,
    estimate_cost,
    parse_pricing_from_models_response,
    resolve_pricing,
)


class TestPricingParser:
    def test_parses_venice_layout(self):
        """Venice exposes prices under model_spec.pricing.{input,output}.usd."""
        data = {
            "data": [
                {
                    "id": "openai-gpt-56-sol",
                    "model_spec": {
                        "pricing": {
                            "input": {"usd": 6.25, "diem": 6.25},
                            "output": {"usd": 37.5, "diem": 37.5},
                        }
                    },
                }
            ]
        }
        p = parse_pricing_from_models_response(data, "openai-gpt-56-sol")
        assert p.input_per_mtok == 6.25
        assert p.output_per_mtok == 37.5
        assert p.source == "/models"
        assert not p.is_unknown()

    def test_handles_bare_number_price(self):
        """Some providers return a bare number instead of {usd: ...}."""
        data = {"data": [{"id": "m", "model_spec": {"pricing": {"input": 2.0, "output": 8.0}}}]}
        p = parse_pricing_from_models_response(data, "m")
        assert p.input_per_mtok == 2.0
        assert p.output_per_mtok == 8.0

    def test_missing_model_returns_unknown(self):
        data = {"data": [{"id": "other", "model_spec": {"pricing": {"input": {"usd": 1}, "output": {"usd": 2}}}}]}
        p = parse_pricing_from_models_response(data, "absent")
        assert p.is_unknown()

    def test_missing_pricing_returns_unknown(self):
        data = {"data": [{"id": "m", "model_spec": {}}]}
        assert parse_pricing_from_models_response(data, "m").is_unknown()

    def test_malformed_envelope_returns_unknown(self):
        assert parse_pricing_from_models_response({"nope": True}, "m").is_unknown()
        assert parse_pricing_from_models_response([], "m").is_unknown()


class TestResolvePricing:
    def test_explicit_overrides_file(self, tmp_path: Path):
        f = tmp_path / "models.json"
        f.write_text(json.dumps({"data": [
            {"id": "m", "model_spec": {"pricing": {"input": {"usd": 1}, "output": {"usd": 2}}}}
        ]}))
        p = resolve_pricing("m", models_file=f, price_in=9.0, price_out=99.0)
        assert (p.input_per_mtok, p.output_per_mtok) == (9.0, 99.0)
        assert p.source == "explicit"

    def test_file_used_when_no_explicit(self, tmp_path: Path):
        f = tmp_path / "models.json"
        f.write_text(json.dumps({"data": [
            {"id": "m", "model_spec": {"pricing": {"input": {"usd": 1.5}, "output": {"usd": 3.5}}}}
        ]}))
        p = resolve_pricing("m", models_file=f)
        assert (p.input_per_mtok, p.output_per_mtok) == (1.5, 3.5)
        assert p.source == "/models"

    def test_unknown_when_nothing_provided(self):
        assert resolve_pricing("m").is_unknown()

    def test_missing_file_falls_back_to_unknown(self):
        # Non-existent file should not crash; just returns unknown.
        assert resolve_pricing("m", models_file="/does/not/exist.json").is_unknown()


class TestEstimateCost:
    def test_basic_calculation(self):
        """50 samples x 8 probes x known pricing -> expected dollar cost."""
        pricing = ModelPricing(input_per_mtok=10.0, output_per_mtok=30.0, source="t")
        est = estimate_cost(
            model="m", samples=50, pricing=pricing,
            num_probes=8, max_tokens=128, reasoning="on",
            prompt_tokens_per_request=24,
        )
        assert est.requests == 50 * 8  # 400
        assert est.est_input_tokens == 400 * 24  # 9600
        assert est.est_output_tokens == 400 * 128  # 51200 (bounded by max_tokens)
        assert est.est_total_tokens == 9600 + 51200
        # $ = in_tok * 10 / 1e6 + out_tok * 30 / 1e6
        expected = 9600 * 10 / 1_000_000 + 51200 * 30 / 1_000_000
        assert est.cost_usd == pytest.approx(expected)
        assert est.input_cost_usd == pytest.approx(9600 * 10 / 1_000_000)
        assert est.output_cost_usd == pytest.approx(51200 * 30 / 1_000_000)

    def test_unknown_pricing_yields_null_cost(self):
        est = estimate_cost(model="m", samples=50, pricing=UNKNOWN_PRICING)
        assert est.cost_usd is None
        assert est.input_cost_usd is None
        assert est.output_cost_usd is None
        assert any("unknown" in n.lower() for n in est.notes)

    def test_output_bounded_by_max_tokens(self):
        """Output estimate should never exceed max_tokens per request."""
        pricing = ModelPricing(1.0, 1.0)
        est = estimate_cost(model="m", samples=10, pricing=pricing, max_tokens=16)
        assert est.est_output_tokens == 10 * DEFAULT_NUM_PROBES * 16

    def test_reasoning_off_uses_smaller_max_tokens(self):
        """With reasoning off + max_tokens 16, output bound is 16."""
        pricing = ModelPricing(1.0, 1.0)
        est = estimate_cost(model="m", samples=10, pricing=pricing, max_tokens=16, reasoning="off")
        assert est.est_output_tokens == 10 * DEFAULT_NUM_PROBES * 16

    def test_explicit_output_override(self):
        pricing = ModelPricing(1.0, 1.0)
        est = estimate_cost(
            model="m", samples=10, pricing=pricing,
            output_tokens_per_request=20,
        )
        assert est.est_output_tokens == 10 * DEFAULT_NUM_PROBES * 20

    def test_as_dict_roundtrips(self):
        pricing = ModelPricing(6.25, 37.5, source="explicit")
        est = estimate_cost(model="gpt", samples=50, pricing=pricing, max_tokens=128, reasoning="on")
        d = est.as_dict()
        assert d["model"] == "gpt"
        assert d["requests"] == 400
        assert d["pricing"]["source"] == "explicit"
        assert d["cost_usd"] is not None


class TestDryRunCLI:
    """The collect --dry-run path must not make any network calls."""

    def test_dry_run_with_models_file(self, tmp_path: Path):
        import os
        import subprocess
        import sys

        models_file = tmp_path / "models.json"
        models_file.write_text(json.dumps({"data": [
            {"id": "openai-gpt-56-sol",
             "model_spec": {"pricing": {"input": {"usd": 6.25}, "output": {"usd": 37.5}}}}
        ]}))
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent.parent / "src"))
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", "https://api.venice.ai/api/v1",
             "--model", "openai-gpt-56-sol",
             "--samples", "50", "--reasoning", "on", "--max-tokens", "128",
             "--dry-run", "--models-file", str(models_file)],
            env=env, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        summary = json.loads(result.stdout)
        assert summary["dry_run"] is True
        assert summary["per_model"]["pricing"]["input_per_mtok"] == 6.25
        assert summary["per_model"]["cost_usd"] is not None
        assert summary["per_model"]["requests"] == 400

    def test_dry_run_explicit_price(self, tmp_path: Path):
        import os
        import subprocess
        import sys

        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent.parent / "src"))
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", "https://api.venice.ai/api/v1",
             "--model", "m", "--samples", "50",
             "--dry-run", "--price-in", "5", "--price-out", "25",
             "--num-models", "3"],
            env=env, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        summary = json.loads(result.stdout)
        assert summary["num_models"] == 3
        assert summary["per_model"]["pricing"]["source"] == "explicit"
        # Total scaled across 3 models.
        assert summary["totals"]["requests"] == 400 * 3

    def test_dry_run_unknown_pricing_reports_null(self):
        import os
        import subprocess
        import sys

        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent.parent / "src"))
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", "https://api.venice.ai/api/v1",
             "--model", "m", "--samples", "25", "--dry-run"],
            env=env, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        summary = json.loads(result.stdout)
        assert summary["per_model"]["cost_usd"] is None
