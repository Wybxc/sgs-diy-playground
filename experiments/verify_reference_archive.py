"""Verify archived summaries and the included paired raw samples, without playing games."""

from __future__ import annotations

import argparse
import gzip
import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.experiment.rule_evidence import digest
from sgs.trace.serde import document_from_json

from .metrics.first_play import diagnostic
from .reference_draft import ARMS, PLAN, STAGES, arm_row, pair, plan, summarize

ROOT = Path(__file__).parent / "results" / "reference_draft"


def _bytes(path: Path, expected: str | None = None) -> bytes:
    raw = gzip.decompress(path.read_bytes())
    if expected is not None and sha256(raw).hexdigest() != expected:
        raise ValueError(f"archive digest mismatch: {path}")
    return raw


def verify(directory: Path, stage: str) -> tuple[int, int]:
    data = json.loads((directory / "pairs.json").read_bytes())
    rows = data["pairs"]
    if (
        data["stage"] != stage
        or data["preregistration_sha256"] != sha256(PLAN.read_bytes()).hexdigest()
        or [r["seed"] for r in rows] != list(STAGES[stage])
        or summarize(rows) != data["summary"]
    ):
        raise ValueError(f"inconsistent {stage} sample or statistics")
    examples: dict[int, dict[str, Any]] = {}
    indexed = {}
    for mode in ARMS:
        folder = directory / mode
        archived = data["study_sha256"][mode]
        study = json.loads(_bytes(folder / "study.json.gz", archived))
        report = json.loads(_bytes(folder / "analysis.json.gz"))
        if (
            digest(study["plan"]) != digest(asdict(plan(stage, mode)))
            or study["plan"] != data["plans"][mode]
            or study["policy_version"] != data["policies"][mode]
            or any(study[k] != data[k] for k in ("content", "reference", "provenance"))
            or report["archive"]["index_sha256"] != archived
            or report["dataset"]["seeds"] != study["plan"]["seeds"]
            or report["dataset"]["status_counts"] != data["summary"][mode]["status"]
            or report["decision_agency"]["total_decisions"] != data["summary"][mode]["decisions"]
            or report["win_rates"]["marginal_baseline"]["pooled_seat_terminal_samples"]
            != 8 * sum(row[mode]["winner"] is not None for row in rows)
        ):
            raise ValueError(f"inconsistent study or report for {mode}")
        indexed[mode] = {}
        samples = report["extensions"]["first_play"]["per_run"]
        for row, result in zip(rows, study["runs"], strict=True):
            seed = row["seed"]
            indexed[mode][seed] = result
            game = row[mode]
            if (
                seed != result["seed"]
                or game["trace_path"] != f"{seed}.trace.json"
                or any(
                    game[k] != result[k]
                    for k in ("game_id", "sha256", "trace_path", "records", "decisions", "status")
                )
                or game["choices"] != result["draft"]["choices"]
                or game["unknown"] != result["policy_telemetry"]["unknown_action_kind_counts"]
                or game["stop_reason"] != result["outcome"]["stop_reason"]
                or game["winner"] != (result["outcome"]["victory"] or {}).get("side")
                or samples[game["game_id"]]["available"] != (game["winner"] is not None)
                or any(
                    row["first"]["setup"][k] != row["uniform"]["setup"][k]
                    for k in ("roles", "ordered_hands", "remaining_deck")
                )
            ):
                raise ValueError(f"inconsistent saved row for {mode} {seed}")
            path = folder / f"{seed}.trace.json.gz"
            if not path.exists():
                continue
            doc = document_from_json(_bytes(path, game["sha256"]).decode())
            if (
                doc.game_id != result["game_id"]
                or doc.seed != seed
                or doc.outcome != result["outcome"]
                or arm_row(result, doc) != game
                or diagnostic(doc).to_dict() != samples[doc.game_id]
            ):
                raise ValueError(f"inconsistent raw evidence: {path}")
            examples.setdefault(seed, {})[mode] = doc
    checked_pairs = 0
    for n, row in enumerate(rows):
        seed = row["seed"]
        if len(docs := examples.get(seed, {})) == 2:
            result = pair(
                docs["first"], docs["uniform"], indexed["first"][seed], indexed["uniform"][seed]
            )
            if result != rows[n]:
                raise ValueError(f"paired evidence changed at {seed}")
            checked_pairs += 1
    if not checked_pairs:
        raise ValueError("missing raw pair")
    return sum(map(len, examples.values())), checked_pairs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    stage = parser.parse_args().stage
    count, pairs = verify(ROOT / stage, stage)
    print(f"{stage}: {len(STAGES[stage])} indexed pairs, {count} raw files including {pairs} pairs")
