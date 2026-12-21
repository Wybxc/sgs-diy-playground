"""Independent production evidence for the numbered damage-event windows.

Source expectations are derived from ``bahamut-2018.3-16``:

* sn=118 H lists 伤害结算开始前❶/❷, then the ten damage-settlement timings
  (伤害结算开始时❶–❸, 造成伤害时❶/❷, 受到伤害时❶–❸, 造成伤害后,
  受到伤害后), HP deduction, and 伤害结算结束后 (chain trigger);
* sn=118 J and sn=120 footnote 31 determine the final value, bounded HP
  reduction and dying insertion after the received-damage windows;
* sn=123 places 古锭刀 at 造成伤害时❶, 麒麟弓/寒冰剑 at ❷, 藤甲 at 受到伤害时❷
  and 白银狮子's cap at 受到伤害时❸.

The oracle records observed timings, slots, amounts, post-stage health and
decision count without calling production damage helpers to derive expected
values; counterfactual mutations of order, amount, HP boundary and decision
timing are rejected.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.choice import Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    DAMAGE_BEFORE,
    DAMAGE_CAUSED,
    DAMAGE_CAUSED_AFTER,
    DAMAGE_RECEIVED,
    DAMAGE_SETTLED,
    DAMAGE_SETTLEMENT_BEFORE,
    DAMAGE_SETTLEMENT_START,
    BoundPlayer,
    Damage,
    DamageEditor,
    General,
    Skill,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    SLASH,
    BasicUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import (
    P1,
    P2,
    P3,
    P4,
)
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)

OBSERVER_SKILL = SkillId("test.s0-damage-window.observer")
INTERRUPTER_SKILL = SkillId("test.s0-damage-window.interrupter")
GUDING = "古锭刀"
VINE = "藤甲"
SILVER_LION = "白银狮子"
QILIN = "麒麟弓"
HANBING = "寒冰剑"
MOUNT = "赤兔"
PEACH = "桃"


@dataclass(frozen=True, slots=True)
class DamageWindowObservation:
    timing: str
    slot: int | None
    amount: int
    health: int
    decisions: int


_OBSERVED: list[DamageWindowObservation] = []
_DECISIONS: list[tuple[int, str]] = []


def _record(owner: BoundPlayer, event: DamageEditor | Damage) -> None:
    if isinstance(event, DamageEditor):
        proposal = event.proposal
        timing = proposal.stage or "damage.before"
        slot = proposal.slot
        amount = proposal.amount
        health = owner.player(proposal.target).hp
    else:
        timing = event.stage or "damage.after"
        slot = event.slot
        amount = event.amount
        health = event.health_after
        if health is None:
            health = owner.player(event.target).hp
    _OBSERVED.append(DamageWindowObservation(timing, slot, amount, health, len(_DECISIONS)))


class DamageWindowObserver(General):
    id = "test.s0-damage-window.observer.general"
    name = "damage-window-observer"
    faction = "test"
    max_health = 4

    observer = Skill("伤害窗口独立探针", id=OBSERVER_SKILL)

    @observer.trigger(DAMAGE_SETTLEMENT_BEFORE)
    async def on_settlement_before(self: BoundPlayer, event: DamageEditor) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_SETTLEMENT_START)
    async def on_settlement_start(self: BoundPlayer, event: DamageEditor) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_BEFORE)
    async def on_before(self: BoundPlayer, event: DamageEditor) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_CAUSED)
    async def on_caused(self: BoundPlayer, event: DamageEditor) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_RECEIVED)
    async def on_received(self: BoundPlayer, event: DamageEditor) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_CAUSED_AFTER)
    async def on_caused_after(self: BoundPlayer, event: Damage) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_AFTER)
    async def on_after(self: BoundPlayer, event: Damage) -> None:
        _record(self, event)

    @observer.trigger(DAMAGE_SETTLED)
    async def on_settled(self: BoundPlayer, event: Damage) -> None:
        _record(self, event)


class DamageWindowInterrupter(General):
    id = "test.s0-damage-window.interrupter.general"
    name = "damage-window-interrupter"
    faction = "test"
    max_health = 4

    interrupter = Skill("伤害窗口中段致命干预", id=INTERRUPTER_SKILL)

    @interrupter.trigger(
        DAMAGE_CAUSED.where(
            lambda owner, event: bool(
                event.stage == "damage.caused"
                and event.slot == 1
                and event.source == P1
                and event.target == P2
                and event.amount == 1
            )
        )
    )
    async def interrupt(self: BoundPlayer, event: DamageEditor) -> None:
        del event
        await self.commit_skill()
        await self.damage(self.player(P2), 4)


class RecordingPolicy:
    """Answer every offered positive option and record the observer/reason."""

    def __call__(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: Any,
    ) -> Selection:
        _DECISIONS.append((int(observation.observer), request.context.reason))
        if choice.kind == "optional":
            return Selection("none")
        if choice.kind == "options":
            return pick(choice.options[0].handle)
        return Selection("list", items=())


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-damage-window",
            version="1",
            generals=(DamageWindowObserver, DamageWindowInterrupter),
        ),
        digest="9" * 64,
    )
    return RuleBook(registry.resolve())


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(card for card in state.cards_in(DECK) if state.cards[card].name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _move_from_deck_to_hand(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(card for card in state.cards_in(DECK) if state.cards[card].name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


@dataclass(frozen=True, slots=True)
class DamageWindowExpectation:
    sequence: tuple[tuple[str, int | None, int, int, int], ...]


def _violations(
    observed: tuple[DamageWindowObservation, ...],
    expected: DamageWindowExpectation,
) -> set[str]:
    violations: set[str] = set()
    observed_tuples = tuple(
        (item.timing, item.slot, item.amount, item.health, item.decisions) for item in observed
    )
    expected_tuples = expected.sequence
    if tuple((a, b) for a, b, *_ in observed_tuples) != tuple(
        (a, b) for a, b, *_ in expected_tuples
    ):
        violations.add("DW1_STAGE_ORDER")
    if tuple(item[2] for item in observed_tuples) != tuple(item[2] for item in expected_tuples):
        violations.add("DW2_AMOUNTS")
    if tuple(item[3] for item in observed_tuples) != tuple(item[3] for item in expected_tuples):
        violations.add("DW3_HEALTH_BOUNDARY")
    if tuple(item[4] for item in observed_tuples) != tuple(item[4] for item in expected_tuples):
        violations.add("DW4_DECISION_STAGE")
    return violations


def _expect(
    rows: tuple[tuple[str, int | None, int, int, int], ...],
) -> DamageWindowExpectation:
    return DamageWindowExpectation(rows)


def _observe_plain_damage() -> tuple[DamageWindowObservation, ...]:
    _OBSERVED.clear()
    _DECISIONS.clear()
    runtime, rules, _recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3),
        triggers=_book(),
    )
    runtime.grant_skill(P3, OBSERVER_SKILL)
    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 1))
    assert outcome.dealt == 1
    return tuple(_OBSERVED)


def test_plain_damage_emits_all_numbered_windows_around_hp_deduction() -> None:
    observed = _observe_plain_damage()
    expected = _expect(
        (
            ("damage.settlement.before", 1, 1, 4, 0),
            ("damage.settlement.before", 2, 1, 4, 0),
            ("damage.settlement.start", 1, 1, 4, 0),
            ("damage.settlement.start", 2, 1, 4, 0),
            ("damage.settlement.start", 3, 1, 4, 0),
            ("damage.before", None, 1, 4, 0),
            ("damage.caused", 1, 1, 4, 0),
            ("damage.caused", 2, 1, 4, 0),
            ("damage.received", 1, 1, 4, 0),
            ("damage.received", 2, 1, 4, 0),
            ("damage.received", 3, 1, 4, 0),
            ("damage.caused.after", None, 1, 3, 0),
            ("damage.after", None, 1, 3, 0),
            ("damage.settled", None, 1, 3, 0),
        )
    )
    assert _violations(observed, expected) == set()
    swapped = list(observed)
    swapped[7], swapped[8] = swapped[8], swapped[7]
    assert "DW1_STAGE_ORDER" in _violations(tuple(swapped), expected)
    wrong_amount = list(observed)
    wrong_amount[6] = replace(wrong_amount[6], amount=2)
    assert "DW2_AMOUNTS" in _violations(tuple(wrong_amount), expected)
    early_hp = list(observed)
    early_hp[10] = replace(early_hp[10], health=3)
    assert "DW3_HEALTH_BOUNDARY" in _violations(tuple(early_hp), expected)


def _observe_guding_vine() -> tuple[DamageWindowObservation, ...]:
    _OBSERVED.clear()
    _DECISIONS.clear()
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: (FIRE_SLASH,), 2: ()},
        seats=(1, 2, 3),
        triggers=_book(),
    )
    state = runtime.state
    runtime.grant_skill(P3, OBSERVER_SKILL)
    _equip_from_deck(state, P1, GUDING)
    _equip_from_deck(state, P2, VINE)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (2, 3)
    assert outcome.weapon_bonus == 1
    assert state.players[P2].health == 1
    return tuple(_OBSERVED)


def test_guding_and_vine_effects_apply_at_caused_1_and_received_2() -> None:
    observed = _observe_guding_vine()
    expected = _expect(
        (
            ("damage.settlement.before", 1, 1, 4, 0),
            ("damage.settlement.before", 2, 1, 4, 0),
            ("damage.settlement.start", 1, 1, 4, 0),
            ("damage.settlement.start", 2, 1, 4, 0),
            ("damage.settlement.start", 3, 1, 4, 0),
            ("damage.before", None, 1, 4, 0),
            ("damage.caused", 1, 1, 4, 0),
            ("damage.caused", 2, 2, 4, 0),
            ("damage.received", 1, 2, 4, 0),
            ("damage.received", 2, 2, 4, 0),
            ("damage.received", 3, 3, 4, 0),
            ("damage.caused.after", None, 3, 1, 0),
            ("damage.after", None, 3, 1, 0),
            ("damage.settled", None, 3, 1, 0),
        )
    )
    assert _violations(observed, expected) == set()
    wrong = list(observed)
    wrong[7] = replace(wrong[7], amount=1)
    assert "DW2_AMOUNTS" in _violations(tuple(wrong), expected)


def _observe_guding_silver_lion() -> tuple[DamageWindowObservation, ...]:
    _OBSERVED.clear()
    _DECISIONS.clear()
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2, 3),
        triggers=_book(),
    )
    state = runtime.state
    runtime.grant_skill(P3, OBSERVER_SKILL)
    _equip_from_deck(state, P1, GUDING)
    _equip_from_deck(state, P2, SILVER_LION)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None
    assert (outcome.damage.requested, outcome.damage.dealt) == (2, 1)
    assert state.players[P2].health == 3
    return tuple(_OBSERVED)


def test_silver_lion_cap_applies_at_received_3_after_guding_bonus() -> None:
    observed = _observe_guding_silver_lion()
    expected = _expect(
        (
            ("damage.settlement.before", 1, 1, 4, 0),
            ("damage.settlement.before", 2, 1, 4, 0),
            ("damage.settlement.start", 1, 1, 4, 0),
            ("damage.settlement.start", 2, 1, 4, 0),
            ("damage.settlement.start", 3, 1, 4, 0),
            ("damage.before", None, 1, 4, 0),
            ("damage.caused", 1, 1, 4, 0),
            ("damage.caused", 2, 2, 4, 0),
            ("damage.received", 1, 2, 4, 0),
            ("damage.received", 2, 2, 4, 0),
            ("damage.received", 3, 2, 4, 0),
            ("damage.caused.after", None, 1, 3, 0),
            ("damage.after", None, 1, 3, 0),
            ("damage.settled", None, 1, 3, 0),
        )
    )
    assert _violations(observed, expected) == set()


def _observe_qilin_stage() -> tuple[tuple[DamageWindowObservation, ...], CardId]:
    _OBSERVED.clear()
    _DECISIONS.clear()
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: (FIRE_SLASH,), 2: ()},
        seats=(1, 2, 3),
        policies={player: ScriptedPolicy(RecordingPolicy()) for player in (P1, P2, P3)},
        triggers=_book(),
    )
    state = runtime.state
    runtime.grant_skill(P3, OBSERVER_SKILL)
    _equip_from_deck(state, P1, QILIN)
    _equip_from_deck(state, P2, VINE)
    mount = _equip_from_deck(state, P2, MOUNT)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_mount == mount
    assert outcome.damage is not None and outcome.damage.dealt == 2
    assert state.players[P2].health == 2
    assert [reason for _, reason in _DECISIONS] == ["standard_military.weapon/qilin_bow"]
    return tuple(_OBSERVED), mount


def test_qilin_decision_occurs_at_caused_2_before_received_armor_window() -> None:
    observed, _mount = _observe_qilin_stage()
    expected = _expect(
        (
            ("damage.settlement.before", 1, 1, 4, 0),
            ("damage.settlement.before", 2, 1, 4, 0),
            ("damage.settlement.start", 1, 1, 4, 0),
            ("damage.settlement.start", 2, 1, 4, 0),
            ("damage.settlement.start", 3, 1, 4, 0),
            ("damage.before", None, 1, 4, 0),
            ("damage.caused", 1, 1, 4, 0),
            ("damage.caused", 2, 1, 4, 0),
            ("damage.received", 1, 1, 4, 1),
            ("damage.received", 2, 1, 4, 1),
            ("damage.received", 3, 2, 4, 1),
            ("damage.caused.after", None, 2, 2, 1),
            ("damage.after", None, 2, 2, 1),
            ("damage.settled", None, 2, 2, 1),
        )
    )
    assert _violations(observed, expected) == set()
    wrong = list(observed)
    wrong[8] = replace(wrong[8], decisions=0)
    assert "DW4_DECISION_STAGE" in _violations(tuple(wrong), expected)
    wrong_amount = list(observed)
    wrong_amount[7] = replace(wrong_amount[7], amount=2)
    assert "DW2_AMOUNTS" in _violations(tuple(wrong_amount), expected)


def _observe_hanbing_stage() -> tuple[DamageWindowObservation, ...]:
    _OBSERVED.clear()
    _DECISIONS.clear()
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: (SLASH,), 2: (PEACH,)},
        seats=(1, 2, 3),
        policies={player: ScriptedPolicy(RecordingPolicy()) for player in (P1, P2, P3)},
        triggers=_book(),
    )
    state = runtime.state
    runtime.grant_skill(P3, OBSERVER_SKILL)
    _equip_from_deck(state, P1, HANBING)
    lion = _equip_from_deck(state, P2, SILVER_LION)
    runtime.change_health(P2, -1, reason="test setup: wounded target")
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.damage is None and outcome.prevented_by == HANBING
    assert outcome.discarded_cards == (ids[2][0], lion)
    assert outcome.recovery is not None and outcome.recovery.recovered == 1
    assert state.players[P2].health == 4
    assert state.hand(P2) == ()
    assert state.cards_in(DISCARD) == (ids[2][0], lion, ids[1][0])
    assert len(_DECISIONS) == 3
    return tuple(_OBSERVED)


def test_hanbing_prevention_occurs_at_caused_2_after_before_window() -> None:
    observed = _observe_hanbing_stage()
    expected = _expect(
        (
            ("damage.settlement.before", 1, 1, 3, 0),
            ("damage.settlement.before", 2, 1, 3, 0),
            ("damage.settlement.start", 1, 1, 3, 0),
            ("damage.settlement.start", 2, 1, 3, 0),
            ("damage.settlement.start", 3, 1, 3, 0),
            ("damage.before", None, 1, 3, 0),
            ("damage.caused", 1, 1, 3, 0),
            ("damage.caused", 2, 1, 3, 0),
        )
    )
    assert _violations(observed, expected) == set()
    with_received = (*observed, replace(observed[-1], timing="damage.received", slot=1))
    assert "DW1_STAGE_ORDER" in _violations(with_received, expected)


def test_damage_window_oracle_rejects_decision_stage_mutation() -> None:
    observed = (DamageWindowObservation("damage.settlement.before", 1, 1, 4, 0),)
    expected = _expect((("damage.settlement.before", 1, 1, 4, 0),))
    assert _violations(observed, expected) == set()
    assert "DW4_DECISION_STAGE" in _violations((replace(observed[0], decisions=1),), expected)


def test_later_numbered_windows_still_emit_after_nonterminal_target_death() -> None:
    _OBSERVED.clear()
    _DECISIONS.clear()
    runtime, rules, _recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3, 4),
        triggers=_book(),
    )
    state = runtime.state
    runtime.grant_skill(P3, OBSERVER_SKILL)
    runtime.grant_skill(P4, INTERRUPTER_SKILL)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 1))

    assert not state.players[P2].alive
    assert outcome.dealt == 1 and outcome.hp_reduced == 0
    assert outcome.hp_after_resolution == 0 and outcome.dying is None
    outer = tuple(item for item in _OBSERVED if item.amount == 1)
    expected = _expect(
        (
            ("damage.settlement.before", 1, 1, 4, 0),
            ("damage.settlement.before", 2, 1, 4, 0),
            ("damage.settlement.start", 1, 1, 4, 0),
            ("damage.settlement.start", 2, 1, 4, 0),
            ("damage.settlement.start", 3, 1, 4, 0),
            ("damage.before", None, 1, 4, 0),
            ("damage.caused", 1, 1, 4, 0),
            ("damage.caused", 2, 1, 0, 0),
            ("damage.received", 1, 1, 0, 0),
            ("damage.received", 2, 1, 0, 0),
            ("damage.received", 3, 1, 0, 0),
            ("damage.caused.after", None, 1, 0, 0),
            ("damage.after", None, 1, 0, 0),
            ("damage.settled", None, 1, 0, 0),
        )
    )
    assert _violations(outer, expected) == set()
    assert state.invariant_violations() == []
