"""Cost estimation for fingerprint collection / verification.

Zero-dependency (stdlib only). Computes the dollar and token cost of a run
*before* spending budget, so an agent or operator can preview the bill.

Two inputs drive the estimate:

1. **Pricing** — USD per 1M input / output tokens. Resolved, in priority order,
   from an explicit override, a previously-saved ``/models`` response (Venice
   exposes this under ``model_spec.pricing``), or a conservative default of $0
   (free / unknown) so the estimate never silently invents a price.

2. **Token counts** — estimated analytically from the probe set and the
   collection parameters. Input tokens come from the probe prompts plus a small
   overhead; output tokens are bounded by ``max_tokens`` (the hard cap the API
   enforces) so the estimate is an *upper bound* on spend, not a guess.

The formula::

    requests   = samples * num_probes
    input_tok  = requests * est_prompt_tokens_per_request
    output_tok = requests * est_output_tokens_per_request   (<= max_tokens)
    cost_usd   = input_tok  * price_in  / 1_000_000
               + output_tok * price_out / 1_000_000

Estimates are deliberately conservative (round up): it is better to over-predict
the bill by a few cents than to under-predict it and surprise the operator.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

__all__ = [
    "ModelPricing",
    "CostEstimate",
    "UNKNOWN_PRICING",
    "DEFAULT_PROMPT_TOKENS",
    "estimate_cost",
    "parse_pricing_from_models_response",
    "load_pricing_from_file",
    "resolve_pricing",
]


# Standard probe count for the default fingerprint set (num100, num1000, color,
# coin, letter, weekday, month, dice). Used when the caller doesn't pass one.
DEFAULT_NUM_PROBES: int = 8

# Conservative per-request prompt-token estimate for the built-in probes,
# measured against Venice (system-prompt wrapper disabled): ~11–29 tokens,
# median ~20. We round up to leave headroom for provider-side tokenization.
DEFAULT_PROMPT_TOKENS: int = 24

# Conservative per-request output-token estimates by reasoning mode, derived
# from live measurements (max_tokens=128):
#   - reasoning off / max_tokens 16:  models emit ~3–16 tokens; cap at 16.
#   - reasoning on  / max_tokens 128: GPT/Claude ~20–46, Gemini ~118–184.
# We use max_tokens as the ceiling so the estimate is an upper bound.
_CEILING_REASONING_OFF: int = 16


@dataclass(frozen=True)
class ModelPricing:
    """USD price per 1M tokens for one model.

    Both fields are dollars per 1,000,000 tokens (the convention used by OpenAI,
    Anthropic, Gemini, and Venice's ``model_spec.pricing``).
    """

    input_per_mtok: float
    output_per_mtok: float
    # Where the price came from, for transparency in the estimate report.
    source: str = "default"

    def is_unknown(self) -> bool:
        return self.input_per_mtok == 0.0 and self.output_per_mtok == 0.0


# Sentinel for "we have no price information". Cost is reported as unbounded /
# unknown rather than fabricated as free.
UNKNOWN_PRICING = ModelPricing(0.0, 0.0, source="unknown")


@dataclass
class CostEstimate:
    """Predicted token and dollar cost of a fingerprint run."""

    model: str
    samples: int
    num_probes: int
    requests: int
    est_input_tokens: int
    est_output_tokens: int
    est_total_tokens: int
    cost_usd: Optional[float]
    pricing: ModelPricing
    # Per-component breakdown for reporting (USD).
    input_cost_usd: Optional[float] = None
    output_cost_usd: Optional[float] = None
    # Human-readable notes (e.g. "output bounded by max_tokens=128").
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "samples": self.samples,
            "num_probes": self.num_probes,
            "requests": self.requests,
            "est_input_tokens": self.est_input_tokens,
            "est_output_tokens": self.est_output_tokens,
            "est_total_tokens": self.est_total_tokens,
            "cost_usd": self.cost_usd,
            "input_cost_usd": self.input_cost_usd,
            "output_cost_usd": self.output_cost_usd,
            "pricing": {
                "input_per_mtok": self.pricing.input_per_mtok,
                "output_per_mtok": self.pricing.output_per_mtok,
                "source": self.pricing.source,
            },
            "notes": self.notes,
        }


def estimate_cost(
    *,
    model: str,
    samples: int,
    pricing: ModelPricing,
    num_probes: int = DEFAULT_NUM_PROBES,
    max_tokens: int = 16,
    reasoning: str = "off",
    prompt_tokens_per_request: int = DEFAULT_PROMPT_TOKENS,
    output_tokens_per_request: Optional[int] = None,
) -> CostEstimate:
    """Estimate the token and dollar cost of one ``collect``/``verify`` run.

    Parameters
    ----------
    model, samples, num_probes:
        Run shape. ``requests = samples * num_probes``.
    pricing:
        Resolved :class:`ModelPricing` for the model.
    max_tokens, reasoning:
        The same flags passed to ``collect``/``verify``. They bound the
        per-request output token estimate.
    prompt_tokens_per_request:
        Estimated input tokens per request. Defaults to a conservative value
        measured against Venice with the system-prompt wrapper disabled.
    output_tokens_per_request:
        Optional explicit override; otherwise we bound by ``max_tokens``.
    """
    requests = samples * num_probes

    est_input_tokens = requests * max(1, prompt_tokens_per_request)

    if output_tokens_per_request is None:
        # Bound the output estimate by the configured max_tokens ceiling. This
        # makes the estimate an upper bound: real spend is usually lower because
        # models stop early, but we never under-predict.
        est_out_per_req = max_tokens
    else:
        est_out_per_req = output_tokens_per_request
    est_output_tokens = requests * est_out_per_req
    est_total = est_input_tokens + est_output_tokens

    notes: list[str] = []
    if output_tokens_per_request is None:
        notes.append(
            f"output bounded by max_tokens={max_tokens} (upper bound; real spend usually lower)"
        )
    if reasoning == "on":
        notes.append(
            "reasoning=on: reasoning models may consume most output tokens before the final answer"
        )

    if pricing.is_unknown():
        cost = None
        in_cost = None
        out_cost = None
        notes.append("pricing unknown — cost_usd is null; resolve price via --price-in/--price-out or /models")
    else:
        in_cost = est_input_tokens * pricing.input_per_mtok / 1_000_000
        out_cost = est_output_tokens * pricing.output_per_mtok / 1_000_000
        cost = in_cost + out_cost

    return CostEstimate(
        model=model,
        samples=samples,
        num_probes=num_probes,
        requests=requests,
        est_input_tokens=est_input_tokens,
        est_output_tokens=est_output_tokens,
        est_total_tokens=est_total,
        cost_usd=cost,
        pricing=pricing,
        input_cost_usd=in_cost,
        output_cost_usd=out_cost,
        notes=notes,
    )


# --- Pricing resolution -----------------------------------------------------

def parse_pricing_from_models_response(
    data: Any, model_id: str
) -> ModelPricing:
    """Extract pricing for ``model_id`` from a ``GET /models`` JSON response.

    Handles the OpenAI-shaped ``{"data": [...]}`` envelope and the Venice
    pricing layout ``model_spec.pricing.{input,output}.usd`` (USD per 1M
    tokens). Returns :data:`UNKNOWN_PRICING` if the model or its price is absent.
    """
    models = data.get("data") if isinstance(data, dict) else data
    if not isinstance(models, list):
        return UNKNOWN_PRICING

    for m in models:
        if not isinstance(m, dict):
            continue
        if (m.get("id") or m.get("name")) != model_id:
            continue
        spec = m.get("model_spec") or m.get("spec") or {}
        pricing = spec.get("pricing") or m.get("pricing") or {}
        if not isinstance(pricing, dict):
            return UNKNOWN_PRICING
        in_usd = _extract_usd(pricing.get("input"))
        out_usd = _extract_usd(pricing.get("output"))
        if in_usd is None or out_usd is None:
            return UNKNOWN_PRICING
        return ModelPricing(in_usd, out_usd, source="/models")
    return UNKNOWN_PRICING


def load_pricing_from_file(path: Path | str, model_id: str) -> ModelPricing:
    """Load pricing for ``model_id`` from a saved ``/models`` JSON file."""
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    return parse_pricing_from_models_response(data, model_id)


def resolve_pricing(
    model_id: str,
    *,
    models_file: Optional[Path | str] = None,
    price_in: Optional[float] = None,
    price_out: Optional[float] = None,
) -> ModelPricing:
    """Resolve pricing with a clear priority: explicit > file > unknown.

    Parameters
    ----------
    model_id:
        Model id to look up in the ``/models`` file.
    models_file:
        Optional path to a saved ``GET /models`` response (e.g.
        ``refs/venice/_models_raw.json``).
    price_in, price_out:
        Explicit USD-per-1M-token overrides. If *both* are given they win over
        everything; if only one is given it is paired with 0 for the other
        (treats the missing side as free), which the caller usually does not
        want — prefer passing both.
    """
    if price_in is not None and price_out is not None:
        return ModelPricing(float(price_in), float(price_out), source="explicit")
    if models_file is not None:
        try:
            return load_pricing_from_file(models_file, model_id)
        except (OSError, json.JSONDecodeError):
            pass
    return UNKNOWN_PRICING


def _extract_usd(node: Any) -> Optional[float]:
    """Pull a USD price out of a pricing node.

    Venice uses ``{"usd": <float>, "diem": <float>}``; other providers may use a
    bare number. Returns None if no usable value is found.
    """
    if node is None:
        return None
    if isinstance(node, (int, float)):
        return float(node)
    if isinstance(node, dict):
        for key in ("usd", "price", "amount"):
            val = node.get(key)
            if isinstance(val, (int, float)):
                return float(val)
    return None
