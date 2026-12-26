"""Named placements through the production interpreter, never rule re-evaluation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord, StateRecord, apply_operations
from sgs.engine.state import GeneralPlacement, GrantSource, IllegalMoveError, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, InvocationClosedError, Skill, add_mark
from sgs.rules.domain import RuleContext, RuleEffectEvent, RuleEffectUntil, RuleViolation
from sgs.rules.sdk import RuleBook
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trigger_limits import _bundle

A, B = PlayerId(1), PlayerId(2)
ON = ZoneRef(ZoneKind.GENERAL, A)
NEXT = ZoneRef(ZoneKind.BESIDE, B)
DISCARD = ZoneRef(ZoneKind.DISCARD)
STORE = SkillId("probe.seals.store")
REDEEM = SkillId("probe.seals.redeem")
TEMP = SkillId("probe.seals.lend")
STAMP = "probe.store"
REDEEM_WINDOW = "probe.take"
LEND = "probe.lend"
DUE = "probe.due"


def _table(*, second: bool = True, fail: bool = False):
    saved: list[BoundPlayer] = []

    class SealKeeper(General):
        id = "probe.seals"
        name = "印吏"
        faction = "test"
        max_health = 4

        store = Skill("封存", id=STORE)
        redeem = Skill("取印", id=REDEEM)
        lend = Skill("借印", id=TEMP)

        @store.trigger(STAMP)
        async def seal(self: BoundPlayer, event: Any) -> None:
            saved.append(self)
            card, next_card = self.hand[:2]
            action = self.place_general_cards(card, label="印", face_down=True)
            assert action.available()
            assert "cards" not in dict(action.describe().parameters)
            if not fail:
                await self.commit_skill()
            await action
            assert not action.available()
            await self.player(B).place_general_cards(
                next_card, label="印", beside=True, face_down=True
            )
            await add_mark(self.player(B), "印数", 1, namespace="probe")

        @redeem.trigger(REDEEM_WINDOW)
        async def redeem_one(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            # Read a designation made by another skill, including both instances.
            first, other = self.general_cards("印")
            assert not self.general_cards("不存在")
            assert self.player(B).general_cards("印", beside=True)
            stale = self.discard_general_cards(first, label="印")
            assert not self.take_general_cards(first, label="别名").available()
            assert not self.take_general_cards(first, label="印", beside=True).available()
            await self.take_general_cards(first, label="印")
            assert not stale.available()
            with pytest.raises(RuleViolation, match="no longer available"):
                await stale
            assert self.general_cards("印") == (other,)
            await self.discard_general_cards(other, label="印")
            await self.place_general_cards(first, label="信")
            assert not stale.available()

        @lend.trigger(LEND)
        async def lend_two(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            for _ in range(2):
                await self.grant_skill(STORE, until=RuleEffectUntil(DUE, subject=A))

    runtime, _, log, cards = _runtime(
        {1: ("杀", "桃", "闪", "酒", "决斗", "南蛮入侵"), 2: ("杀",)},
        triggers=RuleBook(_bundle(SealKeeper)),
    )
    runtime.set_phase_context(1, A, "play")
    runtime.grant_skill(A, REDEEM)
    runtime.grant_skill(A, TEMP)
    if second:
        runtime.grant_skill(A, STORE)
        runtime.grant_skill(A, STORE)
    return runtime, log, cards[1], saved


def _trigger(runtime: Any, timing: str = STAMP) -> None:
    drive(runtime, runtime.dispatch(timing, actor=A, targets=(A,), summary="seal probe"))


def _events(log: Any) -> list[EventRecord]:
    return [
        item
        for item in log.ordered()
        if isinstance(item, EventRecord) and item.timing == "cards_moved"
    ]


def test_only_holder_sees_closed_faces_and_name_ends_on_exit() -> None:
    runtime, log, (first, next_card, other, adjacent, *_), saved = _table()
    state = runtime.state
    initial = state.snapshot()
    start = len(log.records)
    _trigger(runtime)
    assert state.cards_in(ON) == (first, other)
    assert state.cards_in(NEXT) == (next_card, adjacent)
    for observer in [A, B]:
        view = build_production_observation(runtime, observer)
        own, neighbor = view.players
        assert [c.card.id if c.card else None for c in own.on_general] == (
            [first, other] if observer == A else [None, None]
        )
        assert [c.card.id if c.card else None for c in neighbor.beside_general] == (
            [next_card, adjacent] if observer == B else [None, None]
        )
        assert all(
            c.label == "印" and c.face_down for c in (*own.on_general, *neighbor.beside_general)
        )
        assert not any(h.kind == "cards_moved" for h in view.public_events)
        assert (own.hand_count, neighbor.hand_count) == (2, 1)
    with pytest.raises(InvocationClosedError):
        saved[0].general_cards()
    _trigger(runtime, REDEEM_WINDOW)
    assert state.cards_in(ON) == (first,)
    assert state.general_placements[first].label == "信"
    assert state.general_placements[first].source.skill == REDEEM
    assert other not in state.general_placements and state.location_of(other) == DISCARD
    (shown,) = build_production_observation(runtime, B).players[0].on_general
    assert shown.card and shown.card.id == first and not shown.face_down
    moves = [move for e in _events(log) for move in e.payload["moves"] if move["card"] == first]
    assert [m.get("to_general", {}).get("label") for m in moves] == ["印", None, "信"]
    assert moves[1]["from_general"] == moves[0]["to_general"]
    observed = deepcopy(initial)
    for item in log.records[start:]:
        if isinstance(item, StateRecord):
            apply_operations(observed, item.operations)
    assert observed == state.snapshot()
    assert not state.invariant_violations()


def test_live_material_provenance_and_commit_are_required_without_partial_writes() -> None:
    runtime, log, (card, other, *_), _ = _table(fail=True)
    state = runtime.state
    before = state.snapshot()
    with pytest.raises(RuleViolation, match="commit"):
        _trigger(runtime)
    assert not _events(log)
    placement = GeneralPlacement(GrantSource(A, STORE, 3))
    for destination, metadata, ids in [
        (ON, None, (card,)),
        (DISCARD, placement, (card,)),
        (ON, replace(placement, source=GrantSource(A, STORE, 1)), (card,)),
        (ON, placement, (card, other, CardId(999))),
    ]:
        with pytest.raises(IllegalMoveError):
            state.move_cards(ids, destination, general=metadata)
    assert state.snapshot() == before


@dataclass(frozen=True)
class Removal:
    on_general: tuple[CardId, ...]
    beside: tuple[CardId, ...]
    discarded: tuple[CardId, ...]
    remaining_marks: int
    before_notice: bool
    notified: int


def _violations(result: Removal, cards: list[CardId]) -> set[str]:
    # Independently predict from the first and second invocation's hand order.
    one, two, three, four = cards[:4]
    return {
        name
        for name, valid in (
            ("same-name", result.on_general == (three,)),
            ("beside", result.beside == (two, four)),
            ("disposal", result.discarded == (one,)),
            ("marks", result.remaining_marks == 1),
            ("order", result.before_notice and result.notified == 1),
        )
        if not valid
    }


def test_grant_loss_discards_only_its_own_placements_before_move_listeners() -> None:
    runtime, log, cards, _ = _table()
    state = runtime.state
    _trigger(runtime)
    source = state.general_placements[cards[0]].source
    assert source != state.general_placements[cards[2]].source
    with pytest.raises(ValueError, match="revoke_skill_effect"):
        runtime.revoke_skill(A, source.instance, reason="no silent moves")
    seen = []

    async def inspect(moves: Any, to: ZoneRef) -> None:
        seen.append(
            (
                state.grant_of(A, source.instance) is None,
                runtime.mark(B, "probe", "印数"),
                state.cards_in(ON),
                state.cards_in(NEXT),
                to,
            )
        )

    runtime.add_post_move_hook(inspect)
    start = len(_events(log))
    drive(runtime, runtime.revoke_skill_effect(A, source.instance, reason="probe.loss"))
    result = Removal(
        state.cards_in(ON),
        state.cards_in(NEXT),
        state.cards_in(DISCARD),
        runtime.mark(B, "probe", "印数"),
        seen == [(True, 1, (cards[2],), (cards[1], cards[3]), DISCARD)],
        len(_events(log)) - start,
    )
    assert not _violations(result, cards)
    for bad in (
        replace(result, on_general=()),
        replace(result, beside=()),
        replace(result, discarded=()),
        replace(result, remaining_marks=0),
        replace(result, before_notice=False),
        replace(result, notified=2),
    ):
        assert _violations(bad, cards)
    reacquired = runtime.grant_skill(A, STORE)
    assert reacquired != source.instance
    drive(runtime, runtime.revoke_skill_effect(A, reacquired, reason="new grant"))
    assert state.cards_in(ON) == result.on_general and len(seen) == 1
    assert not state.invariant_violations()


def test_two_grants_expire_on_one_milestone_and_cleanup_precedes_nested_event() -> None:
    runtime, log, cards, _ = _table(second=False)
    ctx = RuleContext.wrap(runtime)
    _trigger(runtime, LEND)
    _trigger(runtime)
    assert not drive(runtime, ctx.signal_rule_event(RuleEffectEvent(DUE, subject=B)))
    assert runtime.state.cards_in(ON) == (cards[0], cards[2])
    expired = drive(runtime, ctx.signal_rule_event(RuleEffectEvent(DUE, subject=A)))
    assert len(expired) == 2
    assert not runtime.state.cards_in(ON)
    assert runtime.state.cards_in(NEXT) == (cards[1], cards[3])
    assert not runtime.mark(B, "probe", "印数")
    assert not any(grant.skill == STORE for grant in runtime.player(A).skills)
    events = [e for e in _events(log) if e.summary == "temporary skill grant expired"]
    assert len(events) == 1 and [m["card"] for m in events[0].payload["moves"]] == [
        cards[0],
        cards[2],
    ]
    assert not runtime.state.invariant_violations()


@pytest.mark.parametrize("departed", [A, B])
def test_departure_disposes_both_zones_on_holder_and_marks_in_one_state_record(
    departed: PlayerId,
) -> None:
    runtime, log, cards, _ = _table()
    _trigger(runtime)
    state = runtime.state
    runtime.set_mark(departed, "probe", "personal", 1)
    held = (*state.hand(departed), *state.cards_in(ON if departed == A else NEXT))
    # No rescue cards remain in hand.
    start = len(_events(log))
    source = B if departed == A else A
    drive(runtime, RuleContext.wrap(runtime).damage(source, departed, 4))
    assert not state.players[departed].alive
    assert not runtime.mark(departed, "probe", "personal")
    assert not runtime.mark(B, "probe", "印数")
    (notice,) = _events(log)[start:]
    assert [move["card"] for move in notice.payload["moves"]] == list(held)
    mutation = next(rec for rec in log.records if rec.seq == notice.seq - 1)
    assert isinstance(mutation, StateRecord)
    assert {"marks", "mark_contributions", "general_placements", "zones"} <= {
        op.path[0] for op in mutation.operations
    }
    assert state.cards_in(NEXT) == (() if departed == B else (cards[1], cards[3]))
    assert state.cards_in(ON) == (() if departed == A else (cards[0], cards[2]))
    assert not state.invariant_violations()
