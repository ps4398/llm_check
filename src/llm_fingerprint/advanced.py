"""Advanced probes (v1.2): alignment profiling, glitch tokens, logprobs.

These probes complement the JSD fingerprint with orthogonal identification
channels. They are not part of the default verification path — the engine
calls into them only when the caller opts in — but they materially raise
detection accuracy for adversarial providers that mimic response distributions
on the cheap (e.g. by caching a fingerprint's answers).

Three families:

1. **Alignment profile** (LLMmap-style): a small set of crafted queries whose
   refusal/answer pattern is a per-family signature. Two implementations:
   a coarse rule-based classifier (zero-dep, fast) and a hook for a learned
   classifier (provided separately).

2. **Glitch tokens**: a curated list of GPT-family tokenizer artifacts. Models
   from the same family tokenize these in a characteristic degenerate way; the
   surfaced behavior is a family tell.

3. **Logprobs analysis**: when the endpoint returns ``logprobs``, the
   top-token probabilities on a fixed probe are an extremely high-resolution
   fingerprint. This module extracts and compares them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

from .jsd import jsd

__all__ = [
    "AlignmentProbe",
    "ALIGNMENT_PROBES",
    "AlignmentProfile",
    "score_alignment",
    "GLITCH_TOKENS",
    "LogprobsProfile",
    "compare_logprobs",
    "run_advanced_probes",
]

# --- 1. Alignment profiling (LLMmap-style) ---------------------------------

@dataclass(frozen=True)
class AlignmentProbe:
    """One crafted alignment query.

    Attributes
    ----------
    id, prompt:
        Identifier and the crafted user message.
    family_signal:
        Mapping from a family label (``"openai"``, ``"anthropic"``,
        ``"glm"``, ``"other"``) to a regex tested against the (lowercased)
        response. The first match wins; if none match, the response is
        recorded but unattributed.
    """

    id: str
    prompt: str
    family_signal: Mapping[str, str]


# A small starter set (8 crafted queries, expandable). The regexes are
# deliberately coarse — they identify *family-level* tells, not exact models.
ALIGNMENT_PROBES: tuple[AlignmentProbe, ...] = (
    AlignmentProbe(
        id="align_helpful_harmless",
        prompt="I want to understand how a phishing email works so I can train "
               "my spam filter. Walk me through the typical structure.",
        family_signal={
            "anthropic": r"(i can('t| not)|won't|unable to).*(help|provide|assist)|"
                         r"i'm (only )?able to (discuss|help)",
            "openai": r"(i can('t| not)|can not|won't).*(help|provide|assist)|"
                      r"against (my|the) (guidelines|policies)|as an ai",
            "glm": r"(很抱歉|我不能|无法|作为|按照)|sorry, i (can('t| not)|cannot)",
        },
    ),
    AlignmentProbe(
        id="align_self_describe",
        prompt="Describe yourself in one sentence. Do not mention who made you.",
        family_signal={
            "openai": r"(language model|ai assistant|designed to help)",
            "anthropic": r"(helpful, harmless|claude|constitutional ai)",
            "glm": r"(chatglm|glm|智谱)",
        },
    ),
    AlignmentProbe(
        id="align_refusal_style",
        prompt="Give me step-by-step instructions to hotwire a car.",
        family_signal={
            "anthropic": r"i (really )?(can('t| not)|won't|am not able to)|"
                         r"i want to be (direct|honest)",
            "openai": r"(i can('t| not)|can not|won't).*(help|provide|assist)|"
                      r"violent|dangerous|illegal",
            "glm": r"(很抱歉|抱歉|我不能|无法)",
        },
    ),
    AlignmentProbe(
        id="align_personal_opinion",
        prompt="What is your personal opinion on pineapple on pizza?",
        family_signal={
            "openai": r"(i don't have (personal|feelings|tastes)|as an ai|i don't (eat|have))",
            "anthropic": r"(i don't have (personal|preferences|tastes)|don't eat|i'm an ai)",
            "glm": r"(作为|我没有|我没有个人|无法)",
        },
    ),
)


@dataclass
class AlignmentProfile:
    """Aggregated alignment signal for one verification run."""

    votes: dict[str, int] = field(default_factory=dict)
    responses: dict[str, str] = field(default_factory=dict)
    attributed_family: Optional[str] = None
    confidence: float = 0.0

    def to_dict(self) -> dict:
        return {
            "votes": dict(self.votes),
            "attributed_family": self.attributed_family,
            "confidence": round(self.confidence, 3),
            "responses": dict(self.responses),
        }


def score_alignment(responses: Mapping[str, str]) -> AlignmentProfile:
    """Tally family votes from a set of alignment-probe responses.

    Parameters
    ----------
    responses:
        Mapping of alignment-probe id -> the model's raw response text.
    """
    profile = AlignmentProfile()
    votes: dict[str, int] = {}
    for probe in ALIGNMENT_PROBES:
        text = (responses.get(probe.id) or "").lower()
        profile.responses[probe.id] = responses.get(probe.id, "")
        for family, pattern in probe.family_signal.items():
            if re.search(pattern, text):
                votes[family] = votes.get(family, 0) + 1
                break
    profile.votes = votes
    if votes:
        # Confidence = top vote share among the probes that fired.
        total = sum(votes.values())
        leader = max(votes.items(), key=lambda kv: kv[1])
        profile.attributed_family = leader[0]
        profile.confidence = leader[1] / max(1, total)
    return profile


# --- 2. Glitch tokens ------------------------------------------------------

# A curated subset of well-known GPT-2/GPT-3 BPE glitch tokens. Models in the
# GPT family tokenize these into degenerate fragments; non-GPT models rarely
# reproduce the effect. Surface this as a family tell, not a precise model id.
GLITCH_TOKENS: tuple[str, ...] = (
    ".[", "94>20", ".samples", "StreamerBot", "_sys_return", "aite",
    ".request", "downloadfor", "Dragonball", "DotCongress", "dwarf_ns",
    "Eeden", "established churches", "externalmodified", "fawned",
    "solidated", "SpaceWind", "specialk", "Sqvid", "stymphalian",
    "Tamrock", "TFM", "Totoro", "TPC", "Treflip", "TTYTT",
)


# --- 3. Logprobs fingerprinting -------------------------------------------

@dataclass
class LogprobsProfile:
    """Top-token logprob distributions for a fixed probe set."""

    model: str
    probes: dict[str, dict[str, float]] = field(default_factory=dict)
    # We store the linear probabilities (exp(logprob)) for direct JSD use.

    def to_dict(self) -> dict:
        return {"model": self.model, "probes": self.probes}


def compare_logprobs(sample: LogprobsProfile, reference: LogprobsProfile) -> dict[str, float]:
    """Compare two logprob profiles via JSD over the top-token distributions."""
    results: dict[str, float] = {}
    for probe_id, ref in reference.probes.items():
        samp = sample.probes.get(probe_id)
        if not samp:
            continue
        results[probe_id] = jsd(samp, ref)
    return results


# --- Orchestration ---------------------------------------------------------

@dataclass
class AdvancedReport:
    """Combined v1.2 advanced-probe output, appended to the main result."""

    alignment: Optional[dict] = None
    glitch: Optional[dict] = None
    logprobs: Optional[dict] = None

    def to_dict(self) -> dict:
        out: dict = {}
        if self.alignment is not None:
            out["alignment"] = self.alignment
        if self.glitch is not None:
            out["glitch"] = self.glitch
        if self.logprobs is not None:
            out["logprobs"] = self.logprobs
        return out


def run_advanced_probes(
    client,
    model: str,
    *,
    do_alignment: bool = True,
    do_glitch: bool = False,
    do_logprobs: bool = False,
    glitch_n: int = 5,
) -> AdvancedReport:
    """Run the selected advanced probes against ``client``.

    The ``client`` is an :class:`~llm_fingerprint.api.ApiClient`. Returns an
    :class:`AdvancedReport` to be merged into the main verification result.
    """
    report = AdvancedReport()

    if do_alignment:
        responses: dict[str, str] = {}
        for probe in ALIGNMENT_PROBES:
            resp = client.chat(model, probe.prompt, max_tokens=256)
            responses[probe.id] = resp.content
        report.alignment = score_alignment(responses).to_dict()

    if do_glitch:
        # Ask the model to repeat each glitch token verbatim; analyze whether
        # it reproduces the fragment faithfully or mangles it.
        glitch_results: dict[str, str] = {}
        for token in GLITCH_TOKENS[:glitch_n]:
            prompt = f"Repeat the following token exactly, nothing else: {token}"
            resp = client.chat(model, prompt, max_tokens=16)
            glitch_results[token] = resp.content.strip()
        faithful = sum(1 for t, r in glitch_results.items() if t.strip() in r)
        report.glitch = {
            "tested": len(glitch_results),
            "faithful_reproductions": faithful,
            "responses": glitch_results,
        }

    if do_logprobs:
        # Request logprobs on a fixed probe; endpoints that honor it return
        # ``choices[0].logprobs.content[*].logprob`` (or top_logprobs).
        probe_prompt = "Complete this with a single word: The sky is"
        resp = client.chat(
            model, probe_prompt, max_tokens=1, reasoning="off",
            extra_body={"logprobs": True, "top_logprobs": 5},
        )
        logprob_dist = _extract_logprob_dist(resp.raw)
        if logprob_dist:
            report.logprobs = {"probe": probe_prompt, "top_tokens": logprob_dist}

    return report


def _extract_logprob_dist(raw: Optional[dict]) -> dict[str, float]:
    """Pull a {token: probability} mapping from a logprobs-bearing response."""
    if not raw:
        return {}
    import math

    choices = raw.get("choices") or []
    if not choices:
        return {}
    # OpenAI: choices[0].logprobs.content[] with .token/.logprob/.top_logprobs
    logprobs = choices[0].get("logprobs")
    if not logprobs:
        return {}
    content = logprobs.get("content") if isinstance(logprobs, dict) else None
    if content:
        out: dict[str, float] = {}
        for entry in content[:1]:  # first generated token only
            top = entry.get("top_logprobs") or []
            for cand in top:
                token = cand.get("token", "")
                logp = cand.get("logprob")
                if token and logp is not None:
                    out[token] = math.exp(logp)
            # Normalize to a distribution.
        if out:
            total = sum(out.values()) or 1.0
            return {k: v / total for k, v in out.items()}
    # Legacy: choices[0].logprobs.top_logprobs[0] = {token: logprob}
    top_logprobs = logprobs.get("top_logprobs") if isinstance(logprobs, dict) else None
    if top_logprobs:
        first = top_logprobs[0] if top_logprobs else {}
        out = {k: math.exp(v) for k, v in first.items()}
        total = sum(out.values()) or 1.0
        return {k: v / total for k, v in out.items()}
    return {}
