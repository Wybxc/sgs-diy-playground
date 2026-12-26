"""Interrupted response attempts and already-declared payments in production."""

from __future__ import annotations

from typing import Any

import pytest

from generals.cao_cao import HUJIA, CaoCao
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord, ResolutionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import (
    General,
    ResponseRuleModifier,
    ResponseRuleOp,
    Skill,
    TriggerActivation,
)
from sgs.rules.domain import (
    JUDGMENT_RESULT,
    BoundPlayer,
    CardOperation,
    CardRequest,
    Judgment,
    ResponsePurpose,
    ResponseQuery,
    RuleContext,
    RuleViolation,
)
from sgs.rules.domain.cardplay import CommitAssistedCard
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.basic import (
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import BAGUA_REASON
from sgs.rules.standard_military.tricks import ARCHERY, TrickCardRules
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_response_rules import GATE_SKILL, _GateGeneral, _grant
from tests.test_rule_equipment_revalidation import MoveCardOnCommit
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_rule_response_revalidation import _opened_resolutions_after_victory
from tests.test_s0_reference_cao_cao_hujia_evidence import _book, _build_runtime
from tests.test_standard_military_armor_rules import (
    EVADE,
    ArmorResponder,
    _force_top,
    _table,
)
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    P5,
    REBELS,
    _assert_no_event_opened_after_victory,
    _identity_runtime,
)

P2, P3 = PlayerId(2), PlayerId(3)
PROCESSING, DISCARD = ZoneRef(ZoneKind.PROCESSING), ZoneRef(ZoneKind.DISCARD)


@pytest.mark.parametrize("red", [True, False])
@pytest.mark.parametrize("attack", [SLASH, ARCHERY])
def test_target_departing_in_bagua_judgment_never_generates_or_takes_damage(
    attack: str, red: bool
) -> None:
    runtime, basic, recorder, ids, responder, armor = _table(
        {1: (attack,), 2: (EVADE,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    judgment = _force_top(state, red=red)
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)
    trigger = KillTargetOnEvent(lambda event: event.timing == "judgment", P2)
    runtime.triggers = trigger

    if attack == SLASH:
        slash = drive(runtime, basic.use_slash(P1, ids[1][0], P2))
        assert slash.status is BasicUseStatus.UNAVAILABLE
        assert not slash.response_uses and not slash.evaded and slash.damage is None
        assert slash.bagua is not None and slash.bagua.judgment_card == judgment
        assert slash.bagua.red is red and not slash.bagua.produced_evade
        assert state.players[P3].health == 4
    else:
        area = drive(runtime, TrickCardRules(runtime).use_archery(P1, ids[1][0]))
        assert area.targets == (P2, P3)
        assert [effect.target for effect in area.effects] == [P2, P3]
        [next_result] = area.results
        assert next_result.target == P3 and next_result.damage.dealt == 1
        assert state.players[P3].health == 3
    assert trigger.applied and not state.players[P2].alive
    assert not responder.evade_asked
    assert [r.context for r in recorder.records if isinstance(r, DecisionRecord)] == [BAGUA_REASON]
    assert (
        len(
            [
                r
                for r in recorder.records
                if isinstance(r, ResolutionRecord)
                and r.action == "opened"
                and r.frame_kind == "card_use"
            ]
        )
        == 1
    )
    assert state.cards_in(PROCESSING) == ()
    assert set(state.cards_in(DISCARD)) == {armor, ids[2][0], judgment, ids[1][0]}
    assert state.invariant_violations() == [] and not basic.context.resolutions.stack


@pytest.mark.parametrize("when", ["judgment.before_result", "judgment"])
def test_terminal_during_equipment_offer_absorbs_fallback_and_generated_use(when: str) -> None:
    responder = ArmorResponder()
    responder.bagua_answers.append(True)
    runtime, basic, recorder, ids = _identity_runtime(
        {4: (SLASH,), 5: ("八卦阵", EVADE)}, policies={P5: ScriptedPolicy(responder)}
    )
    state = runtime.state
    armor, evade = ids[5]
    state.move_cards((armor,), ZoneRef(ZoneKind.EQUIPMENT, P5))
    judgment = _force_top(state, red=True)
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(lambda event: event.timing == when, P1)
    enter_play(runtime, P4, 1)

    result = drive(runtime, basic.use_slash(P4, ids[4][0], P5))

    assert result == Victory(WinningSide.REBELS, REBELS, VictoryReason.REBELS_ON_LORD_DEATH)
    assert state.cards_in(PROCESSING) == (ids[4][0], judgment)
    assert state.hand(P5) == (evade,) and not responder.evade_asked
    assert state.cards_in(DISCARD) == ()
    _assert_no_event_opened_after_victory(recorder)
    assert not _opened_resolutions_after_victory(recorder)
    assert not basic.context.resolutions.stack and state.invariant_violations() == []


def test_committed_evade_remains_paid_on_departure_but_cannot_resolve_a_dead_target() -> None:
    runtime, basic, recorder, ids, responder, _ = _table(
        {1: (SLASH,), 2: (EVADE,), 3: ()}, seats=(1, 2, 3)
    )
    responder.bagua_answers.append(False)
    responder.evade_answers.append(0)
    [evade] = ids[2]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == evade, P2
    )
    enter_play(runtime, 1, 1)

    slash = drive(runtime, basic.use_slash(P1, ids[1][0], P2))

    assert not runtime.state.players[P2].alive and slash.status is BasicUseStatus.UNAVAILABLE
    assert not slash.evaded and slash.damage is None
    assert len(slash.responses) == len(slash.response_uses) == 1
    assert slash.response_use.logical.materials == (evade,)
    assert runtime.state.cards_in(DISCARD).count(evade) == 1
    assert runtime.state.cards_in(PROCESSING) == ()
    assert (
        len(
            [
                r
                for r in recorder.records
                if isinstance(r, EventRecord)
                and r.timing == "card_committed"
                and r.source_card == evade
            ]
        )
        == 1
    )
    assert runtime.state.invariant_violations() == []


def test_slash_response_cannot_discard_material_already_moved_on_commit() -> None:
    runtime, basic, _, ids, responder, _ = _table(
        {1: (SLASH,), 2: (EVADE,), 3: ()}, seats=(1, 2, 3)
    )
    responder.bagua_answers.append(False)
    responder.evade_answers.append(0)
    [evade] = ids[2]
    runtime.triggers = MoveCardOnCommit(
        source_card=evade, card=evade, destination=ZoneRef(ZoneKind.HAND, P3)
    )
    enter_play(runtime, 1, 1)
    with pytest.raises(BasicRuleViolation, match="no longer in processing"):
        drive(runtime, basic.use_slash(P1, ids[1][0], P2))
    assert runtime.state.hand(P3) == (evade,)
    assert runtime.state.cards_in(PROCESSING) == (ids[1][0],)
    assert runtime.state.invariant_violations() == []


JUDGMENT_GATE = SkillId("test.interrupt.judgment_gate")
NO_ANSWER = SkillId("test.interrupt.no_answer")


class _DelayedGate(General):
    id = "test.interrupt.gates"
    name = "合成响应限制"
    faction = "test"
    max_health = 4

    late = Skill("判后禁止", id=JUDGMENT_GATE)
    blocked = Skill("禁止本人回应", id=NO_ANSWER)

    @late.trigger(JUDGMENT_RESULT, activation=TriggerActivation.MANDATORY)
    async def forbid_after_reveal(self: BoundPlayer, event: Judgment) -> None:
        await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE and query.responder.id == event.player
                ),
                reason="test: no Evade after judgment",
            )
        )

    @blocked.response_rule(effect=ResponseRuleOp.FORBID, reason="test: provider or user")
    def forbid_self(self: BoundPlayer, query: ResponseQuery) -> bool:
        return query.purpose is ResponsePurpose.EVADE and query.responder.id == self.id


def test_judgment_trigger_can_close_permission_before_red_bagua_generates() -> None:
    runtime, basic, recorder, ids, responder, _ = _table({1: (SLASH,), 2: (EVADE,)})
    runtime.triggers = _book(_DelayedGate)
    _grant(runtime, P1, JUDGMENT_GATE)
    _force_top(runtime.state, red=True)
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)
    result = drive(runtime, basic.use_slash(P1, ids[1][0], P2))
    assert result.status is BasicUseStatus.DAMAGED
    assert result.bagua.red and not result.bagua.produced_evade
    assert not result.response_uses and runtime.state.players[P2].health == 3
    assert runtime.state.hand(P2) == tuple(ids[2])
    assert [r.context for r in recorder.records if isinstance(r, DecisionRecord)] == [BAGUA_REASON]


@pytest.mark.parametrize("blocked", [True, False])
def test_hujia_cannot_bypass_the_owners_response_prohibition(blocked: bool) -> None:
    runtime, recorder, ids, _ = _build_runtime(
        hands={1: (SLASH,), 2: (EVADE,), 3: (EVADE,)},
        factions={1: "吴", 2: "魏", 3: "魏"},
        skills={1: (GATE_SKILL,) if blocked else (), 2: (HUJIA,)},
        actions={2: ("assist",), 3: ("physical",)},
        seats=(1, 2, 3),
    )
    runtime.triggers = _book(CaoCao, _GateGeneral)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, ids[1][0], P2))
    decided = [r.player for r in recorder.records if isinstance(r, DecisionRecord)]
    assert runtime.state.hand(P2) == tuple(ids[2])
    if blocked:
        assert outcome.status is BasicUseStatus.DAMAGED and decided == []
        assert runtime.state.hand(P3) == tuple(ids[3])
        assert outcome.response is None
    else:
        assert outcome.status is BasicUseStatus.EVADED and decided == [P2, P3]
        assert outcome.response.logical.provided_by == P3
        assert runtime.state.hand(P3) == ()
    assert runtime.state.invariant_violations() == []


@pytest.mark.parametrize("blocked", [2, 3])
def test_assisted_commit_checks_both_actors_even_inside_an_authorized_invocation(
    blocked: int,
) -> None:
    skills: dict[int, tuple[SkillId, ...]] = {2: (HUJIA,), 3: ()}
    skills[blocked] = (*skills[blocked], NO_ANSWER)
    runtime, recorder, ids, instances = _build_runtime(
        hands={1: (), 2: (), 3: (EVADE,)},
        factions={1: "吴", 2: "魏", 3: "魏"},
        skills=skills,
        actions={},
        seats=(1, 2, 3),
    )
    runtime.triggers = _book(CaoCao, _DelayedGate)
    request = CardRequest(
        player=P2,
        names=frozenset((EVADE,)),
        operation=CardOperation.PLAY,
        prompt="test",
        options_prompt="test",
        label_prefix="test",
        reason="test/evade",
        purpose=ResponsePurpose.EVADE,
        beneficiary=P2,
    )
    action = CommitAssistedCard(
        user=P2,
        provider=P3,
        assist_skill=HUJIA,
        assist_instance=instances[HUJIA],
        assist_spec_index=0,
        request=request,
        name=EVADE,
        materials=(ids[3][0],),
        operation=CardOperation.PLAY,
        reason="test/forced",
        _view_as_context=request.view_as_context,
    )

    async def attempt(_scope: Any) -> None:
        await action.bind(RuleContext(runtime))

    async def program() -> None:
        await runtime.run_committed_invocation_effect(
            skill=HUJIA,
            owner=P2,
            instance=instances[HUJIA],
            counter=None,
            counter_scope="turn",
            run_handler=attempt,
        )

    with pytest.raises(RuleViolation, match="not permitted"):
        drive(runtime, program())
    assert runtime.state.hand(P3) == tuple(ids[3])
    assert not any(
        isinstance(r, EventRecord) and r.timing == "card_committed" for r in recorder.records
    )
    assert runtime.state.invariant_violations() == []
