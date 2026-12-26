"""sn=112 I.2 + sn=117 (7)/(8) + sn=123, using transferred and inserted effects.

Treat seat order, skill-before-equipment for one owner, and all specified-before-
recipient windows as separate hypotheses. A later loss cannot retract an applied
disable, while an earlier loss removes the opportunity itself.
"""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord, RuleEffectRecord
from sgs.rules.authoring import CARD_TARGET, CARD_TARGET_SPECIFIED, BoundPlayer, General, Skill
from sgs.rules.domain import UsePermission, UseWaiver, rule_effect_ledger
from sgs.rules.standard_military.basic import SLASH, BasicUseStatus
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_s0_reference_weapon_evidence import QINGGANG, RENWANG, SILVER_LION, _equip, _give
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_modifier_composition import _book

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
REMOVE = SkillId("test.specified.remove")
RECEIVE = SkillId("test.specified.receive")
CHECK_HAND = SkillId("test.specified.hand")


def _slash(owner: BoundPlayer, event: Any) -> bool:
    return event.payload.get("name") == SLASH


class WindowProbe(General):
    id = "test.window-probe"
    name = "时机探针"
    faction = "test"
    max_health = 4
    early = Skill("移除武器", id=REMOVE)
    late = Skill("移除装备", id=RECEIVE)
    empty = Skill("空手检查", id=CHECK_HAND)

    @early.trigger(CARD_TARGET_SPECIFIED.where(_slash), priority=-100)
    async def remove(self: BoundPlayer, event: Any) -> None:
        attacker = self.player(P1)
        if attacker.equipment:
            await self.commit_skill()
            await attacker.discard_cards(attacker.equipment)

    @late.trigger(CARD_TARGET.where(_slash))
    async def discard_after(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        attacker = self.player(P1)
        await attacker.discard_cards(attacker.equipment)
        await self.discard_cards(self.equipment)

    @empty.trigger(CARD_TARGET.where(_slash))
    async def observe(self: BoundPlayer, event: Any) -> None:
        if not self.hand:
            await self.commit_skill()
            await self.draw(1, message="目标后已经空手")


@pytest.mark.parametrize(
    ("current", "remover", "disabled"),
    [(P1, P1, False), (P1, P2, True), (P3, P3, False), (P3, P2, True)],
)
def test_weapon_checks_its_slot_between_owner_and_later_seat(
    current: PlayerId, remover: PlayerId, disabled: bool
) -> None:
    runtime, rules, recorder, _ = _runtime({}, seats=(1, 2, 3), triggers=_book(WindowProbe))
    state = runtime.state
    slash = _give(state, P1, SLASH, red=False)
    _equip(state, P1, QINGGANG)
    _equip(state, P2, RENWANG)
    runtime.grant_skill(remover, REMOVE)
    enter_play(runtime, int(current), 1)
    # A forced use outside P1's turn controls the timing anchor. It does
    # not waive range, equipment availability, targets or any response.
    request = UseCardRequest(
        P1,
        SLASH,
        targets=(P2,),
        materials=(slash,),
        permission=UsePermission(frozenset({UseWaiver.PLAY_PHASE})),
    )
    result = drive(runtime, use_card(rules, request)).outcome
    assert result.status == (BasicUseStatus.DAMAGED if disabled else BasicUseStatus.INVALIDATED)
    assert state.players[P2].health == (3 if disabled else 4)
    effects = [r for r in recorder.ordered() if isinstance(r, RuleEffectRecord)]
    assert [r.action for r in effects] == (["applied", "revoked"] if disabled else [])
    assert not rule_effect_ledger(runtime).active
    assert not state.invariant_violations()


def test_disabled_lion_cannot_heal_at_recipient_window_even_after_weapon_loss() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,)}, triggers=_book(WindowProbe))
    state = runtime.state
    state.players[P2].health = 3
    _equip(state, P1, QINGGANG)
    _equip(state, P2, SILVER_LION)
    runtime.grant_skill(P2, RECEIVE)
    enter_play(runtime)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status == BasicUseStatus.DAMAGED
    assert state.players[P2].health == 2
    records = recorder.ordered()
    applied, revoked = [r for r in records if isinstance(r, RuleEffectRecord)]
    target = next(r for r in records if isinstance(r, EventRecord) and r.timing == "card.target")
    assert applied.seq < target.seq < revoked.seq
    assert applied.correlation_effect == revoked.correlation_effect == outcome.effects[0].id
    assert not rule_effect_ledger(runtime).active
    assert not state.invariant_violations()


def test_cixiong_discard_already_visible_to_recipient_trigger() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ("桃",)}, triggers=_book(WindowProbe))
    state = runtime.state
    state.players[P1].gender, state.players[P2].gender = "male", "female"
    _equip(state, P1, "雌雄双股剑")
    runtime.grant_skill(P2, CHECK_HAND)
    enter_play(runtime)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert result.cixiong_swords and result.cixiong_swords.discarded == ids[2][0]
    records = recorder.ordered()
    discard = next(
        r
        for r in records
        if isinstance(r, DecisionRecord) and r.context.endswith("cixiong_swords_discard")
    )
    recipient = next(r for r in records if isinstance(r, EventRecord) and r.timing == "card.target")
    draw = next(r for r in records if isinstance(r, EventRecord) and "目标后已经空手" in r.summary)
    assert discard.seq < recipient.seq < draw.seq
    assert not state.invariant_violations()
