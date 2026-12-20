"""Independent source-derived evidence for three ordinary trick cards.

sn=122 gives 决斗's target-first alternating Slash plays, 借刀杀人's weapon
requirement and forced Slash-or-transfer effect (with two Slash legality checks),
and 火攻's reveal-then-matching-suit-discard fire damage. The duel Slash plays
are sequential PLAY commitments rather than nested Slash uses.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import FIRE_SLASH, SLASH, THUNDER_SLASH
from sgs.rules.standard_military.equipment import ZHUGE_CROSSBOW
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    DUEL,
    FIRE_ATTACK,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_borrow_sword import (
    BORROW_EVADE_REASON,
    BORROW_SLASH_REASON,
    P1,
    P2,
    P3,
    _equip,
)
from tests.test_standard_military_borrow_sword import _runtime as _borrow_runtime
from tests.test_standard_military_tricks import _responder_runtime as _trick_runtime


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _committed_operations(recorder: MemoryRecorder) -> tuple[tuple[PlayerId, str, str], ...]:
    operations: list[tuple[PlayerId, str, str]] = []
    for event in _events(recorder):
        if event.timing != "card_committed":
            continue
        assert event.actor is not None
        operations.append(
            (event.actor, str(event.payload["name"]), str(event.payload["operation"]))
        )
    return tuple(operations)


def _zone_names(state: GameState, zone: ZoneRef) -> tuple[str, ...]:
    return tuple(state.cards[card].name for card in state.cards_in(zone))


def _damage_facts(recorder: MemoryRecorder) -> tuple[PlayerId, PlayerId, int, str] | None:
    events = [event for event in _events(recorder) if event.timing == "damage.before"]
    if not events:
        return None
    event = events[0]
    assert event.actor is not None and event.targets
    return (
        event.actor,
        event.targets[0],
        int(event.payload["amount"]),
        str(event.payload["nature"]),
    )


def _commit_actor(recorder: MemoryRecorder, event_id: object) -> PlayerId | None:
    return next(
        (
            event.actor
            for event in _events(recorder)
            if event.timing == "card_committed" and event.id == event_id
        ),
        None,
    )


@dataclass(frozen=True, slots=True)
class DuelObservation:
    played_cards: tuple[tuple[PlayerId, str], ...]
    decisions: tuple[PlayerId, ...]
    operations: tuple[tuple[PlayerId, str, str], ...]
    discard_names: tuple[str, ...]
    health: tuple[tuple[PlayerId, int], ...]
    damage_source: PlayerId | None
    damage_target: PlayerId | None
    damage_requested: int | None
    damage_dealt: int | None
    damage_nature: str | None
    nullification_count: int
    pending_effects: int
    open_resolutions: bool
    status: str


def _duel_violations(observation: DuelObservation) -> set[str]:
    # Source-derived: target starts; alternating PLAYs of physical Slash faces;
    # the first participant without a Slash takes one normal damage from the other.
    violations: set[str] = set()
    if observation.played_cards != (
        (P2, SLASH),
        (P1, FIRE_SLASH),
        (P2, THUNDER_SLASH),
    ):
        violations.add("D1_ALTERNATION_AND_START")
    if (
        observation.damage_source != P2
        or observation.damage_target != P1
        or observation.damage_requested != 1
        or observation.damage_dealt != 1
        or observation.damage_nature != "normal"
        or observation.health != ((P1, 3), (P2, 4))
    ):
        violations.add("D2_LOSER_AND_NORMAL_DAMAGE")
    if observation.operations != (
        (P1, DUEL, "use"),
        (P2, SLASH, "play"),
        (P1, FIRE_SLASH, "play"),
        (P2, THUNDER_SLASH, "play"),
    ):
        violations.add("D3_DUEL_USE_AND_SLASH_PLAYS")
    if observation.decisions != (P2, P1, P2):
        violations.add("D4_DECISION_SEQUENCE")
    if observation.discard_names != (SLASH, FIRE_SLASH, THUNDER_SLASH, DUEL):
        violations.add("D5_SEQUENTIAL_DISCARD")
    if observation.nullification_count:
        violations.add("D6_NULLIFICATION_BRANCH")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("D7_LEDGER_CLOSURE")
    if observation.status != "damaged":
        violations.add("D8_RESULT_STATUS")
    return violations


def _observe_duel() -> DuelObservation:
    runtime, rules, recorder, ids, responder = _trick_runtime(
        {1: (DUEL, FIRE_SLASH), 2: (SLASH, THUNDER_SLASH)}
    )
    state = runtime.state
    duel = ids[1][0]
    p1_fire = ids[1][1]
    p2_normal, p2_thunder = ids[2]
    responder.duel_script.extend([(P2, p2_normal), (P1, p1_fire), (P2, p2_thunder)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    damage = outcome.damage
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    damage_event = _damage_facts(recorder)
    return DuelObservation(
        played_cards=tuple(
            (item.player, state.cards[item.card].name) for item in outcome.duel_slashes
        ),
        decisions=tuple(record.player for record in _decisions(recorder)),
        operations=_committed_operations(recorder),
        discard_names=_zone_names(state, ZoneRef(ZoneKind.DISCARD)),
        health=((P1, state.players[P1].health), (P2, state.players[P2].health)),
        damage_source=None if damage_event is None else damage_event[0],
        damage_target=None if damage_event is None else damage_event[1],
        damage_requested=None if damage is None or damage_event is None else damage_event[2],
        damage_dealt=None if damage is None else damage.dealt,
        damage_nature=None if damage_event is None else damage_event[3],
        nullification_count=len(outcome.nullifications),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        status=outcome.status.value,
    )


def test_duel_production_matches_source_alternation_and_damage_oracle() -> None:
    observation = _observe_duel()
    assert _duel_violations(observation) == set(), observation


def test_duel_source_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_duel()
    assert _duel_violations(observation) == set()
    assert "D1_ALTERNATION_AND_START" in _duel_violations(
        replace(
            observation,
            played_cards=((P1, FIRE_SLASH), (P2, SLASH), (P1, FIRE_SLASH)),
        )
    )
    assert "D2_LOSER_AND_NORMAL_DAMAGE" in _duel_violations(
        replace(observation, damage_source=P1, damage_nature="fire")
    )
    assert "D3_DUEL_USE_AND_SLASH_PLAYS" in _duel_violations(
        replace(
            observation,
            operations=(
                (P1, DUEL, "use"),
                (P2, SLASH, "use"),
                (P1, FIRE_SLASH, "play"),
                (P2, THUNDER_SLASH, "play"),
            ),
        )
    )
    assert "D4_DECISION_SEQUENCE" in _duel_violations(
        replace(observation, decisions=(P2, P1, P2, P1))
    )
    assert "D5_SEQUENTIAL_DISCARD" in _duel_violations(
        replace(
            observation,
            discard_names=(FIRE_SLASH, SLASH, THUNDER_SLASH, DUEL),
        )
    )
    assert "D6_NULLIFICATION_BRANCH" in _duel_violations(
        replace(observation, nullification_count=1)
    )
    assert "D7_LEDGER_CLOSURE" in _duel_violations(replace(observation, pending_effects=1))
    assert "D8_RESULT_STATUS" in _duel_violations(replace(observation, status="unavailable"))


@dataclass(frozen=True, slots=True)
class FireAttackObservation:
    user: PlayerId
    target: PlayerId
    source_name: str
    reveal_actor: PlayerId | None
    revealed: CardId | None
    revealed_name: str | None
    revealed_suit: str | None
    revealed_retained_by_target: bool
    discarded: CardId | None
    discarded_name: str | None
    discarded_suit: str | None
    discarded_was_user_initial_hand: bool
    damage_source: PlayerId | None
    damage_target: PlayerId | None
    damage_amount: int | None
    damage_nature: str | None
    damage_hp_after_resolution: int | None
    target_health_after: int
    decisions: tuple[PlayerId, ...]
    discard_names: tuple[str, ...]
    nullification_count: int
    pending_effects: int
    open_resolutions: bool
    status: str


def _fire_attack_violations(observation: FireAttackObservation) -> set[str]:
    violations: set[str] = set()
    if observation.user != P1 or observation.target != P2 or observation.source_name != FIRE_ATTACK:
        violations.add("F1_USE_IDENTITY")
    if (
        observation.reveal_actor != P2
        or observation.revealed is None
        or observation.revealed_name != SLASH
        or observation.revealed_suit != "heart"
        or not observation.revealed_retained_by_target
    ):
        violations.add("F2_TARGET_REVEAL_AND_RETENTION")
    if (
        observation.discarded is None
        or observation.discarded_name != SLASH
        or observation.discarded_suit != observation.revealed_suit
        or not observation.discarded_was_user_initial_hand
    ):
        violations.add("F3_MATCHING_SUIT_USER_PAYMENT")
    if (
        observation.damage_source != P1
        or observation.damage_target != P2
        or observation.damage_amount != 1
        or observation.damage_nature != "fire"
        or observation.damage_hp_after_resolution != 3
        or observation.target_health_after != 3
    ):
        violations.add("F4_FIRE_DAMAGE")
    if observation.decisions != (P2, P1):
        violations.add("F5_TARGET_THEN_USER_DECISIONS")
    if observation.discard_names != (SLASH, FIRE_ATTACK):
        violations.add("F6_PAYMENT_THEN_CARD_DISCARD")
    if observation.nullification_count:
        violations.add("F7_NULLIFICATION_BRANCH")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("F8_LEDGER_CLOSURE")
    if observation.status != "damaged":
        violations.add("F9_RESULT_STATUS")
    return violations


def _observe_fire_attack() -> FireAttackObservation:
    runtime, rules, recorder, ids, responder = _trick_runtime(
        {1: (FIRE_ATTACK, SLASH, "桃"), 2: (SLASH, "桃")}
    )
    state = runtime.state
    fire = ids[1][0]
    initial_user_hand = tuple(ids[1])
    responder.fire_reveal_script.append((P2, 0))
    responder.fire_discard_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P2))

    reveal_event = next(event for event in _events(recorder) if event.timing == "card_revealed")
    revealed = outcome.revealed
    discarded = outcome.discarded
    damage = outcome.damage
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    damage_event = _damage_facts(recorder)
    return FireAttackObservation(
        user=outcome.user,
        target=outcome.targets[0],
        source_name=state.cards[outcome.committed.logical.materials[0]].name,
        reveal_actor=reveal_event.actor,
        revealed=revealed,
        revealed_name=None if revealed is None else state.cards[revealed].name,
        revealed_suit=None if revealed is None else state.cards[revealed].suit,
        revealed_retained_by_target=revealed in state.hand(P2),
        discarded=discarded,
        discarded_name=None if discarded is None else state.cards[discarded].name,
        discarded_suit=None if discarded is None else state.cards[discarded].suit,
        discarded_was_user_initial_hand=discarded in initial_user_hand,
        damage_source=None if damage_event is None else damage_event[0],
        damage_target=None if damage_event is None else damage_event[1],
        damage_amount=None if damage is None or damage_event is None else damage_event[2],
        damage_nature=None if damage_event is None else damage_event[3],
        damage_hp_after_resolution=None if damage is None else damage.hp_after_resolution,
        target_health_after=state.players[P2].health,
        decisions=tuple(record.player for record in _decisions(recorder)),
        discard_names=_zone_names(state, ZoneRef(ZoneKind.DISCARD)),
        nullification_count=len(outcome.nullifications),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        status=outcome.status.value,
    )


def test_fire_attack_production_matches_source_reveal_payment_and_fire_oracle() -> None:
    observation = _observe_fire_attack()
    assert _fire_attack_violations(observation) == set(), observation


def test_fire_attack_source_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_fire_attack()
    assert _fire_attack_violations(observation) == set()
    assert "F1_USE_IDENTITY" in _fire_attack_violations(replace(observation, source_name=SLASH))
    assert "F2_TARGET_REVEAL_AND_RETENTION" in _fire_attack_violations(
        replace(observation, revealed_suit="spade")
    )
    assert "F2_TARGET_REVEAL_AND_RETENTION" in _fire_attack_violations(
        replace(observation, revealed_retained_by_target=False)
    )
    assert "F3_MATCHING_SUIT_USER_PAYMENT" in _fire_attack_violations(
        replace(observation, discarded_suit="spade")
    )
    assert "F3_MATCHING_SUIT_USER_PAYMENT" in _fire_attack_violations(
        replace(observation, discarded_was_user_initial_hand=False)
    )
    assert "F4_FIRE_DAMAGE" in _fire_attack_violations(
        replace(observation, damage_source=P2, damage_nature="normal")
    )
    assert "F5_TARGET_THEN_USER_DECISIONS" in _fire_attack_violations(
        replace(observation, decisions=(P1, P2))
    )
    assert "F6_PAYMENT_THEN_CARD_DISCARD" in _fire_attack_violations(
        replace(observation, discard_names=(FIRE_ATTACK, SLASH))
    )
    assert "F7_NULLIFICATION_BRANCH" in _fire_attack_violations(
        replace(observation, nullification_count=1)
    )
    assert "F8_LEDGER_CLOSURE" in _fire_attack_violations(
        replace(observation, open_resolutions=True)
    )
    assert "F9_RESULT_STATUS" in _fire_attack_violations(replace(observation, status="unavailable"))


@dataclass(frozen=True, slots=True)
class BorrowObservation:
    source_name: str
    user: PlayerId
    target: PlayerId
    victim: PlayerId
    weapon: CardId
    target_initially_armed: bool
    victim_initially_in_range: bool
    weapon_zone_kind: str | None
    weapon_zone_owner: PlayerId | None
    slash_attacker: PlayerId | None
    slash_victim: PlayerId | None
    slash_card_name: str | None
    slash_operation: str | None
    slash_evaded: bool | None
    evade_actor: PlayerId | None
    evade_card_name: str | None
    evade_operation: str | None
    damage: tuple[PlayerId, PlayerId, int, str] | None
    operations: tuple[tuple[PlayerId, str, str], ...]
    decisions: tuple[tuple[PlayerId, str], ...]
    user_hand_names: tuple[str, ...]
    target_hand_names: tuple[str, ...]
    target_equipment_names: tuple[str, ...]
    discard_names: tuple[str, ...]
    pending_effects: int
    open_resolutions: bool
    status: str


def _borrow_violations(observation: BorrowObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.source_name != BORROW_SWORD
        or observation.user != P1
        or observation.target != P2
        or observation.victim != P3
        or not observation.target_initially_armed
        or not observation.victim_initially_in_range
    ):
        violations.add("B1_TARGET_AND_VICTIM_SETUP")
    is_slash_branch = observation.slash_attacker is not None
    if is_slash_branch:
        if (
            observation.weapon_zone_kind != "equipment"
            or observation.weapon_zone_owner != P2
            or observation.target_equipment_names != (ZHUGE_CROSSBOW,)
            or observation.slash_attacker != P2
            or observation.slash_victim != P3
            or observation.slash_card_name != SLASH
            or observation.slash_evaded is not True
            or observation.evade_actor != P3
            or observation.evade_card_name != "闪"
            or observation.evade_operation != "play"
        ):
            violations.add("B2_FORCED_SLASH_AND_WEAPON_RETENTION")
        if observation.damage is not None:
            violations.add("B3_EVADED_NO_DAMAGE")
        if observation.slash_operation != "use" or observation.operations != (
            (P1, BORROW_SWORD, "use"),
            (P2, SLASH, "use"),
            (P3, "闪", "play"),
        ):
            violations.add("B4_SLASH_FORCED_USE_ATTRIBUTION")
        if observation.decisions != (
            (P2, BORROW_SLASH_REASON),
            (P3, BORROW_EVADE_REASON),
        ):
            violations.add("B5_SLASH_DECISIONS")
        if observation.discard_names != ("闪", SLASH, BORROW_SWORD):
            violations.add("B6_SLASH_DISCARD_ORDER")
        if observation.user_hand_names or observation.target_hand_names:
            violations.add("B7_SLASH_HANDS")
    else:
        if (
            observation.weapon_zone_kind != "hand"
            or observation.weapon_zone_owner != P1
            or observation.user_hand_names != (ZHUGE_CROSSBOW,)
            or observation.target_equipment_names != ()
            or observation.target_hand_names != (SLASH,)
            or observation.slash_operation is not None
            or observation.slash_evaded is not None
            or observation.evade_actor is not None
            or observation.damage is not None
        ):
            violations.add("B8_DECLINE_WEAPON_TRANSFER")
        if observation.operations != ((P1, BORROW_SWORD, "use"),):
            violations.add("B9_DECLINE_NO_SLASH_OPERATION")
        if observation.decisions != ((P2, BORROW_SLASH_REASON),):
            violations.add("B10_DECLINE_DECISION")
        if observation.discard_names != (BORROW_SWORD,):
            violations.add("B11_DECLINE_DISCARD")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("B12_LEDGER_CLOSURE")
    if observation.status != "resolved":
        violations.add("B13_RESULT_STATUS")
    return violations


def _observe_borrow(declines: bool) -> BorrowObservation:
    hands: dict[int, tuple[str, ...]] = (
        {1: (BORROW_SWORD,), 2: (SLASH,)}
        if declines
        else {1: (BORROW_SWORD,), 2: (SLASH,), 3: ("闪",)}
    )
    runtime, rules, recorder, ids, responder = _borrow_runtime(hands)
    state = runtime.state
    borrow = ids[1][0]
    slash = ids[2][0]
    weapon = _equip(state, P2, ZHUGE_CROSSBOW)
    target_initially_armed = weapon in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
    victim_initially_in_range = rules.context.queries.distance(P2, P3) <= (
        rules.context.queries.attack_range(P2)
    )
    responder.slash_script.append((P2, None if declines else slash))
    if not declines:
        responder.evade_script.append((P3, ids[3][0]))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    evade = None if forced is None else forced.evade
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    weapon_zone = state.locations.get(weapon)
    forced_damage = None if forced is None or forced.damage is None else _damage_facts(recorder)
    return BorrowObservation(
        source_name=state.cards[borrow].name,
        user=outcome.user,
        target=outcome.targets[0],
        victim=outcome.victim,
        weapon=weapon,
        target_initially_armed=target_initially_armed,
        victim_initially_in_range=victim_initially_in_range,
        weapon_zone_kind=None if weapon_zone is None else weapon_zone.kind.value,
        weapon_zone_owner=None if weapon_zone is None else weapon_zone.owner,
        slash_attacker=None if forced is None else forced.attacker,
        slash_victim=None if forced is None else forced.victim,
        slash_card_name=(
            None
            if forced is None
            else " ".join(state.cards[card].name for card in forced.committed.logical.materials)
        ),
        slash_operation=None if forced is None else forced.committed.logical.operation.value,
        slash_evaded=None if forced is None else forced.evaded,
        evade_actor=(None if evade is None else _commit_actor(recorder, evade.event_id)),
        evade_card_name=(
            None
            if evade is None
            else " ".join(state.cards[card].name for card in evade.logical.materials)
        ),
        evade_operation=None if evade is None else evade.logical.operation.value,
        damage=forced_damage,
        operations=_committed_operations(recorder),
        decisions=tuple((record.player, record.context) for record in _decisions(recorder)),
        user_hand_names=_zone_names(state, ZoneRef(ZoneKind.HAND, P1)),
        target_hand_names=_zone_names(state, ZoneRef(ZoneKind.HAND, P2)),
        target_equipment_names=_zone_names(state, ZoneRef(ZoneKind.EQUIPMENT, P2)),
        discard_names=_zone_names(state, ZoneRef(ZoneKind.DISCARD)),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        status=outcome.status.value,
    )


def test_borrow_sword_production_matches_source_slash_and_yield_oracles() -> None:
    used = _observe_borrow(declines=False)
    declined = _observe_borrow(declines=True)
    assert _borrow_violations(used) == set(), used
    assert _borrow_violations(declined) == set(), declined


def test_borrow_sword_source_oracle_rejects_counterfactual_mutations() -> None:
    used = _observe_borrow(declines=False)
    declined = _observe_borrow(declines=True)
    assert _borrow_violations(used) == set()
    assert _borrow_violations(declined) == set()
    assert "B2_FORCED_SLASH_AND_WEAPON_RETENTION" in _borrow_violations(
        replace(used, weapon_zone_owner=P1)
    )
    assert "B3_EVADED_NO_DAMAGE" in _borrow_violations(replace(used, damage=(P2, P3, 1, "normal")))
    assert "B4_SLASH_FORCED_USE_ATTRIBUTION" in _borrow_violations(
        replace(used, slash_operation="play")
    )
    assert "B5_SLASH_DECISIONS" in _borrow_violations(
        replace(used, decisions=((P3, BORROW_EVADE_REASON),))
    )
    assert "B6_SLASH_DISCARD_ORDER" in _borrow_violations(
        replace(used, discard_names=(SLASH, "闪", BORROW_SWORD))
    )
    assert "B8_DECLINE_WEAPON_TRANSFER" in _borrow_violations(
        replace(declined, weapon_zone_owner=P2)
    )
    assert "B9_DECLINE_NO_SLASH_OPERATION" in _borrow_violations(
        replace(
            declined,
            operations=(
                (P1, BORROW_SWORD, "use"),
                (P2, SLASH, "use"),
            ),
        )
    )
    assert "B10_DECLINE_DECISION" in _borrow_violations(replace(declined, decisions=()))
    assert "B12_LEDGER_CLOSURE" in _borrow_violations(replace(used, pending_effects=1))
    assert "B13_RESULT_STATUS" in _borrow_violations(replace(declined, status="unavailable"))
