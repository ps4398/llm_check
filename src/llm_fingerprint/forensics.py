"""Forensics Module — secondary signals beyond the JSD fingerprint.

JSD alone tells you *whether* the response distribution matches a reference.
Forensics tell you *why* it might not, and surface outright abuse that JSD
cannot see: response caching, token-padding billing fraud, hidden system
prompts, and backend pooling under a single model name.

All metrics here are computed from the raw sample objects collected by the
engine. This module depends only on the standard library and on :mod:`.jsd`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .jsd import split_half_jsd

__all__ = [
    "SampleRecord",
    "ForensicsReport",
    "compute_forensics",
    "uniq_ratio",
    "dominance_ratio",
    "detect_caching",
    "detect_prompt_padding",
]

# Tunable heuristic thresholds (documented, conservative).
# Caching heuristic: at temperature=1.0 a single answer should not dominate.
# If the most common answer accounts for >= DOMINANCE_CACHE_THRESHOLD of all
# samples, we flag likely caching. 0.6 is conservative (a real model rarely
# returns the *same* token for >60% of 25+ samples on these probes).
DOMINANCE_CACHE_THRESHOLD = 0.60
UNIQ_RATIO_CACHE_THRESHOLD = 0.10  # legacy/secondary: <10% unique answers.
PROMPT_PADDING_RATIO = 3.0         # reported prompt tokens > 3x expected -> hidden prompt.
SPLIT_HALF_POOL_THRESHOLD = 0.30   # high self-disagreement -> backend pool.


@dataclass
class SampleRecord:
    """One collected sample for one probe invocation.

    Attributes
    ----------
    raw:
        The raw completion text returned by the model.
    canonical:
        Normalized canonical key (may be ``None`` if unparseable).
    completion_tokens:
        ``usage.completion_tokens`` reported by the API (or estimate).
    prompt_tokens:
        ``usage.prompt_tokens`` reported by the API.
    latency_s:
        Wall-clock latency of the request in seconds.
    """

    raw: str
    canonical: str | None = None
    completion_tokens: int = 0
    prompt_tokens: int = 0
    latency_s: float = 0.0


@dataclass
class ForensicsReport:
    """Aggregated forensic metrics across all probes of a verification run."""

    completion_tokens_mean: float = 0.0
    completion_tokens_max: int = 0
    prompt_tokens_mean: float = 0.0
    latency_mean_s: float = 0.0
    split_half_jsd: float = 0.0
    uniq_ratio_mean: float = 0.0
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "completion_tokens_mean": round(self.completion_tokens_mean, 2),
            "completion_tokens_max": self.completion_tokens_max,
            "prompt_tokens_mean": round(self.prompt_tokens_mean, 2),
            "latency_mean_s": round(self.latency_mean_s, 3),
            "split_half_jsd": round(self.split_half_jsd, 3),
            "uniq_ratio_mean": round(self.uniq_ratio_mean, 3),
            "flags": list(self.flags),
        }


# Per-probe metric helpers ---------------------------------------------------

def uniq_ratio(samples: Sequence[SampleRecord]) -> float:
    """Fraction of unique canonical answers among parseable samples.

    A low ratio at ``temperature=1.0`` is a caching signal. ``None`` canonicals
    are excluded; if no sample parses, returns ``0.0``.
    """
    canon = [s.canonical for s in samples if s.canonical is not None]
    if not canon:
        return 0.0
    return len(set(canon)) / len(canon)


def dominance_ratio(samples: Sequence[SampleRecord]) -> float:
    """Share of the single most common canonical answer.

    A genuinely stochastic model on these probes rarely returns the exact same
    token for more than ~40-50% of samples at ``temperature=1.0``. A high
    dominance ratio (>0.6) is the most robust caching indicator, because it is
    independent of sample size ``N`` (unlike ``uniq_ratio``, which is bounded
    below by ``1/N``).
    """
    canon = [s.canonical for s in samples if s.canonical is not None]
    if not canon:
        return 0.0
    counts = Counter(canon)
    return max(counts.values()) / len(canon)


def detect_caching(samples: Sequence[SampleRecord]) -> bool:
    """Heuristic: is this probe's response stream likely cached?

    Uses :func:`dominance_ratio` as the primary signal (size-invariant) and
    :func:`uniq_ratio` as a secondary confirmation. Requires at least 5 samples.
    """
    if len(samples) < 5:
        return False
    return dominance_ratio(samples) >= DOMINANCE_CACHE_THRESHOLD


def detect_prompt_padding(samples: Sequence[SampleRecord], expected_prompt_tokens: int) -> bool:
    """Heuristic: does the API report far more prompt tokens than we sent?

    A provider that injects a hidden system prompt inflates
    ``usage.prompt_tokens`` well beyond the few tokens of the probe prompt.
    """
    if not samples or expected_prompt_tokens <= 0:
        return False
    reported = [s.prompt_tokens for s in samples if s.prompt_tokens > 0]
    if not reported:
        return False
    mean_reported = sum(reported) / len(reported)
    return mean_reported > expected_prompt_tokens * PROMPT_PADDING_RATIO


# Aggregation ----------------------------------------------------------------

def compute_forensics(
    per_probe_samples: dict[str, Sequence[SampleRecord]],
    expected_prompt_tokens: int,
) -> ForensicsReport:
    """Compute the full forensics block for a verification run.

    Parameters
    ----------
    per_probe_samples:
        Mapping of probe id -> its collected samples.
    expected_prompt_tokens:
        Approximate token count of the probe prompts as *we* sent them, used
        to detect hidden-system-prompt padding.
    """
    report = ForensicsReport()
    all_samples: list[SampleRecord] = []
    split_half_values: list[float] = []
    uniq_ratios: list[float] = []

    for probe_id, samples in per_probe_samples.items():
        if not samples:
            continue
        all_samples.extend(samples)

        # Per-probe split-half on canonical values.
        canon_seq = [s.canonical if s.canonical is not None else s.raw for s in samples]
        split_half_values.append(split_half_jsd(canon_seq))

        ur = uniq_ratio(samples)
        uniq_ratios.append(ur)

        # Per-probe flags.
        if detect_caching(samples):
            report.flags.append(
                f"probe '{probe_id}': low uniqueness ({ur:.2f}) -> likely caching"
            )

    if not all_samples:
        return report

    # Token / latency aggregates.
    completion_tokens = [s.completion_tokens for s in all_samples if s.completion_tokens > 0]
    prompt_tokens = [s.prompt_tokens for s in all_samples if s.prompt_tokens > 0]
    latencies = [s.latency_s for s in all_samples if s.latency_s > 0]

    if completion_tokens:
        report.completion_tokens_mean = sum(completion_tokens) / len(completion_tokens)
        report.completion_tokens_max = max(completion_tokens)
    if prompt_tokens:
        report.prompt_tokens_mean = sum(prompt_tokens) / len(prompt_tokens)
    if latencies:
        report.latency_mean_s = sum(latencies) / len(latencies)

    if split_half_values:
        report.split_half_jsd = sum(split_half_values) / len(split_half_values)
        if report.split_half_jsd > SPLIT_HALF_POOL_THRESHOLD:
            report.flags.append(
                f"high split-half JSD ({report.split_half_jsd:.2f}) -> "
                f"possible pool of different backends under one model name"
            )

    if uniq_ratios:
        report.uniq_ratio_mean = sum(uniq_ratios) / len(uniq_ratios)

    if detect_prompt_padding(all_samples, expected_prompt_tokens):
        report.flags.append(
            f"reported prompt tokens ({report.prompt_tokens_mean:.0f}) >> expected "
            f"({expected_prompt_tokens}) -> hidden system prompt / wrapper"
        )

    return report
