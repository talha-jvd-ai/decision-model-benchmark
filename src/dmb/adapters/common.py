"""Pieces shared by the decision model adapters."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..questions import CONTEXT
from ..schema import Turn


@dataclass
class DecisionAnswers:
    """Normalized answers from any decision model."""

    nouls: dict[str, float] = field(default_factory=dict)
    choices: dict[str, dict[str, float]] = field(default_factory=dict)
    model_version: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    request_id: str | None = None
    refusals: list[str] = field(default_factory=list)


def system_one_state(history: list[Turn], message: str) -> dict:
    """State object in the format TypeSafe recommends: named parts and a labelled transcript."""
    return {
        "context": CONTEXT,
        "conversation": [{"from": turn.role, "text": turn.text} for turn in history],
        "latest_user_message": message,
    }


def parse_system_one(body: dict) -> DecisionAnswers:
    """Parse a System One style reply (used by both Jev and Clef)."""
    out = DecisionAnswers(model_version=body.get("model"))
    for qid, answer in (body.get("answers") or {}).items():
        kind = answer.get("type")
        if kind == "noul":
            out.nouls[qid] = float(answer["noul"])
        elif kind == "choice":
            probs = answer.get("probabilities") or {}
            out.choices[qid] = {str(k): float(v) for k, v in probs.items()}
            if not out.choices[qid] and answer.get("choice") is not None:
                out.choices[qid] = {str(answer["choice"]): 1.0}
    usage = body.get("usage") or {}
    out.input_tokens = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
    out.output_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
    out.request_id = body.get("request_id")
    return out


class AdapterError(RuntimeError):
    """A provider call failed after retries."""
