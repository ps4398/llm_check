"""YAML configuration for repeatable audits (v1.1 feature).

A config file describes a batch audit declaratively:

    # audit.yaml
    samples: 30
    probes: [num1000, color, letter, weekday, month]   # optional subset
    references_dir: ./refs
    targets:
      - model: claude-opus-4-8
        base_url: https://api.suspicious.com/v1
        api_key_env: SUS_KEY
      - model: gpt-4o
        base_url: https://api.openai.com/v1
        api_key_env: OPENAI_API_KEY

This module prefers PyYAML when installed (``pip install llm-fingerprint[yaml]``)
and falls back to a tiny built-in parser that understands the subset above:
indentation-based nesting, ``key: value``, ``- item`` lists, inline ``[a, b]``
lists, and ``#`` comments. It is *not* a general YAML parser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

__all__ = ["AuditConfig", "Target", "load_config"]


@dataclass
class Target:
    """One (model, endpoint) pair to audit."""

    model: str
    base_url: str
    api_key_env: str = ""
    reference: Optional[str] = None  # explicit reference file (overrides lookup)


@dataclass
class AuditConfig:
    """Declarative batch-audit configuration."""

    samples: int = 25
    probes: Optional[list[str]] = None
    references_dir: str = "refs"
    targets: list[Target] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AuditConfig":
        targets = []
        for raw in data.get("targets") or []:
            if not isinstance(raw, dict):
                continue
            targets.append(
                Target(
                    model=str(raw.get("model", "")).strip(),
                    base_url=str(raw.get("base_url", "")).strip(),
                    api_key_env=str(raw.get("api_key_env", "")).strip(),
                    reference=raw.get("reference"),
                )
            )
        probes = data.get("probes")
        if isinstance(probes, str):
            probes = [p.strip() for p in probes.split(",") if p.strip()]
        return cls(
            samples=int(data.get("samples", 25)),
            probes=list(probes) if probes else None,
            references_dir=str(data.get("references_dir", "refs")),
            targets=targets,
        )


def load_config(path: str | Path) -> AuditConfig:
    """Load an audit config from a YAML file.

    Uses PyYAML if available; otherwise the built-in minimal parser.
    """
    text = Path(path).read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore[import-not-found]

        data = yaml.safe_load(text) or {}
    except ImportError:
        data = _minimal_yaml_parse(text)
    if not isinstance(data, dict):
        raise ValueError(f"Config {path} did not parse to a mapping.")
    return AuditConfig.from_dict(data)


# --- Minimal YAML subset parser --------------------------------------------

def _minimal_yaml_parse(text: str) -> dict:
    """Parse the supported subset of YAML into nested dicts/lists.

    This is intentionally narrow. It exists so the core CLI stays zero-dep.
    """
    # Strip comments and blank lines, keep indentation.
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        # Remove a trailing ``# comment`` that is preceded by whitespace or BOL.
        stripped = re.sub(r"(^|\s)#.*$", r"\1", raw).rstrip()
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip()))

    root, _ = _parse_block(lines, 0, 0)
    return root if isinstance(root, dict) else {}


def _parse_block(lines: list[tuple[int, str]], start: int, indent: int):
    """Parse a mapping or sequence starting at ``lines[start]`` with ``indent``."""
    if start >= len(lines):
        return {}, start

    # Sequence?
    if lines[start][1].startswith("- "):
        return _parse_sequence(lines, start, indent)

    result: dict[str, Any] = {}
    i = start
    while i < len(lines):
        ind, content = lines[i]
        if ind < indent:
            break
        if ind > indent:
            # Should have been consumed by a nested parse; skip defensively.
            i += 1
            continue
        if content.startswith("- "):
            break  # sequence at our level — caller handles
        if ":" not in content:
            i += 1
            continue
        key, _, value = content.partition(":")
        key = key.strip()
        value = value.strip()
        if value:
            result[key] = _parse_scalar(value)
            i += 1
        else:
            # Nested block: find children with greater indent.
            child_indent = None
            j = i + 1
            children: list[tuple[int, str]] = []
            while j < len(lines):
                cind, ccontent = lines[j]
                if cind <= indent:
                    break
                if child_indent is None:
                    child_indent = cind
                children.append((cind, ccontent))
                j += 1
            if children:
                nested, _ = _parse_block(children, 0, child_indent or (indent + 2))
                result[key] = nested
            i = j
    return result, i


def _parse_sequence(lines: list[tuple[int, str]], start: int, indent: int):
    """Parse a ``- item`` sequence whose items are mappings."""
    items: list[dict] = []
    i = start
    current: Optional[dict] = None
    while i < len(lines):
        ind, content = lines[i]
        if ind < indent:
            break
        if ind == indent and content.startswith("- "):
            # New item.
            inline = content[2:].strip()
            current = {}
            items.append(current)
            if inline:
                if ":" in inline:
                    k, _, v = inline.partition(":")
                    current[k.strip()] = _parse_scalar(v.strip())
                else:
                    current["_"] = _parse_scalar(inline)
            i += 1
            continue
        # Continuation of the current item (deeper indent).
        if current is None:
            i += 1
            continue
        if ":" in content:
            k, _, v = content.partition(":")
            current[k.strip()] = _parse_scalar(v.strip()) if v.strip() else _parse_scalar("true")
        i += 1
    return items, i


def _parse_scalar(value: str) -> Any:
    """Parse a scalar: inline list, int, float, bool, quoted str, or str."""
    v = value.strip()
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part.strip().strip("'\"")) for part in inner.split(",")]
    if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
        return v[1:-1]
    if v.lower() in ("true", "yes", "on"):
        return True
    if v.lower() in ("false", "no", "off"):
        return False
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+", v):
        return float(v)
    return v
