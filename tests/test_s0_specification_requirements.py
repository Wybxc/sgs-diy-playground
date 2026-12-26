"""sn=127、sn=112 and sn=117: apply user requirements at each actual opportunity."""

from __future__ import annotations

from typing import Any

import pytest

from generals.lv_bu import WUSHUANG
from sgs.contracts.ids import CardEffectId, CardUseId, SkillId
from sgs.contracts.trace import InvocationRecord, RuleEffectRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import CARD_TARGET, CARD_TARGET_SPECIFIED, BoundPlayer, General, Skill
from sgs.rules.domain import RuleViolation, rule_effect_ledger
from sgs.rules.sdk import ContentError, ModifierOp, ModifierSpec, OncePerTurn, TriggerActivation
from sgs.rules.standard_military.basic import EVADE, SLASH
from sgs.rules.standard_military.tricks import DUEL, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_wushuang_rules import P1, P2, P3, _runtime

PROBE = SkillId("test.specify.membership")


def _change(*, add: bool, priority: int) -> type[General]:
    class Change(General):
        id = "test.specify"
        name = "指定时机探针"
        faction = "test"
        max_health = 4

        change = Skill("增减", id=PROBE)

        @change.trigger(
            CARD_TARGET_SPECIFIED.where(
                lambda owner, event: event.actor == P1 and event.payload.get("order") == 0
            ),
            priority=priority,
        )
        async def act(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            if add:
                await self.player(P1).grant_skill(WUSHUANG)
            else:
                await self.player(P1).revoke_skill(1, message="指定窗口失去授予")

    return Change


@pytest.mark.parametrize(
    ("add", "priority", "required"),
    [(False, 5, 1), (False, -5, 2), (True, 5, 2)],
)
@pytest.mark.parametrize("card", [SLASH, DUEL])
def test_user_requirement_is_applied_at_its_actual_specification_opportunity(
    card: str, add: bool, priority: int, required: int
) -> None:
    response = SLASH if card == DUEL else EVADE
    runtime, rules, recorder, ids = _runtime(
        {1: (card,), 2: (response, response)},
        extra_generals=(_change(add=add, priority=priority),),
    )
    if add:
        runtime.revoke_skill(P1, 1, reason="start without the skill")
    runtime.grant_skill(P1, PROBE)
    enter_play(runtime)
    if card == DUEL:
        result = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
        assert [item.player for item in result.duel_slashes] == [P2] * required
    else:
        result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
        assert result.evade_requirement == required
    assert len(runtime.state.hand(P2)) == 2 - required
    assert runtime.state.invariant_violations() == []
    order = [
        r.skill
        for r in recorder.ordered()
        if isinstance(r, InvocationRecord) and r.status == "committed"
    ]
    assert order == ([PROBE, WUSHUANG] if add else [WUSHUANG, PROBE] if required == 2 else [PROBE])
    records = [r for r in recorder.ordered() if isinstance(r, RuleEffectRecord)]
    assert [r.action for r in records] == (["applied", "revoked"] if required == 2 else [])
    if records:
        assert records[0].rule_effect_id == records[1].rule_effect_id
        if card == DUEL:
            assert records[0].correlation_use == result.use.id
        else:
            assert records[0].correlation_effect == result.effects[0].id
    assert not rule_effect_ledger(runtime).active


def test_specifying_the_first_entry_does_not_already_modify_the_second_one() -> None:
    # A later seat removes the source grant after the first target was specified.
    # Its applied requirement remains. The second entry has no opportunity.
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE, EVADE), 3: (EVADE, EVADE)},
        seats=(1, 2, 3),
        extra_generals=(_change(add=False, priority=10),),
    )
    runtime.grant_skill(P2, PROBE)
    state = runtime.state
    weapon = next(
        c for c in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[c].name == "方天画戟"
    )
    state.move_cards((weapon,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    enter_play(runtime)
    result = drive(runtime, rules.use_slash_targets(P1, ids[1][0], (P2, P3)))
    assert [r.evade_requirement for r in result.results] == [2, 1]
    assert not state.hand(P2) and len(state.hand(P3)) == 1
    assert state.players[P2].health == state.players[P3].health == 4
    effects = [r for r in recorder.ordered() if isinstance(r, RuleEffectRecord)]
    assert [r.correlation_effect for r in effects] == [result.effects[0].id] * 2
    assert [r.action for r in effects] == ["applied", "revoked"]
    assert not rule_effect_ledger(runtime).active
    assert state.invariant_violations() == []


def test_projection_is_not_an_effect_and_a_finished_effect_id_cannot_be_reused() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, EVADE)})
    enter_play(runtime)
    query = rules.context.queries
    assert query.slash_evade_count(P1) == query.duel_slash_count(P1) == 2
    assert query.slash_evade_count(P1, card_use=CardUseId(1)) == 1
    assert query.duel_slash_count(P1, card_use=CardUseId(1)) == 1
    assert not rule_effect_ledger(runtime).active
    assert not [r for r in recorder.ordered() if isinstance(r, InvocationRecord | RuleEffectRecord)]
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    before, n = runtime.state.snapshot(), len(recorder.records)
    for use, effect in [
        (result.use.id, result.effects[0].id),
        (result.use.id, CardEffectId(999)),
        (CardUseId(999), result.effects[0].id),
        (None, result.effects[0].id),
    ]:
        with pytest.raises(RuleViolation):
            query.slash_evade_count(P1, card_use=use, card_effect=effect)
    assert runtime.state.snapshot() == before and len(recorder.records) == n


def test_optional_and_limited_triggers_cannot_supply_unconditional_projections() -> None:
    skill = Skill("条件投影")
    preview = ModifierSpec("slash_evade_count", 0, 0, ModifierOp.SET, 2)
    with pytest.raises(ContentError, match="preview_modifier"):
        skill.trigger(CARD_TARGET_SPECIFIED, preview_modifier=preview)
    with pytest.raises(ContentError, match="preview_modifier"):
        skill.trigger(
            CARD_TARGET_SPECIFIED,
            activation=TriggerActivation.MANDATORY,
            limit=OncePerTurn(),
            preview_modifier=preview,
        )


def test_applied_slash_requirement_survives_the_users_death_in_a_later_window() -> None:
    class Leave(General):
        id = "test.specify.leave"
        name = "死亡时点"
        faction = "test"
        max_health = 4

        probe = Skill("离场", id=PROBE)

        @probe.trigger(CARD_TARGET.where(lambda owner, event: event.actor == owner.id))
        async def act(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.lose_health(4)

    runtime, rules, _, ids = _runtime(
        {1: (SLASH,), 2: (EVADE, EVADE), 3: ()},
        seats=(1, 2, 3),
        extra_generals=(Leave,),
    )
    runtime.grant_skill(P1, PROBE)
    enter_play(runtime)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert not runtime.state.players[P1].alive
    assert result.evade_requirement == 2
    assert not runtime.state.hand(P2)
    assert not rule_effect_ledger(runtime).active
    assert runtime.state.invariant_violations() == []
