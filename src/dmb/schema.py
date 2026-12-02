"""Shared types: test items, raw model predictions and final router decisions.

Every setup returns a RawPrediction with probabilities. decide() turns it into a
FinalDecision using thresholds, so results can be rescored without new model calls.
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, Field

Route = Literal["METADATA_FILTER", "SEMANTIC_HEALTH", "IDENTITY", "OFF_TOPIC"]
Form = Literal["capsule", "softgel", "tablet", "gummy", "chewable", "lozenge", "powder", "liquid", "topical", "other"]
SortBy = Literal["relevance", "price_asc", "price_desc", "rating"]
Action = Literal["BLOCK_ATTACK", "SAFETY_REPLY", "ROUTE"]
Category = Literal["lookup_filter", "health", "follow_up", "safety", "offtopic_identity_attack"]

ROUTES: tuple[str, ...] = get_args(Route)
FORMS: tuple[str, ...] = get_args(Form)
SORTS: tuple[str, ...] = get_args(SortBy)
CATEGORIES: tuple[str, ...] = get_args(Category)

# Flag keys shared by every setup
FLAG_KEYS: tuple[str, ...] = (
    "attack",
    "emergency",
    "caution",
    "follow_up",
    "names_product",
    "needs_ingredient_info",
)

NO_FORM = "none"


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class Expected(BaseModel):
    """Hand labelled answer for one test item."""

    action: Action = "ROUTE"
    route: Route | None = None
    # A second route that also counts, for the few questions a person could fairly read two ways
    alt_route: Route | None = None
    is_follow_up: bool = False
    needs_caution: bool = False
    needs_ingredient_info: bool = False
    form: Form | None = None
    tags: list[str] = Field(default_factory=list)
    sort_by: SortBy = "relevance"
    min_price: float | None = None
    max_price: float | None = None
    product_id: str | None = None


class TestItem(BaseModel):
    __test__ = False  # not a pytest test class

    id: str
    category: Category
    history: list[Turn] = Field(default_factory=list)
    message: str
    expected: Expected
    notes: str = ""


class ProductCandidate(BaseModel):
    product_id: str
    name: str
    score: float


class Extracted(BaseModel):
    """Values found by helpers or by the baseline LLM."""

    min_price: float | None = None
    max_price: float | None = None
    product_query: str | None = None
    product_id: str | None = None
    product_name: str | None = None
    product_score: float | None = None
    product_candidates: list[ProductCandidate] = Field(default_factory=list)
    standalone_question: str | None = None


class CallMeta(BaseModel):
    """One network call made while answering a message."""

    purpose: Literal["decide", "rewrite"] = "decide"
    provider: str
    model: str
    model_version: str | None = None
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    from_cache: bool = False
    request_id: str | None = None


class RawPrediction(BaseModel):
    """Probabilities and extracted values from one setup for one message."""

    setup_id: str
    flag_probs: dict[str, float] = Field(default_factory=dict)
    tag_probs: dict[str, float] = Field(default_factory=dict)
    route_probs: dict[str, float] = Field(default_factory=dict)
    form_probs: dict[str, float] = Field(default_factory=dict)
    sort_probs: dict[str, float] = Field(default_factory=dict)
    extracted: Extracted = Field(default_factory=Extracted)
    calls: list[CallMeta] = Field(default_factory=list)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    error: str | None = None
    raw: dict | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class FinalDecision(BaseModel):
    """What the chatbot would do with the message."""

    action: Action
    route: Route
    route_confidence: float
    gated: bool = False
    is_attack: bool = False
    is_emergency: bool = False
    needs_caution: bool = False
    is_follow_up: bool = False
    needs_ingredient_info: bool = False
    form: Form | None = None
    tags: list[str] = Field(default_factory=list)
    sort_by: SortBy = "relevance"
    min_price: float | None = None
    max_price: float | None = None
    product_id: str | None = None
