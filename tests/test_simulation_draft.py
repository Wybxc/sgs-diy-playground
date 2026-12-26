"""Private selection drives the real game and yields stable analyst-only identities."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import StateRecord, TraceDocument
from sgs.rules.sdk import ContentBundle
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.identity import (
    IDENTITY_GENERAL_ASSIGN_REASON,
    IDENTITY_GENERAL_DECISION_REASON,
)
from sgs.simulation.development_cli import main
from sgs.simulation.draft_evidence import draft_evidence
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.trace_integrity import identity_seats
from sgs.simulation.trace_report import analyze_traces, render_trace_report_markdown
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

GENERALS = Path(__file__).resolve().parents[1] / "generals"


@pytest.fixture(scope="module")
def pack() -> ContentBundle:
    return ExtensionLoader().load_paths([GENERALS])


@pytest.fixture(scope="module")
def drafted(pack: ContentBundle) -> TraceDocument:
    cfg = DevelopmentConfig(seed=1228201, select_generals=True, policy="belief", max_phases=384)
    run = run_development_game(cfg, content=pack)
    assert run.status == "development-terminal" and run.error is None
    return document_from_json(document_to_json(run.trace))


def test_draft_runs_replays_and_groups_by_picked_id(
    drafted: TraceDocument, pack: ContentBundle
) -> None:
    cfg = DevelopmentConfig.from_document(drafted)
    assert cfg.select_generals and not cfg.generals and cfg.policy == "belief"
    assert run_development_game(cfg, content=pack, replay=drafted).trace == drafted
    draft = draft_evidence(drafted)
    assert draft["status"] == "observed"
    roles, players, ids = identity_seats(drafted)
    assert roles[1] == "lord" and ids == draft["general_ids"]
    assert ids is not None and len(set(ids)) == 8
    for seat, key in enumerate(ids, 1):
        assert pack.general(key).name == players[str(seat)]["name"]
    lord, *others = draft["choices"]
    assert len(lord["offers"]) == 5 and lord["assignment_seq"] < others[0]["seq"]
    assert len({g for c in others for g in c["offers"]}) == 21
    assert others[-1]["seq"] < others[0]["assignment_seq"]
    report = analyze_traces([drafted])
    assert report["drafts"] == [draft]
    assert set(report["win_rates"]["by_general"]) == set(ids)
    assert "私下选将" in render_trace_report_markdown(report)
    assert not report["admitted"]


def test_later_choosers_only_see_the_lord_and_own_private_role(pack: ContentBundle) -> None:
    seen = []

    class Last(BeliefStructuredPolicy):
        async def decide(
            self, observation: Observation, request: DecisionRequest, choice: ChoiceView
        ) -> Selection:
            if request.context.reason == IDENTITY_GENERAL_DECISION_REASON:
                seen.append(observation)
                return pick(choice.options[-1].handle)
            return await super().decide(observation, request, choice)

    run = run_development_game(
        DevelopmentConfig(seed=1228201, max_phases=1, select_generals=True),
        lambda *_: Last(),
        content=pack,
    )
    assert run.status == "capped"
    result = draft_evidence(run.trace)
    assert result["first_options"] == 0
    assert [obs.observer for obs in seen] == list(range(1, 9))
    for obs in seen:
        for player in obs.players:
            assert (player.own_role is not None) == (player.id == obs.observer)
            if obs.observer != PlayerId(1) and player.id == PlayerId(1):
                assert player.general_id == result["general_ids"][0]
            else:
                assert player.general_id is None and not player.skills
            if player.id != PlayerId(1):
                assert player.revealed_role is None


@pytest.mark.parametrize("bad", ["selection", "assignment", "pool", "fixed", "missing"])
def test_missing_or_conflicting_draft_is_unavailable(drafted: TraceDocument, bad: str) -> None:
    doc = replace(drafted, scenario=deepcopy(drafted.scenario))
    records = list(doc.records)
    choice = next(d for d in doc.decisions if d.context == IDENTITY_GENERAL_DECISION_REASON)
    if bad == "selection":
        records[choice.seq - 1] = replace(choice, selected=pick("wrong"))
    elif bad == "assignment":
        assignment = next(
            r
            for r in records
            if isinstance(r, StateRecord) and r.reason == IDENTITY_GENERAL_ASSIGN_REASON
        )
        records[assignment.seq - 1] = replace(assignment, operations=())
    elif bad == "pool":
        doc.scenario["draft_pool"].clear()
    elif bad == "fixed":
        doc.scenario["general_ids"] = ["false"] * 8
    else:
        records = records[: choice.seq]
    changed = replace(doc, records=tuple(records))
    result = draft_evidence(changed)
    assert result["status"] == "unavailable" and result["general_ids"] is None
    with pytest.raises(ValueError, match="unverified"):
        identity_seats(changed)
    if bad == "assignment":
        report = analyze_traces([changed])
        assert set(report["win_rates"]["by_general"]) == {"unknown-draft"}


def test_config_cannot_silently_replace_assignment_or_pool(
    drafted: TraceDocument, pack: ContentBundle
) -> None:
    with pytest.raises(ValueError, match="mutually"):
        DevelopmentConfig(select_generals=True, generals=("fixed",) * 8)
    cfg = DevelopmentConfig.from_document(drafted)
    with pytest.raises(ValueError, match="general pool"):
        run_development_game(cfg)
    bad = replace(drafted, scenario=deepcopy(drafted.scenario))
    bad.scenario["select_generals"] = 1
    with pytest.raises(ReplayMismatch, match="bool"):
        DevelopmentConfig.from_document(bad)
    legacy = replace(drafted, scenario={**drafted.scenario, "content": "empty-general-package"})
    with pytest.raises(ReplayMismatch, match="config"):
        run_development_game(cfg, content=pack, replay=legacy)
    wrong = replace(drafted, scenario=deepcopy(drafted.scenario))
    wrong.scenario["content"]["packages"][0]["digest"] = "other"
    with pytest.raises(ReplayMismatch, match="config"):
        run_development_game(cfg, content=pack, replay=wrong)


def test_draft_cli_round_trip_and_early_cap(tmp_path: Path) -> None:
    for limit in (1, 50000):
        target = tmp_path / str(limit)
        summary = target / "summary.json"
        ext = ["--extension", str(GENERALS)]
        assert (
            main(
                [
                    "run",
                    *ext,
                    "--draft",
                    "--policy",
                    "belief",
                    "--max-phases",
                    "1",
                    "--max-effects",
                    str(limit),
                    "--summary",
                    str(summary),
                    "--trace-dir",
                    str(target),
                ]
            )
            == 0
        )
        data = json.loads(summary.read_text())
        (row,) = data["runs"]
        assert row["status"] == "capped" and data["config"]["select_generals"]
        assert row["policy_telemetry"] is not None
        if limit == 1:
            assert row["draft"]["status"] == "unavailable" and row["general_ids"] is None
        else:
            assert row["general_ids"] == row["draft"]["general_ids"]
            assert len(set(row["general_ids"])) == 8
        assert main(["replay", row["trace_path"], *ext]) == 0
