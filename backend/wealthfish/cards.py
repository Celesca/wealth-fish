"""Fraud persona card loading / saving."""
from __future__ import annotations

import re

import yaml

from . import config
from .schemas import FraudCard


def load_cards() -> dict[str, FraudCard]:
    cards: dict[str, FraudCard] = {}
    for path in sorted(config.CARDS_DIR.glob("*.yaml")):
        cards[path.stem] = FraudCard(**config.load_yaml(path))
    for path in sorted(config.CUSTOM_CARDS_DIR.glob("*.yaml")):
        data = config.load_yaml(path)
        data["custom"] = True
        cards[data["id"]] = FraudCard(**data)
    return cards


def save_custom_card(card: FraudCard) -> FraudCard:
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", card.id):
        raise ValueError("card id must be 3-40 chars of letters, digits, - or _")
    builtin = {p.stem for p in config.CARDS_DIR.glob("*.yaml")}
    if card.id in builtin:
        raise ValueError(f"{card.id} is a built-in card; choose a new id")
    config.CUSTOM_CARDS_DIR.mkdir(parents=True, exist_ok=True)
    data = card.model_dump(exclude={"custom"})
    with open(config.CUSTOM_CARDS_DIR / f"{card.id}.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    card.custom = True
    return card


def delete_custom_card(card_id: str) -> bool:
    path = config.CUSTOM_CARDS_DIR / f"{card_id}.yaml"
    if path.exists():
        path.unlink()
        return True
    return False
