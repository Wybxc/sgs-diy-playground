"""Archive first divergences across two development rule builds.

This is a regression witness, never an estimate of player or general strength.
It deliberately compares versioned *rule* implementations. It does not relax
admission, execution replay or the experimental compatibility checks.
"""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from sgs.contracts.trace import StateRecord, apply_operations
from sgs.trace.serde import document_from_json

ARMS = ("before", "after")
RULE_KEYS = frozenset({"engine_digest", "standard_rules_digest"})


def _headers(before: dict[str, Any], after: dict[str, Any]) -> None:
    for batch in (before, after):
        if (
            batch["mode"] != "development-not-admitted"
            or batch["schema"] != "sgs.development-batch/1"
        ):
            raise ValueError("only development batches are supported")
        if (
            not {
                "target_deck_digest",
                "target_manifest_digest",
                "strategy_runtime_digest",
                "schemas",
            }
            <= batch["provenance"].keys()
        ):
            raise ValueError("incomplete batch provenance")
        if not batch["strategy"] or not batch["strategy"].get("fingerprint"):
            raise ValueError("explicit strategy manifest required")
        seeds = batch["config"]["seeds"]
        if (
            not seeds
            or any(type(seed) is not int for seed in seeds)
            or seeds != [r["seed"] for r in batch["runs"]]
            or len(set(seeds)) != len(seeds)
        ):
            raise ValueError("expected unique planned seeds in run order")
        if dict(Counter(r["status"] for r in batch["runs"])) != batch["counts"]:
            raise ValueError("batch counts disagree with actual statuses")
    for field in ("config", "content", "strategy"):
        if before[field] != after[field]:
            raise ValueError(f"uncontrolled {field} change")
    a, b = before["provenance"], after["provenance"]
    changed = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
    if a.keys() != b.keys() or not a.keys() >= RULE_KEYS or not changed or changed - RULE_KEYS:
        raise ValueError("expected a change only in engine or rules provenance")


def _checked(raw: bytes, batch: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    doc = document_from_json(raw.decode("utf-8"))
    if (
        doc.scenario.get("mode") != batch["mode"]
        or any(
            doc.scenario.get(key) != batch["config"][key]
            for key in ("policy", "max_phases", "max_actions", "max_effects")
        )
        or doc.scenario.get("provenance") != batch["provenance"]
        or doc.scenario.get("content") != batch["content"]
        or doc.scenario.get("general_ids") != run["general_ids"]
        or doc.seed != run["seed"]
        or doc.game_id != run["game_id"]
        or doc.outcome != run["outcome"]
        or not doc.outcome
        or doc.outcome.get("status") != run["status"]
        or doc.outcome.get("error") != run["error"]
        or len(doc.records) != run["records"]
        or len(doc.decisions) != run["decisions"]
    ):
        raise ValueError(f"unmatched summary entry for {run['seed']}")
    state = deepcopy(doc.initial_state)
    for seq, record in enumerate(doc.records, 1):
        if record.seq != seq:
            raise ValueError(f"trace sequence gap for {doc.seed} at {seq}")
        if isinstance(record, StateRecord):
            apply_operations(state, record.operations)
    if state != doc.final_state:
        raise ValueError(f"incomplete state history for {doc.seed}")
    # Compare original serialized facts, including fields a decoder may ignore.
    return json.loads(raw)


def _difference(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    for field in (
        "game_id",
        "schema_version",
        "seed",
        "rules_version",
        "initial_state",
        "policies",
    ):
        if a[field] != b[field]:
            raise ValueError(f"uncontrolled trace {field} change")
    scenarios = [{k: v for k, v in d["scenario"].items() if k != "provenance"} for d in (a, b)]
    if scenarios[0] != scenarios[1]:
        raise ValueError("uncontrolled scenario change")
    left, right = a["records"], b["records"]
    first = next((i for i, (x, y) in enumerate(zip(left, right, strict=False), 1) if x != y), None)
    if first is None and len(left) != len(right):
        first = min(len(left), len(right)) + 1
    return {
        "first_different_seq": first,
        "same_outcome": a["outcome"] == b["outcome"],
        "same_final_state": a["final_state"] == b["final_state"],
    }


def archive(before: Path, after: Path, output: Path) -> dict[str, Any]:
    """Validate the full set before publishing the archive in a new directory."""

    if output.exists():
        raise FileExistsError(output)
    inputs = (before.resolve(), after.resolve())
    summaries = [path.read_bytes() for path in inputs]
    a, b = (json.loads(raw) for raw in summaries)
    _headers(a, b)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp) / "data"
        digests = {}
        for arm, data in zip(ARMS, summaries, strict=True):
            (root / arm / "traces").mkdir(parents=True)
            (root / arm / "summary.json.gz").write_bytes(gzip.compress(data, mtime=0))
            digests[arm] = sha256(data).hexdigest()
        pairs = []
        for x, y in zip(a["runs"], b["runs"], strict=True):
            raw = []
            for file, run in zip(inputs, (x, y), strict=True):
                relative = Path(run["trace_path"])
                path = (file.parent / relative).resolve()
                if relative.is_absolute() or not path.is_relative_to(file.parent):
                    raise ValueError("use a relative trace directory beside each summary")
                raw.append(path.read_bytes())
            diff = _difference(_checked(raw[0], a, x), _checked(raw[1], b, y))
            changed = diff["first_different_seq"] is not None or not (
                diff["same_outcome"] and diff["same_final_state"]
            )
            pair = {"seed": x["seed"], "game_id": x["game_id"], **diff}
            for arm, data, entry in zip(ARMS, raw, (x, y), strict=True):
                path = None
                if changed:
                    path = f"{arm}/traces/{x['seed']}.trace.json.gz"
                    (root / path).write_bytes(gzip.compress(data, mtime=0))
                pair[arm] = {
                    "status": entry["status"],
                    "sha256": sha256(data).hexdigest(),
                    "archived": path,
                }
            pairs.append(pair)
        result = {
            "schema": "sgs.development-rule-regression/1",
            "admitted": False,
            "summary_sha256": digests,
            "pairs": pairs,
        }
        (root / "index.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        root.rename(output)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = archive(args.before, args.after, args.output)
    print(
        len(result["pairs"]),
        "pairs,",
        sum(bool(p["after"]["archived"]) for p in result["pairs"]),
        "changed",
    )


if __name__ == "__main__":
    main()
