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
from sgs.rules.authoring import (
    CARD_TARGET,
    CARD_TARGET_SPECIFIED,
    CARD_USE_DECLARED,
    BoundPlayer,
    General,
    Skill,
)
from sgs.rules.domain import (
    CARD_USE_OPENED,
    HEALTH_CHANGED,
    CardUseOpened,
    HealthChange,
    UsePermission,
    UseWaiver,
    rule_effect_ledger,
)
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


def test_fan_conversion_precedes_opened_use_and_survives_weapon_removal() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,)}, triggers=_book(WindowProbe))
    state = runtime.state
    _equip(state, P1, "朱雀羽扇")
    _equip(state, P2, "藤甲")
    runtime.grant_skill(P1, REMOVE)
    enter_play(runtime)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert result.nature_changed_by == "朱雀羽扇"
    assert result.damage and result.damage.dealt == 2
    assert result.committed.logical.name == SLASH
    assert result.use.logical.name == result.use.logical.face.name == "火杀"
    assert result.use.logical.materials == result.committed.logical.materials == (ids[1][0],)
    assert result.use.logical.face.suit == result.committed.logical.face.suit
    assert rules.context.card_uses.use_for_commit(result.committed.event_id) == result.use
    assert rules.context.used_in_phase(P1, SLASH) == 1
    assert rules.context.used_in_phase(P1, "火杀") == 0
    records = recorder.ordered()
    (prompt,) = [
        r for r in records if isinstance(r, DecisionRecord) and r.context.endswith("zhuque_fan")
    ]
    windows = {
        r.timing: r
        for r in records
        if isinstance(r, EventRecord)
        and r.timing
        in {
            "card_committed",
            "card_use.declared",
            "card_use.opened",
            "card.target_specified",
            "card.target",
        }
    }
    assert windows["card_committed"].payload["name"] == SLASH
    assert windows["card_use.declared"].seq < prompt.seq < windows["card_use.opened"].seq
    for timing in ("card_use.opened", "card.target_specified", "card.target"):
        assert windows[timing].payload["name"] == "火杀"
        assert windows[timing].payload["card_use"] == int(result.use.id)
    assert not state.invariant_violations()


def test_declaration_skill_can_remove_fan_before_equipment_opportunity() -> None:
    skill = SkillId("test.declaration.remove")

    class RemoveFan(General):
        id = "test.declaration"
        name = "声明后探针"
        faction = "test"
        max_health = 4
        remove = Skill("停扇", id=skill)

        @remove.trigger(CARD_USE_DECLARED.where(lambda owner, fact: fact.user == owner.id))
        async def act(self: BoundPlayer, fact: CardUseOpened) -> None:
            if fact.name == SLASH and self.equipment:
                await self.commit_skill()
                await self.discard_cards(self.equipment)

    runtime, rules, recorder, ids = _runtime({1: (SLASH,)}, triggers=_book(RemoveFan))
    _equip(runtime.state, P1, "朱雀羽扇")
    _equip(runtime.state, P2, "藤甲")
    runtime.grant_skill(P1, skill)
    enter_play(runtime)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert result.status == BasicUseStatus.INVALIDATED
    assert result.use.logical == result.committed.logical
    assert not any(isinstance(r, DecisionRecord) for r in recorder.ordered())
    assert not runtime.state.invariant_violations()


def test_bound_author_receives_decoded_use_and_health_facts_in_a_real_slash() -> None:
    skill = SkillId("test.typed.author")
    seen: list[tuple[str, int]] = []

    class Typed(General):
        id = "test.typed-general"
        name = "用牌与体力变化探针"
        faction = "test"
        max_health = 4
        record = Skill("观察", id=skill)

        @record.trigger(CARD_USE_OPENED.where(lambda owner, fact: fact.user == owner.id))
        async def opened(self: BoundPlayer, fact: CardUseOpened) -> None:
            assert isinstance(fact, CardUseOpened)
            await self.commit_skill()
            seen.append((fact.name, int(fact.card_use)))

        @record.trigger(HEALTH_CHANGED.where(lambda owner, fact: fact.target != owner.id))
        async def change(self: BoundPlayer, fact: HealthChange) -> None:
            assert isinstance(fact, HealthChange)
            await self.commit_skill()
            seen.append(("delta", fact.health_delta))

    runtime, rules, _, ids = _runtime({1: (SLASH,)}, triggers=_book(Typed))
    _equip(runtime.state, P1, "朱雀羽扇")
    runtime.grant_skill(P1, skill)
    enter_play(runtime)
    use = drive(runtime, rules.use_slash(P1, ids[1][0], P2)).use
    assert seen == [("火杀", int(use.id)), ("delta", -1)]
