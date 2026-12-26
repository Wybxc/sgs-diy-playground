"""Production evidence for userless delayed effects, physical identity and phase membership."""

from typing import Any

from generals.cao_cao import JIANXIONG, CaoCao
from generals.da_qiao import GUOSE, DaQiao
from sgs.contracts.action import CommitCardActionView
from sgs.contracts.ids import CardEffectId, PlayerId
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    ResolutionRecord,
    StateRecord,
    apply_operations,
)
from sgs.engine.events import GameEvent
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain.carduse import card_use_ledger
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.delayed import INDULGENCE, LIGHTNING, SUPPLY_SHORTAGE
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import NULLIFY, TrickCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_rule_effects import EventProbe
from tests.test_s0_reference_daqiao_guose_evidence import _find_card
from tests.test_s0_reference_general_evidence import _book, _grant, _runtime
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_delayed_tricks import (
    _enter_judge,
    _put_judge,
    _set_top,
    _top_lightning_failure,
    _top_lightning_success,
)
from tests.test_standard_military_warehouse import OX, SLOT, _store

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DISCARD = ZoneRef(ZoneKind.DISCARD)
JUDGE = ZoneRef(ZoneKind.JUDGE, P1)


def _response(record: DecisionRecord) -> CommitCardActionView:
    assert record.context == "standard_military.tricks/nullify"
    action = record.view.children[0].options[0].action
    assert isinstance(action, CommitCardActionView)
    return action


def test_guose_placement_patch_and_live_judge_response_share_logical_identity() -> None:
    """A diamond Slash is still public Indulgence in processing. Only the counter has a user."""
    runtime, recorder, ids = _runtime(
        {2: (NULLIFY,), 3: (NULLIFY,)}, seats=(1, 2, 3), book=_book(DaQiao)
    )
    state = runtime.state
    diamond = _find_card(state, name="杀", suit="diamond")
    state.move_cards((diamond,), ZoneRef(ZoneKind.HAND, P1))
    heart = _find_card(state, suit="heart")
    _set_top(state, heart)
    _grant(state, P1, GUOSE)
    snapshot = state.snapshot()
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)
    [request] = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.name == INDULGENCE
        and action.source_skill == GUOSE
        and action.targets == (P2,)
    ]
    execution = drive(runtime, use_card(rules, request))
    assert execution.effects == ()
    assert not any(isinstance(r, DecisionRecord) for r in recorder.records)
    expected = {"name": INDULGENCE, "use": execution.use.id}
    assert state.judge_placements[diamond].snapshot() == expected
    assert state.cards[diamond].name == "杀"
    _scheduler, phases = _enter_judge(runtime, P2, order=(P2, P3, P1))
    [result] = drive(runtime, phases.resolve_judge_phase(P2)).resolutions
    assert result.name == INDULGENCE and result.judgment == heart and not result.skipped
    first, counter = result.nullifications
    assert [(n.user, n.card, n.effective) for n in (first, counter)] == [
        (P2, ids[2][0], False),
        (P3, ids[3][0], True),
    ]
    assert first.effect.target_effect is not None
    assert counter.effect.target_effect == first.effect.id
    ledger = card_use_ledger(runtime)
    root = ledger.effect(first.effect.target_effect)
    assert root.target == P2 and root.use == execution.use.id and root.current_use is None
    assert ledger.effect_card(root) == execution.use.logical
    assert not any(ledger.is_pending(e) for e in (root, first.effect, counter.effect))
    assert not state.judge_placements and state.invariant_violations() == []
    assert state.cards_in(DISCARD) == (ids[3][0], ids[2][0], heart, diamond)

    ordered = recorder.ordered()
    outer, inner = [r for r in ordered if isinstance(r, DecisionRecord)]
    a, b = _response(outer), _response(inner)
    assert (a.response_to, a.beneficiary, a.source_player) == (INDULGENCE, P2, None)
    assert (b.response_to, b.source_player) == (NULLIFY, P2)
    events = [r for r in ordered if isinstance(r, EventRecord)]
    [before] = [r for r in events if r.timing == "delayed_trick.before_effect"]
    assert before.actor is None and before.source_card == diamond and before.targets == (P2,)
    assert before.payload == {
        "card": diamond,
        "name": INDULGENCE,
        "player": P2,
        "user": None,
        "placement_use": execution.use.id,
        "card_effect": root.id,
    }
    [resolved] = [r for r in events if r.timing == "delayed_trick.resolved"]
    assert resolved.actor is None and resolved.payload["card_effect"] == root.id
    opened, closed = [
        r for r in ordered if isinstance(r, ResolutionRecord) and r.resolution_id == root.resolution
    ]
    assert opened.seq < before.seq < outer.seq < inner.seq < resolved.seq < closed.seq
    assert [r.payload["name"] for r in events if r.timing == "card_use.opened"] == [
        INDULGENCE,
        NULLIFY,
        NULLIFY,
    ]
    # Apply actual trace patches. Each movement describes the same destination
    # as its independently reconstructed frame, including judge -> processing.
    steps: list[tuple[str, str, Any, Any]] = []
    for record in ordered:
        if isinstance(record, StateRecord):
            apply_operations(snapshot, record.operations)
        if isinstance(record, EventRecord) and record.timing == "cards_moved":
            moves: Any = record.payload["moves"]
            for move in moves:
                if move["card"] == diamond:
                    steps.append(
                        (
                            move["from_kind"],
                            move["to_kind"],
                            move.get("from_judge"),
                            move.get("to_judge"),
                        )
                    )
                    assert snapshot["judge_placements"].get(str(diamond)) == move.get("to_judge")
    assert steps == [
        ("hand", "processing", None, None),
        ("processing", "judge", None, expected),
        ("judge", "processing", expected, expected),
        ("processing", "discard", expected, None),
    ]
    assert snapshot == state.snapshot()


def test_seeded_lightning_has_no_invented_user_or_history_and_can_be_obtained() -> None:
    runtime, recorder, _ = _runtime({}, book=_book(CaoCao))
    state = runtime.state
    _grant(state, P1, JIANXIONG)
    lightning = _find_card(state, name=LIGHTNING)
    _put_judge(state, P1, lightning)
    judgment = _top_lightning_success(state)
    _set_top(state, judgment)
    _scheduler, phases = _enter_judge(runtime)
    [result] = drive(runtime, phases.resolve_judge_phase(P1)).resolutions
    assert result.damage is not None and result.damage.dealt == 3
    assert state.hand(P1) == (lightning,) and state.cards_in(DISCARD) == (judgment,)
    assert state.judge_placements == {} and state.invariant_violations() == []
    events = [r for r in recorder.records if isinstance(r, EventRecord)]
    [before] = [r for r in events if r.timing == "delayed_trick.before_effect"]
    assert before.actor is None and before.payload["placement_use"] is None
    assert not any(r.timing == "card_use.opened" for r in events)
    ledger = card_use_ledger(runtime)
    root = ledger.effect(CardEffectId(1))
    assert root.id == before.payload["card_effect"]
    assert root.use is None and root.current_use is None and root.target == P1
    assert ledger.effect_card(root).materials == (lightning,)
    assert not ledger.is_pending(root)
    [loss] = [r for r in events if r.timing == "health.changed"]
    assert loss.payload["source_effect"] == root.id
    assert loss.payload.get("source_use") is None


def test_transferred_lightning_keeps_placement_and_opens_a_fresh_userless_effect() -> None:
    runtime, recorder, ids = _runtime({1: (LIGHTNING,)})
    state = runtime.state
    [lightning] = ids[1]
    miss = _top_lightning_failure(state)
    hit = _top_lightning_success(state)
    _set_top(state, miss, hit)
    enter_play(runtime, 1, 1)
    placement = drive(runtime, TrickCardRules(runtime).use_lightning(P1, lightning))
    first_entry = state.judge_placements[lightning]
    _scheduler, phases = _enter_judge(runtime)
    [first] = drive(runtime, phases.resolve_judge_phase(P1)).resolutions
    assert first.judgment == miss and first.moved_to == P2
    second_entry = state.judge_placements[lightning]
    assert first_entry == second_entry and first_entry is not second_entry
    _scheduler, phases = _enter_judge(runtime, P2, order=(P2, P1))
    [second] = drive(runtime, phases.resolve_judge_phase(P2)).resolutions
    assert second.judgment == hit and second.damage is not None and second.damage.dealt == 3
    events = [r for r in recorder.ordered() if isinstance(r, EventRecord)]
    before = [r for r in events if r.timing == "delayed_trick.before_effect"]
    assert [
        (r.actor, r.targets, r.payload["placement_use"], r.payload["card_effect"]) for r in before
    ] == [(None, (P1,), placement.use.id, 1), (None, (P2,), placement.use.id, 2)]
    assert not state.judge_placements
    assert state.cards_in(DISCARD) == (miss, hit, lightning)


def test_departing_and_returning_same_card_must_wait_until_the_next_phase() -> None:
    runtime, _recorder, _ = _runtime({})
    state = runtime.state
    old = _find_card(state, name=INDULGENCE)
    new = _find_card(state, name=SUPPLY_SHORTAGE)
    _put_judge(state, P1, old)
    _put_judge(state, P1, new)
    entry = state.judge_placements[old]
    club = _find_card(state, suit="club")
    heart = _find_card(state, suit="heart")
    _set_top(state, club, heart)

    async def replace_card(
        engine: GameRuntime, _event: GameEvent, _player: PlayerId, _instance: int | None
    ) -> None:
        await engine.move_cards((old,), DISCARD, reason="test: remove waiting card")
        assert old not in state.judge_placements
        await engine.move_cards((old,), JUDGE, reason="test: return same physical card")

    runtime.triggers = EventProbe(lambda event: event.timing == "judgment", replace_card)
    _scheduler, phases = _enter_judge(runtime)
    first = drive(runtime, phases.resolve_judge_phase(P1))
    assert first.judged == (new,)
    assert state.cards_in(JUDGE) == (old,)
    assert state.judge_placements[old] == entry and state.judge_placements[old] is not entry
    runtime.triggers = _book()
    _scheduler, phases = _enter_judge(runtime)
    second = drive(runtime, phases.resolve_judge_phase(P1))
    assert second.judged == (old,) and second.resolutions[0].judgment == heart
    assert not state.judge_placements and state.invariant_violations() == []


def test_stored_nullify_waits_for_supply_shortage_and_preserves_the_deck() -> None:
    runtime, rules, recorder, ids = _basic_runtime({1: (OX, NULLIFY), 2: (SUPPLY_SHORTAGE,)})
    runtime.observer = build_production_observation
    state = runtime.state
    ox, nullify = ids[1]
    [supply] = ids[2]
    state.move_cards((ox,), SLOT)
    enter_play(runtime)
    _store(rules, nullify)
    assert state.stored_under(ox) == (nullify,)
    enter_play(runtime, 2, 2)
    trick = TrickCardRules(runtime)
    placed = drive(runtime, trick.use_supply_shortage(P2, supply, P1))
    assert placed.placed and not placed.effects and not placed.nullifications
    assert not any(
        isinstance(r, DecisionRecord) and r.context == "standard_military.tricks/nullify"
        for r in recorder.records
    )
    assert state.cards_in(JUDGE) == (supply,)
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    scheduler, phases = _enter_judge(runtime)
    [result] = drive(runtime, phases.resolve_judge_phase(P1)).resolutions
    assert result.nullified and result.judgment is None
    assert not scheduler.skipped and deck == state.cards_in(ZoneRef(ZoneKind.DECK))
    assert state.cards_in(DISCARD) == (nullify, supply)
    assert not state.stored_under(ox) and state.hand(P1) == ()
    assert not state.judge_placements and not state.invariant_violations()
    [decision] = [
        r
        for r in recorder.records
        if isinstance(r, DecisionRecord) and r.context == "standard_military.tricks/nullify"
    ]
    action = _response(decision)
    assert (action.beneficiary, action.source_player, action.response_to) == (
        P1,
        None,
        SUPPLY_SHORTAGE,
    )
    assert action.materials[0].zone == "warehouse"
    [before] = [
        r
        for r in recorder.records
        if isinstance(r, EventRecord) and r.timing == "delayed_trick.before_effect"
    ]
    assert before.seq < decision.seq and before.payload["placement_use"] == placed.use.id


def test_nested_delayed_sheng_lun_records_both_materials_and_exact_opposed_effects() -> None:
    from experiments.original_designs.guo_jia import SHENG_LUN
    from tests.test_guo_jia_sheng_lun import _cards
    from tests.test_guo_jia_sheng_lun import _runtime as sheng_lun_runtime

    pair = _cards("闪", count=2, suit="heart")
    [physical] = _cards(NULLIFY)
    [trick] = _cards(INDULGENCE)
    runtime, _, recorder = sheng_lun_runtime({1: pair, 2: (physical,)}, skills={1: (SHENG_LUN,)})
    state = runtime.state
    _put_judge(state, P1, trick)
    _, phases = _enter_judge(runtime)
    [result] = drive(runtime, phases.resolve_judge_phase(P1)).resolutions
    assert not result.nullified and result.judgment is not None
    assert state.cards_in(DISCARD)[:3] == (physical, *pair)
    assert not state.invariant_violations()
    events = [r for r in recorder.records if isinstance(r, EventRecord)]
    [resolved] = [e.payload for e in events if e.timing == "delayed_trick.resolved"]
    opened = [e.payload for e in events if e.timing == "card_use.opened"]
    assert len(opened) == 2
    outer, inner = resolved["nullifications"]
    assert resolved["placement_use"] is None
    assert outer["materials"] == list(pair) and outer["card"] == pair[0]
    assert outer["source_skill"] == str(SHENG_LUN) and outer["source_instance"] == 1
    assert outer["target_effect"] == resolved["card_effect"] == 1
    assert inner["target_effect"] == outer["card_effect"] == 2
    assert inner["materials"] == [physical] and inner["source_skill"] is None
    assert (outer["effective"], inner["effective"]) == (False, True)
    for reply, use, outcome in zip((outer, inner), opened, result.nullifications, strict=True):
        assert {key: reply[key] for key in use} == use
        assert reply["effect_resolution"] == outcome.effect.resolution
        assert reply["card_effect"] == outcome.effect.id
        assert any(
            isinstance(r, ResolutionRecord)
            and r.frame_kind == "card_effect"
            and r.resolution_id == reply["effect_resolution"]
            for r in recorder.records
        )
