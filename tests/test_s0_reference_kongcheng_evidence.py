"""Independent full-duty evidence for standard/標 诸葛亮 空城.

Source: bahamut-2018.3-16 sn=125 standard/標 诸葛亮's locked 空城 ("if you
have no hand cards, you are not a legal target of Slash or Duel"), read with
sn=117's target legality and sn=121's three printed Slash faces sharing the
logical card name. The oracle derives expected target eligibility and
contribution facts from these source conditions and scenario inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.zhuge_liang import GUANXING, KONGCHENG, ZhugeLiang
from sgs.contracts.ids import PlayerId
from sgs.rules.domain import RuleViolation, TargetPurpose, build_target_query
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_s0_reference_general_evidence import (
    _book,
    _grant,
    _move_equipment,
    _runtime,
)

P1, P2 = PlayerId(1), PlayerId(2)
CARD_NAMES = ("杀", "火杀", "雷杀", "决斗")
SORTED_NAMES = tuple(sorted(CARD_NAMES))


@dataclass(frozen=True, slots=True)
class KongChengObservation:
    scenario: str
    offered_target_names: tuple[str, ...]
    rejected_names: tuple[str, ...]
    accepted_names: tuple[str, ...]
    query_allowed: tuple[bool, ...]
    contributing_source: str | None
    contributing_reason: str | None
    state_unchanged_after_rejections: bool
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "empty_blocked": {
        "offered": (),
        "rejected": SORTED_NAMES,
        "accepted": (),
        "allowed": (False, False, False, False),
        "source": "skill:standard.kongcheng#instance:1#target_rule:0",
        "reason": "空城：没有手牌时不是【杀】或【决斗】的合法目标",
    },
    "equipment_only_blocked": {
        "offered": (),
        "rejected": SORTED_NAMES,
        "accepted": (),
        "allowed": (False, False, False, False),
        "source": "skill:standard.kongcheng#instance:1#target_rule:0",
        "reason": "空城：没有手牌时不是【杀】或【决斗】的合法目标",
    },
    "with_hand_allowed": {
        "offered": SORTED_NAMES,
        "rejected": (),
        "accepted": (),
        "allowed": (True, True, True, True),
        "source": None,
        "reason": None,
    },
    "grant_revoked_allowed": {
        "offered": SORTED_NAMES,
        "rejected": (),
        "accepted": (),
        "allowed": (True, True, True, True),
        "source": None,
        "reason": None,
    },
    "skill_on_other_owner_allowed": {
        "offered": SORTED_NAMES,
        "rejected": (),
        "accepted": (),
        "allowed": (True, True, True, True),
        "source": None,
        "reason": None,
    },
}


def _violations(observation: KongChengObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"K0_SCENARIO"}
    violations: set[str] = set()
    if observation.offered_target_names != expected["offered"]:
        violations.add("K1_OFFER")
    if observation.rejected_names != expected["rejected"]:
        violations.add("K2_REJECTION")
    if observation.accepted_names != expected["accepted"]:
        violations.add("K3_ACCEPTANCE")
    if observation.query_allowed != expected["allowed"]:
        violations.add("K4_PURE_QUERY")
    if observation.contributing_source != expected["source"]:
        violations.add("K5_SOURCE")
    if observation.contributing_reason != expected["reason"]:
        violations.add("K5_REASON")
    if not observation.state_unchanged_after_rejections:
        violations.add("K6_PREMATURE_MUTATION")
    if not observation.invariants_clean:
        violations.add("K7_INVARIANTS")
    return violations


def _run(scenario: str) -> KongChengObservation:
    runtime, recorder, ids = _runtime(
        {1: CARD_NAMES, 2: ("桃",) if scenario == "with_hand_allowed" else ()},
        seats=(1, 2),
        book=_book(ZhugeLiang),
    )
    state = runtime.state
    if scenario in {"empty_blocked", "equipment_only_blocked", "with_hand_allowed"}:
        _grant(state, P2, KONGCHENG)
    if scenario == "equipment_only_blocked":
        _move_equipment(runtime, P2, "八卦阵")
    if scenario == "skill_on_other_owner_allowed":
        _grant(state, P1, KONGCHENG)
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)

    offered = tuple(
        sorted(
            action.name
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseCardRequest)
            and action.targets == (P2,)
            and action.name in CARD_NAMES
        )
    )
    query_results = tuple(
        rules.context.queries.can_target(
            build_target_query(
                state,
                source=P1,
                target=P2,
                name=name,
                purpose=TargetPurpose.CARD_USE,
            )
        )
        for name in CARD_NAMES
    )
    allowed = tuple(result.allowed for result in query_results)
    contributions = tuple(
        contribution for result in query_results for contribution in result.contributions
    )
    before = state.snapshot()
    before_records = len(recorder.records)
    rejected: list[str] = []
    accepted: list[str] = []
    if scenario in {"empty_blocked", "equipment_only_blocked"}:
        for name, card in zip(CARD_NAMES, ids[1], strict=True):
            try:
                drive(
                    runtime,
                    use_card(
                        rules,
                        UseCardRequest(
                            user=P1,
                            name=name,
                            materials=(card,),
                            targets=(P2,),
                            reason="测试空城目标合法性",
                        ),
                    ),
                )
            except RuleViolation:
                rejected.append(name)
            else:
                accepted.append(name)
    return KongChengObservation(
        scenario=scenario,
        offered_target_names=offered,
        rejected_names=tuple(sorted(rejected)),
        accepted_names=tuple(sorted(accepted)),
        query_allowed=allowed,
        contributing_source=None if not contributions else contributions[0].source,
        contributing_reason=None if not contributions else contributions[0].reason,
        state_unchanged_after_rejections=(
            state.snapshot() == before and len(recorder.records) == before_records
        ),
        invariants_clean=not state.invariant_violations(),
    )


def test_kongcheng_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_kongcheng_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("empty_blocked")
    assert "K1_OFFER" in _violations(replace(valid, offered_target_names=SORTED_NAMES))
    assert "K2_REJECTION" in _violations(replace(valid, rejected_names=()))
    assert "K3_ACCEPTANCE" in _violations(replace(valid, accepted_names=("杀",)))
    assert "K4_PURE_QUERY" in _violations(replace(valid, query_allowed=(True, True, True, True)))
    assert "K5_SOURCE" in _violations(replace(valid, contributing_source="wrong"))
    assert "K5_REASON" in _violations(replace(valid, contributing_reason="wrong"))
    assert "K6_PREMATURE_MUTATION" in _violations(
        replace(valid, state_unchanged_after_rejections=False)
    )
    assert "K7_INVARIANTS" in _violations(replace(valid, invariants_clean=False))


def test_zhuge_liang_compiled_bundle_includes_kongcheng_alongside_guanxing() -> None:
    compiled = ZhugeLiang.compile()
    definition = compiled.definition
    assert (definition.id, definition.name, definition.faction) == (
        "standard.zhuge_liang",
        "诸葛亮",
        "蜀",
    )
    assert definition.gender == "male" and definition.max_health == 3
    assert definition.skills == (GUANXING, KONGCHENG)
    assert definition.initial_skills == (GUANXING, KONGCHENG)
    assert len(compiled.skills) == 2
    guanxing = compiled.skills[0]
    assert (guanxing.display_name, guanxing.tags) == ("观星", frozenset())
    assert len(guanxing.triggers) == 1
    skill = compiled.skills[1]
    assert (skill.display_name, skill.tags) == ("空城", frozenset({"locked"}))
    assert len(skill.target_rules) == 1
    assert len(skill.triggers) == 0 and skill.active is None
