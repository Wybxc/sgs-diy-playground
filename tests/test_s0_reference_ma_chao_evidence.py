"""Full-duty evidence for standard/標 马超·马术 and 铁骑.

The source facts are distilled from bahamut-2018.3-16 sn=125 (standard/標
马超), sn=117 (move and target-settlement windows), and sn=110 (directed
distance). Every positive and negative scenario uses real compiled content and
the production BasicCardRules/card-use response path.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.ma_chao import MASHU, TIEJI, MaChao
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, RuleEffectRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import rule_effect_ledger
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, SkillTag
from sgs.rules.standard_military.basic import (
    EVADE,
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import (
    _accept_first,
    _book,
    _grant,
    _runtime,
)

P1, P2, P3, P4, P6 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4), PlayerId(6)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
EVADE_REASON = "standard_military.basic/evade"
BAGUA_REASON = "standard_military.armor/bagua"


@dataclass(frozen=True, slots=True)
class GeneralObservation:
    name: str
    faction: str
    max_health: int
    skills: tuple[str, ...]
    tags: tuple[tuple[str, frozenset[SkillTag]], ...]


def _general_violations(observation: GeneralObservation) -> set[str]:
    violations: set[str] = set()
    if observation.name != "马超":
        violations.add("M0_NAME")
    if observation.faction != "蜀":
        violations.add("M1_FACTION")
    if observation.max_health != 4:
        violations.add("M2_MAX_HEALTH")
    if observation.skills != ("马术", "铁骑"):
        violations.add("M3_SKILL_MEMBERSHIP")
    expected_tags = {
        "马术": frozenset({SkillTag.LOCKED}),
        "铁骑": frozenset(),
    }
    if dict(observation.tags) != expected_tags:
        violations.add("M4_TAGS")
    return violations


@dataclass(frozen=True, slots=True)
class DistanceObservation:
    baseline: tuple[int, int, int, int]
    mashu_only: tuple[int, int, int, int]
    with_defensive_mount: tuple[int, int, int, int, int, int]
    with_both_mounts: tuple[int, int, int, int, int]
    after_mashu_revoked: tuple[int, int, int, int, int]
    slash_legal_without_mashu: bool
    slash_legal_with_mashu: bool


def _distance_violations(observation: DistanceObservation) -> set[str]:
    violations: set[str] = set()
    # Four queried pairs: P1->P4, P4->P1, P1->P6, P1->P3.
    if observation.baseline != (3, 3, 1, 2):
        violations.add("D1_BASE")
    if observation.mashu_only != (2, 3, 1, 1):
        violations.add("D2_OUTGOING_ONLY_AND_FLOOR")
    # Extra P3->P1 query: P3's defensive mount only lengthens incoming distance.
    if observation.with_defensive_mount != (2, 3, 1, 2, 2, 1):
        violations.add("D3_DEFENSIVE_MOUNT_DIRECTION")
    # Offensive mount and Mashu both reduce P1's outgoing distance.
    if observation.with_both_mounts != (1, 3, 1, 1, 2):
        violations.add("D4_OFFENSIVE_MOUNT_STACK")
    if observation.after_mashu_revoked != (2, 3, 1, 2, 2):
        violations.add("D5_REVOCATION")
    if observation.slash_legal_without_mashu is not False:
        violations.add("D6_ILLEGAL_WITHOUT_MASHU")
    if observation.slash_legal_with_mashu is not True:
        violations.add("D7_LEGAL_WITH_MASHU")
    return violations


@dataclass(frozen=True, slots=True)
class TiejiObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    tieji_decisions: tuple[tuple[int, str], ...]
    judgment_suits: tuple[str, ...]
    judgment_attribution_ok: bool
    other_decisions: tuple[tuple[int, str], ...]
    all_decisions_accepted: bool
    outcome_statuses: tuple[str, ...]
    target_healths: tuple[tuple[int, int], ...]
    target_hand_counts: tuple[tuple[int, int], ...]
    rule_effect_actions: tuple[str, ...]
    effects_active_after: int
    invariants_clean: bool


EXPECTED_TIEJI: dict[str, dict[str, Any]] = {
    "red_single_with_bagua_target": {
        "invocation_statuses": ("opportunity", "started", "committed", "completed"),
        "tieji_decisions": ((1, f"{TIEJI}/activate"),),
        "judgment_suits": ("heart",),
        "other_decisions": (),
        "outcome_statuses": (BasicUseStatus.DAMAGED.value,),
        "target_healths": ((2, 3),),
        "target_hand_counts": ((2, 1),),
        "rule_effect_actions": ("applied", "revoked"),
    },
    "black_single": {
        "invocation_statuses": ("opportunity", "started", "committed", "completed"),
        "tieji_decisions": ((1, f"{TIEJI}/activate"),),
        "judgment_suits": ("spade",),
        "other_decisions": ((2, EVADE_REASON),),
        "outcome_statuses": (BasicUseStatus.EVADED.value,),
        "target_healths": ((2, 4),),
        "target_hand_counts": ((2, 0),),
        "rule_effect_actions": (),
    },
    "declined": {
        "invocation_statuses": ("opportunity", "started", "declined", "completed"),
        "tieji_decisions": ((1, f"{TIEJI}/activate"),),
        "judgment_suits": (),
        "other_decisions": ((2, EVADE_REASON),),
        "outcome_statuses": (BasicUseStatus.EVADED.value,),
        "target_healths": ((2, 4),),
        "target_hand_counts": ((2, 0),),
        "rule_effect_actions": (),
    },
    "revoked": {
        "invocation_statuses": (),
        "tieji_decisions": (),
        "judgment_suits": (),
        "other_decisions": ((2, EVADE_REASON),),
        "outcome_statuses": (BasicUseStatus.EVADED.value,),
        "target_healths": ((2, 4),),
        "target_hand_counts": ((2, 0),),
        "rule_effect_actions": (),
    },
    "not_owner": {
        "invocation_statuses": (),
        "tieji_decisions": (),
        "judgment_suits": (),
        "other_decisions": ((2, EVADE_REASON),),
        "outcome_statuses": (BasicUseStatus.EVADED.value,),
        "target_healths": ((2, 4),),
        "target_hand_counts": ((2, 0),),
        "rule_effect_actions": (),
    },
    "multi_target_red_then_black": {
        "invocation_statuses": (
            "opportunity",
            "started",
            "committed",
            "completed",
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "tieji_decisions": ((1, f"{TIEJI}/activate"), (1, f"{TIEJI}/activate")),
        "judgment_suits": ("heart", "spade"),
        "other_decisions": ((3, EVADE_REASON),),
        "outcome_statuses": (
            BasicUseStatus.DAMAGED.value,
            BasicUseStatus.EVADED.value,
        ),
        "target_healths": ((2, 3), (3, 4)),
        "target_hand_counts": ((2, 1), (3, 0)),
        "rule_effect_actions": ("applied", "revoked"),
    },
}


def _tieji_violations(observation: TiejiObservation) -> set[str]:
    violations: set[str] = set()
    expected = EXPECTED_TIEJI.get(observation.scenario)
    if expected is None:
        return {"T0_SCENARIO"}
    for field, code in (
        ("invocation_statuses", "T1_INVOCATION"),
        ("tieji_decisions", "T2_DECISIONS"),
        ("judgment_suits", "T3_JUDGMENT"),
        ("other_decisions", "T4_RESPONSE_WINDOW"),
        ("outcome_statuses", "T5_OUTCOME"),
        ("target_healths", "T6_HEALTH"),
        ("target_hand_counts", "T7_MATERIALS"),
        ("rule_effect_actions", "T8_EFFECT_LIFECYCLE"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if not observation.judgment_attribution_ok:
        violations.add("T3_JUDGMENT_ATTRIBUTION")
    if not observation.all_decisions_accepted:
        violations.add("T2_DECISIONS_REJECTED")
    if observation.effects_active_after != 0:
        violations.add("T9_EFFECT_LEAK")
    if not observation.invariants_clean:
        violations.add("T10_INVARIANTS")
    return violations


class _TiejiPolicy:
    def __init__(self, *, accept_tieji: bool = True) -> None:
        self.accept_tieji = accept_tieji

    def __call__(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        if request.context.reason == f"{TIEJI}/activate":
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动【铁骑】", "不发动"]
            index = 0 if self.accept_tieji else 1
            return pick(choice.options[index].handle)
        return _accept_first(observation, request, choice)


def _card_in_deck(state: GameState, name: str) -> CardId:
    return next(card for card in state.cards_in(DECK) if state.cards[card].name == name)


def _put_draw_order(state: GameState, suits: tuple[str, ...]) -> None:
    deck = state.cards_in(DECK)
    selected: list[CardId] = []
    for suit in suits:
        card = next(
            candidate
            for candidate in deck
            if state.cards[candidate].suit == suit and candidate not in selected
        )
        selected.append(card)
    state.move_cards(tuple(selected), DISCARD)
    for card in reversed(selected):
        state.move_cards((card,), DECK, placement="top")
    assert tuple(state.cards_in(DECK)[: len(selected)]) == tuple(selected)


def _slash_legal_without_or_with_mashu(*, grant_mashu: bool) -> bool:
    runtime, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
        book=_book(MaChao),
    )
    state = runtime.state
    if grant_mashu:
        _grant(state, P1, MASHU)
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)
    try:
        outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P3))
    except BasicRuleViolation:
        return False
    return outcome.status is BasicUseStatus.DAMAGED


def _observe_distances() -> DistanceObservation:
    runtime, _recorder, _ids = _runtime(
        {},
        seats=(1, 2, 3, 4, 5, 6),
        book=_book(MaChao),
    )
    state = runtime.state
    rules = BasicCardRules(runtime)
    queries = rules.context.queries
    baseline = (
        queries.distance(P1, P4),
        queries.distance(P4, P1),
        queries.distance(P1, P6),
        queries.distance(P1, PlayerId(3)),
    )
    _grant(state, P1, MASHU)
    mashu_only = (
        queries.distance(P1, P4),
        queries.distance(P4, P1),
        queries.distance(P1, P6),
        queries.distance(P1, PlayerId(3)),
    )
    state.move_cards((_card_in_deck(state, "的卢"),), ZoneRef(ZoneKind.EQUIPMENT, PlayerId(3)))
    with_defensive_mount = (
        queries.distance(P1, P4),
        queries.distance(P4, P1),
        queries.distance(P1, P6),
        queries.distance(P1, PlayerId(3)),
        queries.distance(PlayerId(3), P1),
        queries.distance(P1, PlayerId(2)),
    )
    state.move_cards((_card_in_deck(state, "赤兔"),), ZoneRef(ZoneKind.EQUIPMENT, P1))
    with_both_mounts = (
        queries.distance(P1, P4),
        queries.distance(P4, P1),
        queries.distance(P1, P6),
        queries.distance(P1, PlayerId(3)),
        queries.distance(PlayerId(3), P1),
    )
    state.players[P1].skills[:] = [
        grant for grant in state.players[P1].skills if grant.skill != MASHU
    ]
    after_revoked = (
        queries.distance(P1, P4),
        queries.distance(P4, P1),
        queries.distance(P1, P6),
        queries.distance(P1, PlayerId(3)),
        queries.distance(PlayerId(3), P1),
    )
    return DistanceObservation(
        baseline=baseline,
        mashu_only=mashu_only,
        with_defensive_mount=with_defensive_mount,
        with_both_mounts=with_both_mounts,
        after_mashu_revoked=after_revoked,
        slash_legal_without_mashu=_slash_legal_without_or_with_mashu(grant_mashu=False),
        slash_legal_with_mashu=_slash_legal_without_or_with_mashu(grant_mashu=True),
    )


def _observe_tieji(scenario: str) -> TiejiObservation:
    accept_tieji = scenario != "declined"
    hands: dict[int, tuple[str, ...]]
    seats: tuple[int, ...]
    if scenario == "multi_target_red_then_black":
        hands = {1: (SLASH,), 2: (EVADE,), 3: (EVADE,)}
        seats = (1, 2, 3)
        suits = ("heart", "spade")
    elif scenario == "black_single":
        hands = {1: (SLASH,), 2: (EVADE,)}
        seats = (1, 2)
        suits = ("spade",)
    else:
        hands = {1: (SLASH,), 2: (EVADE,)}
        seats = (1, 2)
        suits = ("heart",)
    runtime, recorder, ids = _runtime(
        hands,
        seats=seats,
        book=_book(MaChao),
        policy=ScriptedPolicy(_TiejiPolicy(accept_tieji=accept_tieji)),
    )
    state = runtime.state
    if scenario == "not_owner":
        _grant(state, P2, TIEJI)
    else:
        _grant(state, P1, TIEJI)
        if scenario == "revoked":
            state.players[P1].skills[:] = []
    if scenario == "red_single_with_bagua_target":
        state.move_cards(
            (_card_in_deck(state, "八卦阵"),),
            ZoneRef(ZoneKind.EQUIPMENT, P2),
        )
    if scenario == "multi_target_red_then_black":
        state.move_cards(
            (_card_in_deck(state, "方天画戟"),),
            ZoneRef(ZoneKind.EQUIPMENT, P1),
        )
    _put_draw_order(state, suits)
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)
    slash = ids[1][0]
    if scenario == "multi_target_red_then_black":
        multi = drive(runtime, rules.use_slash_targets(P1, slash, (P2, P3)))
        statuses = tuple(result.status.value for result in multi.results)
        targets = (P2, P3)
    else:
        outcome = drive(runtime, rules.use_slash(P1, slash, P2))
        statuses = (outcome.status.value,)
        targets = (P2,)
    records = recorder.records
    invocations = [
        record
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == TIEJI
    ]
    judgments = [
        record
        for record in records
        if isinstance(record, EventRecord) and record.timing == "judgment"
    ]
    committed_ids = {record.invocation_id for record in invocations if record.status == "committed"}
    decisions = [record for record in records if isinstance(record, DecisionRecord)]
    tieji_decisions = tuple(
        (int(record.player), record.context)
        for record in decisions
        if record.context == f"{TIEJI}/activate"
    )
    other_decisions = tuple(
        (int(record.player), record.context)
        for record in decisions
        if record.context != f"{TIEJI}/activate"
    )
    effect_records = [record for record in records if isinstance(record, RuleEffectRecord)]
    tieji_effects = [record for record in effect_records if str(TIEJI) in record.source]
    return TiejiObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        tieji_decisions=tieji_decisions,
        judgment_suits=tuple(str(record.payload.get("suit")) for record in judgments),
        judgment_attribution_ok=all(
            record.source_skill == TIEJI and record.invocation_id in committed_ids
            for record in judgments
        ),
        other_decisions=other_decisions,
        all_decisions_accepted=all(record.accepted for record in decisions),
        outcome_statuses=statuses,
        target_healths=tuple((int(player), state.players[player].health) for player in targets),
        target_hand_counts=tuple((int(player), len(state.hand(player))) for player in targets),
        rule_effect_actions=tuple(record.action for record in tieji_effects),
        effects_active_after=len(rule_effect_ledger(runtime).active),
        invariants_clean=not state.invariant_violations(),
    )


def test_machao_metadata_and_locked_tag_match_source_oracle() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-reference-ma-chao",
            version="1",
            generals=(MaChao,),
        ),
        digest="7" * 64,
    )
    bundle = registry.resolve()
    definition = bundle.general("马超")
    compiled = MaChao.compile()
    observation = GeneralObservation(
        name=definition.name,
        faction=definition.faction,
        max_health=definition.max_health,
        skills=tuple(skill.display_name for skill in compiled.skills),
        tags=tuple((skill.display_name, skill.tags) for skill in compiled.skills),
    )

    assert _general_violations(observation) == set()
    assert definition.id == "standard.ma_chao"
    assert definition.initial_skills == (MASHU, TIEJI)


def test_mashu_distance_and_slash_legality_match_source_oracle() -> None:
    observation = _observe_distances()

    assert _distance_violations(observation) == set()


def test_tieji_full_duty_response_prohibition_and_target_scope_match_source_oracle() -> None:
    for scenario in (
        "red_single_with_bagua_target",
        "black_single",
        "declined",
        "revoked",
        "not_owner",
        "multi_target_red_then_black",
    ):
        observation = _observe_tieji(scenario)
        assert _tieji_violations(observation) == set(), scenario


def test_machao_counterfactual_mutations_are_rejected_by_same_oracles() -> None:
    metadata = GeneralObservation(
        name="马超",
        faction="蜀",
        max_health=4,
        skills=("马术", "铁骑"),
        tags=(("马术", frozenset({SkillTag.LOCKED})), ("铁骑", frozenset())),
    )
    assert _general_violations(metadata) == set()
    assert "M1_FACTION" in _general_violations(replace(metadata, faction="魏"))
    assert "M4_TAGS" in _general_violations(
        replace(
            metadata,
            tags=(("马术", frozenset()), ("铁骑", frozenset())),
        )
    )
    distance = _observe_distances()
    assert _distance_violations(distance) == set()
    assert "D2_OUTGOING_ONLY_AND_FLOOR" in _distance_violations(
        replace(distance, mashu_only=(3, 2, 1, 2))
    )
    assert "D6_ILLEGAL_WITHOUT_MASHU" in _distance_violations(
        replace(distance, slash_legal_without_mashu=True)
    )
    tieji = _observe_tieji("red_single_with_bagua_target")
    assert _tieji_violations(tieji) == set()
    assert "T4_RESPONSE_WINDOW" in _tieji_violations(
        replace(tieji, other_decisions=((2, EVADE_REASON),))
    )
    assert "T8_EFFECT_LIFECYCLE" in _tieji_violations(
        replace(tieji, rule_effect_actions=("applied",))
    )
    assert "T5_OUTCOME" in _tieji_violations(
        replace(tieji, outcome_statuses=(BasicUseStatus.EVADED.value,))
    )


def test_two_target_entries_for_the_same_player_do_not_share_a_judgment() -> None:
    """sn=117/125: the second red result cannot prevent the first entry's Evade."""

    from generals.da_qiao import LIULI, DaQiao
    from tests.test_s0_reference_daqiao_liuli_evidence import _LiuliPolicy

    transfer = _LiuliPolicy()

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if request.context.reason.startswith(str(LIULI)):
            return transfer(observation, request, view)
        return _accept_first(observation, request, view)

    runtime, recorder, ids = _runtime(
        {1: (SLASH,), 2: ("桃",), 3: (EVADE, EVADE)},
        seats=(1, 2, 3, 4),
        book=_book(MaChao, DaQiao),
        policy=ScriptedPolicy(choose),
    )
    state = runtime.state
    _grant(state, P1, TIEJI)
    _grant(state, P2, LIULI)
    state.move_cards((_card_in_deck(state, "方天画戟"),), ZoneRef(ZoneKind.EQUIPMENT, P1))
    _put_draw_order(state, ("spade", "heart"))
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)
    outcome = drive(runtime, rules.use_slash_targets(P1, ids[1][0], (P2, P3)))
    assert outcome.targets == (P3, P3)
    assert [result.status for result in outcome.results] == [
        BasicUseStatus.EVADED,
        BasicUseStatus.DAMAGED,
    ]
    assert len(state.hand(P3)) == 1 and state.players[P3].health == 3
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    specified = [record for record in events if record.timing == "card.target_specified"]
    after = [record for record in events if record.timing == "card.target" and record.actor == P1]
    assert len(specified) == len(after) == 2
    assert specified[-1].seq < after[0].seq
    assert [item.payload["card_effect"] for item in specified] == [e.id for e in outcome.effects]
    assert len({item.payload["target_entry"] for item in specified}) == 2
    assert not rule_effect_ledger(runtime).active
    assert not state.invariant_violations()
