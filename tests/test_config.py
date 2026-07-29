"""Tests for the minimal YAML config parser and audit-config dataclass."""

from __future__ import annotations

from pathlib import Path

import pytest

from llm_fingerprint.config import AuditConfig, load_config


SAMPLE_YAML = """\
# Repeatable batch audit
samples: 30
temperature: 1.0
references_dir: ./refs
probes: [num1000, color, letter, weekday, month]
targets:
  - model: claude-opus-4-8
    base_url: https://api.suspicious.com/v1
    api_key_env: SUS_KEY
  - model: gpt-4o
    base_url: https://api.openai.com/v1
    api_key_env: OPENAI_API_KEY
    reference: ./refs/gpt-4o.json
"""


class TestMinimalYamlParser:
    def test_parses_full_config(self, tmp_path: Path):
        path = tmp_path / "audit.yaml"
        path.write_text(SAMPLE_YAML, encoding="utf-8")
        cfg = load_config(path)
        assert cfg.samples == 30
        assert cfg.references_dir == "./refs"
        assert cfg.probes == ["num1000", "color", "letter", "weekday", "month"]
        assert len(cfg.targets) == 2
        assert cfg.targets[0].model == "claude-opus-4-8"
        assert cfg.targets[1].reference == "./refs/gpt-4o.json"

    def test_inline_list(self, tmp_path: Path):
        path = tmp_path / "c.yaml"
        path.write_text("probes: [a, b, c]\n", encoding="utf-8")
        cfg = load_config(path)
        assert cfg.probes == ["a", "b", "c"]

    def test_scalar_types(self, tmp_path: Path):
        path = tmp_path / "c.yaml"
        path.write_text(
            "samples: 50\n"
            "temperature: 0.7\n"
            "alert_flag: true\n"
            "name: \"hello\"\n",
            encoding="utf-8",
        )
        cfg = load_config(path)
        # samples/temperature land in AuditConfig defaults unless overridden;
        # here we mainly assert the parser yields sane scalar types.
        assert cfg.samples == 50

    def test_comments_stripped(self, tmp_path: Path):
        path = tmp_path / "c.yaml"
        path.write_text(
            "samples: 10  # inline comment\n"
            "# full line comment\n"
            "references_dir: ./r\n",
            encoding="utf-8",
        )
        cfg = load_config(path)
        assert cfg.samples == 10
        assert cfg.references_dir == "./r"


class TestAuditConfigFromDict:
    def test_targets_with_string_probes(self):
        cfg = AuditConfig.from_dict({
            "samples": 25,
            "probes": "num100, color",
            "targets": [{"model": "m", "base_url": "u"}],
        })
        assert cfg.probes == ["num100", "color"]
        assert cfg.targets[0].model == "m"

    def test_empty_targets(self):
        cfg = AuditConfig.from_dict({})
        assert cfg.targets == []
        assert cfg.samples == 25
