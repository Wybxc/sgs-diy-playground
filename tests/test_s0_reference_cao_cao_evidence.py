"""Independent full-duty evidence for standard/標 曹操 奸雄.

Source: bahamut-2018.3-16 sn=124 standard/標 曹操's 奸雄 ("after you are
damaged, you may obtain all physical cards corresponding to the card of this
damage's channel"), read with sn=117's obtain/processing-zone rules and sn=118
H/J's damage-after fact. The oracle below derives expected decisions,
invocation lifecycle, destinations of every channel material and remaining
target consequences from scenario inputs without calling production helpers.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.cao_cao import HUJIA, JIANXIONG, CaoCao
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    DamageNature,
    ObtainDamageChannelCards,
    PublicSourceZone,
    RuleContext,
    RuleViolation,
)
from sgs.rules.sdk import General, Skill, VirtualCard
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicCardRules,
)
from sgs.rules.standard_military.delayed import LIGHTNING
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.tricks import (
    DUEL,
    SAVAGE,
    TrickCardRules,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option
from tests.test_s0_reference_general_evidence import _book, _grant, _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
DECK = ZoneRef(ZoneKind.DECK)
JIANXIONG_REASON = f"{JIANXIONG}/activate"
RESCUE_REASON = "standard_military.basic/dying_rescue"
LABELS = ("发动【奸雄】", "不发动")
ACCEPT = ("opportunity", "started", "committed", "completed")
DECLINE = ("opportunity", "started", "declined", "completed")

TWO_CARD_SLASH = SkillId("test.cao-cao-evidence.two-card-slash")
WRONG_ACTOR_PROBE = SkillId("test.cao-cao-evidence.wrong-actor-probe")
TAKE_CHANNEL_PROBE = SkillId("test.cao-cao-evidence.take-channel-probe")


def _accept_optional(choice: ChoiceView) -> Selection:
    assert choice.kind == "optional"
    child = choice.children[0]
    assert child.kind == "options"
    return Selection("some", items=(pick(child.options[0].handle),))


class _ChoicePolicy:
    def __init__(self, *, accept_jianxiong: bool, accept_rescue: bool = False) -> None:
        self.accept_jianxiong = accept_jianxiong
        self.accept_rescue = accept_rescue
        self.labels: dict[str, tuple[str, ...]] = {}

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        reason = request.context.reason
        if reason == RESCUE_REASON:
            return _accept_optional(choice) if self.accept_rescue else Selection("none")
        if reason == JIANXIONG_REASON:
            assert choice.kind == "options"
            self.labels[reason] = tuple(option.label for option in choice.options)
            return pick(choice.options[0 if self.accept_jianxiong else 1].handle)
        if choice.kind == "optional":
            return Selection("none")
        return first_option(choice)


class _TwoCardSlash(General):
    id = "test.cao-cao-evidence.two-card-slash"
    name = "two-card-slash"
    faction = "test"
    max_health = 4

    slash = Skill("双牌化杀", id=TWO_CARD_SLASH)

    @slash.view_as()
    def view_as_slash(self: BoundPlayer, use: str) -> tuple[VirtualCard, ...]:
        if use != "play" or len(self.hand) < 2:
            return ()
        return (VirtualCard(name=SLASH, materials=self.hand[:2], use=use),)


class _WrongActorProbe(General):
    id = "test.cao-cao-evidence.wrong-actor-probe"
    name = "wrong-actor-probe"
    faction = "test"
    max_health = 4

    probe = Skill("错误取得探针", id=WRONG_ACTOR_PROBE)

    @probe.trigger(DAMAGE_AFTER.where(lambda self, event: event.target != self.id))
    async def attempt_foreign_channel(self: BoundPlayer, event: Damage) -> None:
        try:
            await self.obtain_damage_channel_cards(event, message="非法探针取得伤害管道")
        except RuleViolation:
            return


class _TakeChannelProbe(General):
    id = "test.cao-cao-evidence.take-channel-probe"
    name = "take-channel-probe"
    faction = "test"
    max_health = 4

    probe = Skill("先取伤害管道探针", id=TAKE_CHANNEL_PROBE)

    @probe.trigger(DAMAGE_AFTER.where(lambda self, event: event.target != self.id))
    async def take_first(self: BoundPlayer, event: Damage) -> None:
        cards = self.damage_channel_cards(event)
        if not cards:
            return
        await self.commit_skill()
        await self.obtain_card(
            cards[0],
            from_zone=PublicSourceZone.PROCESSING,
            message="探针：先取得处理区的伤害管道牌",
        )


@dataclass(frozen=True, slots=True)
class JianxiongObservation:
    scenario: str
    decision_reasons: tuple[str, ...]
    labels: tuple[tuple[str, ...], ...]
    invocation_statuses: tuple[str, ...]
    acquired_names: tuple[str, ...]
    channel_zones: tuple[str | None, ...]
    hand_names: tuple[str, ...]
    processing_empty: bool
    acquisition_linked_to_damage_after: bool
    owner_health: int
    owner_alive: bool
    other_health: tuple[tuple[int, int], ...]
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "slash_accept": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("杀",),
        "zones": ("hand",),
        "hand": ("杀",),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "slash_decline": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": DECLINE,
        "acquired": (),
        "zones": ("discard",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "slash_no_grant": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": ("discard",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "slash_revoked_grant": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": ("discard",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "other_player_target": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": ("discard",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 4,
        "owner_alive": True,
        "other_health": ((2, 3), (3, 4)),
    },
    "converted_two_material_accept": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("杀", "杀"),
        "zones": ("hand", "hand"),
        "hand": ("杀", "杀"),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "two_point_slash_once": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("杀",),
        "zones": ("hand",),
        "hand": ("杀",),
        "processing_empty": True,
        "linked": True,
        "owner_health": 2,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "duel_accept": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("决斗",),
        "zones": ("hand",),
        "hand": ("决斗",),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "cardless_skill_damage": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": (),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "lightning_judge_accept": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("闪电",),
        "zones": ("hand",),
        "hand": ("闪电",),
        "processing_empty": True,
        "linked": True,
        "owner_health": 1,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "savage_mid_settlement_accept": {
        "decisions": (JIANXIONG_REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("南蛮入侵",),
        "zones": ("hand",),
        "hand": ("南蛮入侵",),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 3), (3, 3), (4, 4)),
    },
    "dying_rescued_accept": {
        "decisions": (RESCUE_REASON, JIANXIONG_REASON),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "acquired": ("杀",),
        "zones": ("hand",),
        "hand": ("杀",),
        "processing_empty": True,
        "linked": True,
        "owner_health": 1,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
    "dying_dead_no_offer": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": ("discard",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 0,
        "owner_alive": False,
        "other_health": ((2, 4),),
    },
    "channel_taken_before_offer": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": ("hand",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4), (3, 4)),
    },
    "wrong_actor_action_rejected": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "acquired": (),
        "zones": ("discard",),
        "hand": (),
        "processing_empty": True,
        "linked": True,
        "owner_health": 3,
        "owner_alive": True,
        "other_health": ((2, 4),),
    },
}


def _violations(observation: JianxiongObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"JX0_SCENARIO"}
    actual = {
        "decisions": observation.decision_reasons,
        "labels": observation.labels,
        "statuses": observation.invocation_statuses,
        "acquired": observation.acquired_names,
        "zones": observation.channel_zones,
        "hand": observation.hand_names,
        "processing_empty": observation.processing_empty,
        "linked": observation.acquisition_linked_to_damage_after,
        "owner_health": observation.owner_health,
        "owner_alive": observation.owner_alive,
        "other_health": observation.other_health,
    }
    violations: set[str] = set()
    for key, expected_value in expected.items():
        if actual[key] != expected_value:
            violations.add(f"JX_{key.upper()}")
    if not observation.invariants_clean:
        violations.add("JX_INVARIANTS")
    return violations


def _find(
    state: Any,
    *,
    name: str | None = None,
    suit: str | None = None,
    rank: int | None = None,
) -> CardId:
    for card in state.cards_in(DECK):
        face = state.cards[card]
        if name is not None and face.name != name:
            continue
        if suit is not None and face.suit != suit:
            continue
        if rank is not None and face.rank != rank:
            continue
        return card
    raise AssertionError(f"target deck has no matching {name}/{suit}/{rank}")


def _observe(
    scenario: str,
    *,
    runtime: Any,
    recorder: Any,
    policy: _ChoicePolicy,
    channel_cards: tuple[CardId, ...],
) -> JianxiongObservation:
    state = runtime.state
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    damage_after_ids = {event.id for event in events if event.timing == "damage.after"}
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.context in {JIANXIONG_REASON, RESCUE_REASON}
    ]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JIANXIONG
    ]
    acquisition_events = [
        event
        for event in events
        if event.timing == "cards_moved"
        and event.source_skill is not None
        and str(event.source_skill) == str(JIANXIONG)
        and str(event.payload.get("reason", "")).startswith("奸雄")
    ]
    acquired_names = tuple(
        state.cards[CardId(int(move["card"]))].name
        for event in acquisition_events
        for move in event.payload.get("moves", ())
    )
    acquisition_linked = all(
        event.parent in damage_after_ids
        and all(
            move.get("to_kind") == "hand" and move.get("to_owner") == int(P1)
            for move in event.payload.get("moves", ())
        )
        for event in acquisition_events
    )
    if acquisition_events:
        acquisition_linked = acquisition_linked and bool(acquired_names)
    zones = tuple(
        None if (location := state.location_of(card)) is None else str(location.kind.value)
        for card in channel_cards
    )
    other_health = tuple(
        (int(player.id), int(player.health))
        for player in sorted(state.players.values(), key=lambda item: item.seat)
        if player.id != P1
    )
    return JianxiongObservation(
        scenario=scenario,
        decision_reasons=tuple(record.context for record in decisions),
        labels=tuple(policy.labels.values()),
        invocation_statuses=tuple(record.status for record in invocations),
        acquired_names=acquired_names,
        channel_zones=zones,
        hand_names=tuple(sorted(state.cards[card].name for card in state.hand(P1))),
        processing_empty=not state.cards_in(PROCESSING),
        acquisition_linked_to_damage_after=acquisition_linked,
        owner_health=state.players[P1].health,
        owner_alive=state.players[P1].alive,
        other_health=other_health,
        invariants_clean=not state.invariant_violations(),
    )


def _run(scenario: str) -> JianxiongObservation:
    grant_jianxiong = scenario not in {
        "slash_no_grant",
        "slash_revoked_grant",
        "other_player_target",
        "wrong_actor_action_rejected",
    }
    accept_jianxiong = scenario not in {"slash_decline", "dying_dead_no_offer"}
    accept_rescue = scenario == "dying_rescued_accept"
    policy = _ChoicePolicy(
        accept_jianxiong=accept_jianxiong,
        accept_rescue=accept_rescue,
    )
    probe: type[General] | None = None
    if scenario == "wrong_actor_action_rejected":
        probe = _WrongActorProbe
    elif scenario == "channel_taken_before_offer":
        probe = _TakeChannelProbe
    extra = (_TwoCardSlash,) if scenario == "converted_two_material_accept" else ()
    book_generals = (CaoCao, *extra, *(() if probe is None else (probe,)))
    seats: tuple[int, ...] = (
        (1, 2, 3, 4)
        if scenario == "savage_mid_settlement_accept"
        else (
            (1, 2, 3)
            if scenario in {"other_player_target", "channel_taken_before_offer"}
            else (1, 2)
        )
    )
    hands: dict[int, tuple[str, ...]] = {1: (), 2: ()}
    if scenario == "slash_accept":
        hands[2] = (SLASH,)
    elif scenario in {
        "slash_decline",
        "slash_no_grant",
        "slash_revoked_grant",
        "dying_rescued_accept",
        "dying_dead_no_offer",
        "wrong_actor_action_rejected",
    }:
        hands[2] = (SLASH,)
        if scenario == "dying_rescued_accept":
            hands[1] = (PEACH,)
    elif scenario == "other_player_target":
        hands = {1: (), 2: (), 3: (SLASH,)}
    elif scenario == "channel_taken_before_offer":
        hands = {1: (), 2: (SLASH,), 3: ()}
    elif scenario == "converted_two_material_accept":
        hands[2] = (SLASH, SLASH)
    elif scenario == "two_point_slash_once":
        hands[2] = (WINE, SLASH)
    elif scenario == "duel_accept":
        hands[2] = (DUEL,)
    elif scenario == "savage_mid_settlement_accept":
        hands[4] = (SAVAGE,)

    runtime, recorder, _ids = _runtime(
        hands,
        seats=seats,
        book=_book(*book_generals),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    BasicCardRules(runtime)
    if grant_jianxiong:
        _grant(state, P1, JIANXIONG)
    if scenario == "slash_revoked_grant":
        state.players[P1].skills.clear()
    if scenario == "converted_two_material_accept":
        _grant(state, P2, TWO_CARD_SLASH)
    if scenario == "wrong_actor_action_rejected":
        _grant(state, P2, WRONG_ACTOR_PROBE)
    if scenario == "channel_taken_before_offer":
        _grant(state, P3, TAKE_CHANNEL_PROBE)

    channel_cards: tuple[CardId, ...] = ()
    if scenario in {
        "slash_accept",
        "slash_decline",
        "slash_no_grant",
        "slash_revoked_grant",
        "dying_rescued_accept",
        "dying_dead_no_offer",
        "wrong_actor_action_rejected",
    }:
        slash = state.hand(P2)[0]
        channel_cards = (slash,)
        if scenario in {"dying_rescued_accept", "dying_dead_no_offer"}:
            state.players[P1].health = 1
        enter_play(runtime, 2, 1)
        drive(runtime, BasicCardRules(runtime).use_slash(P2, slash, P1))
    elif scenario == "channel_taken_before_offer":
        slash = state.hand(P2)[0]
        channel_cards = (slash,)
        enter_play(runtime, 2, 1)
        drive(runtime, BasicCardRules(runtime).use_slash(P2, slash, P1))
    elif scenario == "other_player_target":
        slash = state.hand(P3)[0]
        channel_cards = (slash,)
        enter_play(runtime, 3, 1)
        drive(runtime, BasicCardRules(runtime).use_slash(P3, slash, P2))
    elif scenario == "converted_two_material_accept":
        materials = state.hand(P2)
        channel_cards = materials
        enter_play(runtime, 2, 1)
        drive(
            runtime,
            use_card(
                BasicCardRules(runtime),
                UseCardRequest(
                    user=P2,
                    name=SLASH,
                    materials=materials,
                    targets=(P1,),
                    source_skill=TWO_CARD_SLASH,
                    source_instance=1,
                    reason="测试：双牌视为杀",
                ),
            ),
        )
    elif scenario == "two_point_slash_once":
        wine, slash = state.hand(P2)
        channel_cards = (slash,)
        enter_play(runtime, 2, 1)
        drive(runtime, BasicCardRules(runtime).use_wine(P2, wine))
        drive(runtime, BasicCardRules(runtime).use_slash(P2, slash, P1))
    elif scenario == "duel_accept":
        duel = state.hand(P2)[0]
        channel_cards = (duel,)
        enter_play(runtime, 2, 1)
        drive(runtime, TrickCardRules(runtime).use_duel(P2, duel, P1))
    elif scenario == "cardless_skill_damage":
        drive(runtime, RuleContext(runtime).damage(P2, P1, 1, nature=DamageNature.NORMAL))
    elif scenario == "lightning_judge_accept":
        lightning = _find(state, name=LIGHTNING)
        state.move_cards((lightning,), ZoneRef(ZoneKind.JUDGE, P1))
        judgment = _find(state, suit="spade", rank=2)
        if judgment in state.cards_in(DECK):
            state.move_cards((judgment,), ZoneRef(ZoneKind.DISCARD))
        state.move_cards((judgment,), DECK, placement="top")
        channel_cards = (lightning,)
        runtime.set_phase_context(1, P1, "judge")
        drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P1))
    elif scenario == "savage_mid_settlement_accept":
        savage = state.hand(P4)[0]
        channel_cards = (savage,)
        enter_play(runtime, 4, 1)
        drive(runtime, TrickCardRules(runtime).use_savage(P4, savage))
    else:
        raise AssertionError(f"unknown scenario {scenario}")
    return _observe(
        scenario,
        runtime=runtime,
        recorder=recorder,
        policy=policy,
        channel_cards=channel_cards,
    )


def test_jianxiong_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_jianxiong_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("slash_accept")
    assert _violations(valid) == set()
    assert "JX_DECISIONS" in _violations(replace(valid, decision_reasons=()))
    assert "JX_LABELS" in _violations(replace(valid, labels=(("接受", "拒绝"),)))
    assert "JX_STATUSES" in _violations(replace(valid, invocation_statuses=DECLINE))
    assert "JX_ACQUIRED" in _violations(replace(valid, acquired_names=()))
    assert "JX_ZONES" in _violations(replace(valid, channel_zones=("discard",)))
    assert "JX_HAND" in _violations(replace(valid, hand_names=()))
    assert "JX_PROCESSING_EMPTY" in _violations(replace(valid, processing_empty=False))
    assert "JX_LINKED" in _violations(replace(valid, acquisition_linked_to_damage_after=False))
    assert "JX_OWNER_HEALTH" in _violations(replace(valid, owner_health=4))
    assert "JX_OWNER_ALIVE" in _violations(replace(valid, owner_alive=False))
    assert "JX_OTHER_HEALTH" in _violations(replace(valid, other_health=((2, 3),)))
    assert "JX_INVARIANTS" in _violations(replace(valid, invariants_clean=False))


def test_obtain_damage_channel_cards_rejects_stale_outside_window_reuse() -> None:
    runtime, recorder, _ids = _runtime({}, seats=(1, 2), book=_book(CaoCao))
    BasicCardRules(runtime)
    state = runtime.state
    _grant(state, P1, JIANXIONG)
    card = state.cards_in(DECK)[0]
    state.move_cards((card,), PROCESSING)
    damage = Damage(
        source=P2,
        target=P1,
        amount=1,
        nature=DamageNature.NORMAL,
        card=card,
        health_after=3,
        target_alive=True,
    )
    before = state.snapshot()
    before_records = len(recorder.records)
    with pytest.raises(RuleViolation, match=r"only during damage\.after"):
        drive(
            runtime,
            ObtainDamageChannelCards(
                actor=P1,
                damage=damage,
                reason="过期伤害管道探针",
                source_skill=JIANXIONG,
            ).bind(RuleContext(runtime)),
        )
    assert state.snapshot() == before
    assert len(recorder.records) == before_records
    assert state.location_of(card) == PROCESSING

    # A real damage.after acquisition is one-shot: reusing its Damage fact
    # after the window closed is rejected and leaves the already acquired card
    # in hand without moving it again.
    policy = _ChoicePolicy(accept_jianxiong=True)
    runtime2, _recorder2, _ids2 = _runtime(
        {2: (SLASH,)},
        seats=(1, 2),
        book=_book(CaoCao),
        policy=ScriptedPolicy(policy),
    )
    state2 = runtime2.state
    _grant(state2, P1, JIANXIONG)
    slash = state2.hand(P2)[0]
    enter_play(runtime2, 2, 1)
    drive(runtime2, BasicCardRules(runtime2).use_slash(P2, slash, P1))
    stale = Damage(
        source=P2,
        target=P1,
        amount=1,
        nature=DamageNature.NORMAL,
        card=slash,
        health_after=3,
        target_alive=True,
    )
    snapshot = state2.snapshot()
    with pytest.raises(RuleViolation, match=r"only during damage\.after"):
        drive(
            runtime2,
            ObtainDamageChannelCards(
                actor=P1,
                damage=stale,
                reason="复用伤害管道探针",
                source_skill=JIANXIONG,
            ).bind(RuleContext(runtime2)),
        )
    assert state2.snapshot() == snapshot
    assert state2.hand(P1) == (slash,)


def test_cao_cao_reference_class_compiles_complete_jianxiong_and_hujia() -> None:
    compiled = CaoCao.compile()
    definition = compiled.definition
    assert (
        definition.id,
        definition.name,
        definition.faction,
        definition.gender,
        definition.max_health,
    ) == ("standard.cao_cao", "曹操", "魏", "male", 4)
    assert definition.skills == (JIANXIONG, HUJIA)
    assert definition.initial_skills == (JIANXIONG, HUJIA)
    by_id = {skill.id: skill for skill in compiled.skills}
    assert set(by_id) == {JIANXIONG, HUJIA}
    assert by_id[JIANXIONG].display_name == "奸雄"
    assert by_id[JIANXIONG].tags == frozenset()
    assert len(by_id[JIANXIONG].triggers) == 1
    assert by_id[JIANXIONG].triggers[0].timing == "damage.after"
    assert by_id[HUJIA].display_name == "护驾"
    assert {str(tag) for tag in by_id[HUJIA].tags} == {"lord"}
    assert len(by_id[HUJIA].response_assists) == 1
