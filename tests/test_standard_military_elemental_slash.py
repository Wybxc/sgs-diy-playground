"""Typed fire/thunder Slash base damage in the target-deck prototype, not formal coverage."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation, VisibleCard
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.rules.domain import DamageNature, DamageOutcome, DyingOutcome, describe
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    EVADE,
    FIRE_SLASH,
    NULLIFY,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    THUNDER_SLASH,
    WINE,
    BasicUsePrototype,
    BasicUseResult,
)
from tests.helpers import drive
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    _decisions,
    _discard,
    _give,
    _named,
    _one,
    _processing,
    _table,
    _timings,
)

ELEMENTAL_SLASHES = [
    pytest.param(FIRE_SLASH, DamageNature.FIRE, id="fire"),
    pytest.param(THUNDER_SLASH, DamageNature.THUNDER, id="thunder"),
]


def _damage_event(table: BasicUsePrototype, timing: str) -> EventRecord:
    records = [
        record
        for record in table.recorder.records
        if isinstance(record, EventRecord) and record.timing == timing
    ]
    assert len(records) == 1
    return records[0]


@pytest.mark.parametrize(("face", "nature"), ELEMENTAL_SLASHES)
def test_elemental_slash_deals_its_typed_base_damage_without_elemental_side_effects(
    face: str, nature: DamageNature
) -> None:
    deck = build_target_deck()
    slash = _one(deck, face)
    retained = _named(deck, PEACH)[0]
    table = _table()
    _give(table, P1, slash)
    _give(table, P2, retained)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result == BasicUseResult(
        "damaged",
        P1,
        slash.id,
        (P2,),
        damage=DamageOutcome(
            requested=1,
            dealt=1,
            prevented=False,
            nature=nature,
            hp_before=4,
            hp_after_application=3,
            hp_after_resolution=3,
            alive_after_resolution=True,
            hp_reduced=1,
        ),
    )
    assert result.response_card is None and result.recovery is None
    assert result.drawn == () and result.nullifications == () and result.duel_slashes == ()
    assert table.state.players[P1].health == 4 and table.state.players[P2].health == 3
    assert table.state.hand(P1) == () and table.state.hand(P2) == (retained.id,)
    assert _processing(table) == () and _discard(table) == (slash.id,)
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert table.rules.skills == {} and table.state.players[P1].skills == []
    assert _timings(table) == [
        "cards_moved",
        "health.changed",
        "damage.after",
        "damage.before",
        "cards_moved",
    ]
    assert _decisions(table) == []
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)
    before = _damage_event(table, "damage.before")
    assert before.actor == P1 and before.targets == (P2,) and before.source_card == slash.id
    assert before.payload["source"] == int(P1) and before.payload["target"] == int(P2)
    assert before.payload["amount"] == 1 and before.payload["nature"] == nature.value
    assert before.payload["card"] == int(slash.id) and before.payload["health_after"] == 3
    after = _damage_event(table, "damage.after")
    assert after.actor == P1 and after.targets == (P2,) and after.source_card == slash.id
    assert after.payload["nature"] == nature.value and after.payload["health_after"] == 3
    assert after.payload["alive"] is True
    # No elemental chaining state exists in this prototype; only the damage's
    # typed nature changed, with no extra targets or triggered effects.


@pytest.mark.parametrize(("face", "nature"), ELEMENTAL_SLASHES)
def test_wine_boosts_armed_elemental_slash_damage_and_is_consumed(
    face: str, nature: DamageNature
) -> None:
    deck = build_target_deck()
    wine = _one(deck, WINE)
    slash = _one(deck, face)
    table = _table()
    _give(table, P1, wine, slash)
    table.enter_play(1, P1)

    armed = drive(table.runtime, table.use_wine(P1, wine.id))
    assert armed.status == "wine_armed"
    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged"
    assert result.damage == DamageOutcome(
        requested=2,
        dealt=2,
        prevented=False,
        nature=nature,
        hp_before=4,
        hp_after_application=2,
        hp_after_resolution=2,
        alive_after_resolution=True,
        hp_reduced=2,
    )
    assert result.nullifications == () and result.duel_slashes == ()
    assert table.state.players[P2].health == 2 and table.state.players[P1].health == 4
    assert _discard(table) == (wine.id, slash.id) and _processing(table) == ()
    assert _timings(table) == [
        "cards_moved",
        "cards_moved",
        "health.changed",
        "damage.after",
        "damage.before",
        "cards_moved",
    ]
    assert _decisions(table) == []
    event = _damage_event(table, "damage.after")
    assert event.payload["amount"] == 2 and event.payload["nature"] == nature.value


@pytest.mark.parametrize(("face", "nature"), ELEMENTAL_SLASHES)
def test_actual_evade_cancels_elemental_slash_and_preserves_its_nature_without_damage(
    face: str, nature: DamageNature
) -> None:
    deck = build_target_deck()
    slash = _one(deck, face)
    evade = _named(deck, EVADE)[0]
    seen: list[tuple[Observation, DecisionRequest, ChoiceView, Selection]] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P2 and request.context.player == P2
        assert request.context.reason == "standard_military.prototype/evade"
        assert view.kind == "optional" and len(view.children) == 1
        inner = view.children[0]
        assert inner.kind == "options"
        assert [option.label for option in inner.options] == [f"打出{describe(evade)}"]
        assert observation.processing == (
            VisibleCard(slash.id, slash.name, slash.suit, slash.rank, kind=slash.kind),
        )
        selected = Selection("some", items=(pick(inner.options[0].handle),))
        seen.append((observation, request, view, selected))
        return selected

    table = _table(answer)
    _give(table, P1, slash)
    _give(table, P2, evade)
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result == BasicUseResult("evaded", P1, slash.id, (P2,), response_card=evade.id)
    assert result.damage is None and result.recovery is None and result.drawn == ()
    assert result.nullifications == () and result.duel_slashes == ()
    assert table.state.players[P2].health == 4 and table.state.players[P1].health == 4
    assert table.state.hand(P2) == () and table.state.hand(P1) == ()
    assert _discard(table) == (evade.id, slash.id) and _processing(table) == ()
    assert _timings(table) == ["cards_moved"] * 3
    assert "damage.before" not in _timings(table) and "damage.after" not in _timings(table)
    assert _decisions(table)[0].selected == seen[0][3]


def test_lethal_fire_slash_dying_outcome_retains_fire_nature() -> None:
    deck = build_target_deck()
    slash = _one(deck, FIRE_SLASH)
    # A Wuxie cannot respond to a Slash or rescue its dying holder.
    irrelevant = _one(deck, NULLIFY)
    table = _table()
    _give(table, P1, slash)
    _give(table, P2, irrelevant)
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged" and result.response_card is None
    assert result.damage == DamageOutcome(
        requested=1,
        dealt=1,
        prevented=False,
        nature=DamageNature.FIRE,
        hp_before=1,
        hp_after_application=0,
        hp_after_resolution=0,
        alive_after_resolution=False,
        hp_reduced=1,
        dying=DyingOutcome(
            target=P2,
            source=P1,
            entered_at_health=0,
            rescues=(),
            died=True,
            health_after=0,
        ),
    )
    assert table.state.players[P2].alive is False and table.state.players[P2].health == 0
    assert table.state.players[P1].health == 4 and table.state.hand(P2) == ()
    assert _discard(table) == (irrelevant.id, slash.id) and _processing(table) == ()
    assert _decisions(table) == []
    before = _damage_event(table, "damage.before")
    assert before.payload["nature"] == "fire" and before.payload["amount"] == 1
    assert before.payload["health_after"] == 0
    after = _damage_event(table, "damage.after")
    assert after.payload["nature"] == "fire" and after.payload["alive"] is False
    assert after.payload["health_after"] == 0
    timings = _timings(table)
    assert timings.count("dying.enter") == 1 and timings.count("death") == 1
    assert timings[-1] == "cards_moved" and _discard(table)[-1] == slash.id
    # Typed nature does not invent chain damage or a second death/damage event.
    assert timings.count("damage.before") == 1 and timings.count("damage.after") == 1
    assert table.state.players[P3].health == 4
