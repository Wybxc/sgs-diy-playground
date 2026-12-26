"""Observation-only assistance decisions, including a real eight-seat response."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from generals.cao_cao import HUJIA
from sgs.contracts.action import CommitCardActionView, MaterialView
from sgs.contracts.choice import ChoiceView, OptionView
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import SkillGrant
from sgs.rules.standard_military.basic import BasicUseStatus
from sgs.strategy.cognition import CognitionContribution, CognitionEstimate, ResponseLikelihoodQuery
from sgs.strategy.policies import BeliefStructuredPolicy
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.valuation import PublicResourceModel
from tests.helpers import drive, enter_play
from tests.test_identity_belief import _observation, _request
from tests.test_public_resource_valuation import _identity_runtime_with_policies
from tests.test_s0_reference_cao_cao_hujia_evidence import _book
from tests.test_standard_military_identity_rules import P1, P2, P3, P4, P5, P8


def _production(
    helper: PlayerId, *, enabled: bool, hidden_swap: bool = False
) -> tuple[DecisionRecord, dict[str, Any]]:
    model = PublicResourceModel(plan_defensive_assistance=enabled)
    policy = BeliefStructuredPolicy(resource_model=model)
    runtime, rules, recorder, ids = _identity_runtime_with_policies(
        {8: ("杀",), int(helper): ("闪",), 5: ("桃",), 3: ("酒",)}, {helper: policy}
    )
    runtime.triggers = _book()
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, HUJIA))
    state.players[helper].faction = "魏"
    if hidden_swap:
        # Same public counts and self hand, different unseen seats and hand faces.
        from sgs.engine.state import ZoneKind, ZoneRef

        state.players[P3].role, state.players[P5].role = (
            state.players[P5].role,
            state.players[P3].role,
        )
        state.move_cards(tuple(ids[3]), ZoneRef(ZoneKind.HAND, P5))
        state.move_cards(tuple(ids[5]), ZoneRef(ZoneKind.HAND, P3))
    enter_play(runtime, P8, 1)

    result = drive(runtime, rules.use_slash(P8, ids[8][0], P1))

    [decision] = [
        r for r in recorder.records if isinstance(r, DecisionRecord) and r.player == helper
    ]
    assert decision.accepted and decision.source_skill == HUJIA
    paid = [
        r.payload
        for r in recorder.records
        if isinstance(r, EventRecord)
        and r.timing == "card_committed"
        and r.payload.get("provided_by") == helper
    ]
    if helper == P4 and enabled:
        assert decision.selected.kind == "none" and not paid
        assert state.hand(helper) == tuple(ids[helper])
        assert result.status is BasicUseStatus.DAMAGED and state.players[P1].health == 4
    else:
        assert decision.selected.kind == "some" and len(paid) == 1
        assert paid[0]["materials"] == ids[helper] and not state.hand(helper)
        assert result.status is BasicUseStatus.EVADED and state.players[P1].health == 5
    assert not state.invariant_violations()
    return decision, policy.telemetry.to_dict()


def test_real_hujia_helper_switches_only_on_own_side_and_not_hidden_worlds() -> None:
    old, _ = _production(P4, enabled=False)
    rebel, telemetry = _production(P4, enabled=True)
    assert replace(old, selected=rebel.selected) == rebel
    assert (rebel, telemetry) == _production(P4, enabled=True, hidden_swap=True)
    loyal, _ = _production(P2, enabled=True)
    assert loyal.selected is not None and loyal.selected.kind == "some"


def _menu(
    names: tuple[str, ...] = ("闪",),
    *,
    purpose: str = "evade",
    beneficiary: int = 1,
) -> ChoiceView:
    options = tuple(
        OptionView(
            str(i),
            "no semantics in label",
            action=CommitCardActionView(
                player=4,
                name=name,
                operation="play",
                material_count=1,
                virtual=False,
                source_skill=None,
                source_instance=None,
                purpose=purpose,
                materials=(MaterialView(i, name, "club", 3, "hand"),),
                beneficiary=beneficiary,
                source_player=4,
            ),
        )
        for i, name in enumerate(names, 1)
    )
    return ChoiceView("optional", "x", children=(ChoiceView("options", "y", options=options),))


@pytest.mark.parametrize("role,expected", [("rebel", "opposed"), ("loyalist", "aligned")])
def test_alternate_typed_faces_use_one_defensive_relation_without_parsing_labels(
    role: str, expected: str
) -> None:
    obs = _observation(observer=P4, own_role=role, revealed={P1: "lord"})
    policy = BeliefStructuredPolicy()
    result = run_policy(policy, obs, _request(P4), _menu(("杀", "雷杀"), purpose="slash_play"))
    gate = policy.telemetry.decisions[-1].response_gate
    assert gate is not None and gate.assistance is not None
    assert gate.mode == "defensive_assistance"
    assert gate.assistance.basis == expected and gate.assistance.beneficiary == P1
    assert gate.accepted is (role == "loyalist")
    assert result.kind == ("some" if gate.accepted else "none")
    assert -1.0 <= gate.assistance.alignment <= 1.0
    assert gate.to_dict()["assistance"]["alignment"] == pytest.approx(
        1.0 if gate.accepted else -1.0
    )
    assert gate.to_dict()["assistance"]["threshold"] == 0.1


def test_renegade_can_protect_critical_public_lord_only_before_final_duel() -> None:
    obs = _observation(observer=P4, own_role="renegade", revealed={P1: "lord"})
    critical = replace(obs, players=(replace(obs.players[0], health=1), *obs.players[1:]))
    endgame = replace(
        critical,
        alive=(P1, P4),
        players=tuple(replace(p, alive=p.id in (P1, P4)) for p in critical.players),
    )
    for situation, expected in ((obs, False), (critical, True), (endgame, False)):
        policy = BeliefStructuredPolicy()
        assert run_policy(policy, situation, _request(P4), _menu()).kind == (
            "some" if expected else "none"
        )
        gate = policy.telemetry.decisions[-1].response_gate
        assert gate is not None and gate.assistance is not None
        assert gate.assistance.basis == ("preserve_lord" if expected else "opposed")


def test_assistance_does_not_claim_self_response_unrelated_request_or_missing_belief() -> None:
    obs = _observation(observer=P4, own_role="rebel", revealed={P1: "lord"})
    blank = _observation(observer=P4, own_role=None)
    for current, menu in (
        (obs, _menu(beneficiary=4)),
        (obs, _menu(purpose="slash_use")),
        (blank, _menu()),
    ):
        policy = BeliefStructuredPolicy()
        assert run_policy(policy, current, _request(P4), menu).kind == "some"
        assert policy.telemetry.decisions[-1].response_gate is None
        assert policy.telemetry.decisions[-1].fallback == "no_cognitive_contribution"


def test_authored_assistance_has_priority_and_only_one_ablation_flag_differs() -> None:
    obs = _observation(observer=P4, own_role="rebel", revealed={P1: "lord"})
    skill = SkillId("test.benefit")
    obs = replace(
        obs,
        players=tuple(replace(p, skills=(str(skill),)) if p.id == P4 else p for p in obs.players),
    )
    contribution = CognitionContribution(
        contribution_id="test.assistance",
        version="1",
        skill_id=skill,
        evaluate=lambda _, q: (
            CognitionEstimate(0.98, 1.0, "pay for a triggered benefit")
            if isinstance(q, ResponseLikelihoodQuery) and q.beneficiary == P1
            else None
        ),
    )
    policy = BeliefStructuredPolicy(contributions=(contribution,))
    assert run_policy(policy, obs, _request(P4), _menu()).kind == "some"
    gate = policy.telemetry.decisions[-1].response_gate
    assert gate is not None and gate.mode == "cognition_threshold"
    assert gate.assistance is None and gate.sources == ("test.assistance@1",)
    off = PublicResourceModel(plan_defensive_assistance=False)
    on = PublicResourceModel()
    assert off.manifest() | {"plan_defensive_assistance": True} == on.manifest()
    assert off.source != on.source
    with pytest.raises(TypeError, match="plan_defensive_assistance"):
        PublicResourceModel(plan_defensive_assistance=1)  # ty: ignore[invalid-argument-type]
