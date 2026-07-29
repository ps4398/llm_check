"""Tests for the CLI argument parser and command plumbing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from llm_fingerprint.cli import build_parser


# Ensure src is importable when tests run without an editable install.
SRC = str(Path(__file__).resolve().parent.parent / "src")


class TestParser:
    def test_verify_subcommand(self):
        parser = build_parser()
        args = parser.parse_args([
            "verify", "--base-url", "https://x/v1", "--api-key-env", "K",
            "--model", "claude-opus-4-8", "--reference", "./refs/x.json",
            "--samples", "30",
        ])
        assert args.command == "verify"
        assert args.base_url == "https://x/v1"
        assert args.model == "claude-opus-4-8"
        assert args.reference == "./refs/x.json"
        assert args.samples == 30

    def test_verify_requires_reference_source(self):
        parser = build_parser()
        # No --reference, no --ref-base-url, no auto: that's a runtime error,
        # not a parse error, so parsing itself succeeds.
        args = parser.parse_args([
            "verify", "--base-url", "https://x/v1", "--model", "m",
        ])
        assert args.reference is None
        assert args.ref_base_url is None

    def test_collect_subcommand(self):
        parser = build_parser()
        args = parser.parse_args([
            "collect", "--base-url", "https://x/v1", "--api-key-env", "K",
            "--model", "m", "--out", "./refs/m.json",
        ])
        assert args.command == "collect"
        assert args.out == "./refs/m.json"

    def test_audit_subcommand(self):
        parser = build_parser()
        args = parser.parse_args([
            "audit", "--base-url", "https://x/v1", "--models-file", "models.txt",
            "--reference-dir", "./refs", "--report", "out.html",
        ])
        assert args.command == "audit"
        assert args.report == "out.html"

    def test_probes_subset_validated(self):
        parser = build_parser()
        args = parser.parse_args([
            "verify", "--base-url", "https://x/v1", "--model", "m",
            "--probes", "num100", "color",
        ])
        assert args.probes == ["num100", "color"]

    def test_probes_invalid_rejected(self):
        parser = build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args([
                "verify", "--base-url", "https://x/v1", "--model", "m",
                "--probes", "bogus",
            ])

    def test_extra_body_parsed_on_all_subcommands(self):
        parser = build_parser()
        eb = '{"venice_parameters":{"include_venice_system_prompt":false}}'
        for cmd in ("verify", "collect", "audit"):
            base = [cmd, "--base-url", "https://x/v1"]
            if cmd == "collect":
                base += ["--model", "m", "--out", "r.json"]
            elif cmd == "verify":
                base += ["--model", "m"]
            else:
                base += ["--models-file", "m.txt"]
            args = parser.parse_args(base + ["--extra-body", eb])
            assert args.extra_body == eb

    def test_extra_body_optional_defaults_none(self):
        parser = build_parser()
        args = parser.parse_args([
            "collect", "--base-url", "https://x/v1", "--model", "m", "--out", "r.json",
        ])
        assert args.extra_body is None


class TestCollectViaMock:
    """Run the actual `collect` command against the mock server via subprocess."""

    def test_collect_writes_reference(self, mock_server, tmp_path: Path, monkeypatch):
        _, base_url = mock_server
        out = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", base_url, "--api-key-env", "TEST_KEY",
             "--model", "claude-like", "--out", str(out),
             "--samples", "15"],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        assert out.exists()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["model"] == "claude-like"
        assert "distributions" in data


class TestVerifyViaMock:
    def test_verify_against_self_reference(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        ref_path = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")

        # 1. Collect a reference.
        subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", base_url, "--api-key-env", "TEST_KEY",
             "--model", "claude-like", "--out", str(ref_path),
             "--samples", "20"],
            env=env, capture_output=True, text=True, timeout=60, check=True,
        )

        # 2. Verify against it.
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "verify",
             "--base-url", base_url, "--api-key-env", "TEST_KEY",
             "--model", "claude-like", "--reference", str(ref_path),
             "--samples", "20"],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["verdict"] == "MATCH"
        assert payload["model"] == "claude-like"
        assert "forensics" in payload


class TestExtraBody:
    """The --extra-body flag must reach the provider's request body verbatim."""

    def test_collect_merges_extra_body_into_request(self, mock_server, tmp_path: Path):
        server, base_url = mock_server
        out = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", base_url, "--api-key-env", "TEST_KEY",
             "--model", "claude-like", "--out", str(out),
             "--samples", "5",
             "--extra-body", '{"venice_parameters":{"include_venice_system_prompt":false}}'],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        # The merged field must appear in every outgoing request body.
        assert server.last_request_body.get("venice_parameters") == {
            "include_venice_system_prompt": False,
        }

    def test_collect_without_extra_body_leaves_request_clean(self, mock_server, tmp_path: Path):
        server, base_url = mock_server
        out = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", base_url, "--api-key-env", "TEST_KEY",
             "--model", "claude-like", "--out", str(out),
             "--samples", "5"],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        assert "venice_parameters" not in server.last_request_body

    def test_invalid_json_extra_body_errors(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        out = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        result = subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", "collect",
             "--base-url", base_url, "--api-key-env", "TEST_KEY",
             "--model", "claude-like", "--out", str(out),
             "--samples", "5", "--extra-body", "{not json"],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 2
        assert "not valid JSON" in result.stderr


class TestHistoryFlow:
    """End-to-end: verify writes to history DB; history list/show/diff read it."""

    def _run(self, *cli_args, db_path, env):
        full_env = dict(env, LFV_DB_PATH=str(db_path))
        return subprocess.run(
            [sys.executable, "-m", "llm_fingerprint", *cli_args],
            env=full_env, capture_output=True, text=True, timeout=120,
        )

    def test_verify_records_and_history_lists(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        db = tmp_path / "h.db"
        ref = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")

        # collect a reference
        self._run("collect", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--out", str(ref), "--samples", "15",
                  db_path=db, env=env)
        # two verifies
        self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--reference", str(ref), "--samples", "15",
                  db_path=db, env=env)
        self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--reference", str(ref), "--samples", "15",
                  db_path=db, env=env)

        # history list prints both
        r = self._run("history", "list", "--model", "claude-like",
                      db_path=db, env=env)
        assert r.returncode == 0, r.stderr
        assert r.stdout.count("claude-like") >= 2
        # two distinct run ids present
        ids = [ln.split()[-1] for ln in r.stdout.splitlines() if "claude-like" in ln]
        assert len(set(ids)) >= 2

    def test_history_diff_between_two_runs(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        db = tmp_path / "h.db"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        ref_claude = tmp_path / "c.json"
        ref_gpt = tmp_path / "g.json"
        self._run("collect", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--out", str(ref_claude), "--samples", "15",
                  db_path=db, env=env)
        self._run("collect", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "gpt-like", "--out", str(ref_gpt), "--samples", "15",
                  db_path=db, env=env)
        # verify against claude ref, then against gpt ref -> different distributions
        self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--reference", str(ref_claude),
                  "--samples", "15", db_path=db, env=env)
        self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--reference", str(ref_gpt),
                  "--samples", "15", db_path=db, env=env)

        # fetch two run ids
        r = self._run("history", "list", "--model", "claude-like",
                      db_path=db, env=env)
        ids = [ln.split()[-1] for ln in r.stdout.splitlines() if "claude-like" in ln]
        assert len(ids) >= 2
        a, b = ids[0], ids[1]

        rd = self._run("history", "diff", a, b, db_path=db, env=env)
        assert rd.returncode == 0, rd.stderr
        diff = json.loads(rd.stdout)
        assert "per_probe_jsd" in diff
        assert "jsd_mean" in diff and "verdict" in diff

    def test_no_history_flag_skips_db(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        db = tmp_path / "h.db"
        ref = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        self._run("collect", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--out", str(ref), "--samples", "10",
                  db_path=db, env=env)
        r = self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                      "--model", "claude-like", "--reference", str(ref),
                      "--samples", "10", "--no-history",
                      db_path=db, env=env)
        assert r.returncode == 0, r.stderr
        # DB file should not have been created (or is empty of runs).
        assert not db.exists() or self._run("history", "list", db_path=db, env=env).stdout.count("claude-like") == 0

    def test_save_raw_then_show_includes_samples(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        db = tmp_path / "h.db"
        ref = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        self._run("collect", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--out", str(ref), "--samples", "10",
                  db_path=db, env=env)
        self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--reference", str(ref),
                  "--samples", "10", "--save-raw",
                  db_path=db, env=env)
        r = self._run("history", "list", "--model", "claude-like",
                      db_path=db, env=env)
        run_id = [ln.split()[-1] for ln in r.stdout.splitlines() if "claude-like" in ln][0]
        rs = self._run("history", "show", run_id, "--samples", db_path=db, env=env)
        assert rs.returncode == 0, rs.stderr
        data = json.loads(rs.stdout)
        assert data["raw_captured"] is True
        assert "samples_raw" in data and data["samples_raw"]
        # raw text actually present (not redacted, since --redact-raw was not passed)
        first_probe = next(iter(data["samples_raw"].values()))
        assert first_probe[0]["raw"] != "<redacted>"

    def test_redact_raw_masks_text(self, mock_server, tmp_path: Path):
        _, base_url = mock_server
        db = tmp_path / "h.db"
        ref = tmp_path / "ref.json"
        env = dict(os.environ, PYTHONPATH=SRC, TEST_KEY="test-key")
        self._run("collect", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--out", str(ref), "--samples", "10",
                  db_path=db, env=env)
        self._run("verify", "--base-url", base_url, "--api-key-env", "TEST_KEY",
                  "--model", "claude-like", "--reference", str(ref),
                  "--samples", "10", "--save-raw", "--redact-raw",
                  db_path=db, env=env)
        r = self._run("history", "list", "--model", "claude-like",
                      db_path=db, env=env)
        run_id = [ln.split()[-1] for ln in r.stdout.splitlines() if "claude-like" in ln][0]
        rs = self._run("history", "show", run_id, "--samples", db_path=db, env=env)
        data = json.loads(rs.stdout)
        for records in data["samples_raw"].values():
            for rec in records:
                assert rec["raw"] == "<redacted>"
