"""Settings from config/settings.yaml and secrets from the environment or .env."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_root() -> Path:
    """Repo root: DMB_ROOT if set, else the first folder holding config/settings.yaml."""
    env_root = os.environ.get("DMB_ROOT")
    if env_root:
        return Path(env_root).resolve()
    candidates = [Path.cwd(), *Path(__file__).resolve().parents]
    for folder in candidates:
        if (folder / "config" / "settings.yaml").is_file():
            return folder
    return Path.cwd()


ROOT = _find_root()
DATA_DIR = ROOT / "data"
CATALOG_DIR = DATA_DIR / "catalog"
CATALOG_INDEX = CATALOG_DIR / "products.json"
VOCAB_FILE = CATALOG_DIR / "vocab.json"
TESTSET_FILE = DATA_DIR / "testset" / "testset.jsonl"
CACHE_DIR = DATA_DIR / "cache"
RESULTS_DIR = DATA_DIR / "results"
SETTINGS_FILE = ROOT / "config" / "settings.yaml"


class Prices(BaseModel):
    """USD per million tokens."""

    input: float
    cached_input: float = 0.0
    output: float = 0.0

    def cost(self, input_tokens: int, output_tokens: int, cached_tokens: int = 0) -> float:
        uncached = max(input_tokens - cached_tokens, 0)
        total = uncached * self.input + cached_tokens * self.cached_input + output_tokens * self.output
        return total / 1_000_000


Provider = Literal["openai_responses", "typesafe", "openai_decisions", "cloudflare"]


class SetupConfig(BaseModel):
    id: str = ""
    label: str
    kind: Literal["llm", "decision"]
    provider: Provider
    model: str
    route: str | None = None
    reasoning_effort: str | None = None
    price_per_million: Prices


class RewriteConfig(BaseModel):
    provider: Literal["openai_responses"] = "openai_responses"
    model: str
    reasoning_effort: str | None = None
    price_per_million: Prices


class Thresholds(BaseModel):
    attack: float = 0.5
    emergency: float = 0.5
    caution: float = 0.5
    follow_up: float = 0.5
    names_product: float = 0.5
    needs_ingredient_info: float = 0.5
    tag: float = 0.5
    route_min_probability: float = 0.5


class ProductMatchConfig(BaseModel):
    min_score: float = 88.0
    min_margin: float = 3.0


class Settings(BaseModel):
    setups: dict[str, SetupConfig]
    rewrite_llm: RewriteConfig
    thresholds: Thresholds = Field(default_factory=Thresholds)
    product_match: ProductMatchConfig = Field(default_factory=ProductMatchConfig)
    concurrency: int = 4
    request_timeout_s: float = 30.0


class Secrets(BaseSettings):
    """Read from environment variables, then from .env in the repo root."""

    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), env_file_encoding="utf-8", extra="ignore")

    typesafe_api_key: str = ""
    openai_api_key: str = ""
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    app_password: str = ""
    session_secret: str = ""
    live_calls_per_day: int = 300


def load_settings(path: Path | None = None) -> Settings:
    raw = yaml.safe_load((path or SETTINGS_FILE).read_text(encoding="utf-8"))
    settings = Settings.model_validate(raw)
    for setup_id, setup in settings.setups.items():
        setup.id = setup_id
    return settings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


@lru_cache(maxsize=1)
def get_secrets() -> Secrets:
    return Secrets()


def missing_keys(setup: SetupConfig, secrets: Secrets) -> list[str]:
    """Names of the environment variables a setup still needs."""
    needed: dict[str, str] = {}
    if setup.provider in ("openai_responses", "openai_decisions"):
        needed["OPENAI_API_KEY"] = secrets.openai_api_key
    elif setup.provider == "typesafe":
        needed["TYPESAFE_API_KEY"] = secrets.typesafe_api_key
        # Follow-up rewrites use the OpenAI small model
        needed["OPENAI_API_KEY"] = secrets.openai_api_key
    elif setup.provider == "cloudflare":
        needed["CLOUDFLARE_ACCOUNT_ID"] = secrets.cloudflare_account_id
        needed["CLOUDFLARE_API_TOKEN"] = secrets.cloudflare_api_token
        needed["OPENAI_API_KEY"] = secrets.openai_api_key
    return [name for name, value in needed.items() if not value.strip()]
