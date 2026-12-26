"""Implementation, schema and target-deck provenance for reproducible runs."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from sgs.contracts.observation import OBSERVATION_SCHEMA_VERSION
from sgs.contracts.trace import SCHEMA_VERSION
from sgs.engine.state import Card
from sgs.trace.catalog import card_catalog_digest

PROVENANCE_SCHEMA = "sgs.implementation-provenance/1"
_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
_ENGINE_SOURCES = (
    "contracts",
    "effects",
    "engine",
    "trace",
    "rules/domain",
    "rules/sdk",
    "rules/identity.py",
    "rules/outcome.py",
)
_STANDARD_RULES_SOURCES = ("rules/standard_military",)
_STRATEGY_SOURCES = ("strategy",)


def _source_digest(root: Path, relatives: tuple[str, ...]) -> str:
    files: set[Path] = set()
    for relative in relatives:
        path = root / relative
        if path.is_file():
            files.add(path)
        elif path.is_dir():
            files.update(item for item in path.rglob("*.py") if "__pycache__" not in item.parts)
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def card_catalog(cards: tuple[Card, ...]) -> list[dict[str, Any]]:
    """Serialize the physical faces once, preserving deck order and local IDs."""

    return [
        {
            "id": int(card.id),
            "name": card.name,
            "suit": card.suit,
            "rank": card.rank,
            "kind": None if card.kind is None else card.kind.value,
        }
        for card in cards
    ]


def target_deck_digest(cards: tuple[Card, ...]) -> str:
    """Hash the ordered physical target deck values, including local IDs."""

    return card_catalog_digest(card_catalog(cards))


@lru_cache(maxsize=1)
def implementation_provenance() -> dict[str, Any]:
    """Return the current engine/rule/strategy/schema/deck provenance snapshot."""

    import sgs.rules.standard_military as standard_military

    manifest_bytes = standard_military.TARGET_MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    return {
        "schema": PROVENANCE_SCHEMA,
        "engine_digest": _source_digest(_PACKAGE_ROOT, _ENGINE_SOURCES),
        "standard_rules_digest": _source_digest(_PACKAGE_ROOT, _STANDARD_RULES_SOURCES),
        "strategy_runtime_digest": _source_digest(_PACKAGE_ROOT, _STRATEGY_SOURCES),
        "target_deck_digest": target_deck_digest(standard_military.build_target_deck()),
        "target_manifest_digest": hashlib.sha256(manifest_bytes).hexdigest(),
        "target_manifest_status": manifest.get("status"),
        "schemas": {
            "trace": SCHEMA_VERSION,
            "observation": OBSERVATION_SCHEMA_VERSION,
        },
    }


__all__ = [
    "PROVENANCE_SCHEMA",
    "implementation_provenance",
    "target_deck_digest",
]
