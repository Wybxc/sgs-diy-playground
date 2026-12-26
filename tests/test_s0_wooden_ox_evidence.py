"""Independent chronology for one treasure passing between two players.

sn=123 (treasure and spear), sn=114 (definite quantity), sn=117 (movement),
sn=120 (visibility and permission), sn=122 (Duel and Snatch).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import combinations

from sgs.contracts.action import CommitCardActionView, SelectCardActionView
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, StateRecord, apply_operations
from sgs.rules.standard_military.equipment import EquipmentCardRules
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import TrickCardRules
from sgs.rules.standard_military.warehouse import TRANSFER_REASON
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_warehouse import (
    DISCARD,
    OTHER,
    P1,
    P2,
    PROCESSING,
    _offers,
    _store,
)


@dataclass(frozen=True)
class Facts:
    charges: tuple[int, ...]
    before: tuple[CardId, ...]
    after: tuple[CardId, ...]
    disclosed: bool
    pairs: frozenset[frozenset[CardId]]
    response: tuple[CardId, ...]
    from_holder: tuple[int | None, ...]
    hp: tuple[int, int]
    stolen: tuple[CardId, ...]
    retained: tuple[CardId, ...]
    discarded: tuple[CardId, ...]
    loss_nested: bool
    clean: bool


def _violations(f: Facts, ids: dict[int, list[CardId]]) -> set[str]:
    # Derive from the authored test deal and script, without any use of an
    # offer generator, ownership predicate, equipment profile or evaluator.
    ox, wine, evade, duel, snatch = ids[1]
    spear, peach = ids[2]
    failures = set()
    if f.charges != (4, 0, 3, 0):
        failures.add("quota")
    if f.before != (wine,) or f.after != (wine, evade) or f.disclosed:
        failures.add("visibility")
    expected = frozenset(frozenset(t) for t in combinations((peach, wine, evade), 2))
    if f.pairs != expected or f.response != (peach, evade) or f.from_holder != (None, 2):
        failures.add("materials")
    if f.hp != (3, 4):
        failures.add("duel")
    if (
        f.stolen != (ox,)
        or f.retained != (spear,)
        or f.discarded != (peach, evade, duel, wine, snatch)
    ):
        failures.add("settlement")
    if not f.loss_nested or not f.clean:
        failures.add("closure")
    return failures


def _respond(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
    if request.context.reason == TRANSFER_REASON:
        # Retain once, then transfer. The count is already public.
        return pick(view.options[observation.players[0].storage[0].count - 1].handle)
    if view.kind == "optional":
        for option in view.children[0].options:
            action = option.action
            if isinstance(action, CommitCardActionView) and {m.name for m in action.materials} == {
                "桃",
                "闪",
            }:
                return Selection("some", items=(pick(option.handle),))
        return Selection("none")
    for option in view.options:
        action = option.action
        if (
            isinstance(action, SelectCardActionView)
            and action.card is not None
            and action.card.name == "木牛流马"
        ):
            return pick(option.handle)
    raise AssertionError(request.context.reason)


def _observe() -> tuple[Facts, dict[int, list[CardId]]]:
    runtime, rules, log, ids = _runtime(
        {1: ("木牛流马", "酒", "闪", "决斗", "顺手牵羊"), 2: ("丈八蛇矛", "桃")},
        policies={p: ScriptedPolicy(_respond) for p in (P1, P2)},
    )
    runtime.observer = build_production_observation
    state = runtime.state
    snapshot = state.snapshot()
    ox, wine, evade, duel, snatch = ids[1]
    spear, _peach = ids[2]
    equip = EquipmentCardRules(runtime)
    enter_play(runtime, 2, 1)
    drive(runtime, equip.use_equip(P2, spear))
    enter_play(runtime, 1, 2)
    drive(runtime, equip.use_equip(P1, ox))
    quota = [len(_offers(rules))]
    _store(rules, wine)
    quota.append(len(_offers(rules)))
    old = build_production_observation(runtime, P1).players[0].storage[0].cards
    outsider = build_production_observation(runtime, P2).players[0].storage[0]
    enter_play(runtime, 1, 3)
    quota.append(len(_offers(rules)))
    _store(rules, evade)
    quota.append(len(_offers(rules)))
    transferred = build_production_observation(runtime, P2).players[1].storage[0].cards
    former = build_production_observation(runtime, P1).players[1].storage[0]
    tricks = TrickCardRules(runtime)
    clash = drive(runtime, tricks.use_duel(P1, duel, P2))
    [slash] = clash.duel_slashes
    drive(runtime, tricks.use_snatch(P1, snatch, P2))
    moves = []
    pairs = []
    for record in log.ordered():
        if isinstance(record, StateRecord):
            apply_operations(snapshot, record.operations)
        elif isinstance(record, DecisionRecord) and record.player == P2:
            for option in record.view.children[0].options:
                action = option.action
                assert isinstance(action, CommitCardActionView) and action.source_equipment == spear
                pairs.append(frozenset(m.id for m in action.materials))
        elif isinstance(record, EventRecord) and record.timing == "cards_moved":
            moves.append(record)
    [payment] = [
        m
        for m in moves
        if m.payload["moves"][0]["card"] == ids[2][1]
        and m.payload["moves"][0]["to_kind"] == "processing"
    ]
    [loss] = [
        m
        for m in moves
        if m.payload["moves"][0]["card"] == ox and m.payload["moves"][0]["to_kind"] == "hand"
    ]
    [cleanup] = [
        m
        for m in moves
        if m.payload["moves"][0]["card"] == wine and m.payload["moves"][0]["to_kind"] == "discard"
    ]
    return Facts(
        tuple(quota),
        tuple(c.id for c in old or ()),
        tuple(c.id for c in transferred or ()),
        outsider.cards is not None
        or outsider.count != 1
        or former.cards is not None
        or former.count != 2,
        frozenset(pairs),
        slash.materials,
        tuple(m.get("from_container_holder") for m in payment.payload["moves"]),
        (state.players[P1].health, state.players[P2].health),
        state.hand(P1),
        state.cards_in(OTHER),
        state.cards_in(DISCARD),
        cleanup.parent == loss.id and loss.seq < cleanup.seq,
        snapshot == state.snapshot()
        and not state.containers
        and not state.hand(P2)
        and not state.equipment_charges
        and not state.cards_in(PROCESSING)
        and not state.invariant_violations()
        and not rules.context.resolutions.stack
        and len(pairs) == len(set(pairs)),
    ), ids


def test_stored_visibility_definite_quantity_and_non_exchange_loss_match_sources() -> None:
    facts, ids = _observe()
    assert _violations(facts, ids) == set()


def test_storage_oracle_rejects_counterfactuals() -> None:
    f, ids = _observe()
    assert not _violations(f, ids)
    for key, bad in (
        ("quota", replace(f, charges=(4, 3, 3, 2))),
        ("visibility", replace(f, disclosed=True)),
        ("visibility", replace(f, after=f.before)),
        ("materials", replace(f, pairs=frozenset())),
        ("materials", replace(f, from_holder=(None, 1))),
        ("duel", replace(f, hp=(4, 3))),
        ("settlement", replace(f, stolen=(*f.stolen, ids[1][1]))),
        ("settlement", replace(f, discarded=f.discarded[:-2] + f.discarded[-1:])),
        ("closure", replace(f, loss_nested=False)),
        ("closure", replace(f, clean=False)),
    ):
        assert _violations(bad, ids) == {key}
