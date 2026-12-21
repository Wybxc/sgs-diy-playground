"""Independent full-duty evidence for standard/標 郭嘉 天妒.

Source: bahamut-2018.3-16 sn=124 standard/標 郭嘉's 天妒 ("after the result of
your judgment is determined, you may obtain the judgment card"), read with
sn=118 G's judgment event and sn=117's card movement/processing rules. The
oracle below derives expected card destinations and invocation facts from the
scenario inputs and observed public trace facts without calling production
helpers.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.guo_jia import TIANDU, YIJI, GuoJia
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    JUDGMENT_BEFORE_RESULT,
    BoundPlayer,
    General,
    JudgmentProposal,
    Skill,
    TriggerActivation,
)
from sgs.rules.domain import RuleContext
from sgs.rules.standard_military.basic import BasicCardRules
from tests.helpers import ScriptedPolicy, drive
from tests.test_s0_reference_general_evidence import _book, _grant, _runtime

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
REASON = f"{TIANDU}/activate"
LABELS = ("发动【天妒】", "不发动")
ACCEPT = ("opportunity", "started", "committed", "completed")
DECLINE = ("opportunity", "started", "declined", "completed")
CLAIM_REASON = "天妒：获得本次判定牌"
REPLACE_SKILL = SkillId("test.tiandu-evidence.replace")


class _TianduPolicy:
    def __init__(self, accept: bool) -> None:
        self.accept = accept
        self.labels: dict[str, tuple[str, ...]] = {}

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        if request.context.reason == REASON:
            assert view.kind == "options"
            self.labels[request.context.reason] = tuple(option.label for option in view.options)
            return pick(view.options[0 if self.accept else 1].handle)
        raise AssertionError(f"unexpected decision {request.context.reason}")


class _ReplaceProbe(General):
    id = "test.tiandu-evidence.replace-probe"
    name = "replace-probe"
    faction = "test"
    max_health = 4

    replace = Skill("判定替换探针", id=REPLACE_SKILL)

    @replace.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: event.player == self.id),
        activation=TriggerActivation.MANDATORY,
    )
    async def replace_card(self: BoundPlayer, event: JudgmentProposal) -> None:
        await self.replace_judgment_card(
            self.hand[0],
            expected_card=event.card,
            message="证据：替换判定牌",
        )


def _put_on_top(state: Any, card: CardId) -> None:
    if card in state.cards_in(DECK):
        state.move_cards((card,), DISCARD)
    state.move_cards((card,), DECK, placement="top")


def _deck_card(state: Any, *, name: str | None = None, suit: str | None = None) -> CardId:
    for card in state.cards_in(DECK):
        face = state.cards[card]
        if name is not None and face.name != name:
            continue
        if suit is not None and face.suit != suit:
            continue
        return card
    raise AssertionError("target deck has no matching card")


@dataclass(frozen=True, slots=True)
class TianduObservation:
    scenario: str
    decision_reasons: tuple[str, ...]
    labels: tuple[tuple[str, ...], ...]
    invocation_statuses: tuple[str, ...]
    judged_card_in_hand: bool
    judged_card_in_discard: bool
    original_card_in_discard: bool
    processing_empty: bool
    hand_size: int
    claim_after_judgment: bool
    claim_attribution: str | None
    auto_discard_absent: bool
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "accept": {
        "decisions": (REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "judged_in_hand": True,
        "judged_in_discard": False,
        "original_in_discard": False,
        "hand_size": 1,
        "claim_later": True,
        "claim_source": str(TIANDU),
        "auto_discard_absent": True,
    },
    "decline": {
        "decisions": (REASON,),
        "labels": (LABELS,),
        "statuses": DECLINE,
        "judged_in_hand": False,
        "judged_in_discard": True,
        "original_in_discard": True,
        "hand_size": 0,
        "claim_later": True,
        "claim_source": None,
        "auto_discard_absent": False,
    },
    "absent_grant": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "judged_in_hand": False,
        "judged_in_discard": True,
        "original_in_discard": True,
        "hand_size": 0,
        "claim_later": True,
        "claim_source": None,
        "auto_discard_absent": False,
    },
    "other_owner_judgment": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "judged_in_hand": False,
        "judged_in_discard": True,
        "original_in_discard": True,
        "hand_size": 0,
        "claim_later": True,
        "claim_source": None,
        "auto_discard_absent": False,
    },
    "accept_after_replacement": {
        "decisions": (REASON,),
        "labels": (LABELS,),
        "statuses": ACCEPT,
        "judged_in_hand": True,
        "judged_in_discard": False,
        "original_in_discard": True,
        "hand_size": 1,
        "claim_later": True,
        "claim_source": str(TIANDU),
        "auto_discard_absent": True,
    },
}


def _violations(observation: TianduObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"T0_SCENARIO"}
    violations: set[str] = set()
    actual = {
        "decisions": observation.decision_reasons,
        "labels": observation.labels,
        "statuses": observation.invocation_statuses,
        "judged_in_hand": observation.judged_card_in_hand,
        "judged_in_discard": observation.judged_card_in_discard,
        "original_in_discard": observation.original_card_in_discard,
        "hand_size": observation.hand_size,
        "claim_later": observation.claim_after_judgment,
        "claim_source": observation.claim_attribution,
        "auto_discard_absent": observation.auto_discard_absent,
    }
    for key, expected_value in expected.items():
        if actual[key] != expected_value:
            violations.add(f"T_{key.upper()}")
    if not observation.processing_empty:
        violations.add("T_PROCESSING")
    if not observation.invariants_clean:
        violations.add("T_INVARIANTS")
    return violations


def _run(scenario: str) -> TianduObservation:
    accept = scenario in {"accept", "accept_after_replacement"}
    policy = _TianduPolicy(accept)
    book = _book(GuoJia, *(_ReplaceProbe,) if scenario == "accept_after_replacement" else ())
    runtime, recorder, _ids = _runtime({}, seats=(1, 2), book=book, policy=ScriptedPolicy(policy))
    state = runtime.state
    if scenario != "absent_grant":
        _grant(state, P1, TIANDU)
    if scenario == "accept_after_replacement":
        state.players[P1].skills.append(SkillGrant(2, REPLACE_SKILL))
    initial = _deck_card(state, name="杀")
    final = initial
    if scenario == "accept_after_replacement":
        replacement = _deck_card(state, name="闪")
        state.move_cards((replacement,), ZoneRef(ZoneKind.HAND, P1))
        final = replacement
    _put_on_top(state, initial)
    BasicCardRules(runtime)
    judge = P2 if scenario == "other_owner_judgment" else P1
    drive(runtime, RuleContext(runtime).judge(judge, reason="证据：天妒判定"))

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judgment_event = next(event for event in events if event.timing == "judgment")
    claim_move = next(
        (
            event
            for event in events
            if event.timing == "cards_moved" and event.payload.get("reason") == CLAIM_REASON
        ),
        None,
    )
    auto_discard = next(
        (
            event
            for event in events
            if event.timing == "cards_moved" and event.payload.get("reason") == "判定牌进入弃牌堆"
        ),
        None,
    )
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.source_skill is not None
        and str(record.source_skill) == str(TIANDU)
    ]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == TIANDU
    ]
    discard = state.cards_in(DISCARD)
    return TianduObservation(
        scenario=scenario,
        decision_reasons=tuple(record.context for record in decisions),
        labels=tuple(policy.labels.values()),
        invocation_statuses=tuple(record.status for record in invocations),
        judged_card_in_hand=final in state.hand(P1),
        judged_card_in_discard=final in discard,
        original_card_in_discard=initial in discard,
        processing_empty=not state.cards_in(PROCESSING),
        hand_size=len(state.hand(P1)),
        claim_after_judgment=claim_move is None or int(claim_move.seq) > int(judgment_event.seq),
        claim_attribution=None if claim_move is None else str(claim_move.source_skill),
        auto_discard_absent=auto_discard is None,
        invariants_clean=not state.invariant_violations(),
    )


def test_tiandu_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_tiandu_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("accept")
    assert "T_DECISIONS" in _violations(replace(valid, decision_reasons=("wrong",)))
    assert "T_LABELS" in _violations(replace(valid, labels=(("接受", "拒绝"),)))
    assert "T_STATUSES" in _violations(replace(valid, invocation_statuses=DECLINE))
    assert "T_JUDGED_IN_HAND" in _violations(replace(valid, judged_card_in_hand=False))
    assert "T_JUDGED_IN_DISCARD" in _violations(replace(valid, judged_card_in_discard=True))
    assert "T_ORIGINAL_IN_DISCARD" in _violations(replace(valid, original_card_in_discard=True))
    assert "T_HAND_SIZE" in _violations(replace(valid, hand_size=2))
    assert "T_CLAIM_LATER" in _violations(replace(valid, claim_after_judgment=False))
    assert "T_CLAIM_SOURCE" in _violations(replace(valid, claim_attribution=None))
    assert "T_AUTO_DISCARD_ABSENT" in _violations(replace(valid, auto_discard_absent=False))
    assert "T_PROCESSING" in _violations(replace(valid, processing_empty=False))
    assert "T_INVARIANTS" in _violations(replace(valid, invariants_clean=False))


def test_guo_jia_compiled_bundle_includes_tiandu_alongside_yiji() -> None:
    compiled = GuoJia.compile()
    definition = compiled.definition
    assert (definition.id, definition.name, definition.faction) == (
        "standard.guo_jia",
        "郭嘉",
        "魏",
    )
    assert definition.gender == "male" and definition.max_health == 3
    assert definition.skills == (TIANDU, YIJI)
    assert definition.initial_skills == (TIANDU, YIJI)
    assert len(compiled.skills) == 2
    assert compiled.skills[0].display_name == "天妒"
    assert compiled.skills[0].tags == frozenset()
    assert len(compiled.skills[0].triggers) == 1
    assert compiled.skills[0].triggers[0].timing == "judgment"
    assert compiled.skills[1].display_name == "遗计"
    assert compiled.skills[1].tags == frozenset()
    assert len(compiled.skills[1].triggers) == 1
    assert compiled.skills[1].triggers[0].timing == "damage.after"
