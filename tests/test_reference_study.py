"""Reference admission is separately exercised after CI has verified the fresh receipt."""

from __future__ import annotations

import gzip
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from experiments.metrics.first_play import diagnostic
from experiments.reference_draft import setup
from sgs.contracts.ids import PlayerId
from sgs.experiment import reference
from sgs.experiment.admission import ExperimentNotAdmitted
from sgs.experiment.reference import ReferencePlan, replay_reference, run_reference
from sgs.experiment.reference_cli import main
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.draft_evidence import draft_evidence
from sgs.simulation.production import run_development_game
from sgs.simulation.trace_integrity import first_choice_difference, identity_seats, outcome_frames
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json

ROOT = Path(__file__).resolve().parents[1]


def test_invalid_workspaces_cannot_load_content_or_create_an_experiment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    state = shutil.copytree(reference._S0, tmp_path / "bad")
    monkeypatch.setattr(reference, "_S0", state)
    evidence = state / "verified-tests.json"
    data = json.loads(evidence.read_bytes())
    data["passed"].pop()
    evidence.write_text(json.dumps(data))
    monkeypatch.setattr(ExtensionLoader, "load_paths", lambda *_: pytest.fail("unauthorized load"))
    out = tmp_path / "out"
    with pytest.raises(ExperimentNotAdmitted):
        run_reference(ReferencePlan((7,)), out)
    assert main(["run", "--seed", "7", "--output-dir", str(out)]) == 2
    assert "formal experiment blocked" in capsys.readouterr().err
    assert not out.exists()


def test_reference_arguments_cannot_override_the_reviewed_inputs(tmp_path: Path) -> None:
    for arg in ("--extension", "--ledger", "--general", "--role", "--strategy"):
        with pytest.raises(SystemExit):
            main(["run", "--seed", "1", "--output-dir", str(tmp_path), arg, "override"])
    with pytest.raises(ValueError, match="distinct"):
        ReferencePlan((1, 1))
    with pytest.raises(ValueError, match="distinct"):
        ReferencePlan((True,))
    with pytest.raises(ValueError, match="positive"):
        ReferencePlan((1,), max_actions=0)


def test_private_draft_tie_break_changes_selections_without_consuming_game_randomness() -> None:
    content = ExtensionLoader().load_paths([ROOT / "generals"])
    baseline = ReferencePlan((1228201,), "first", max_phases=1)
    uniform = replace(baseline, draft="uniform")

    def development(plan: ReferencePlan):
        # The shared executor can be exercised before a new receipt is available.
        # These traces must retain the development status even on a frozen workspace.
        result = run_development_game(
            plan.config(1228201),
            lambda _, seat, seed: plan.policy(seed, seat),
            content=content,
        )
        assert result.status == "capped" and result.error is None
        assert result.trace.scenario["mode"] == "development-not-admitted"
        assert result.trace.final_state is not None
        assert set(result.trace.policies.values()) == {plan.policy_version()}
        return result.trace

    a, b = development(baseline), development(uniform)
    assert b == development(uniform)
    with pytest.raises(ReplayMismatch, match="reference trace"):
        replay_reference(a)
    assert baseline.policy_version() != uniform.policy_version()
    assert uniform.policy(1228201, PlayerId(1)) is not uniform.policy(1228201, PlayerId(1))
    assert first_choice_difference(a, b) == 21
    assert draft_evidence(a)["first_options"] == 8
    seats = draft_evidence(b)["choices"]
    assert seats[0]["selected_index"] == 3
    assert {s["selected_index"] for s in seats[1:]} == {0, 1, 2}
    assert a.final_state is not None and b.final_state is not None
    assert a.final_state["zones"] == b.final_state["zones"]
    assert identity_seats(a)[0] == identity_seats(b)[0]
    assert identity_seats(a)[2] != identity_seats(b)[2]
    assert first_choice_difference(b, development(replace(uniform, draft_seed=11))) is not None
    assert first_choice_difference(a, development(replace(baseline, draft_seed=11))) is None


@pytest.mark.parametrize(("effects", "draft_status"), [(12, "unavailable"), (520, "observed")])
def test_interrupted_identity_records_cannot_claim_results(effects: int, draft_status: str) -> None:
    plan = ReferencePlan((1228201,), max_effects=effects)
    result = run_development_game(
        plan.config(1228201),
        lambda _, seat, seed: plan.policy(seed, seat),
        content=ExtensionLoader().load_paths([ROOT / "generals"]),
    )
    doc = result.trace
    assert result.status == "capped" and doc.outcome is not None
    assert reference._recorded_draft(doc)["status"] == draft_status
    assert sum(1 for _ in outcome_frames(doc)) == len(doc.records)
    for extra in ({"victory": {"side": "rebel"}}, {"draw": {}}, {"error": "failed"}):
        with pytest.raises(ValueError, match="terminal data"):
            reference._recorded_draft(replace(doc, outcome={**doc.outcome, **extra}))
    with pytest.raises(ValueError, match="final snapshot"):
        list(outcome_frames(replace(doc, final_state={})))
    with pytest.raises(ValueError, match="conflicting reference result"):
        reference._recorded_draft(replace(doc, outcome={"status": "simulation-error"}))
    # The later sample cuts an active frame short. Even a matching fake
    # result would still fail to turn its aborted closure into a draw.
    expected = "terminal event" if effects == 12 else "invalid resolution closure"
    with pytest.raises(ValueError, match=expected):
        list(
            outcome_frames(
                replace(
                    doc,
                    outcome={"status": "development-terminal", "stop_reason": "draw", "draw": {}},
                )
            )
        )


def test_first_play_keeps_real_deaths_without_a_play_prompt_separate_from_censoring() -> None:
    folder = ROOT / "experiments" / "results" / "reference_draft" / "first"

    def archived(seed: int):
        raw = folder / f"standard-military-development-{seed}.trace.json.gz"
        return document_from_json(gzip.decompress(raw.read_bytes()).decode())

    game = archived(1228201)
    result = diagnostic(game)
    assert result.available
    assert len(result.value) == 8
    assert [r["seat"] for r in result.value if r["result"] == "died_before_offer"] == [8]
    seat = result.value[7]
    assert seat["death"] == 1010
    assert seat["other_prompts_before_first_alternative"] == 2
    assert seat["first_menu"] is None and seat["first_alternative"] is None
    assert any(x.seq == 1010 and x.game_id == game.game_id for x in result.evidence)
    assert setup(game)["seq"] == 248
    assert not diagnostic(replace(game, records=game.records[:-2])).available
    assert not diagnostic(archived(1228207)).available
