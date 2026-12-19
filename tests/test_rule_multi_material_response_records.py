"""Converted response outcomes retain every consumed physical material."""

from __future__ import annotations

from types import SimpleNamespace

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import GameEvent, TriggerInvocation
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.sdk.types import VirtualCard
from sgs.rules.standard_military.basic import EVADE, PEACH, SLASH, WINE
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    DUEL,
    INSIGHT,
    TrickCardRules,
    TrickUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import P1, P2, _identity_runtime


class _MultiMaterialResponseSource:
    """Synthetic production rule source offering one two-card conversion."""

    def __init__(
        self,
        *,
        skill: SkillId,
        materials: tuple[CardId, ...],
        name: str,
        use: str,
    ) -> None:
        self.skill = skill
        self.materials = materials
        self.name = name
        self.use = use
        self.instance = 0

    def definition(self, skill: SkillId) -> object | None:
        if skill != self.skill:
            return None
        return SimpleNamespace(display_name="synthetic conversion")

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, event, state
        return ()

    def virtual_cards(
        self, state: GameState, player: PlayerId, use: str
    ) -> tuple[VirtualCard, ...]:
        if player != P2 or use != self.use or self.instance == 0:
            return ()
        owned = set(state.hand(player)) | set(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)))
        if not all(material in owned for material in self.materials):
            return ()
        return (
            VirtualCard(
                self.name,
                self.materials,
                use=self.use,
                source_skill=self.skill,
                source_instance=self.instance,
            ),
        )


def _install_source(
    runtime: GameRuntime,
    *,
    materials: tuple[CardId, ...],
    name: str,
    use: str,
) -> None:
    source = _MultiMaterialResponseSource(
        skill=SkillId("test.multi-material/conversion"),
        materials=materials,
        name=name,
        use=use,
    )
    source.instance = runtime.grant_skill(P2, source.skill)
    runtime.triggers = source


def test_multi_material_nullification_records_all_materials_in_outcome() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (INSIGHT,), 2: (PEACH, WINE)})
    state = runtime.state
    insight = ids[1][0]
    first, second = ids[2]
    _install_source(runtime, materials=(first, second), name="无懈可击", use="play")
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert len(outcome.nullifications) == 1
    used = outcome.nullifications[0]
    assert (used.user, used.card, used.additional_materials, used.materials) == (
        P2,
        first,
        (second,),
        (first, second),
    )
    assert used.effective is True
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second, insight)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_multi_material_duel_slash_records_all_materials_in_outcome() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (DUEL,), 2: (PEACH, WINE)})
    state = runtime.state
    duel = ids[1][0]
    first, second = ids[2]
    _install_source(runtime, materials=(first, second), name=SLASH, use="respond")
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert len(outcome.duel_slashes) == 1
    slashed = outcome.duel_slashes[0]
    assert (slashed.player, slashed.card, slashed.additional_materials, slashed.materials) == (
        P2,
        first,
        (second,),
        (first, second),
    )
    assert slashed.use.logical.materials == (first, second)
    assert state.players[P1].health == 4
    assert state.hand(P2) == ()
    assert state.invariant_violations() == []


def test_multi_material_archery_evade_records_all_materials_in_outcome() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (ARCHERY,), 2: (PEACH, WINE)})
    state = runtime.state
    archery = ids[1][0]
    first, second = ids[2]
    _install_source(runtime, materials=(first, second), name=EVADE, use="respond")
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_archery(P1, archery))

    assert outcome.status is TrickUseStatus.RESOLVED
    first_result = outcome.results[0]
    assert first_result.target == P2
    assert (
        first_result.evade,
        first_result.additional_materials,
        first_result.materials,
    ) == (first, (second,), (first, second))
    assert first_result.response_use is not None
    assert first_result.response_use.logical.materials == (first, second)
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
