"""LLM Fingerprint Verify — black-box verification of LLM providers.

Statistical fingerprinting of LLM behavior on simple probabilistic prompts
at ``temperature=1.0``. Two hosts of the same model yield similar response
distributions; two different models yield dissimilar ones. The dissimilarity
is measured with Jensen-Shannon Divergence (JSD).

Core package is zero-dependency (Python standard library only). The optional
``yaml`` extra adds PyYAML-backed config parsing.
"""

from __future__ import annotations

__version__ = "1.0.0"
__all__ = ["__version__"]
