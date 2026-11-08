"""Paths, .env loading and YAML config access."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
CONFIG_DIR = BACKEND_DIR / "configs"
RUNS_DIR = Path(os.environ.get("WEALTHFISH_RUNS_DIR", BACKEND_DIR / "runs"))
CARDS_DIR = DATA_DIR / "fraud_cards"
CUSTOM_CARDS_DIR = CARDS_DIR / "custom"
REAL_DIR = DATA_DIR / "real"            # real (git-ignored) data, preferred if present
REAL_SAMPLE_DIR = DATA_DIR / "real_sample"  # synthetic sample with the same shape


def _load_dotenv() -> None:
    for path in (ROOT_DIR / ".env", BACKEND_DIR / ".env"):
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache
def models_config() -> dict:
    return load_yaml(CONFIG_DIR / "models.yaml")


def theta() -> dict:
    return load_yaml(CONFIG_DIR / "theta.yaml")


@lru_cache
def segments_config() -> dict:
    return load_yaml(DATA_DIR / "segments.yaml")["segments"]


def api_key() -> str:
    return os.environ.get("OPENROUTER_API_KEY") or os.environ.get("LLM_API_KEY") or ""


def base_url() -> str:
    return os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")


def llm_available() -> bool:
    key = api_key()
    return bool(key) and "your-key" not in key
