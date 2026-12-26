"""Batch evidence for development environments, independent of reference admission.

A reader only consumes bytes. It can check internal consistency but cannot
attest who ran the experiment or recover unrecorded policy estimates.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.contracts.trace import TraceDocument
from sgs.experiment.allocation import Arrangement
from sgs.experiment.environment import (
    SCOPE,
    Environment,
    EnvironmentPlan,
    check_lock,
    game_identifier,
)
from sgs.experiment.packs import CATALOG_SCHEMA, PackCatalog, names, read_table
from sgs.experiment.rule_evidence import digest
from sgs.simulation.draft_evidence import draft_evidence
from sgs.simulation.policy_experiment import _trace_selected_label, summarize_policy_telemetry
from sgs.simulation.trace_integrity import identity_seats, outcome_frames
from sgs.simulation.trace_report import locate_decision
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

ARCHIVE_SCHEMA = "sgs.environment-batch/1"
INDEX = "environment.json"
REPLAYABLE = {"development-terminal", "capped"}
ERRORS = {"invalid-policy", "simulation-error", "rule-violation"}


def write_json(path: Path, value: dict[str, Any]) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(encoded + "\n")


def _filename(seed: int) -> str:
    return f"{seed}.trace.json.gz"


def trace_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    return gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data


def archived_plan(lock: dict[str, Any]) -> EnvironmentPlan:
    manifest = check_lock(lock)
    catalog = manifest["catalog"]
    eligible = names(catalog["eligible"], "eligible", required=True)
    plan = EnvironmentPlan.parse(manifest["settings"], eligible)
    members = set()
    for entry in catalog["packs"]:
        descriptor = {k: v for k, v in entry.items() if k != "digest"}
        if digest(descriptor) != entry["digest"]:
            raise ValueError("pack descriptor differs from its digest")
        if entry["name"] in plan.packs:
            members.update(entry["members"])
    if (
        catalog["schema"] != CATALOG_SCHEMA
        or catalog["selected"] != list(plan.packs)
        or catalog["eligible"] != sorted(members)
        or sorted(catalog["strategy_sources"]) != list(plan.policy.packages)
        or manifest["design"] != plan.design
        or digest(plan.manifest()) != digest(manifest["settings"])
    ):
        raise ValueError("inconsistent catalog or allocation plan")
    return plan


def _check_scenario(
    doc: TraceDocument,
    lock: dict[str, Any],
    plan: EnvironmentPlan,
    allocation: Arrangement,
) -> None:
    scenario = doc.scenario
    manifest = lock["manifest"]
    pins = manifest["catalog"]["extensions"]
    version = ";".join(f"{p['name']}=={p['version']}#{p['digest']}" for p in pins)
    target = manifest["settings"]["target"]
    roles = allocation.role_map()
    draft = plan.selection.method == "draft"
    field = plan.policy.field.kind
    expected = {
        "mode": SCOPE,
        "seats": 8,
        "roles": None if roles is None else {str(p): r.value for p, r in roles.items()},
        "ruleset": target["ruleset"],
        "candidate_baseline": target["baseline"],
        "max_phases": plan.max_phases,
        "max_actions": plan.max_actions,
        "max_effects": plan.max_effects,
        "policy": "belief"
        if field in {"recommended", "belief"}
        else "structured"
        if field in {"structured", "cognitive"}
        else "uniform",
        "provenance": manifest["provenance"],
        "environment": {"lock": lock, "allocation": allocation.manifest()},
        "content": {"version": version, "packages": pins},
        "general_ids": allocation.manifest()["generals"],
    }
    if (
        doc.seed != allocation.seed
        or doc.game_id != game_identifier(lock["digest"], allocation.seed)
        or doc.schema_version != manifest["provenance"]["schemas"]["trace"]
        or doc.rules_version != ";".join((version, target["baseline"], SCOPE))
        or "reference" in scenario
        or scenario.get("select_generals", False) is not draft
        or digest({k: scenario[k] for k in expected}) != digest(expected)
        or sorted(doc.policies) != list("12345678")
        or not all(isinstance(v, str) and v for v in doc.policies.values())
    ):
        raise ValueError(f"trace differs from locked scenario for seed {allocation.seed}")
    if draft:
        if scenario["generals"] is not None or [g["id"] for g in scenario["draft_pool"]] != list(
            plan.selection.draft_pool
        ):
            raise ValueError("recorded draft pool differs from locked selection")
    elif "draft_pool" in scenario or scenario["generals"] != [
        doc.initial_state["players"][seat]["name"] for seat in "12345678"
    ]:
        raise ValueError("assigned names differ from initial roster")


def _observed(doc: TraceDocument) -> dict[str, Any]:
    outcome = doc.outcome or {}
    status = outcome.get("status")
    draft = draft_evidence(doc) if doc.scenario.get("select_generals") else None
    generals = draft["general_ids"] if draft else doc.scenario["general_ids"]
    roles = None
    if status in REPLAYABLE:
        for _ in outcome_frames(doc):
            pass
        # An effect budget may interrupt role assignment or private selection.
        early = outcome.get("stop_reason") == "max_effects" and not outcome["phases_played"]
        if not early or (
            generals
            and all(player.get("role") for player in (doc.final_state or {})["players"].values())
        ):
            seats, _, generals = identity_seats(doc)
            roles = [seats[i] for i in range(1, 9)]
    elif (
        status not in ERRORS
        or not isinstance(outcome.get("error"), str)
        or outcome.get("victory") is not None
        or outcome.get("draw") is not None
    ):
        raise ValueError("missing or conflicting development result")
    return {
        "seed": doc.seed,
        "game_id": doc.game_id,
        "status": status,
        "outcome": outcome,
        "error": outcome.get("error"),
        "trace_path": _filename(doc.seed),
        "records": len(doc.records),
        "decisions": len(doc.decisions),
        "policies": doc.policies,
        "roles": roles,
        "general_ids": generals,
        "draft": draft,
        "allocation": doc.scenario["environment"]["allocation"],
    }


def _validate_samples(doc: TraceDocument, stats: dict[str, Any]) -> None:
    """Check the sampled coordinates. Scores cannot be reconstructed from a trace."""
    decisions = {r.decision_id: r for r in doc.decisions}
    seen = set()
    for sample in stats["decision_rationale_samples"]:
        entry = sample["trace"]
        if entry is None:
            continue
        key = sample["decision_id"]
        if key in seen or type(key) is not int or key not in decisions:
            raise ValueError("duplicate or missing decision in policy sample")
        seen.add(key)
        r = decisions[key]
        label = _trace_selected_label(r.view, r.selected)
        if (
            digest(entry["locator"]) != digest(locate_decision(doc, r).to_dict())
            or entry["accepted"] is not r.accepted
            or entry["context"] != r.context
            or entry["source_skill"] != r.source_skill
            or entry["selected_label"] != label
            or entry["matches_policy_selection"] is not (sample["policy_selected_label"] == label)
            or sample["context"] != r.context
            or sample["player"] != r.player
            or sample["choice_kind"] != r.view.kind
            or (
                r.accepted
                and entry["matches_policy_selection"]
                and (
                    r.selected is None
                    or sample["selected_handle"] != r.selected.handle
                    or sample["selected_kind"] != r.selected.kind
                )
            )
        ):
            raise ValueError(f"policy sample differs from decision {key}")


def run_batch(
    catalog: PackCatalog,
    lock: dict[str, Any],
    directory: Path,
    *,
    verify_replay: bool = False,
) -> dict[str, Any]:
    """Publish the index last. Never turn a partial write into a complete study."""
    env = Environment.from_lock(catalog, lock)
    plan = archived_plan(lock)
    directory.mkdir(parents=True, exist_ok=False)
    rows = []
    for seed in plan.seeds:
        result, players = env.play(seed)
        data = document_to_json(result.trace).encode()
        path = directory / _filename(seed)
        with path.open("xb") as stream:
            stream.write(gzip.compress(data, compresslevel=6, mtime=0))
        saved = document_from_json(trace_bytes(path).decode())
        if saved != result.trace:
            raise ValueError(f"recording failed for seed {seed}")
        _check_scenario(saved, lock, plan, env.allocation(seed))
        row = _observed(saved)
        replay = "not-requested"
        if result.status not in REPLAYABLE:
            replay = "failed-run"
        elif verify_replay:
            if env.replay(saved) != saved:
                raise ReplayMismatch(f"replayed environment differs for seed {seed}")
            replay = "verified"
        stats = summarize_policy_telemetry(players, saved)
        _validate_samples(saved, stats)
        rows.append(
            {
                **row,
                "sha256": sha256(data).hexdigest(),
                "replay": replay,
                "policy_telemetry": stats,
            }
        )
    Environment.from_lock(catalog, lock)
    summary = {
        "schema": ARCHIVE_SCHEMA,
        "mode": SCOPE,
        "lock": lock,
        "verify_replay": verify_replay,
        "status_counts": dict(Counter(r["status"] for r in rows)),
        "runs": rows,
    }
    write_json(directory / INDEX, summary)
    return summary


@dataclass(frozen=True, slots=True)
class EnvironmentArchive:
    """Check the header on open. Verify each document as it is consumed."""

    directory: Path
    index: dict[str, Any]
    index_sha256: str
    plan: EnvironmentPlan

    @classmethod
    def open(cls, directory: Path) -> EnvironmentArchive:
        path = directory / INDEX
        checksum = sha256(path.read_bytes()).hexdigest()
        index = read_table(path)
        if checksum != sha256(path.read_bytes()).hexdigest():
            raise ValueError("index changed during read")
        if index["schema"] != ARCHIVE_SCHEMA or index["mode"] != SCOPE:
            raise ValueError("unsupported development batch")
        plan = archived_plan(index["lock"])
        if (
            type(index["verify_replay"]) is not bool
            or digest([r["seed"] for r in index["runs"]]) != digest(list(plan.seeds))
            or digest(dict(Counter(r["status"] for r in index["runs"])))
            != digest(index["status_counts"])
        ):
            raise ValueError("missing, reordered or inconsistent environment rows")
        return cls(directory, index, checksum, plan)

    def document(self, position: int) -> TraceDocument:
        seed = self.plan.seeds[position]
        row = self.index["runs"][position]
        path = _filename(seed)
        if row["trace_path"] != path:
            raise ValueError("invalid trace path")
        raw = trace_bytes(self.directory / path)
        if sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"trace digest differs for seed {seed}")
        doc = document_from_json(raw.decode())
        allocation = self.plan.selection.arrange(seed, position)
        _check_scenario(doc, self.index["lock"], self.plan, allocation)
        observed = _observed(doc)
        replay = (
            "failed-run"
            if observed["status"] in ERRORS
            else "verified"
            if self.index["verify_replay"]
            else "not-requested"
        )
        if (
            digest({key: row[key] for key in observed}) != digest(observed)
            or row["replay"] != replay
            or row["policy_telemetry"]["trace_decision_links"]["trace_decisions"]
            != len(doc.decisions)
        ):
            raise ValueError(f"inconsistent environment row for seed {seed}")
        _validate_samples(doc, row["policy_telemetry"])
        return doc

    def documents(self) -> Iterator[TraceDocument]:
        for i in range(len(self.plan.seeds)):
            yield self.document(i)
