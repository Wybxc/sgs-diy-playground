"""Independent source-derived evidence for 貂蝉·离间 and its metadata.

bahamut-2018.3-16 sn=127 records the standard/標 Diao Chan general as 群, 3/3
with 离间 and 闭月. Its 离间 clause lets the owner, once per play phase,
discard one card and choose a male character A able to use a material-less
【决斗】 plus a distinct male legal target B, after which A uses that Duel on B.
sn=117 fixes the material-less card's no-color/no-material identity and the
actual-target legality example (空城/离间); the scenario below supplies a
test-local pure target-rule contribution with sn=125 空城's exact condition to
verify live composition, candidate filtering and submission revalidation.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.diao_chan import BIYUE, LIJIAN, DiaoChan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    Skill,
    TargetQuery,
    TargetRuleOp,
)
from sgs.rules.domain import CARD_TARGET_EVENT
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.tricks import DUEL
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DISCARD = ZoneRef(ZoneKind.DISCARD)
EQUIPMENT = ZoneRef(ZoneKind.EQUIPMENT, P1)
EMPTY_HAND_WARD = SkillId("test.s0-lijian-evidence.empty-hand-target")


@dataclass(frozen=True, slots=True)
class DiaoChanDefinitionObservation:
    name: str
    general_id: str
    faction: str
    max_health: int
    skills: tuple[str, ...]
    skill_names: tuple[str, ...]
    skill_tags: tuple[frozenset[str], ...]


def _diao_chan_violations(observation: DiaoChanDefinitionObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.name != "貂蝉"
        or observation.general_id != "standard.diao_chan"
        or observation.faction != "群"
        or observation.max_health != 3
    ):
        violations.add("D1_GENERAL_METADATA")
    if observation.skills != (str(LIJIAN), str(BIYUE)) or observation.skill_names != (
        "离间",
        "闭月",
    ):
        violations.add("D2_SKILL_ORDER_AND_IDENTITY")
    if observation.skill_tags != (frozenset(), frozenset()):
        violations.add("D3_UNMERGED_TAG_VARIANTS")
    return violations


def _observe_diao_chan_definition() -> DiaoChanDefinitionObservation:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-lijian-definition",
            version="1",
            generals=(DiaoChan,),
        ),
        digest="9" * 64,
    )
    content = registry.resolve()
    definition = content.general("貂蝉")
    return DiaoChanDefinitionObservation(
        name=definition.name,
        general_id=definition.id,
        faction=definition.faction,
        max_health=definition.max_health,
        skills=tuple(str(skill) for skill in definition.skills),
        skill_names=tuple(content.skill(skill).display_name for skill in definition.skills),
        skill_tags=tuple(content.skill(skill).tags for skill in definition.skills),
    )


def test_diao_chan_standard_definition_matches_source_oracle() -> None:
    observation = _observe_diao_chan_definition()
    assert _diao_chan_violations(observation) == set(), observation


def test_diao_chan_definition_oracle_rejects_wrong_variant_mutations() -> None:
    observation = _observe_diao_chan_definition()
    assert _diao_chan_violations(observation) == set()
    cases = [
        (replace(observation, name="貂蝉（界限突破）"), "D1_GENERAL_METADATA"),
        (replace(observation, faction="魏"), "D1_GENERAL_METADATA"),
        (replace(observation, max_health=4), "D1_GENERAL_METADATA"),
        (replace(observation, skills=(str(BIYUE), str(LIJIAN))), "D2_SKILL_ORDER_AND_IDENTITY"),
        (replace(observation, skill_names=("闭月", "离间")), "D2_SKILL_ORDER_AND_IDENTITY"),
        (
            replace(observation, skill_tags=(frozenset({"locked"}), frozenset())),
            "D3_UNMERGED_TAG_VARIANTS",
        ),
    ]
    for mutated, expected in cases:
        assert expected in _diao_chan_violations(mutated)


class _EmptyHandTargetRestriction(General):
    """Test-local production contribution with sn=125 空城's exact condition."""

    id = "test.s0-lijian-evidence.empty-hand-target-general"
    name = "空城例证探针"
    faction = "群"
    max_health = 3

    empty_hand = Skill("空城例证", id=EMPTY_HAND_WARD)

    @empty_hand.target_rule(
        layer=10,
        priority=0,
        effect=TargetRuleOp.FORBID,
        reason="空手角色不是【杀】或【决斗】的合法目标",
    )
    def restrict(self: BoundPlayer, query: TargetQuery) -> bool:
        return bool(
            query.target.id == self.id
            and query.target.hand_count == 0
            and query.name in {"杀", "火杀", "雷杀", "决斗"}
        )


def _book(*additional: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-lijian-evidence",
            version="1",
            generals=(DiaoChan, *additional),
        ),
        digest="a" * 64,
    )
    return RuleBook(registry.resolve())


def _pick(choice: ChoiceView) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    if choice.kind == "optional":
        child = choice.children[0]
        assert child.kind == "options"
        return Selection("some", items=(pick(child.options[0].handle),))
    return pick(choice.options[0].handle)


@dataclass(frozen=True, slots=True)
class LijianObservation:
    scenario: str
    decisions: tuple[tuple[int, str], ...]
    actor_labels: tuple[str, ...]
    target_labels: tuple[str, ...]
    healths: tuple[int, int, int]
    damage_source: int | None
    damage_target: int | None
    damage_amount: int | None
    damage_card: int | None
    damage_nature: str | None
    cost_left_origin: bool
    cost_in_discard: bool
    physical_duel_committed: bool
    committed_names: tuple[str, ...]
    generated_name: str | None
    generated_materials: tuple[int, ...] | None
    generated_user: int | None
    generated_targets: tuple[int, ...] | None
    generated_by: str | None
    generated_authorized: bool
    lijian_statuses: tuple[str, ...]
    same_phase_offer_count: int | None
    new_phase_offer_count: int | None
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_LIJIAN: dict[str, dict[str, Any]] = {
    "hand_cost_keeps_physical_duel": {
        "decisions": (
            (int(P1), "standard.lijian/discard"),
            (int(P1), "standard.lijian/actor"),
            (int(P1), "standard.lijian/target"),
            (int(P3), "standard_military.tricks/duel_slash"),
            (int(P2), "standard_military.tricks/duel_slash"),
        ),
        "actor_labels": ("seat-2", "seat-3"),
        "target_labels": ("seat-3",),
        "healths": (4, 4, 3),
        "damage_source": int(P2),
        "damage_target": int(P3),
        "damage_amount": 1,
        "damage_card": None,
        "damage_nature": "normal",
        "cost_left_origin": True,
        "cost_in_discard": True,
        "physical_duel_committed": False,
        "committed_names": ("杀", "杀"),
        "generated_name": DUEL,
        "generated_materials": (),
        "generated_user": int(P2),
        "generated_targets": (int(P3),),
        "generated_by": str(LIJIAN),
        "generated_authorized": True,
        "lijian_statuses": ("committed", "started", "completed"),
        "same_phase_offer_count": 0,
        "new_phase_offer_count": 1,
    },
    "equipment_cost_reversed_actor_target": {
        "decisions": (
            (int(P1), "standard.lijian/discard"),
            (int(P1), "standard.lijian/actor"),
            (int(P1), "standard.lijian/target"),
        ),
        "actor_labels": ("seat-2", "seat-3"),
        "target_labels": ("seat-2",),
        "healths": (4, 3, 4),
        "damage_source": int(P3),
        "damage_target": int(P2),
        "damage_amount": 1,
        "damage_card": None,
        "damage_nature": "normal",
        "cost_left_origin": True,
        "cost_in_discard": True,
        "physical_duel_committed": False,
        "committed_names": (),
        "generated_name": DUEL,
        "generated_materials": (),
        "generated_user": int(P3),
        "generated_targets": (int(P2),),
        "generated_by": str(LIJIAN),
        "generated_authorized": True,
        "lijian_statuses": ("committed", "started", "completed"),
        "same_phase_offer_count": None,
        "new_phase_offer_count": None,
    },
    "target_restriction_excludes_prohibited_b": {
        "decisions": (
            (int(P1), "standard.lijian/discard"),
            (int(P1), "standard.lijian/actor"),
            (int(P1), "standard.lijian/target"),
        ),
        "actor_labels": ("seat-3",),
        "target_labels": ("seat-2",),
        "healths": (4, 3, 4),
        "damage_source": int(P3),
        "damage_target": int(P2),
        "damage_amount": 1,
        "damage_card": None,
        "damage_nature": "normal",
        "cost_left_origin": True,
        "cost_in_discard": True,
        "physical_duel_committed": False,
        "committed_names": (),
        "generated_name": DUEL,
        "generated_materials": (),
        "generated_user": int(P3),
        "generated_targets": (int(P2),),
        "generated_by": str(LIJIAN),
        "generated_authorized": True,
        "lijian_statuses": ("committed", "started", "completed"),
        "same_phase_offer_count": None,
        "new_phase_offer_count": None,
    },
}


def _lijian_violations(observation: LijianObservation) -> set[str]:
    expected = _EXPECTED_LIJIAN.get(observation.scenario)
    if expected is None:
        return {"L0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("decisions", "L1_DECISION_SEQUENCE"),
        ("actor_labels", "L2_SELECTION_CANDIDATES"),
        ("target_labels", "L2_SELECTION_CANDIDATES"),
        ("healths", "L3_DAMAGE_OUTCOME"),
        ("damage_source", "L3_DAMAGE_OUTCOME"),
        ("damage_target", "L3_DAMAGE_OUTCOME"),
        ("damage_amount", "L3_DAMAGE_OUTCOME"),
        ("damage_card", "L3_DAMAGE_OUTCOME"),
        ("damage_nature", "L3_DAMAGE_OUTCOME"),
        ("cost_left_origin", "L4_COST_MOVEMENT"),
        ("cost_in_discard", "L4_COST_MOVEMENT"),
        ("physical_duel_committed", "L5_NO_PHYSICAL_DUEL_MATERIAL"),
        ("committed_names", "L5_NO_PHYSICAL_DUEL_MATERIAL"),
        ("generated_name", "L6_GENERATED_USE_PROVENANCE"),
        ("generated_materials", "L6_GENERATED_USE_PROVENANCE"),
        ("generated_user", "L6_GENERATED_USE_PROVENANCE"),
        ("generated_targets", "L6_GENERATED_USE_PROVENANCE"),
        ("generated_by", "L6_GENERATED_USE_PROVENANCE"),
        ("generated_authorized", "L6_GENERATED_USE_PROVENANCE"),
        ("lijian_statuses", "L7_LIJIAN_LIFECYCLE"),
        ("same_phase_offer_count", "L8_ONCE_PER_PHASE"),
        ("new_phase_offer_count", "L8_ONCE_PER_PHASE"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("L9_LEDGER_CLOSURE")
    if not observation.invariants_clean:
        violations.add("L10_INVARIANTS")
    return violations


def _observe_lijian(scenario: str) -> LijianObservation:
    hands: dict[int, tuple[str, ...]]
    if scenario == "hand_cost_keeps_physical_duel":
        hands = {1: ("闪", "桃"), 2: ("决斗", "杀"), 3: ("杀",)}
        setup = "hand"
        seats = (1, 2, 3)
        additional_generals: tuple[type[General], ...] = ()
    elif scenario == "target_restriction_excludes_prohibited_b":
        hands = {1: ("闪",), 2: ("桃",), 3: ()}
        setup = "hand"
        seats = (1, 2, 3)
        additional_generals = (_EmptyHandTargetRestriction,)
    else:
        hands = {1: ("八卦阵",), 2: (), 3: ()}
        setup = "equipment"
        seats = (1, 2, 3)
        additional_generals = ()

    def chooser(
        observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if scenario == "equipment_cost_reversed_actor_target":
            if reason == "standard.lijian/actor":
                return Selection(
                    "list",
                    items=(
                        pick(
                            next(
                                option.handle
                                for option in choice.options
                                if option.label == "seat-3"
                            )
                        ),
                    ),
                )
            if reason == "standard.lijian/target":
                return Selection(
                    "list",
                    items=(
                        pick(
                            next(
                                option.handle
                                for option in choice.options
                                if option.label == "seat-2"
                            )
                        ),
                    ),
                )
        return _pick(choice)

    policies = {PlayerId(seat): ScriptedPolicy(chooser) for seat in seats}
    runtime, rules, recorder, ids = _basic_runtime(
        hands,
        seats=seats,
        policies=policies,
        triggers=_book(*additional_generals),
    )
    state = runtime.state
    for seat in seats:
        state.players[PlayerId(seat)].gender = "female" if seat == 1 else "male"
    state.players[P1].skills.append(SkillGrant(1, LIJIAN))
    if scenario == "target_restriction_excludes_prohibited_b":
        state.players[P3].skills.append(SkillGrant(1, EMPTY_HAND_WARD))
    cost = ids[1][0]
    if setup == "equipment":
        state.move_cards((cost,), EQUIPMENT)
    enter_play(runtime, 1, 1)
    action = next(
        item
        for item in generate_play_actions(rules, P1).iter_actions()
        if isinstance(item, UseActive) and item.skill == LIJIAN
    )
    drive(runtime, execute_play_action(rules, P1, action))

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    actor_decision = next(
        record for record in decisions if record.context == "standard.lijian/actor"
    )
    target_decision = next(
        record for record in decisions if record.context == "standard.lijian/target"
    )

    def view_labels(record: DecisionRecord) -> tuple[str, ...]:
        assert isinstance(record.view, ChoiceView) and record.view.kind == "subset"
        return tuple(option.label for option in record.view.options)

    actor_labels = view_labels(actor_decision)
    target_labels = view_labels(target_decision)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    target_event = next(
        event
        for event in events
        if event.timing == CARD_TARGET_EVENT and event.payload["name"] == DUEL
    )
    ledger = rules.context.card_uses
    generated_use = ledger.use(CardUseId(int(target_event.payload["card_use"])))
    try:
        authorization = ledger.generated_use_authorization(generated_use.id)
    except ValueError:
        authorized = False
    else:
        authorized = (
            authorization.user == generated_use.user
            and authorization.generated_by == str(LIJIAN)
            and authorization.logical == generated_use.logical
        )
    damage_after = [event for event in events if event.timing == "damage.after"]
    damage = damage_after[0] if damage_after else None
    commitments = [event for event in events if event.timing == "card_committed"]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LIJIAN
    ]
    same_offers: int | None
    new_offers: int | None
    if scenario == "hand_cost_keeps_physical_duel":
        same_offers = sum(
            isinstance(item, UseActive) and item.skill == LIJIAN
            for item in generate_play_actions(rules, P1).iter_actions()
        )
        enter_play(runtime, 1, 1)
        new_offers = sum(
            isinstance(item, UseActive) and item.skill == LIJIAN
            for item in generate_play_actions(rules, P1).iter_actions()
        )
    else:
        same_offers = None
        new_offers = None
    pending = len(getattr(ledger, "_pending", ()))
    return LijianObservation(
        scenario=scenario,
        decisions=tuple((int(record.player), record.context) for record in decisions),
        actor_labels=actor_labels,
        target_labels=target_labels,
        healths=(state.players[P1].health, state.players[P2].health, state.players[P3].health),
        damage_source=None if damage is None or damage.actor is None else int(damage.actor),
        damage_target=None if damage is None or not damage.targets else int(damage.targets[0]),
        damage_amount=None if damage is None else int(damage.payload["amount"]),
        damage_card=None
        if damage is None or damage.payload.get("card") is None
        else int(damage.payload["card"]),
        damage_nature=None if damage is None else str(damage.payload["nature"]),
        cost_left_origin=cost not in state.cards_in(ZoneRef(ZoneKind.HAND, P1))
        and cost not in state.cards_in(EQUIPMENT),
        cost_in_discard=cost in state.cards_in(DISCARD),
        physical_duel_committed=any(event.payload.get("name") == DUEL for event in commitments),
        committed_names=tuple(str(event.payload["name"]) for event in commitments),
        generated_name=generated_use.logical.name,
        generated_materials=generated_use.logical.materials,
        generated_user=int(generated_use.user),
        generated_targets=tuple(int(target) for target in generated_use.targets),
        generated_by=generated_use.logical.generated_by,
        generated_authorized=authorized,
        lijian_statuses=tuple(record.status for record in invocations),
        same_phase_offer_count=same_offers,
        new_phase_offer_count=new_offers,
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_lijian_full_duty_production_matches_source_oracle() -> None:
    for scenario in _EXPECTED_LIJIAN:
        observation = _observe_lijian(scenario)
        assert _lijian_violations(observation) == set(), observation


def test_lijian_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_lijian("hand_cost_keeps_physical_duel")
    assert _lijian_violations(observation) == set()
    cases = [
        (replace(observation, scenario="unknown"), "L0_SCENARIO"),
        (replace(observation, decisions=observation.decisions[:-1]), "L1_DECISION_SEQUENCE"),
        (replace(observation, actor_labels=("seat-2", "seat-4")), "L2_SELECTION_CANDIDATES"),
        (replace(observation, target_labels=("seat-2", "seat-3")), "L2_SELECTION_CANDIDATES"),
        (replace(observation, healths=(4, 3, 4)), "L3_DAMAGE_OUTCOME"),
        (replace(observation, damage_source=int(P3)), "L3_DAMAGE_OUTCOME"),
        (replace(observation, damage_amount=2), "L3_DAMAGE_OUTCOME"),
        (replace(observation, cost_in_discard=False), "L4_COST_MOVEMENT"),
        (replace(observation, physical_duel_committed=True), "L5_NO_PHYSICAL_DUEL_MATERIAL"),
        (replace(observation, generated_materials=(CardId(1),)), "L6_GENERATED_USE_PROVENANCE"),
        (replace(observation, generated_by="wrong"), "L6_GENERATED_USE_PROVENANCE"),
        (replace(observation, generated_authorized=False), "L6_GENERATED_USE_PROVENANCE"),
        (replace(observation, lijian_statuses=("committed", "completed")), "L7_LIJIAN_LIFECYCLE"),
        (replace(observation, same_phase_offer_count=1), "L8_ONCE_PER_PHASE"),
        (replace(observation, pending_effects=1), "L9_LEDGER_CLOSURE"),
        (replace(observation, invariants_clean=False), "L10_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _lijian_violations(mutated)
