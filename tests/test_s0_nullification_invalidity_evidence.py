"""Independent production evidence for nullification, invalidity and target lists.

Source expectations are derived from ``bahamut-2018.3-16``:

* sn=117's per-target use flow (before-effect / effect / after-effect /
  canceled-after) and target-list examples, together with sn=112's inserted
  settlement order;
* sn=114's definitions of ineffective versus canceled, sn=120 footnote 40 and
  sn=122's ordinary identity-mode 无懈可击;
* sn=123's 仁王盾/藤甲 invalidation and 青釭剑's per-Slash armor disablement;
* sn=117's rule that a target replacement creates a fresh target entry and
  reorders the live list while the committed target history is retained.

The oracles below never call production settlement helpers to derive expected
values. They compare observed production facts against independent expected
tuples and reject counterfactual mutations.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.choice import Selection, pick
from sgs.contracts.ids import CardId, CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.authoring import CARD_TARGET_BECOMING, BoundPlayer
from sgs.rules.domain import is_red
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, General, RuleBook, Skill
from sgs.rules.standard_military.basic import SLASH, BasicUseStatus
from sgs.rules.standard_military.tricks import (
    NULLIFY,
    PEACH_GARDEN,
    SAVAGE,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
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

TRANSFER = SkillId("test.s0-nullification-invalidity.transfer")
QINGGANG = "青釭剑"
RENWANG = "仁王盾"
EVADE = "闪"
PEACH = "桃"


def _redirect_area_target(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    return bool(
        owner.alive
        and owner.id == P2
        and isinstance(payload, dict)
        and payload.get("name") == SAVAGE
        and payload.get("target") == int(P2)
    )


class AreaTargetProbe(General):
    id = "test.s0-nullification-invalidity.area-target.general"
    name = "area-target-list-probe"
    faction = "test"
    max_health = 4

    redirect = Skill("南蛮目标转移探针", id=TRANSFER)

    @redirect.trigger(CARD_TARGET_BECOMING.where(_redirect_area_target))
    async def move_area_target(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        await self.transfer_card_target(
            CardUseId(int(event.payload["card_use"])),
            self.player(P4),
            message="测试：把南蛮目标转移给四号位",
        )


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-nullification-invalidity",
            version="1",
            generals=generals,
        ),
        digest="7" * 64,
    )
    return RuleBook(registry.resolve())


class _NullifyScript:
    """Answer ordinary 无懈可击 prompts and record their observer order."""

    def __init__(self, accept_at: int | None = None) -> None:
        self.accept_at = accept_at
        self.nullify_asks: list[int] = []

    def __call__(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: Any,
    ) -> Selection:
        if request.context.reason == "standard_military.tricks/nullify":
            index = len(self.nullify_asks)
            self.nullify_asks.append(int(observation.observer))
            if self.accept_at is not None and index == self.accept_at:
                inner = choice.children[0]
                return Selection("some", items=(pick(inner.options[0].handle),))
            return Selection("none")
        if choice.kind == "optional":
            return Selection("none")
        if choice.kind == "options":
            return Selection("option", handle=choice.options[0].handle)
        return Selection("list", items=())


def _sorted_hand_names(state: GameState, player: PlayerId) -> tuple[str, ...]:
    return tuple(sorted(state.cards[card].name for card in state.hand(player)))


def _pending_effect_count(rules: Any, outcome: Any) -> int:
    effects = (
        *outcome.effects,
        *(item.effect for item in outcome.nullifications),
    )
    return sum(1 for effect in effects if rules.context.card_uses.is_pending(effect))


@dataclass(frozen=True, slots=True)
class ModifiedAreaNullifyObservation:
    original_targets: tuple[int, ...]
    live_targets: tuple[int, ...]
    effect_targets: tuple[tuple[int, int], ...]
    result_targets: tuple[int, ...]
    canceled: tuple[bool, ...]
    invalidated: tuple[str | None, ...]
    nullify_prompts: tuple[int, ...]
    nullification_summary: tuple[tuple[int, int, bool], ...]
    nullified_effect_matches: bool
    healths: tuple[int, ...]
    hands: tuple[tuple[int, tuple[str, ...]], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    pending_effects: int
    invariants_clean: bool


@dataclass(frozen=True, slots=True)
class ModifiedAreaNullifyExpectation:
    original_targets: tuple[int, ...]
    live_targets: tuple[int, ...]
    effect_targets: tuple[tuple[int, int], ...]
    result_targets: tuple[int, ...]
    canceled: tuple[bool, ...]
    invalidated: tuple[str | None, ...]
    nullify_prompts: tuple[int, ...]
    nullification_summary: tuple[tuple[int, int, bool], ...]
    healths: tuple[int, ...]
    hands: tuple[tuple[int, tuple[str, ...]], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    pending_effects: int


def _modified_area_violations(
    observation: ModifiedAreaNullifyObservation,
    expected: ModifiedAreaNullifyExpectation,
) -> set[str]:
    violations: set[str] = set()
    if (
        observation.original_targets != expected.original_targets
        or observation.live_targets != expected.live_targets
        or observation.effect_targets != expected.effect_targets
        or observation.result_targets != expected.result_targets
    ):
        violations.add("M1_TARGET_LIST_AND_EFFECTS")
    if observation.canceled != expected.canceled or observation.invalidated != expected.invalidated:
        violations.add("M2_CANCELLATION_ISOLATION")
    if (
        observation.nullify_prompts != expected.nullify_prompts
        or observation.nullification_summary != expected.nullification_summary
        or not observation.nullified_effect_matches
    ):
        violations.add("M3_NULLIFY_WINDOWS_AND_LINK")
    if (
        observation.healths != expected.healths
        or observation.hands != expected.hands
        or observation.discard != expected.discard
        or observation.processing != expected.processing
        or observation.pending_effects != expected.pending_effects
    ):
        violations.add("M4_HEALTH_AND_MATERIALS")
    if not observation.invariants_clean:
        violations.add("M5_INVARIANTS")
    return violations


def _run_modified_area_nullification() -> tuple[
    ModifiedAreaNullifyObservation, dict[int, list[CardId]]
]:
    script = _NullifyScript(accept_at=3)
    hands: dict[int, tuple[str, ...]] = {
        1: (SAVAGE,),
        2: (NULLIFY, SLASH),
        3: (SLASH, PEACH),
        4: (SLASH, SLASH, NULLIFY),
    }
    runtime, rules, _recorder, ids = _basic_runtime(
        hands,
        seats=(1, 2, 3, 4),
        policies={player: ScriptedPolicy(script) for player in (P1, P2, P3, P4)},
        triggers=_book(AreaTargetProbe),
    )
    state = runtime.state
    runtime.grant_skill(P2, TRANSFER)
    enter_play(runtime, 1, 1)
    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=SAVAGE,
                materials=(ids[1][0],),
                targets=(P2, P3, P4),
                reason="test/s0-nullification-modified-targets",
            ),
        ),
    )
    outcome = execution.outcome
    nullifications = outcome.nullifications
    effect_ids = tuple(int(effect.id) for effect in outcome.effects)
    nullified_effect_matches = bool(
        len(nullifications) == 1
        and nullifications[0].effect.target_effect is not None
        and int(nullifications[0].effect.target_effect) == effect_ids[1]
        and len(set(effect_ids)) == len(effect_ids)
    )
    observation = ModifiedAreaNullifyObservation(
        original_targets=tuple(int(target) for target in outcome.use.targets),
        live_targets=tuple(int(target) for target in outcome.targets),
        effect_targets=tuple((int(effect.target), effect.order) for effect in outcome.effects),
        result_targets=tuple(int(result.target) for result in outcome.results),
        canceled=tuple(bool(result.canceled) for result in outcome.results),
        invalidated=tuple(result.invalidated_by for result in outcome.results),
        nullify_prompts=tuple(script.nullify_asks),
        nullification_summary=tuple(
            (int(item.user), int(item.card), bool(item.effective)) for item in nullifications
        ),
        nullified_effect_matches=nullified_effect_matches,
        healths=tuple(int(state.players[player].health) for player in (P1, P2, P3, P4)),
        hands=tuple(
            (int(player), _sorted_hand_names(state, player)) for player in (P1, P2, P3, P4)
        ),
        discard=tuple(int(card) for card in state.cards_in(DISCARD)),
        processing=tuple(int(card) for card in state.cards_in(PROCESSING)),
        pending_effects=_pending_effect_count(rules, outcome),
        invariants_clean=not state.invariant_violations(),
    )
    return observation, ids


def test_modified_area_target_entries_keep_independent_nullification_windows() -> None:
    observation, ids = _run_modified_area_nullification()
    p4_nullify = ids[4][2]
    base_card = ids[1][0]
    expected = ModifiedAreaNullifyExpectation(
        original_targets=(2, 3, 4),
        live_targets=(3, 4, 4),
        effect_targets=((3, 0), (4, 1), (4, 2)),
        result_targets=(3, 4, 4),
        canceled=(False, True, False),
        invalidated=(None, None, None),
        nullify_prompts=(2, 4, 2, 4, 2, 2),
        nullification_summary=((4, p4_nullify, True),),
        healths=(4, 4, 3, 3),
        hands=(
            (1, ()),
            (2, tuple(sorted((NULLIFY, SLASH)))),
            (3, tuple(sorted((SLASH, PEACH)))),
            (4, tuple(sorted((SLASH, SLASH)))),
        ),
        discard=(p4_nullify, base_card),
        processing=(),
        pending_effects=0,
    )
    assert _modified_area_violations(observation, expected) == set()


def test_modified_area_nullification_oracle_rejects_counterfactual_mutations() -> None:
    observation, ids = _run_modified_area_nullification()
    p4_nullify = ids[4][2]
    base_card = ids[1][0]
    valid = ModifiedAreaNullifyExpectation(
        original_targets=(2, 3, 4),
        live_targets=(3, 4, 4),
        effect_targets=((3, 0), (4, 1), (4, 2)),
        result_targets=(3, 4, 4),
        canceled=(False, True, False),
        invalidated=(None, None, None),
        nullify_prompts=(2, 4, 2, 4, 2, 2),
        nullification_summary=((4, p4_nullify, True),),
        healths=(4, 4, 3, 3),
        hands=(
            (1, ()),
            (2, tuple(sorted((NULLIFY, SLASH)))),
            (3, tuple(sorted((SLASH, PEACH)))),
            (4, tuple(sorted((SLASH, SLASH)))),
        ),
        discard=(p4_nullify, base_card),
        processing=(),
        pending_effects=0,
    )
    assert _modified_area_violations(observation, valid) == set()
    assert "M1_TARGET_LIST_AND_EFFECTS" in _modified_area_violations(
        observation, replace(valid, live_targets=(3, 4))
    )
    assert "M1_TARGET_LIST_AND_EFFECTS" in _modified_area_violations(
        observation, replace(valid, effect_targets=((3, 0), (4, 1)))
    )
    assert "M2_CANCELLATION_ISOLATION" in _modified_area_violations(
        observation, replace(valid, canceled=(False, False, False))
    )
    assert "M2_CANCELLATION_ISOLATION" in _modified_area_violations(
        observation, replace(valid, canceled=(False, True, True))
    )
    assert "M3_NULLIFY_WINDOWS_AND_LINK" in _modified_area_violations(
        observation, replace(valid, nullify_prompts=(2, 4, 2, 4, 2))
    )
    assert "M3_NULLIFY_WINDOWS_AND_LINK" in _modified_area_violations(
        observation, replace(valid, nullify_prompts=(2, 4, 4, 2, 2))
    )
    assert "M3_NULLIFY_WINDOWS_AND_LINK" in _modified_area_violations(
        observation, replace(valid, nullification_summary=((4, p4_nullify, False),))
    )
    assert "M4_HEALTH_AND_MATERIALS" in _modified_area_violations(
        observation, replace(valid, healths=(4, 4, 3, 4))
    )
    assert "M4_HEALTH_AND_MATERIALS" in _modified_area_violations(
        observation, replace(valid, discard=(base_card, p4_nullify))
    )
    assert "M4_HEALTH_AND_MATERIALS" in _modified_area_violations(
        observation, replace(valid, processing=(base_card,))
    )
    assert "M4_HEALTH_AND_MATERIALS" in _modified_area_violations(
        observation, replace(valid, pending_effects=1)
    )
    assert "M5_INVARIANTS" in _modified_area_violations(
        replace(observation, invariants_clean=False), valid
    )


@dataclass(frozen=True, slots=True)
class InvalidVersusCanceledObservation:
    use_targets: tuple[int, ...]
    outcome_targets: tuple[int, ...]
    effect_targets: tuple[tuple[int, int], ...]
    canceled: tuple[bool, ...]
    invalidated: tuple[str | None, ...]
    recoveries: tuple[tuple[int, int, int] | None, ...]
    nullify_prompts: tuple[int, ...]
    nullification_summary: tuple[tuple[int, int, bool], ...]
    nullified_effect_matches: bool
    health_before: tuple[int, ...]
    health_after: tuple[int, ...]
    hands: tuple[tuple[int, tuple[str, ...]], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    pending_effects: int
    invariants_clean: bool


@dataclass(frozen=True, slots=True)
class InvalidVersusCanceledExpectation:
    use_targets: tuple[int, ...]
    outcome_targets: tuple[int, ...]
    effect_targets: tuple[tuple[int, int], ...]
    canceled: tuple[bool, ...]
    invalidated: tuple[str | None, ...]
    recoveries: tuple[tuple[int, int, int] | None, ...]
    nullify_prompts: tuple[int, ...]
    nullification_summary: tuple[tuple[int, int, bool], ...]
    health_before: tuple[int, ...]
    health_after: tuple[int, ...]
    hands: tuple[tuple[int, tuple[str, ...]], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    pending_effects: int


def _invalid_versus_canceled_violations(
    observation: InvalidVersusCanceledObservation,
    expected: InvalidVersusCanceledExpectation,
) -> set[str]:
    violations: set[str] = set()
    if (
        observation.use_targets != expected.use_targets
        or observation.outcome_targets != expected.outcome_targets
        or observation.effect_targets != expected.effect_targets
    ):
        violations.add("P1_TARGET_HISTORY")
    if (
        observation.canceled != expected.canceled
        or observation.invalidated != expected.invalidated
        or observation.recoveries != expected.recoveries
    ):
        violations.add("P2_INVALID_VERSUS_CANCELED")
    if (
        observation.nullify_prompts != expected.nullify_prompts
        or observation.nullification_summary != expected.nullification_summary
        or not observation.nullified_effect_matches
    ):
        violations.add("P3_NULLIFY_WINDOW_AND_LINK")
    if (
        observation.health_before != expected.health_before
        or observation.health_after != expected.health_after
        or observation.hands != expected.hands
        or observation.discard != expected.discard
        or observation.processing != expected.processing
        or observation.pending_effects != expected.pending_effects
    ):
        violations.add("P4_HEALTH_AND_MATERIALS")
    if not observation.invariants_clean:
        violations.add("P5_INVARIANTS")
    return violations


def _run_invalid_versus_canceled() -> tuple[
    InvalidVersusCanceledObservation, dict[int, list[CardId]]
]:
    script = _NullifyScript(accept_at=0)
    hands: dict[int, tuple[str, ...]] = {
        1: (PEACH_GARDEN, SLASH),
        2: (SLASH,),
        3: (NULLIFY, PEACH),
    }
    runtime, rules, _recorder, ids = _basic_runtime(
        hands,
        seats=(1, 2, 3),
        policies={player: ScriptedPolicy(script) for player in (P1, P2, P3)},
    )
    state = runtime.state
    state.players[P1].health = 3
    state.players[P3].health = 3
    health_before = tuple(int(state.players[player].health) for player in (P1, P2, P3))
    enter_play(runtime, 1, 1)
    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=PEACH_GARDEN,
                materials=(ids[1][0],),
                targets=(P1, P2, P3),
                reason="test/s0-invalid-vs-canceled",
            ),
        ),
    )
    outcome = execution.outcome
    nullifications = outcome.nullifications
    effect_ids = tuple(int(effect.id) for effect in outcome.effects)
    nullified_effect_matches = bool(
        len(nullifications) == 1
        and nullifications[0].effect.target_effect is not None
        and int(nullifications[0].effect.target_effect) == effect_ids[0]
        and len(set(effect_ids)) == len(effect_ids)
    )
    recoveries: list[tuple[int, int, int] | None] = []
    for result in outcome.results:
        recovery = result.recovery
        recoveries.append(
            None
            if recovery is None
            else (int(recovery.target), recovery.health_before, recovery.health_after)
        )
    observation = InvalidVersusCanceledObservation(
        use_targets=tuple(int(target) for target in outcome.use.targets),
        outcome_targets=tuple(int(target) for target in outcome.targets),
        effect_targets=tuple((int(effect.target), effect.order) for effect in outcome.effects),
        canceled=tuple(bool(result.canceled) for result in outcome.results),
        invalidated=tuple(result.invalidated_by for result in outcome.results),
        recoveries=tuple(recoveries),
        nullify_prompts=tuple(script.nullify_asks),
        nullification_summary=tuple(
            (int(item.user), int(item.card), bool(item.effective)) for item in nullifications
        ),
        nullified_effect_matches=nullified_effect_matches,
        health_before=health_before,
        health_after=tuple(int(state.players[player].health) for player in (P1, P2, P3)),
        hands=tuple((int(player), _sorted_hand_names(state, player)) for player in (P1, P2, P3)),
        discard=tuple(int(card) for card in state.cards_in(DISCARD)),
        processing=tuple(int(card) for card in state.cards_in(PROCESSING)),
        pending_effects=_pending_effect_count(rules, outcome),
        invariants_clean=not state.invariant_violations(),
    )
    return observation, ids


def test_ineffective_target_has_no_nullification_window_while_effective_is_canceled() -> None:
    observation, ids = _run_invalid_versus_canceled()
    p3_nullify = ids[3][0]
    base_card = ids[1][0]
    expected = InvalidVersusCanceledExpectation(
        use_targets=(1, 2, 3),
        outcome_targets=(1, 2, 3),
        effect_targets=((1, 0), (2, 1), (3, 2)),
        canceled=(True, False, False),
        invalidated=(None, PEACH_GARDEN, None),
        recoveries=(None, None, (3, 3, 4)),
        nullify_prompts=(3,),
        nullification_summary=((3, p3_nullify, True),),
        health_before=(3, 4, 3),
        health_after=(3, 4, 4),
        hands=(
            (1, (SLASH,)),
            (2, (SLASH,)),
            (3, (PEACH,)),
        ),
        discard=(p3_nullify, base_card),
        processing=(),
        pending_effects=0,
    )
    assert _invalid_versus_canceled_violations(observation, expected) == set()


def test_ineffective_target_oracle_rejects_counterfactual_mutations() -> None:
    observation, ids = _run_invalid_versus_canceled()
    p3_nullify = ids[3][0]
    base_card = ids[1][0]
    valid = InvalidVersusCanceledExpectation(
        use_targets=(1, 2, 3),
        outcome_targets=(1, 2, 3),
        effect_targets=((1, 0), (2, 1), (3, 2)),
        canceled=(True, False, False),
        invalidated=(None, PEACH_GARDEN, None),
        recoveries=(None, None, (3, 3, 4)),
        nullify_prompts=(3,),
        nullification_summary=((3, p3_nullify, True),),
        health_before=(3, 4, 3),
        health_after=(3, 4, 4),
        hands=(
            (1, (SLASH,)),
            (2, (SLASH,)),
            (3, (PEACH,)),
        ),
        discard=(p3_nullify, base_card),
        processing=(),
        pending_effects=0,
    )
    assert _invalid_versus_canceled_violations(observation, valid) == set()
    assert "P1_TARGET_HISTORY" in _invalid_versus_canceled_violations(
        observation, replace(valid, outcome_targets=(1, 3))
    )
    assert "P2_INVALID_VERSUS_CANCELED" in _invalid_versus_canceled_violations(
        observation, replace(valid, canceled=(True, True, False))
    )
    assert "P2_INVALID_VERSUS_CANCELED" in _invalid_versus_canceled_violations(
        observation, replace(valid, invalidated=(None, None, None))
    )
    assert "P2_INVALID_VERSUS_CANCELED" in _invalid_versus_canceled_violations(
        observation, replace(valid, recoveries=(None, (2, 4, 4), (3, 3, 4)))
    )
    assert "P3_NULLIFY_WINDOW_AND_LINK" in _invalid_versus_canceled_violations(
        observation, replace(valid, nullify_prompts=(2, 3))
    )
    assert "P3_NULLIFY_WINDOW_AND_LINK" in _invalid_versus_canceled_violations(
        observation, replace(valid, nullification_summary=((3, p3_nullify, False),))
    )
    assert "P4_HEALTH_AND_MATERIALS" in _invalid_versus_canceled_violations(
        observation, replace(valid, health_after=(3, 4, 3))
    )
    assert "P4_HEALTH_AND_MATERIALS" in _invalid_versus_canceled_violations(
        observation, replace(valid, discard=(base_card, p3_nullify))
    )
    assert "P5_INVARIANTS" in _invalid_versus_canceled_violations(
        replace(observation, invariants_clean=False), valid
    )


@dataclass(frozen=True, slots=True)
class SlashInvalidityObservation:
    first_status: str
    first_invalidated: str | None
    first_dealt: int | None
    second_status: str
    second_invalidated: str | None
    second_dealt: int | None
    evade_prompts: tuple[int, ...]
    defender_health: int
    defender_hand: tuple[str, ...]
    defender_equipment: tuple[str, ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    invariants_clean: bool


@dataclass(frozen=True, slots=True)
class SlashInvalidityExpectation:
    first_status: str
    first_invalidated: str | None
    first_dealt: int | None
    second_status: str
    second_invalidated: str | None
    second_dealt: int | None
    evade_prompts: tuple[int, ...]
    defender_health: int
    defender_hand: tuple[str, ...]
    defender_equipment: tuple[str, ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]


def _slash_invalidity_violations(
    observation: SlashInvalidityObservation,
    expected: SlashInvalidityExpectation,
) -> set[str]:
    violations: set[str] = set()
    if (
        observation.first_status != expected.first_status
        or observation.first_invalidated != expected.first_invalidated
        or observation.first_dealt != expected.first_dealt
        or observation.second_status != expected.second_status
        or observation.second_invalidated != expected.second_invalidated
        or observation.second_dealt != expected.second_dealt
    ):
        violations.add("Q1_SLASH_OUTCOMES")
    if observation.evade_prompts != expected.evade_prompts:
        violations.add("Q2_RESPONSE_WINDOWS")
    if (
        observation.defender_health != expected.defender_health
        or observation.defender_hand != expected.defender_hand
        or observation.defender_equipment != expected.defender_equipment
        or observation.discard != expected.discard
        or observation.processing != expected.processing
    ):
        violations.add("Q3_HEALTH_AND_CARDS")
    if not observation.invariants_clean:
        violations.add("Q4_INVARIANTS")
    return violations


def _give_from_deck(
    state: GameState, player: PlayerId, name: str, *, red: bool | None = None
) -> CardId:
    card = next(
        card
        for card in state.cards_in(DECK)
        if state.cards[card].name == name
        and (red is None or is_red(state.cards[card]) == red)
        and card not in state.hand(player)
    )
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(card for card in state.cards_in(DECK) if state.cards[card].name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _run_slash_invalidity() -> tuple[SlashInvalidityObservation, dict[str, CardId]]:
    prompts: list[int] = []

    def chooser(observation: Observation, _request: DecisionRequest, choice: Any) -> Selection:
        prompts.append(int(observation.observer))
        if choice.kind == "optional":
            return Selection("none")
        return Selection("option", handle=choice.options[0].handle)

    runtime, rules, _recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3),
        policies={player: ScriptedPolicy(chooser) for player in (P1, P2, P3)},
    )
    state = runtime.state
    _equip_from_deck(state, P1, QINGGANG)
    _equip_from_deck(state, P2, RENWANG)
    first_slash = _give_from_deck(state, P1, SLASH, red=False)
    second_slash = _give_from_deck(state, P3, SLASH, red=False)
    evade = _give_from_deck(state, P2, EVADE)
    enter_play(runtime, 1, 1)
    first = drive(runtime, rules.use_slash(P1, first_slash, P2))
    enter_play(runtime, 3, 1)
    second = drive(runtime, rules.use_slash(P3, second_slash, P2))
    observation = SlashInvalidityObservation(
        first_status=first.status.value,
        first_invalidated=first.invalidated_by,
        first_dealt=None if first.damage is None else first.damage.dealt,
        second_status=second.status.value,
        second_invalidated=second.invalidated_by,
        second_dealt=None if second.damage is None else second.damage.dealt,
        evade_prompts=tuple(prompts),
        defender_health=int(state.players[P2].health),
        defender_hand=_sorted_hand_names(state, P2),
        defender_equipment=tuple(
            sorted(
                state.cards[card].name for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
            )
        ),
        discard=tuple(int(card) for card in state.cards_in(DISCARD)),
        processing=tuple(int(card) for card in state.cards_in(PROCESSING)),
        invariants_clean=not state.invariant_violations(),
    )
    return observation, {
        "first_slash": first_slash,
        "second_slash": second_slash,
        "evade": evade,
    }


def test_skill_invalidity_disables_armor_for_one_slash_and_armor_invalidity_resumes() -> None:
    observation, cards = _run_slash_invalidity()
    expected = SlashInvalidityExpectation(
        first_status=BasicUseStatus.DAMAGED.value,
        first_invalidated=None,
        first_dealt=1,
        second_status=BasicUseStatus.INVALIDATED.value,
        second_invalidated=RENWANG,
        second_dealt=None,
        evade_prompts=(2,),
        defender_health=3,
        defender_hand=(EVADE,),
        defender_equipment=(RENWANG,),
        discard=(cards["first_slash"], cards["second_slash"]),
        processing=(),
    )
    assert _slash_invalidity_violations(observation, expected) == set()
    assert "Q1_SLASH_OUTCOMES" in _slash_invalidity_violations(
        observation, replace(expected, first_invalidated=RENWANG)
    )
    assert "Q1_SLASH_OUTCOMES" in _slash_invalidity_violations(
        observation, replace(expected, second_status=BasicUseStatus.DAMAGED.value)
    )
    assert "Q2_RESPONSE_WINDOWS" in _slash_invalidity_violations(
        observation, replace(expected, evade_prompts=(2, 2))
    )
    assert "Q3_HEALTH_AND_CARDS" in _slash_invalidity_violations(
        observation, replace(expected, defender_health=2)
    )
    assert "Q3_HEALTH_AND_CARDS" in _slash_invalidity_violations(
        observation, replace(expected, defender_hand=())
    )
    assert "Q3_HEALTH_AND_CARDS" in _slash_invalidity_violations(
        observation, replace(expected, defender_equipment=())
    )
    assert "Q3_HEALTH_AND_CARDS" in _slash_invalidity_violations(
        observation, replace(expected, processing=(cards["second_slash"],))
    )
    assert "Q4_INVARIANTS" in _slash_invalidity_violations(
        replace(observation, invariants_clean=False), expected
    )
