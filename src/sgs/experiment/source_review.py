"""Check the version decisions that supersede early S0 manifest questions.

The notes are historical inputs. Editing an old note should invalidate its
review even when the row count stays the same. No rule code is imported.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .rule_evidence import EvidenceError

REVIEW_FILE = "applicability.reviewed.json"
EFFECTS = ("armor", "basic", "mount", "treasure", "trick", "weapon")


def _addresses(value: object, path: str) -> Iterator[str]:
    """Enumerate notes even inside individual entries and lists of questions."""
    if isinstance(value, list):
        for pos, row in enumerate(value):
            yield from _addresses(row, f"{path}/{pos}")
    if isinstance(value, dict):
        for name, item in value.items():
            key = f"{path}/{name}"
            if name in {"pending", "unresolved", "known_divergences", "gaps", "authority"}:
                if isinstance(item, list):
                    yield from (f"{key}/{pos}" for pos in range(len(item)))
                elif item:
                    yield key
            else:
                yield from _addresses(item, key)


def _names(value: object, label: str) -> set[str]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(v, str) and v.strip() for v in value)
        or len(set(value)) != len(value)
    ):
        raise EvidenceError(f"expected unique non-empty entries for {label}")
    return set(value)


def _printings(
    selected: object,
    sources: dict[str, dict[str, Any]],
    requirements: set[str],
) -> dict[str, int]:
    """Every physical card picks a label; several printings may share one rule."""

    if not isinstance(selected, dict) or set(selected) != {"界限突破", "军争", "EX"}:
        raise EvidenceError("invalid identity printings")
    labels = {key: _names(value, key) for key, value in selected.items()}
    actual = {key: set() for key in labels}
    counts = dict.fromkeys(labels, 0)
    for row in sources["cards.target"]["cards"]:
        if row["ex"]:
            label = "EX"
        elif row["pack"] == "military":
            label = "军争"
        else:
            label = "界限突破"
        actual[label].add(row["name"])
        counts[label] += 1
    if labels != actual:
        raise EvidenceError("selected printings do not match the physical identity deck")

    effects = [e for kind in EFFECTS for e in sources[f"{kind}-effects.target"]["entries"]]
    unique = _names([entry["name"] for entry in effects], "normalized effects")
    if unique != set.union(*labels.values()) or {f"card-rule:{name}" for name in unique} != {
        ident for ident in requirements if ident.startswith("card-rule:")
    }:
        raise EvidenceError("effect names must cover the selected deck and rule catalog exactly")
    for entry in effects:
        for field in ("labels", "printed_labels", "historical_labels"):
            if field in entry:
                available = _names(entry[field], entry["name"])
                if any(k not in available and entry["name"] in v for k, v in labels.items()):
                    raise EvidenceError(f"unavailable label for {entry['name']}")
    return counts


def check_applicability(
    manifest: Path, requirements: set[str], read: Callable[[Path], dict[str, Any]]
) -> dict[str, Any]:
    """Require an exact partition of the historical pending notes and version choices."""

    review = read(manifest / REVIEW_FILE)
    paths = {
        p.stem: p
        for p in manifest.glob("*.json")
        if p.name not in (REVIEW_FILE, "requirements.frozen.json")
    }
    hashes = {key: hashlib.sha256(p.read_bytes()).hexdigest() for key, p in paths.items()}
    if (
        review.get("schema") != "sgs.s0.applicability-review/1"
        or review.get("baseline") != "bahamut-2018.3-16"
        or review.get("scope") != "identity-eight-standard-military"
        or review.get("inputs") != hashes
    ):
        raise EvidenceError("applicability review is missing, stale or for a different baseline")
    sources = {key: read(path) for key, path in paths.items()}
    addresses = {addr for name, doc in sources.items() for addr in _addresses(doc, name + "#")}
    owners = {
        address: "card-rule:" + entry["name"]
        for file, doc in sources.items()
        if file.endswith("-effects.target")
        for pos, entry in enumerate(doc.get("entries", ()))
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
        for address in _addresses(entry, f"{file}#/entries/{pos}")
    }
    pending = addresses.copy()
    decisions = review.get("decisions")
    if not isinstance(decisions, list) or not all(isinstance(row, dict) for row in decisions):
        raise EvidenceError("expected an applicability decision list")
    _names([row.get("id") for row in decisions], "decision ids")
    covered = set[str]()
    for row in decisions:
        key = row["id"]
        if not all(
            isinstance(row.get(k), str) and row[k].strip() for k in ("locators", "decision")
        ):
            raise EvidenceError(f"missing source or decision for {key}")
        linked = _names(row.get("obligations"), key)
        if not linked <= requirements:
            raise EvidenceError(f"unrecognized obligation in {key}")
        covered.update(linked)
        assigned = _names(row.get("addresses"), key)
        if not assigned <= pending:
            raise EvidenceError(
                f"unknown or multiply reviewed source: {sorted(assigned - pending)}"
            )
        if any(addr in owners and owners[addr] not in linked for addr in assigned):
            raise EvidenceError(f"missing the named card obligation for {key}")
        pending.difference_update(assigned)
    if pending:
        raise EvidenceError(f"unreviewed source questions: {sorted(pending)}")
    if any(key.startswith("card-rule:") for key in requirements - covered):
        raise EvidenceError("applicability decisions omit a card rule")
    try:
        printings = _printings(review.get("printing"), sources, requirements)
    except (KeyError, TypeError) as error:
        raise EvidenceError("incomplete source entries for printings") from error
    return {
        "inputs": len(hashes),
        "digest": hashlib.sha256((manifest / REVIEW_FILE).read_bytes()).hexdigest(),
        "decisions": len(decisions),
        "addresses": len(addresses),
        "physical_by_label": printings,
    }
