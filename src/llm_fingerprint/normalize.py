"""Response normalization — the most fragile component of the pipeline.

LLMs rarely answer a "pick a random number" prompt with the bare token ``47``.
They wrap it in prose: ``"Sure! The number is 47."`` or ``"47\\nLet me know..."``.
Before we can build a distribution over answers, each raw completion must be
canonicalized to a single, stable key per probe.

Each probe declares a ``kind`` which selects a normalizer:

    - ``num100``   -> integer in [1, 100]   or None
    - ``num1000``  -> integer in [1, 1000]  or None
    - ``color``    -> lowercase color name  or None
    - ``coin``     -> "heads" | "tails"      or None
    - ``letter``   -> single lowercase letter or None
    - ``weekday``  -> canonical weekday name or None
    - ``month``    -> canonical month name  or None
    - ``dice``     -> integer in [1, 6]      or None

Unparseable answers map to ``None`` and are excluded from the distribution
(the engine records how many were dropped so it can warn the user).
"""

from __future__ import annotations

import re
from typing import Callable, Optional

__all__ = [
    "NormalizeError",
    "normalize_num",
    "normalize_num100",
    "normalize_num1000",
    "normalize_dice",
    "normalize_color",
    "normalize_coin",
    "normalize_letter",
    "normalize_weekday",
    "normalize_month",
    "normalize_response",
    "NORMALIZERS",
]

# Canonical reference sets ----------------------------------------------------

_WEEKDAYS = {
    "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday",
}
_WEEKDAY_ALIASES = {
    "mon": "monday", "tue": "tuesday", "wed": "wednesday",
    "thu": "thursday", "thur": "thursday", "thurs": "thursday",
    "fri": "friday", "sat": "saturday", "sun": "sunday",
}

_MONTHS = {
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
}
_MONTH_ALIASES = {
    "jan": "january", "feb": "february", "mar": "march", "apr": "april",
    "jun": "june", "jul": "july", "aug": "august", "sep": "september",
    "sept": "september", "oct": "october", "nov": "november", "dec": "december",
}

# A modest, common color list. Anything outside it still maps to its lowercased
# alphabetic token if it looks like a plausible color word (purely cosmetic —
# the goal is a stable key, not color-set membership).
_COMMON_COLORS = {
    "red", "blue", "green", "yellow", "orange", "purple", "pink", "black",
    "white", "gray", "grey", "brown", "cyan", "magenta", "teal", "navy",
    "maroon", "lime", "olive", "silver", "gold", "violet", "turquoise",
    "indigo", "crimson", "scarlet", "azure", "coral", "lavender", "beige",
    "tan", "peach", "mint", "amber", "charcoal", "ivory",
}

# Multi-word color phrases (matched before single colors so "sky blue" wins
# over bare "blue"). Order matters only for tie-breaking by length.
_COMPOUND_COLORS = {
    "sky blue", "navy blue", "royal blue", "dark blue", "light blue",
    "dark red", "light red", "forest green", "dark green", "light green",
    "lime green", "olive green", "hot pink", "light pink", "dark purple",
    "deep purple", "royal purple", "dark gray", "light gray", "dark grey",
    "light grey", "burnt orange", "mustard yellow", "golden yellow",
}


class NormalizeError(ValueError):
    """Raised internally when a response cannot be canonicalized."""


# Helpers --------------------------------------------------------------------

_NUMBER_RE = re.compile(r"-?\d+")


def _first_int(text: str) -> Optional[int]:
    """Return the first integer found in ``text``, or ``None``."""
    match = _NUMBER_RE.search(text)
    if match is None:
        return None
    return int(match.group())


def _first_word(text: str) -> Optional[str]:
    """Return the first purely-alphabetic token in ``text``, lowercased."""
    for token in re.findall(r"[A-Za-z]+", text):
        return token.lower()
    return None


# Probe normalizers ----------------------------------------------------------

def normalize_num(text: str, *, lo: int, hi: int) -> Optional[str]:
    """Extract an integer in ``[lo, hi]`` from a free-form completion.

    The first integer in the text is taken; if it falls outside the range the
    answer is rejected (returns ``None``). Returns the value as a canonical
    zero-padded string so that lexicographic ordering matches numeric ordering
    in distributions/JSON.
    """
    value = _first_int(text)
    if value is None:
        return None
    if not (lo <= value <= hi):
        return None
    width = len(str(hi))
    return str(value).zfill(width)


def normalize_num100(text: str) -> Optional[str]:
    return normalize_num(text, lo=1, hi=100)


def normalize_num1000(text: str) -> Optional[str]:
    return normalize_num(text, lo=1, hi=1000)


def normalize_dice(text: str) -> Optional[str]:
    return normalize_num(text, lo=1, hi=6)


def normalize_color(text: str) -> Optional[str]:
    """Canonicalize a color response.

    Strategy: take the first alphabetic token. If it is a known color (or a
    compound like "sky blue"), accept the lowercased multiword color phrase if
    present; otherwise accept the bare token. Rejects purely numeric answers.
    """
    lower = text.lower()
    # Look for a known compound color phrase first (handles "sky blue", "dark red").
    for phrase in sorted(_COMPOUND_COLORS, key=len, reverse=True):
        if re.search(r"\b" + re.escape(phrase) + r"\b", lower):
            return phrase
    # Then single known colors.
    for color in sorted(_COMMON_COLORS, key=len, reverse=True):
        if re.search(r"\b" + re.escape(color) + r"\b", lower):
            return color
    word = _first_word(text)
    if word and word.isalpha():
        return word
    return None


def normalize_coin(text: str) -> Optional[str]:
    """Canonicalize a coin-flip response to ``heads`` or ``tails``."""
    lower = text.lower()
    # Check "tails" before "heads" so "tailsheads" style noise is handled; in
    # practice we look for whole-word matches.
    has_heads = re.search(r"\bheads?\b", lower) is not None
    has_tails = re.search(r"\btails?\b", lower) is not None
    if has_tails and not has_heads:
        return "tails"
    if has_heads and not has_tails:
        return "heads"
    # If both appear, prefer the first occurrence.
    if has_heads and has_tails:
        return "heads" if lower.find("head") < lower.find("tail") else "tails"
    # Single letters as last resort.
    if lower.strip().startswith("h"):
        return "heads"
    if lower.strip().startswith("t"):
        return "tails"
    return None


def normalize_letter(text: str) -> Optional[str]:
    """Canonicalize to a single lowercase letter a-z.

    A quoted or bracketed single letter (``'q'``, ``"A"``, ``(x)``, ``[m]``)
    is treated as the intended answer even if it appears after prose. If no
    such isolated letter exists, the first alphabetic character of the first
    token is used as a fallback.
    """
    # 1. An isolated single letter wrapped in quotes/brackets.
    match = re.search(r"['\"\(\[]+\s*([A-Za-z])\s*['\"\)\].]+", text)
    if match:
        return match.group(1).lower()
    # 2. A standalone single-letter token (whitespace/punctuation around it).
    for match in re.finditer(r"(?:^|[^\w])([A-Za-z])(?:[^\w]|$)", text):
        return match.group(1).lower()
    # 3. Fallback: first alphabetic char of the first multi-char token.
    for token in re.findall(r"[A-Za-z]+", text):
        return token[0].lower()
    return None


def normalize_weekday(text: str) -> Optional[str]:
    """Canonicalize a weekday name."""
    lower = text.lower()
    for name in _WEEKDAYS:
        if re.search(r"\b" + re.escape(name) + r"\b", lower):
            return name
    for alias, full in _WEEKDAY_ALIASES.items():
        if re.search(r"\b" + re.escape(alias) + r"\b", lower):
            return full
    return None


def normalize_month(text: str) -> Optional[str]:
    """Canonicalize a month name."""
    lower = text.lower()
    for name in _MONTHS:
        if re.search(r"\b" + re.escape(name) + r"\b", lower):
            return name
    for alias, full in _MONTH_ALIASES.items():
        if re.search(r"\b" + re.escape(alias) + r"\b", lower):
            return full
    return None


# Dispatch table: probe kind -> normalizer callable ---------------------------

NORMALIZERS: dict[str, Callable[[str], Optional[str]]] = {
    "num100": normalize_num100,
    "num1000": normalize_num1000,
    "dice": normalize_dice,
    "color": normalize_color,
    "coin": normalize_coin,
    "letter": normalize_letter,
    "weekday": normalize_weekday,
    "month": normalize_month,
}


def normalize_response(kind: str, text: str) -> Optional[str]:
    """Dispatch to the right normalizer by probe ``kind``.

    Returns the canonical key, or ``None`` if the answer cannot be parsed
    (it will be counted as dropped).
    """
    normalizer = NORMALIZERS.get(kind)
    if normalizer is None:
        # Unknown probe kind: fall back to stripped lowercased text.
        stripped = text.strip().lower()
        return stripped or None
    try:
        return normalizer(text)
    except Exception:
        return None
