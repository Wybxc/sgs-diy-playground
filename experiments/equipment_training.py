"""Check each crossed development block and freeze training choices."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sgs.contracts.trace import TraceDocument
from sgs.experiment.environment_archive import ERRORS, EnvironmentArchive, write_json
from sgs.experiment.pool_comparison import PoolPosition, check_pool_block
from sgs.experiment.rule_evidence import digest

from .equipment_pools import (
    SELECTION,
    Cell,
    across_stages,
    choose_weights,
    open_study,
    registration,
    seeds,
)


def verified_blocks(
    archives: dict[Cell, EnvironmentArchive],
) -> Iterator[tuple[int, dict[Cell, TraceDocument], dict[Cell, PoolPosition]]]:
    """Consume complete per-seed evidence. Failed runs cannot supply endpoints."""
    for i, seed in enumerate(next(iter(archives.values())).plan.seeds):
        docs = {c: a.document(i) for c, a in archives.items()}
        valid = [c for c, d in docs.items() if (d.outcome or {})["status"] not in ERRORS]
        checked = (
            check_pool_block(
                [archives[c] for c in valid],
                [docs[c] for c in valid],
                group="probe",
                position=i,
            )
            if valid
            else ()
        )
        matched = dict(zip(valid, checked, strict=True))
        yield seed, docs, matched


def focus_win(doc: TraceDocument, position: PoolPosition | None) -> int | None:
    outcome = doc.outcome or {}
    if (
        position is None
        or outcome["status"] != "development-terminal"
        or outcome.get("victory") is None
    ):
        return None
    winners = outcome["victory"]["winners"]
    if (
        not winners
        or any(type(p) is not int or not 1 <= p <= 8 for p in winners)
        or len(set(winners)) != len(winners)
    ):
        raise ValueError("inconsistent winner seats")
    return int(position.focus in winners)


def verify_grid(directory: Path) -> dict[str, Any]:
    stage, archives, _ = open_study(directory)
    if stage not in {"development", "training"}:
        raise ValueError("no policy selection on evaluation data")
    conditions = {across_stages(a.index["lock"]) for a in archives.values()}
    if len(conditions) != 1:
        raise ValueError("inconsistent policy tuning conditions")
    evidence: dict[str, dict[str, Any]] = {}
    outcomes: dict[str, list[int | None]] = {}
    for cell, a in archives.items():
        outcomes[cell.name] = []
        evidence[cell.name] = {
            "index_sha256": a.index_sha256,
            "environment": a.index["lock"]["digest"],
            "status_counts": a.index["status_counts"],
            "replay_counts": dict(Counter(r["replay"] for r in a.index["runs"])),
            "runs": [],
        }
    for seed, docs, positions in verified_blocks(archives):
        for cell, doc in docs.items():
            pos = positions.get(cell)
            won = focus_win(doc, pos)
            outcomes[cell.name].append(won)
            row = archives[cell].index["runs"][len(outcomes[cell.name]) - 1]
            evidence[cell.name]["runs"].append(
                {
                    "seed": seed,
                    "sha256": row["sha256"],
                    "focus_win": won,
                    "status": row["status"],
                    "stop_reason": row["outcome"].get("stop_reason"),
                    "error": row["error"],
                    "focus": row["allocation"]["focus_seat"],
                    "probe": pos.probe if pos else None,
                    "initial_deal_sha256": pos.initial_deal_sha256 if pos else None,
                    "roles": row["roles"],
                    "general_ids": row["general_ids"],
                    "records": len(doc.records),
                    "decisions": len(doc.decisions),
                }
            )
    return {
        "schema": SELECTION if stage == "training" else "sgs.equipment-pool-pilot/1",
        "registration": registration(),
        "seeds": list(seeds(stage)),
        "conditions": next(iter(conditions)),
        "evidence": evidence,
        "outcomes": outcomes,
        "choices": choose_weights(outcomes) if stage == "training" else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    result = verify_grid(args.directory)
    write_json(args.output, result)
    rows = [r for x in result["evidence"].values() for r in x["runs"]]
    print(
        f"{len(rows)} runs, {sum(r['records'] for r in rows)} records, "
        f"{sum(r['decisions'] for r in rows)} decisions, {digest(result)}"
    )
    for cell, data in (result["choices"] or {}).items():
        print(cell, len(data["common_seeds"]), data["wins"], data["selected"])


if __name__ == "__main__":
    main()
