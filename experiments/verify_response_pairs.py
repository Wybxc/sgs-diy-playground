"""Recompute the paired study tables and validate raw evidence without running a game."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.contracts.trace import TraceDocument
from sgs.simulation.trace_integrity import first_choice_difference
from sgs.trace.serde import document_from_json

from .response_pairs import ARMS, ResponseExperiment, paired_comparison
from .run_defensive_assistance import STUDY as ASSIST
from .run_voluntary_loss import STUDY as COST


def _equal(label: str, actual: Any, expected: Any) -> None:
    # Python compares True and 1 equal. Check the values as stored in the artifact.
    def canonical(data: Any) -> str:
        return json.dumps(data, sort_keys=True, allow_nan=False)

    if canonical(actual) != canonical(expected):
        raise ValueError(f"{label}: evidence mismatch")


def _read(
    design: ResponseExperiment, root: Path, report: dict[str, Any], pair: dict[str, Any], arm: str
) -> TraceDocument:
    seed = pair["seed"]
    row = pair[arm]
    name = f"traces/{arm}/{seed}.trace.json"
    _equal("trace path", row["trace_path"], name)
    path = root / name
    if path.is_file():
        raw = path.read_bytes()
    else:
        raw = gzip.decompress((root / (name + ".gz")).read_bytes())
    _equal(f"{name} sha256", row["sha256"], sha256(raw).hexdigest())
    doc = document_from_json(raw.decode())
    _equal(f"{name} locator", [doc.seed, doc.game_id], [seed, f"{design.identifier}-{arm}-{seed}"])
    for key in ("provenance", "content"):
        _equal(f"{name} {key}", doc.scenario[key], report[key])
    for key in ("max_phases", "max_actions", "max_effects"):
        _equal(f"{name} {key}", doc.scenario[key], report["config"][key])
    for general, display, identifier in zip(
        design.roster, doc.scenario["generals"], doc.scenario["general_ids"], strict=True
    ):
        if general not in (display, identifier):
            raise ValueError(f"{name}: unexpected general")
    _equal(f"{name} seats", sorted(doc.policies), [str(i + 1) for i in range(len(design.roster))])
    _equal(
        f"{name} policies",
        sorted(set(doc.policies.values())),
        sorted(report["strategies"][arm]["policy_versions_observed"]),
    )
    # Scores are a policy sidecar. Only their decision links can be checked here.
    observed = design.observe(doc)
    expected = {
        **observed,
        **{field: row[field] for field in design.telemetry_fields},
        "trace_path": name,
        "sha256": row["sha256"],
        "run_status": (doc.outcome or {})["status"],
        "error": None,
        "decisions": len(doc.decisions),
        "records": len(doc.records),
        "victory": (doc.outcome or {}).get("victory"),
    }
    _equal(f"{name} observations", row, expected)
    return doc


def verify(root: Path, report: dict[str, Any], *, examples: tuple[int, ...] = ()) -> dict[str, Any]:
    """Check all rows, then every trace unless explicitly limited to named examples."""
    designs = {d.schema: d for d in (ASSIST, COST)}
    design = designs[report["schema"]]
    config = report["config"]
    seeds = tuple(config["seeds"])
    _equal("stage", report["stage"], design.stage(seeds))
    _equal("registered seeds", seeds, getattr(design, report["stage"]))
    _equal("roster", config["generals"], design.roster)
    _equal("phase and action limits", [config["max_phases"], config["max_actions"]], [384, 1000])
    off = report["strategies"]["baseline"]["strategy_manifest"]
    on = report["strategies"]["planned"]["strategy_manifest"]
    _equal("baseline factor", off["response_model"][design.factor], False)
    expected_on = off | {"response_model": off["response_model"] | {design.factor: True}}
    _equal("single strategy change", on, expected_on)
    _equal("treatment seat", off.get("switch_seat"), design.switch_seat)
    if design.switch_seat is not None:
        _equal("unchanged seats", off["other_seats"], off["response_model"])
    _equal("protocol", report["plan_sha256"], sha256(design.plan.read_bytes()).hexdigest())
    _equal("primary", report["primary"], design.primary)
    _equal("bootstrap seed", config["bootstrap_seed"], design.bootstrap_seed)
    _equal("resamples", config["bootstrap_resamples"], design.resamples)
    _equal("study mode", [report["mode"], report["admitted"]], ["development-not-admitted", False])
    pairs = report["pairs"]
    _equal("pair order", [p["seed"] for p in pairs], seeds)
    if not set(examples).issubset(seeds) or len(set(examples)) != len(examples):
        raise ValueError("unknown or duplicate examples")
    replay_seed = design.replay_seed if design.replay_seed in seeds else seeds[0]
    replay = report["replay_verification"]
    _equal("replay seed", replay["seed"], replay_seed)
    for arm in ARMS:
        sample = pairs[seeds.index(replay_seed)][arm]
        _equal(
            f"reported replay {arm}",
            replay["variants"][arm],
            {
                "consistent": True,
                "skipped": False,
                "records": sample["records"],
                "status": sample["run_status"],
            },
        )
    totals: Counter[str] = Counter()
    records = 0
    for pair in pairs:
        for arm in ARMS:
            row = pair[arm]
            _equal("row seed", row["seed"], pair["seed"])
            if row["error"] is not None or row["run_status"] not in (
                "development-terminal",
                "capped",
            ):
                raise ValueError("unresolved game error")
            _equal(
                "complete victory",
                row["status"] == "observed",
                row["run_status"] == "development-terminal" and bool(row["victory"]),
            )
            totals[pair[arm]["run_status"]] += 1
        included = all(pair[a]["status"] == "observed" for a in ARMS)
        _equal("pair inclusion", pair["included"], included)
        if design.verify_pair:
            design.verify_pair(pair)
        if examples and pair["seed"] not in examples:
            continue
        left, right = (_read(design, root, report, pair, a) for a in ARMS)
        records += len(left.records) + len(right.records)
        changed = {p for p in left.policies if left.policies[p] != right.policies[p]}
        expected = {str(design.switch_seat)} if design.switch_seat else set(left.policies)
        if changed != expected:
            raise ValueError("different treatment seats")
        seq = first_choice_difference(left, right)
        _equal("first difference", pair["first_difference"], seq)
        if included and seq is not None and design.check_first_window:
            for arm in ARMS:
                if seq not in {w["locator"]["seq"] for w in pair[arm]["windows"]}:
                    raise ValueError("first difference outside studied opportunities")
    _equal("statuses", report["status_totals"], dict(totals))
    _equal("comparison", report["comparison"], paired_comparison(design, pairs))
    return {
        "study": design.identifier,
        "stage": report["stage"],
        "rows_checked": len(pairs) * 2,
        "raw_scope": "named examples" if examples else "all pairs",
        "raw_seeds": list(examples or seeds),
        "records_checked": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--examples", nargs="+", type=int, help="limit raw trace checks to these seeds"
    )
    args = parser.parse_args()
    report = json.loads((args.root / "summary.json").read_text())
    print(json.dumps(verify(args.root, report, examples=tuple(args.examples or ()))))


if __name__ == "__main__":
    main()
