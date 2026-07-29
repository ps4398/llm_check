"""Tests for reference storage, lookup, and Zenodo conversion."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_fingerprint.engine import Fingerprint
from llm_fingerprint.references import (
    load_reference,
    load_reference_by_model,
    reference_filename,
    save_reference,
    zenodo_to_fingerprints,
)


@pytest.fixture
def sample_fingerprint() -> Fingerprint:
    return Fingerprint(
        model="claude-opus-4-8",
        base_url="https://api.anthropic.com/v1",
        distributions={
            "num100": {"047": 8, "042": 4, "073": 3},
            "color": {"blue": 6, "teal": 4},
        },
        samples=15,
        probes=["num100", "color"],
        created_at="2026-07-27T00:00:00+00:00",
    )


class TestRoundTrip:
    def test_save_and_load(self, tmp_path: Path, sample_fingerprint):
        out = tmp_path / "ref.json"
        save_reference(sample_fingerprint, out)
        loaded = load_reference(out)
        assert loaded.model == sample_fingerprint.model
        assert loaded.distributions == sample_fingerprint.distributions
        assert loaded.samples == sample_fingerprint.samples

    def test_to_from_dict(self, sample_fingerprint):
        d = sample_fingerprint.to_dict()
        assert Fingerprint.from_dict(d) == sample_fingerprint


class TestFilenameAndLookup:
    def test_filename_safe(self):
        assert reference_filename("claude-opus-4-8") == "claude-opus-4-8.json"
        assert reference_filename("gpt 4o / weird") == "gpt-4o-weird.json"

    def test_lookup_by_canonical_filename(self, tmp_path: Path, sample_fingerprint):
        save_reference(sample_fingerprint, tmp_path / reference_filename(sample_fingerprint.model))
        found = load_reference_by_model(sample_fingerprint.model, tmp_path)
        assert found is not None
        assert found.model == sample_fingerprint.model

    def test_lookup_by_model_field(self, tmp_path: Path, sample_fingerprint):
        # File has a non-canonical name, but the model field matches.
        save_reference(sample_fingerprint, tmp_path / "custom-name.json")
        found = load_reference_by_model(sample_fingerprint.model, tmp_path)
        assert found is not None

    def test_lookup_missing_returns_none(self, tmp_path: Path):
        assert load_reference_by_model("nonexistent", tmp_path) is None

    def test_lookup_nonexistent_dir_returns_none(self, tmp_path: Path):
        assert load_reference_by_model("x", tmp_path / "nope") is None


class TestZenodoConversion:
    def test_basic_conversion(self, tmp_path: Path):
        intermediate = {
            "model": "gpt-4o-2024-08-06",
            "language": "en",
            "source": "zenodo:12345",
            "task_distributions": {
                "random_number_1_100": {"47": 12, "42": 5},
                "random_color": {"blue": 8, "red": 3},
                "unknown_task": {"x": 1},  # should be skipped
            },
        }
        path = tmp_path / "intermediate.json"
        path.write_text(json.dumps(intermediate), encoding="utf-8")
        fps = zenodo_to_fingerprints(path, language="en")
        assert len(fps) == 1
        fp = fps[0]
        assert fp.model == "gpt-4o-2024-08-06"
        assert "num100" in fp.distributions
        assert "color" in fp.distributions
        assert "unknown_task" not in fp.distributions

    def test_language_filter(self, tmp_path: Path):
        intermediate = [
            {"model": "m1", "language": "en", "task_distributions": {"random_color": {"blue": 1}}},
            {"model": "m2", "language": "fr", "task_distributions": {"random_color": {"bleu": 1}}},
        ]
        path = tmp_path / "i.json"
        path.write_text(json.dumps(intermediate), encoding="utf-8")
        fps = zenodo_to_fingerprints(path, language="en")
        assert {fp.model for fp in fps} == {"m1"}

    def test_fuzzy_task_match(self, tmp_path: Path):
        intermediate = {
            "model": "m",
            "language": "en",
            "task_distributions": {"num_1_100": {"47": 5}},
        }
        path = tmp_path / "i.json"
        path.write_text(json.dumps(intermediate), encoding="utf-8")
        fps = zenodo_to_fingerprints(path)
        assert "num100" in fps[0].distributions
