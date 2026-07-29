"""Tests for JSON and HTML report rendering."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_fingerprint.engine import Fingerprint, VerificationResult
from llm_fingerprint.report_html import render_audit_html, render_html, save_html
from llm_fingerprint.report_json import render_audit_summary, render_json


@pytest.fixture
def result() -> VerificationResult:
    return VerificationResult(
        model="claude-opus-4-8",
        base_url="https://api.suspicious.com/v1",
        samples=25,
        jsd_vs_reference={"num100": 0.12, "color": 0.21, "letter": 0.19},
        jsd_mean=0.173,
        verdict="MATCH",
        forensics={
            "completion_tokens_mean": 3.2,
            "completion_tokens_max": 8,
            "prompt_tokens_mean": 14.5,
            "latency_mean_s": 0.42,
            "split_half_jsd": 0.061,
            "uniq_ratio_mean": 0.78,
            "flags": [],
        },
        warnings=["temperature=0.7 != 1.0 — signal degraded."],
        reference_model="claude-opus-4-8",
        reference_source="file:./refs/claude-opus-4-8.json",
    )


class TestJsonReport:
    def test_spec_shape(self, result):
        text = render_json(result)
        data = json.loads(text)
        # Keys mandated by spec section 5.
        for key in ("model", "base_url", "samples", "jsd_vs_reference",
                    "jsd_mean", "verdict", "forensics", "warnings"):
            assert key in data
        assert data["verdict"] == "MATCH"

    def test_audit_summary_tally(self, result):
        results = [
            result,
            VerificationResult(model="b", base_url="u", samples=25, verdict="MISMATCH", jsd_mean=0.5),
            VerificationResult(model="c", base_url="u", samples=25, verdict="UNCERTAIN", jsd_mean=0.3),
        ]
        summary = render_audit_summary(results)
        assert summary["total"] == 3
        assert summary["match"] == 1
        assert summary["uncertain"] == 1
        assert summary["mismatch"] == 1
        assert len(summary["rows"]) == 3


class TestHtmlReport:
    def test_single_report_contains_verdict(self, result, tmp_path: Path):
        html = render_html(result)
        assert "MATCH" in html
        assert "claude-opus-4-8" in html
        assert "<svg" in html or "JSD per probe" in html  # chart or table

    def test_save_html(self, result, tmp_path: Path):
        out = save_html(result, tmp_path / "report.html")
        assert out.exists()
        content = out.read_text(encoding="utf-8")
        assert content.startswith("<!DOCTYPE html>")

    def test_audit_html_rows(self, result, tmp_path: Path):
        results = [result]
        summary = render_audit_summary(results)
        html = render_audit_html(summary, results)
        assert "Batch audit report" in html
        assert "claude-opus-4-8" in html

    def test_reference_distribution_chart(self, result, tmp_path: Path):
        ref = Fingerprint(
            model="claude-opus-4-8",
            base_url="x",
            distributions={"color": {"blue": 6, "teal": 4}},
        )
        html = render_html(result, reference=ref)
        assert "<svg" in html
        assert "reference" in html
