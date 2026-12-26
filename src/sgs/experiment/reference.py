"""Gate-bound identity experiments with private drafting from the reviewed pool.

Only this composition root can start a reference batch. It has no extension,
override-ledger, forced-hand, role or preassigned-general parameters. Read-only
analysis of an arbitrary trace cannot grant it this status.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from random import Random
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import TraceDocument
from sgs.experiment.admission import (
    FROZEN_LEDGER_FILENAME,
    evaluate_s0_workspace,
    load_frozen_catalog,
    load_ledger,
)
from sgs.experiment.rule_evidence import digest
from sgs.rules.sdk import ContentBundle
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.draft_evidence import draft_evidence
from sgs.simulation.policy_experiment import summarize_policy_telemetry
from sgs.simulation.production import (
    DEFAULT_MAX_EFFECTS,
    DevelopmentConfig,
    DevelopmentRun,
    _run_identity_game,
)
from sgs.simulation.trace_integrity import identity_seats, outcome_frames
from sgs.strategy.policies.draft import DraftBeliefPolicy, DraftMode
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

_ROOT = Path(__file__).resolve().parents[3]
_S0 = _ROOT / "rulesets" / "standard-military" / "s0"
REFERENCE_SCHEMA = "sgs.reference-study/1"
REFERENCE_MODE = "reference-identity"


@dataclass(frozen=True, slots=True)
class ReferencePlan:
    seeds: tuple[int, ...]
    draft: DraftMode = "uniform"
    draft_seed: int = 1228299
    max_phases: int = 384
    max_actions: int = 1000
    max_effects: int = DEFAULT_MAX_EFFECTS

    def __post_init__(self) -> None:
        if (
            not isinstance(self.seeds, tuple)
            or not self.seeds
            or any(type(seed) is not int for seed in (*self.seeds, self.draft_seed))
            or len(set(self.seeds)) != len(self.seeds)
        ):
            raise ValueError("distinct integer seeds and a separate integer draft seed required")
        if self.draft not in ("first", "uniform"):
            raise ValueError("unknown draft baseline")
        self.config(self.seeds[0])  # validate budgets before loading any package

    def config(self, seed: int) -> DevelopmentConfig:
        return DevelopmentConfig(
            game_id=f"reference-{self.draft}-{self.draft_seed}-{seed}",
            seed=seed,
            max_phases=self.max_phases,
            max_actions=self.max_actions,
            max_effects=self.max_effects,
            policy="belief",
            select_generals=True,
        )

    def policy(self, seed: int, player: PlayerId) -> DraftBeliefPolicy:
        # Create a private sampler outside the policy. It never receives the engine
        # seed or an oracle for the deck, role or offer streams.
        stream = f"sgs.draft-policy/1:{self.draft_seed}:{seed}:{int(player)}".encode()
        return DraftBeliefPolicy(self.draft, draft_rng=Random(sha256(stream).digest()))

    def policy_version(self) -> str:
        instance = self.policy(self.seeds[0], PlayerId(1))
        return f"{instance.policy_id}@{instance.version}"


def _require_release(draft_seed: int) -> dict[str, Any]:
    gate = evaluate_s0_workspace(_S0)
    gate.require()
    catalog = load_frozen_catalog(_S0 / "manifest")
    ledger = load_ledger(_S0 / FROZEN_LEDGER_FILENAME)
    return {
        "schema": "sgs.reference-environment/1",
        "ruleset_version": gate.ruleset_version,
        "catalog_digest": catalog.digest,
        "snapshot_digest": catalog.frozen_snapshot,
        "rule_digest": catalog.rule_digest,
        "review_digest": catalog.review_digest,
        "verified_tests_digest": ledger.verified_tests_digest,
        "rules_admission": gate.to_dict(),
        "draft_stream": "sgs.draft-policy/1",
        "draft_seed": draft_seed,
    }


def _play(
    plan: ReferencePlan,
    seed: int,
    content: ContentBundle,
    release: dict[str, Any],
    replay: TraceDocument | None = None,
) -> tuple[DevelopmentRun, dict[PlayerId, DraftBeliefPolicy]]:
    players: dict[PlayerId, DraftBeliefPolicy] = {}

    def factory(_game: str, seat: PlayerId, _seed: int) -> DraftBeliefPolicy:
        players[seat] = plan.policy(seed, seat)
        return players[seat]

    result = _run_identity_game(
        plan.config(seed), factory, content=content, reference=release, replay=replay
    )
    return result, players


def replay_reference(document: TraceDocument) -> TraceDocument:
    """Consume the saved chance and decision streams under the same checked release."""
    scenario = document.scenario
    if scenario.get("mode") != REFERENCE_MODE or not isinstance(scenario.get("reference"), dict):
        raise ReplayMismatch("a reference trace is required")
    reference = scenario["reference"]
    for mode in ("first", "uniform"):
        plan = ReferencePlan(
            (document.seed,),
            mode,
            reference["draft_seed"],
            scenario["max_phases"],
            scenario["max_actions"],
            scenario["max_effects"],
        )
        if set(document.policies.values()) == {plan.policy_version()}:
            break
    else:
        raise ReplayMismatch("unknown reference policy versions")
    release = _require_release(plan.draft_seed)
    if digest(reference) != digest(release):
        raise ReplayMismatch("recorded reference differs from the checked release")
    content = ExtensionLoader().load_paths([_ROOT / "generals"])
    result, _ = _play(plan, document.seed, content, release, replay=document)
    if result.trace != document:
        raise ReplayMismatch("replayed reference document differs")
    return result.trace


def _recorded_draft(doc: TraceDocument) -> dict[str, Any]:
    result = draft_evidence(doc)
    outcome = doc.outcome or {}
    status = outcome.get("status")
    if status in {"reference-terminal", "capped"}:
        if status == "reference-terminal" or result["status"] == "observed":
            identity_seats(doc)
        for _ in outcome_frames(doc):
            pass
    elif (
        status not in {"invalid-policy", "rule-violation", "simulation-error"}
        or not isinstance(outcome.get("error"), str)
        or outcome.get("victory") is not None
        or outcome.get("draw") is not None
    ):
        raise ValueError("missing or conflicting reference result")
    return result


def _filename(seed: int) -> str:
    return f"{seed}.trace.json"


def run_reference(plan: ReferencePlan, directory: Path) -> dict[str, Any]:
    """Run without interventions. Save every run, even if it is censored or failed."""
    release = _require_release(plan.draft_seed)
    content = ExtensionLoader().load_paths([_ROOT / "generals"])
    directory.mkdir(parents=True, exist_ok=False)
    rows = []
    for seed in plan.seeds:
        result, policies = _play(plan, seed, content, release)
        filename = _filename(seed)
        raw = document_to_json(result.trace).encode()
        with (directory / filename).open("xb") as stream:
            stream.write(raw)
        saved = document_from_json((directory / filename).read_text(encoding="utf-8"))
        if saved != result.trace:
            raise ValueError(f"recording mismatch for seed {seed}")
        rows.append(
            {
                "seed": seed,
                "game_id": saved.game_id,
                "status": result.status,
                "error": result.error,
                "trace_path": filename,
                "sha256": sha256(raw).hexdigest(),
                "outcome": saved.outcome,
                "records": len(saved.records),
                "decisions": len(saved.decisions),
                "draft": _recorded_draft(saved),
                "policy_telemetry": summarize_policy_telemetry(policies, saved),
            }
        )
    if release != _require_release(plan.draft_seed):
        raise ValueError("release changed during study")
    summary = {
        "schema": REFERENCE_SCHEMA,
        "mode": REFERENCE_MODE,
        "reference": release,
        "plan": asdict(plan),
        "policy_version": plan.policy_version(),
        "provenance": saved.scenario["provenance"],
        "content": saved.scenario["content"],
        "status_counts": dict(Counter(row["status"] for row in rows)),
        "runs": rows,
    }
    with (directory / "study.json").open("x", encoding="utf-8") as out:
        json.dump(summary, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return summary


def read_reference(directory: Path) -> tuple[dict[str, Any], tuple[TraceDocument, ...]]:
    """Check saved evidence only. Self-reported headers do not attest a run."""
    summary = json.loads((directory / "study.json").read_bytes())
    if summary["schema"] != REFERENCE_SCHEMA or summary["mode"] != REFERENCE_MODE:
        raise ValueError("unsupported reference study")
    config = summary["plan"]
    plan = ReferencePlan(
        tuple(config["seeds"]),
        config["draft"],
        config["draft_seed"],
        config["max_phases"],
        config["max_actions"],
        config["max_effects"],
    )
    if digest(config) != digest(asdict(plan)):
        raise ValueError("reference plan contains unknown settings")
    if [r["seed"] for r in summary["runs"]] != list(plan.seeds):
        raise ValueError("missing, duplicated or reordered study seeds")
    docs = []
    for seed, row in zip(plan.seeds, summary["runs"], strict=True):
        path = _filename(seed)
        if row["trace_path"] != path:
            raise ValueError("invalid trace path")
        raw = (directory / path).read_bytes()
        if sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"trace digest differs for {seed}")
        doc = document_from_json(raw.decode())
        scenario = doc.scenario
        cfg = plan.config(seed)
        if (
            doc.game_id != cfg.game_id
            or doc.game_id != row["game_id"]
            or doc.seed != seed
            or doc.rules_version
            != ";".join(
                (
                    summary["content"]["version"],
                    scenario["candidate_baseline"],
                    summary["reference"]["ruleset_version"],
                )
            )
            or scenario.get("ruleset") != "standard-military"
            or scenario.get("mode") != REFERENCE_MODE
            or scenario.get("policy") != "belief"
            or scenario.get("select_generals") is not True
            or scenario.get("roles") is not None
            or scenario.get("seats") != 8
            or any(
                scenario.get(key) != summary[key] for key in ("reference", "content", "provenance")
            )
            or scenario["reference"]["draft_seed"] != plan.draft_seed
            or any(
                scenario.get(k) != getattr(cfg, k)
                for k in ("max_phases", "max_actions", "max_effects")
            )
            or doc.policies != {str(seat): summary["policy_version"] for seat in range(1, 9)}
            or not summary["policy_version"].endswith(f"+draft@1/{plan.draft}")
            or len(doc.records) != row["records"]
            or len(doc.decisions) != row["decisions"]
            or digest(doc.outcome) != digest(row["outcome"])
            or (doc.outcome or {}).get("error") != row["error"]
            or (doc.outcome or {}).get("status") != row["status"]
            or _recorded_draft(doc) != row["draft"]
        ):
            raise ValueError(f"inconsistent study row for seed {seed}")
        docs.append(doc)
    if Counter(r["status"] for r in summary["runs"]) != summary["status_counts"]:
        raise ValueError("inconsistent study totals")
    return summary, tuple(docs)
