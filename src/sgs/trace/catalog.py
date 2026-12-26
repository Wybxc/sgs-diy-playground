"""Offline display data. This layer never loads content or evaluates a rule."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def card_catalog_digest(catalog: list[dict[str, Any]]) -> str:
    """Same ordered physical faces as the original target deck digest."""

    encoded = json.dumps(
        catalog, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_catalogs(scenario: dict[str, Any]) -> None:
    """Check v17 display data and its binding to recorded deck provenance.

    Small fixture documents may have neither a catalog nor provenance.
    A digest correspondence is an internal check, not source authentication.
    """

    provenance = scenario.get("provenance")
    expected = provenance.get("target_deck_digest") if isinstance(provenance, dict) else None
    if "card_catalog" in scenario or (
        scenario.get("ruleset") == "standard-military" and expected is not None
    ):
        cards = scenario.get("card_catalog")
        if not isinstance(cards, list) or not cards:
            raise ValueError("missing or invalid trace card_catalog")
        seen: set[int] = set()
        for card in cards:
            if (
                not isinstance(card, dict)
                or type(card.get("id")) is not int
                or card["id"] <= 0
                or card["id"] in seen
                or not isinstance(card.get("name"), str)
                or not card["name"]
                or card.get("suit") not in ("spade", "heart", "club", "diamond")
                or type(card.get("rank")) is not int
                or not 1 <= card["rank"] <= 13
                or (card.get("kind") is not None and not isinstance(card["kind"], str))
            ):
                raise ValueError("invalid or duplicate trace card_catalog entry")
            seen.add(card["id"])
        if expected is not None and card_catalog_digest(cards) != expected:
            raise ValueError("trace card_catalog does not match its deck provenance")
    skills = scenario.get("skill_catalog", {})
    if not isinstance(skills, dict) or any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in skills.items()
    ):
        raise ValueError("invalid trace skill_catalog")
