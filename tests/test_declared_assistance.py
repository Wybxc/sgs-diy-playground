"""One declared target from optional legal offer to payment and opening."""

from __future__ import annotations

import gzip
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Literal

import pytest

from experiments.response_pairs import ARMS, _variants, paired_comparison, paired_report
from experiments.run_declared_assistance import STUDY
from generals.liu_bei import JIJIANG
from sgs.contracts.action import CommitCardActionView, MaterialView
from sgs.contracts.choice import ChoiceView, OptionView, Selection
from sgs.contracts.ids import SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.play import ClosedPlayRules
from sgs.simulation.assistance_evidence import declared_assistance_report
from sgs.simulation.trace_integrity import first_choice_difference
from sgs.strategy.cognition import CognitionContribution, CognitionEstimate, ResponseLikelihoodQuery
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.valuation import PublicResourceModel
from sgs.trace.serde import document_from_json
from tests.helpers import drive, enter_play
from tests.test_identity_belief import _observation, _request
from tests.test_public_resource_valuation import _identity_runtime_with_policies
from tests.test_s0_reference_liu_bei_jijiang_evidence import _book
from tests.test_standard_military_identity_rules import P1, P2, P3, P4, P8

ARCHIVE = Path(__file__).parents[1] / (
    "experiments/results/trace_cases/declared_targets/1227905.trace.json.gz"
)


def _menu(
    *targets: int | None,
    user: int | None = 1,
    purpose: str = "slash_use",
    operation: Literal["use", "play"] = "play",
) -> ChoiceView:
    options = []
    for i, target in enumerate(targets, 1):
        name = "杀" if i == 1 else "雷杀"
        options.append(
            OptionView(
                f"handle{i}",
                "arbitrary",
                action=CommitCardActionView(
                    player=4,
                    name=name,
                    operation=operation,
                    material_count=1,
                    materials=(MaterialView(i, name, "club", i, "hand"),),
                    purpose=purpose,
                    virtual=False,
                    source_skill=None,
                    source_instance=None,
                    beneficiary=user,
                    use_target=target,
                ),
            )
        )
    return ChoiceView(
        "optional", "a", children=(ChoiceView("options", "b", options=tuple(options)),)
    )


def test_self_payment_requires_a_consistent_public_use_and_an_optional_menu() -> None:
    obs = _observation(observer=P4, own_role="loyalist", revealed={P1: "lord"})
    policy = BeliefStructuredPolicy()
    for menu in (_menu(4), _menu(4, 4)):
        assert run_policy(policy, obs, _request(P4), menu).kind == "none"
        gate = policy.telemetry.decisions[-1].response_gate
        assert gate and gate.mode == "avoid_funding_self_attack"
        assert gate.to_dict()["declared_use"] == {"user": 1, "target": 4}
    for other in (
        _menu(2),
        _menu(None),
        _menu(4, 2),
        _menu(4, user=None),
        _menu(4, user=4),
        _menu(4, operation="use"),
        _menu(4, purpose="unrelated"),
    ):
        assert run_policy(policy, obs, _request(P4), other).kind == "some"
        assert policy.telemetry.decisions[-1].response_gate is None
    mandatory = _menu(4).children[0]
    assert run_policy(policy, obs, _request(P4), mandatory).kind == "option"
    off = BeliefStructuredPolicy(
        resource_model=PublicResourceModel(avoid_funding_self_attack=False)
    )
    assert run_policy(off, obs, _request(P4), _menu(4, 4)).kind == "some"
    assert off.version != policy.version
    _variants(STUDY)  # Reject any other changed public valuation parameter.


def test_authored_response_opportunity_can_override_the_generic_preference() -> None:
    skill = SkillId("test.reactive")
    obs = _observation(observer=P4, own_role="loyalist", revealed={P1: "lord"})
    obs = replace(
        obs,
        players=tuple(replace(p, skills=(str(skill),)) if p.id == P4 else p for p in obs.players),
    )
    contribution = CognitionContribution(
        contribution_id="test.response",
        skill_id=skill,
        version="1",
        evaluate=lambda _, query: (
            CognitionEstimate(0.99, 1.0, "benefit from being targeted")
            if isinstance(query, ResponseLikelihoodQuery)
            and query.use_target == P4
            and query.beneficiary == P1
            and query.involved_players() == (P4, P1)
            else None
        ),
    )
    policy = BeliefStructuredPolicy(contributions=(contribution,))
    assert run_policy(policy, obs, _request(P4), _menu(4)).kind == "some"
    gate = policy.telemetry.decisions[-1].response_gate
    assert gate is not None and gate.mode == "cognition_threshold"
    assert (
        P2
        not in ResponseLikelihoodQuery(
            P4, None, "slash_use", "杀", "play", beneficiary=P1, use_target=P4
        ).involved_players()
    )


def test_archived_provider_link_and_conflicting_evidence() -> None:
    doc = document_from_json(gzip.decompress(ARCHIVE.read_bytes()).decode())
    result = declared_assistance_report(doc)
    assert result["status"] == "observed"
    row = next(r for r in result["windows"] if r["locator"]["seq"] == 332)
    assert row["player"] == row["declared_target"] == 2
    assert row["beneficiary"] == 1 and row["materials"] == [139]
    assert row["move_seq"] == 334 and row["commit"]["seq"] == 335
    assert row["opened"]["seq"] == 338 and row["card_use"] == 4
    decision, move, commit, opened = [doc.records[n - 1] for n in (332, 334, 335, 338)]
    assert isinstance(decision, DecisionRecord)
    assert isinstance(move, EventRecord)
    assert isinstance(commit, EventRecord)
    assert isinstance(opened, EventRecord)
    for altered in (
        replace(decision, selected=Selection("none")),
        replace(move, actor=None),
        replace(commit, payload=commit.payload | {"declared_target": 4}),
        replace(opened, payload=opened.payload | {"targets": [1]}),
        replace(opened, invocation_id=None),
    ):
        other = replace(
            doc, records=tuple(altered if rec.seq == altered.seq else rec for rec in doc.records)
        )
        assert declared_assistance_report(other)["status"] == "unavailable"


def test_production_pair_keeps_card_choices_legal_and_changes_only_the_declared_use(
    tmp_path: Path,
) -> None:
    data = paired_report(STUDY, seeds=(1227905,), output_dir=tmp_path / "games")
    assert data["admitted"] is False
    (item,) = data["pairs"]
    assert item["included"] and item["first_difference"] == 332
    assert item["baseline"]["metrics"]["paid_against_self"] >= 1
    assert item["planned"]["metrics"]["paid_against_self"] == 0
    assert data["comparison"]["estimates"]["paid_against_self"]["negative"] == 1
    with pytest.raises(ValueError, match="development"):
        STUDY.stage((STUDY.evaluation[0],))


def _production(*, enabled: bool, swap: bool = False):
    policies = {
        pid: BeliefStructuredPolicy(
            resource_model=PublicResourceModel(avoid_funding_self_attack=enabled)
        )
        for pid in (P1, P2, P3)
    }
    runtime, _, recorder, ids = _identity_runtime_with_policies(
        {2: ("雷杀",), 3: ("杀",), 4: ("酒",), 8: ("桃",)}, policies
    )
    runtime.triggers = _book()
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, JIJIANG))
    state.players[P2].faction = state.players[P3].faction = "蜀"
    if swap:
        state.players[P4].role, state.players[P8].role = (
            state.players[P8].role,
            state.players[P4].role,
        )
        state.move_cards(tuple(ids[4]), ZoneRef(ZoneKind.HAND, P8))
        state.move_cards(tuple(ids[8]), ZoneRef(ZoneKind.HAND, P4))
    enter_play(runtime, P1, 1)
    rules = ClosedPlayRules(runtime)
    action = next(
        a
        for a in generate_play_actions(rules, P1).iter_actions()
        if isinstance(a, UseActive) and a.skill == JIJIANG
    )
    drive(runtime, execute_play_action(rules, P1, action))
    calls = [
        r
        for r in recorder.records
        if isinstance(r, DecisionRecord) and r.context == "standard.jijiang/assist"
    ]
    assert [r.player for r in calls] == ([P2, P3] if enabled else [P2])
    assert all(r.accepted for r in calls)
    (payment,) = [
        r.payload
        for r in recorder.records
        if isinstance(r, EventRecord)
        and r.timing == "card_committed"
        and r.payload.get("provided_by")
    ]
    provider = P3 if enabled else P2
    assert payment["declared_target"] == P2 and payment["provided_by"] == provider
    assert payment["materials"] == ids[provider]
    assert state.hand(P2) == (tuple(ids[P2]) if enabled else ())
    assert state.players[P2].health == 3 and not state.invariant_violations()
    return calls, policies[P2].telemetry.to_dict()


def test_public_risk_does_not_depend_on_hidden_world_or_imply_attack_prevention() -> None:
    original, _ = _production(enabled=False)
    choices, telemetry = _production(enabled=True)
    assert replace(original[0], selected=choices[0].selected) == choices[0]
    assert (choices, telemetry) == _production(enabled=True, swap=True)


@pytest.mark.parametrize(
    ("stage", "summary_digest", "samples"),
    [
        (
            "development",
            "4bea6f80adf07339dbdb556d6d0ae3ef09e498597af72d7a552f5bc690e31805",
            {1227905, 1227935},
        ),
        (
            "evaluation",
            "7835ba76fc29585da80edb85a12e8446f9edcc0a8d937f75ac63a7605e7f440c",
            {1228408, 1228417},
        ),
    ],
)
def test_archived_natural_pairs(stage: str, summary_digest: str, samples: set[int]) -> None:
    root = ARCHIVE.parents[2] / "declared_assistance" / stage
    raw = (root / "summary.json").read_bytes()
    assert sha256(raw).hexdigest() == summary_digest
    data = json.loads(raw)
    assert data["stage"] == stage and not data["admitted"]
    assert data["plan_sha256"] == sha256(STUDY.plan.read_bytes()).hexdigest()
    assert set(STUDY.evaluation).isdisjoint(STUDY.development)
    seeds = STUDY.development if stage == "development" else STUDY.evaluation
    assert tuple(row["seed"] for row in data["pairs"]) == seeds
    assert data["comparison"] == paired_comparison(STUDY, data["pairs"])
    for pair in data["pairs"]:
        assert pair["included"] and all(pair[arm]["status"] == "observed" for arm in ARMS)
        assert STUDY.verify_pair is not None
        STUDY.verify_pair(pair)
        if pair["seed"] not in samples:
            continue
        docs = []
        for arm in ARMS:
            item = pair[arm]
            raw = gzip.decompress((root / (item["trace_path"] + ".gz")).read_bytes())
            assert sha256(raw).hexdigest() == item["sha256"]
            doc = document_from_json(raw.decode())
            assert doc.seed == pair["seed"] and doc.game_id == item["game_id"]
            assert doc.scenario["provenance"] == data["provenance"]
            observed = declared_assistance_report(doc)
            assert observed == {k: item[k] for k in observed}
            docs.append(doc)
        assert first_choice_difference(*docs) == pair["first_difference"]
