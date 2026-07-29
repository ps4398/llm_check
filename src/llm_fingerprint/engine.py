"""The Fingerprint Engine — orchestrates collect -> compare -> forensics.

This is the integration layer that ties together :mod:`.api`, :mod:`.probes`,
:mod:`.normalize`, :mod:`.jsd` and :mod:`.forensics` into a single coherent
verification pipeline. It is deliberately free of any I/O policy beyond what
the :class:`~llm_fingerprint.api.ApiClient` provides, so it can be driven from
the CLI or tests with a mock client.

Two main entry points:

- :func:`collect` — gather a reference fingerprint (probe battery -> samples
  -> normalized distributions).
- :func:`run_verification` — gather a live sample, compare it to a reference,
  compute forensics, and emit a verdict.
"""

from __future__ import annotations

import datetime as _dt
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional, Sequence

from .api import ApiClient, ApiResponse
from .forensics import ForensicsReport, SampleRecord, compute_forensics
from .jsd import jsd, jsd_mean, verdict_from_jsd
from .normalize import normalize_response
from .probes import DEFAULT_PROBES, Probe

__all__ = [
    "Fingerprint",
    "VerificationResult",
    "collect",
    "run_verification",
    "compare",
    "probe_prompt_token_estimate",
]

# Heuristic: ~4 chars per token for these short English prompts. Used only to
# size the forensics "expected prompt tokens" baseline.
_CHARS_PER_TOKEN = 4.0


def probe_prompt_token_estimate(prompts: Sequence[str]) -> int:
    """Rough token count of the probe prompts as we send them."""
    total_chars = sum(len(p) for p in prompts)
    return max(1, int(total_chars / _CHARS_PER_TOKEN))


@dataclass
class Fingerprint:
    """A collected fingerprint: per-probe canonical answer distributions.

    Serializable to JSON via :meth:`to_dict` / :meth:`from_dict`. This is the
    on-disk reference format consumed by :func:`run_verification`.
    """

    model: str
    base_url: str = ""
    distributions: dict[str, dict[str, int]] = field(default_factory=dict)
    samples: int = 0
    temperature: float = 1.0
    max_tokens: int = 16
    probes: list[str] = field(default_factory=list)
    created_at: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "base_url": self.base_url,
            "samples": self.samples,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "probes": list(self.probes),
            "created_at": self.created_at,
            "notes": self.notes,
            "distributions": {
                probe: dict(counter) for probe, counter in self.distributions.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Fingerprint":
        return cls(
            model=data.get("model", "unknown"),
            base_url=data.get("base_url", ""),
            distributions={
                k: dict(v) for k, v in (data.get("distributions") or {}).items()
            },
            samples=int(data.get("samples", 0)),
            temperature=float(data.get("temperature", 1.0)),
            max_tokens=int(data.get("max_tokens", 16)),
            probes=list(data.get("probes", [])),
            created_at=data.get("created_at", ""),
            notes=data.get("notes", ""),
        )


@dataclass
class VerificationResult:
    """The full output of one verification run (mirrors the JSON in spec §5).

    New fields (additive, default-empty) enable history & cross-run comparison:

    - ``temperature``/``reasoning``: collection parameters used (for audit).
    - ``distributions``: the live sample's per-probe canonical distributions.
      Always populated. Lets any two runs be compared directly via JSD without
      keeping raw text around.
    - ``samples_raw``: per-probe serialized :class:`SampleRecord` payloads.
      Populated only when the caller passes ``capture_raw=True`` to
      :func:`run_verification`. May be redacted by the persistence layer.
    """

    model: str
    base_url: str
    samples: int
    jsd_vs_reference: dict[str, float] = field(default_factory=dict)
    jsd_mean: float = 0.0
    verdict: str = "MATCH"
    forensics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    reference_model: str = ""
    reference_source: str = ""
    # Audit/collection parameters.
    temperature: float = 1.0
    reasoning: str = "off"
    # Live distribution (compact) + optional per-sample detail.
    distributions: dict[str, dict[str, int]] = field(default_factory=dict)
    samples_raw: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def to_dict(
        self,
        *,
        include_samples_raw: bool = True,
        include_distributions: bool = True,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "model": self.model,
            "base_url": self.base_url,
            "samples": self.samples,
            "jsd_vs_reference": {k: round(v, 3) for k, v in self.jsd_vs_reference.items()},
            "jsd_mean": round(self.jsd_mean, 3),
            "verdict": self.verdict,
            "forensics": self.forensics,
            "warnings": list(self.warnings),
            "reference_model": self.reference_model,
            "reference_source": self.reference_source,
            "temperature": self.temperature,
            "reasoning": self.reasoning,
        }
        if include_distributions:
            data["distributions"] = {k: dict(v) for k, v in self.distributions.items()}
        if include_samples_raw and self.samples_raw:
            data["samples_raw"] = {k: list(v) for k, v in self.samples_raw.items()}
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VerificationResult":
        return cls(
            model=data.get("model", ""),
            base_url=data.get("base_url", ""),
            samples=int(data.get("samples", 0)),
            jsd_vs_reference={k: float(v) for k, v in (data.get("jsd_vs_reference") or {}).items()},
            jsd_mean=float(data.get("jsd_mean", 0.0)),
            verdict=data.get("verdict", "MATCH"),
            forensics=data.get("forensics") or {},
            warnings=list(data.get("warnings") or []),
            reference_model=data.get("reference_model", ""),
            reference_source=data.get("reference_source", ""),
            temperature=float(data.get("temperature", 1.0)),
            reasoning=data.get("reasoning", "off"),
            distributions={k: dict(v) for k, v in (data.get("distributions") or {}).items()},
            samples_raw={k: list(v) for k, v in (data.get("samples_raw") or {}).items()},
        )


# Collection -----------------------------------------------------------------

def _run_probe(
    client: ApiClient,
    probe: Probe,
    model: str,
    n: int,
    *,
    temperature: float,
    max_tokens: int,
    reasoning: str,
    extra_body: Optional[dict] = None,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> list[SampleRecord]:
    """Send ``n`` requests for a single probe and return raw sample records."""
    records: list[SampleRecord] = []
    for i in range(n):
        resp: ApiResponse = client.chat(
            model,
            probe.prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning=reasoning,
            extra_body=extra_body,
        )
        canonical = normalize_response(probe.kind, resp.content)
        records.append(
            SampleRecord(
                raw=resp.content,
                canonical=canonical,
                completion_tokens=resp.completion_tokens,
                prompt_tokens=resp.prompt_tokens,
                latency_s=resp.latency_s,
            )
        )
        if progress is not None:
            progress(probe.id, i + 1, n)
    return records


def collect(
    client: ApiClient,
    model: str,
    *,
    probes: Iterable[Probe] = DEFAULT_PROBES,
    samples: int = 25,
    temperature: float = 1.0,
    max_tokens: int = 16,
    reasoning: str = "off",
    extra_body: Optional[dict] = None,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> tuple[Fingerprint, dict[str, list[SampleRecord]]]:
    """Collect a reference fingerprint from a live endpoint.

    Returns both the serializable :class:`Fingerprint` (distributions) and the
    raw per-probe sample records (for optional forensics on the reference
    collection run itself).
    """
    probes = tuple(probes) if probes is not None else tuple(DEFAULT_PROBES)
    distributions: dict[str, dict[str, int]] = {}
    raw_samples: dict[str, list[SampleRecord]] = {}

    for probe in probes:
        records = _run_probe(
            client, probe, model, samples,
            temperature=temperature, max_tokens=max_tokens,
            reasoning=reasoning, extra_body=extra_body, progress=progress,
        )
        raw_samples[probe.id] = records
        counter: Counter = Counter()
        dropped = 0
        for rec in records:
            if rec.canonical is None:
                dropped += 1
                continue
            counter[rec.canonical] += 1
        distributions[probe.id] = dict(counter)
        if dropped:
            # The caller can inspect warnings via progress; we keep collecting.
            pass

    fingerprint = Fingerprint(
        model=model,
        base_url=client.chat_url,
        distributions=distributions,
        samples=samples,
        temperature=temperature,
        max_tokens=max_tokens,
        probes=[p.id for p in probes],
        created_at=_dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
    )
    return fingerprint, raw_samples


# Comparison -----------------------------------------------------------------

def compare(
    sample_distributions: dict[str, dict[str, int]],
    reference: Fingerprint,
) -> tuple[dict[str, float], float, str]:
    """Compare live sample distributions against a reference fingerprint.

    Returns ``(per_probe_jsd, jsd_mean, verdict)``. Probes present in the
    reference but missing from the sample are skipped (with a warning emitted
    by the caller).
    """
    per_probe: dict[str, float] = {}
    for probe_id, ref_dist in reference.distributions.items():
        sample_dist = sample_distributions.get(probe_id)
        if not sample_dist:
            continue
        per_probe[probe_id] = jsd(sample_dist, ref_dist)
    mean = jsd_mean(per_probe.values())
    verdict = verdict_from_jsd(mean)
    return per_probe, mean, verdict


# Full verification ----------------------------------------------------------

def run_verification(
    client: ApiClient,
    model: str,
    reference: Fingerprint,
    *,
    samples: int = 25,
    temperature: float = 1.0,
    max_tokens: int = 16,
    reasoning: str = "off",
    reference_source: str = "",
    capture_raw: bool = False,
    extra_body: Optional[dict] = None,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> VerificationResult:
    """End-to-end verification: sample -> compare -> forensics -> verdict.

    Parameters
    ----------
    client:
        Live :class:`ApiClient` for the endpoint under test.
    model:
        Model id being verified.
    reference:
        Reference fingerprint to compare against.
    samples, temperature, max_tokens, reasoning:
        Collection parameters. ``temperature`` should be ``1.0``; if not, a
        warning is added (the signal is degraded).
    reference_source:
        Free-text provenance of the reference (file path, "live:provider-b").
    """
    warnings: list[str] = []

    if temperature != 1.0:
        warnings.append(
            f"temperature={temperature} != 1.0 — fingerprint signal is degraded; "
            f"results may be unreliable."
        )
    if samples < 25:
        warnings.append(
            f"only {samples} samples per probe (< 25) — statistical stability "
            f"is reduced; use 50+ for critical verdicts."
        )

    # Which probes to run: those present in the reference.
    probe_ids = list(reference.distributions.keys())
    probes = [p for p in DEFAULT_PROBES if p.id in probe_ids]
    # Preserve any probe id in the reference that isn't in DEFAULT_PROBES by
    # synthesizing a generic Probe (kind inferred from normalize dispatch).
    known_ids = {p.id for p in probes}
    for pid in probe_ids:
        if pid not in known_ids:
            probes.append(_synth_probe(pid))

    # Override max_tokens for reasoning models per spec limitations.
    effective_max_tokens = max_tokens
    if reasoning == "on":
        effective_max_tokens = max(max_tokens, 128)
        warnings.append(
            "reasoning is enabled — max_tokens raised to >=128 and final-answer "
            "normalization may be noisier."
        )

    fingerprint, raw_samples = collect(
        client, model,
        probes=probes, samples=samples,
        temperature=temperature, max_tokens=effective_max_tokens,
        reasoning=reasoning, extra_body=extra_body, progress=progress,
    )

    per_probe_jsd, mean_jsd, verdict = compare(fingerprint.distributions, reference)

    # Warn about probes that couldn't be compared.
    compared = set(per_probe_jsd)
    missing = [pid for pid in probe_ids if pid not in compared]
    for pid in missing:
        warnings.append(
            f"probe '{pid}' could not be compared (empty distribution after "
            f"normalization) — exclude it or increase samples."
        )

    expected_tokens = probe_prompt_token_estimate([p.prompt for p in probes])
    forensics_report: ForensicsReport = compute_forensics(raw_samples, expected_tokens)
    warnings.extend(forensics_report.flags)

    # Optionally serialize the per-sample records for full audit / history.
    samples_raw: dict[str, list[dict[str, Any]]] = {}
    if capture_raw:
        for probe_id, records in raw_samples.items():
            samples_raw[probe_id] = [_sample_to_dict(r) for r in records]

    return VerificationResult(
        model=model,
        base_url=client.chat_url,
        samples=samples,
        jsd_vs_reference=per_probe_jsd,
        jsd_mean=mean_jsd,
        verdict=verdict,
        forensics=forensics_report.to_dict(),
        warnings=warnings,
        reference_model=reference.model,
        reference_source=reference_source,
        temperature=temperature,
        reasoning=reasoning,
        distributions=fingerprint.distributions,
        samples_raw=samples_raw,
    )


def _sample_to_dict(rec: SampleRecord) -> dict[str, Any]:
    """Serialize a :class:`SampleRecord` for storage / JSON output."""
    return {
        "raw": rec.raw,
        "canonical": rec.canonical,
        "completion_tokens": rec.completion_tokens,
        "prompt_tokens": rec.prompt_tokens,
        "latency_s": round(rec.latency_s, 4),
    }


def _synth_probe(probe_id: str) -> Probe:
    """Build a minimal Probe for an id not in DEFAULT_PROBES.

    The kind defaults to the id itself, which the normalize dispatch falls
    back on by stripping/lowercasing the raw text.
    """
    return Probe(
        id=probe_id,
        prompt=f"Respond with a single token for: {probe_id}",
        kind=probe_id,
        strength="medium",
        description="Synthesized probe from a reference entry not in the default battery.",
    )
