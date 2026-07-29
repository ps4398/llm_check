"""Jensen-Shannon Divergence (JSD) and verdict thresholds.

This module is the statistical heart of the package. JSD measures the
dissimilarity between two discrete probability distributions built from the
response counts of a single probe. It is symmetric, bounded to ``[0, 1]``
(when using base-2 logarithms), and finite even when the distributions have
disjoint support — properties that make it far more robust than KL divergence
for fingerprint comparison.

The verdict thresholds are calibrated on the empirical observations in the
product spec (section 2):

    JSD ≈ 0.14  -> same model, same host
    JSD ≈ 0.23  -> same model, different host
    JSD ≈ 0.46  -> different models

This module depends only on the Python standard library.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Iterable, Mapping, Sequence

__all__ = [
    "MATCH_THRESHOLD",
    "UNCERTAIN_THRESHOLD",
    "Verdict",
    "jsd",
    "jsd_mean",
    "verdict_from_jsd",
    "split_half_jsd",
    "to_distribution",
]

# Verdict thresholds (inclusive lower bounds, exclusive upper where ambiguous).
# JSD <= MATCH_THRESHOLD            -> MATCH
# MATCH_THRESHOLD < JSD <= UNCERTAIN -> UNCERTAIN
# JSD > UNCERTAIN_THRESHOLD         -> MISMATCH
MATCH_THRESHOLD: float = 0.25
UNCERTAIN_THRESHOLD: float = 0.35

#: Allowed verdict strings (also used in JSON output).
Verdict = str  # one of: "MATCH", "UNCERTAIN", "MISMATCH"

# Numerical floor: the natural logarithm of 2, used so that
# x * log2(x) -> 0 as x -> 0 without raising on log(0).
_LOG2 = math.log(2.0)


def _x_log2_x(x: float) -> float:
    """Return ``x * log2(x)``, defined as ``0`` when ``x == 0``."""
    if x <= 0.0:
        return 0.0
    return x * (math.log(x) / _LOG2)


def to_distribution(counts: Mapping[str, int] | Counter) -> dict[str, float]:
    """Normalize a count mapping into a probability distribution.

    Parameters
    ----------
    counts:
        Mapping from canonical response value to its raw count.

    Returns
    -------
    dict[str, float]
        Mapping from value to probability (sums to 1.0). Returns an empty
        dict if the total count is zero.
    """
    total = sum(counts.values())
    if total <= 0:
        return {}
    return {k: v / total for k, v in counts.items()}


def jsd(p: Mapping[str, int] | Mapping[str, float], q: Mapping[str, int] | Mapping[str, float]) -> float:
    """Compute the Jensen-Shannon Divergence (base 2) between two distributions.

    Accepts either raw counts (ints) or pre-normalized probabilities (floats).
    Counts are normalized internally. The result lies in ``[0, 1]``.

    JSD(P, Q) = 1/2 * KL(P || M) + 1/2 * KL(Q || M),  M = (P + Q) / 2

    Parameters
    ----------
    p, q:
        Mappings from response value to count or probability. Supports can
        differ — values present in only one distribution contribute to the
        divergence (treated as probability 0 in the other).

    Returns
    -------
    float
        JSD in ``[0, 1]``. Returns ``0.0`` if both inputs are empty.

    Notes
    -----
    - Symmetric: ``jsd(p, q) == jsd(q, p)``.
    - ``jsd(p, p) == 0.0``.
    - Bounded at 1.0 when the distributions have disjoint support.
    """
    # Normalize: detect counts (int values) vs probabilities (float values).
    p_dist = _normalize_input(p)
    q_dist = _normalize_input(q)

    if not p_dist and not q_dist:
        return 0.0
    # If one side is empty, divergence is maximal (1.0) — fully disjoint.
    if not p_dist or not q_dist:
        return 1.0

    support = set(p_dist) | set(q_dist)
    divergence = 0.0
    for key in support:
        pi = p_dist.get(key, 0.0)
        qi = q_dist.get(key, 0.0)
        mi = 0.5 * (pi + qi)
        # KL(P || M) term and KL(Q || M) term, averaged by construction of M.
        divergence += 0.5 * (_x_log2_x(pi) - _x_log2_x(mi))
        divergence += 0.5 * (_x_log2_x(qi) - _x_log2_x(mi))

    # Clamp to [0, 1] to absorb floating-point noise at the boundaries.
    if divergence < 0.0:
        return 0.0
    if divergence > 1.0:
        return 1.0
    return divergence


def _normalize_input(dist: Mapping[str, int] | Mapping[str, float]) -> dict[str, float]:
    """Normalize a raw input mapping to a probability distribution.

    Integer values are treated as counts and summed. Float values in ``[0, 1]``
    are assumed to already be probabilities and are used directly (after a
    defensive re-normalization to sum 1.0 to absorb rounding).
    """
    if not dist:
        return {}
    values = list(dist.values())
    # Heuristic: if all values are ints (or whole-number floats >= 1), treat
    # them as counts. Otherwise treat as probabilities.
    looks_like_counts = all(isinstance(v, int) or (float(v).is_integer() and v >= 1) for v in values if v != 0)
    if looks_like_counts:
        return to_distribution({k: int(v) for k, v in dist.items() if v})
    # Probabilities: re-normalize defensively.
    total = sum(values)
    if total <= 0:
        return {}
    return {k: v / total for k, v in dist.items() if v > 0}


def jsd_mean(per_probe_jsd: Iterable[float]) -> float:
    """Arithmetic mean of per-probe JSD values.

    Empty input returns ``0.0`` (no evidence → treat as identical, the
    caller should emit a warning about insufficient probes).
    """
    values = [v for v in per_probe_jsd if v is not None]
    if not values:
        return 0.0
    return sum(values) / len(values)


def verdict_from_jsd(value: float) -> Verdict:
    """Map a JSD value to one of ``MATCH`` / ``UNCERTAIN`` / ``MISMATCH``."""
    if value <= MATCH_THRESHOLD:
        return "MATCH"
    if value <= UNCERTAIN_THRESHOLD:
        return "UNCERTAIN"
    return "MISMATCH"


def split_half_jsd(samples: Sequence[str]) -> float:
    """Split-half self-JSD: internal consistency of a single probe's samples.

    Splits the sample sequence into two halves and computes the JSD between
    their empirical distributions. A high value indicates the responses are
    not internally coherent — a hallmark of a pool of different backends
    hiding behind a single model name.

    Parameters
    ----------
    samples:
        Raw (or canonicalized) response strings for a single probe.

    Returns
    -------
    float
        JSD between the two halves in ``[0, 1]``. Returns ``0.0`` if fewer
        than 2 samples are available (nothing to split).
    """
    n = len(samples)
    if n < 2:
        return 0.0
    mid = n // 2
    first = Counter(samples[:mid])
    second = Counter(samples[mid:])
    # If a half is empty (only possible for n==1, handled above), guard anyway.
    if not first or not second:
        return 0.0
    return jsd(first, second)
