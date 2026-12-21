"""Per-damage weapon capture must not leak across nested damage settlement."""

from __future__ import annotations

from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import (
    DAMAGE_CAUSED,
    BoundPlayer,
    DamageProposal,
    General,
    trigger,
)
from sgs.rules.domain import DamageNature
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P3,
    _identity_runtime,
)

QILIN = "麒麟弓"
HANBING = "寒冰剑"
MOUNT_A = "赤兔"
QILIN_REASON = "standard_military.weapon/qilin_bow"
HANBING_REASON = "standard_military.weapon/hanbing_sword"
HANBING_CHOICE_REASON = "standard_military.weapon/hanbing_sword_choice"
NESTED_SKILL = SkillId("test.damage-capture.nested")


def _book(skill: SkillId = NESTED_SKILL) -> RuleBook:
    class NestedDamage(General):
        id = "test.damage-capture.nested-general"
        name = "nested-damage-probe"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "nested damage probe",
            DAMAGE_CAUSED.where(
                lambda self, event: (
                    event.source == P1
                    and event.target == P2
                    and event.slot == 1
                    and event.source_effect is not None
                )
            ),
        )
        async def inner(self: BoundPlayer, event: DamageProposal) -> None:
            del event
            await self.commit_skill()
            if self.id == P1:
                await self.damage(self.player(P3), 1, nature=DamageNature.FIRE)

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.damage-capture",
            version="1",
            generals=(NestedDamage,),
        ),
        digest="c" * 64,
    )
    return RuleBook(registry.resolve())


class _WeaponAnswers:
    def __init__(self, *, qilin: bool = False, hanbing: bool = False) -> None:
        self.qilin = qilin
        self.hanbing = hanbing
        self.reasons: list[str] = []

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        view: ChoiceView,
    ) -> Selection:
        reason = request.context.reason
        self.reasons.append(reason)
        assert view.kind == "options"
        if reason == QILIN_REASON:
            return pick(view.options[0 if self.qilin else 1].handle)
        if reason == HANBING_REASON:
            return pick(view.options[0 if self.hanbing else 1].handle)
        if reason == HANBING_CHOICE_REASON:
            return pick(view.options[0].handle)
        raise AssertionError(f"unexpected decision reason {reason!r}")


def _equip(state: Any, player: PlayerId, name: str) -> int:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return int(card)


def _runtime_with_skill(
    *,
    hands: dict[int, tuple[str, ...]],
    answers: _WeaponAnswers,
) -> tuple[Any, Any, Any, dict[int, list[Any]]]:
    runtime, rules, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(answers)},
        triggers=_book(),
    )
    runtime.grant_skill(P1, NESTED_SKILL)
    return runtime, rules, recorder, ids


def test_nested_damage_does_not_consume_outer_qilin_bow_capture() -> None:
    answers = _WeaponAnswers(qilin=True)
    runtime, rules, _recorder, ids = _runtime_with_skill(
        hands={1: (SLASH,), 2: (), 3: ()},
        answers=answers,
    )
    state = runtime.state
    mount = _equip(state, P2, MOUNT_A)
    _equip(state, P1, QILIN)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_mount == mount
    assert (state.players[P2].health, state.players[P3].health) == (3, 3)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert answers.reasons == [QILIN_REASON]


def test_nested_damage_does_not_consume_outer_hanbing_sword_capture() -> None:
    answers = _WeaponAnswers(hanbing=True)
    runtime, rules, _recorder, ids = _runtime_with_skill(
        hands={1: (SLASH,), 2: (PEACH, WINE), 3: ()},
        answers=answers,
    )
    state = runtime.state
    target_cards = tuple(ids[2])
    _equip(state, P1, HANBING)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.prevented_by == HANBING
    assert outcome.discarded_cards == target_cards
    assert state.players[P2].health == 4 and state.players[P3].health == 3
    assert state.hand(P2) == ()
    assert answers.reasons == [HANBING_REASON, HANBING_CHOICE_REASON, HANBING_CHOICE_REASON]


def test_nested_chain_follow_up_damage_keeps_outer_qilin_capture() -> None:
    answers = _WeaponAnswers(qilin=True)
    runtime, rules, _recorder, ids = _runtime_with_skill(
        hands={1: (SLASH,), 2: (), 3: ()},
        answers=answers,
    )
    state = runtime.state
    mount = _equip(state, P2, MOUNT_A)
    _equip(state, P1, QILIN)
    runtime.set_mark(P1, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_mount == mount
    assert (state.players[P1].health, state.players[P2].health, state.players[P3].health) == (
        3,
        3,
        3,
    )
    assert answers.reasons == [QILIN_REASON]


def test_inner_terminal_stops_outer_weapon_activation_without_fake_result() -> None:
    terminal_skill = SkillId("test.damage-capture.inner_terminal")

    class KillLord(General):
        id = "test.damage-capture.kill-lord"
        name = "kill-lord-probe"
        faction = "test"
        max_health = 4

        @trigger(
            terminal_skill,
            "kill lord inside outer slash damage",
            DAMAGE_CAUSED.where(
                lambda self, event: (
                    event.source == P1
                    and event.target == P2
                    and event.slot == 1
                    and event.source_effect is not None
                )
            ),
        )
        async def finish(self: BoundPlayer, event: DamageProposal) -> None:
            del event
            await self.commit_skill()
            await self.damage(self, 5)

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.damage-capture.terminal",
            version="1",
            generals=(KillLord,),
        ),
        digest="d" * 64,
    )
    runtime, rules, recorder, ids = _identity_runtime({1: (SLASH,)})
    runtime.triggers = RuleBook(registry.resolve())
    runtime.grant_skill(P1, terminal_skill)
    state = runtime.state
    mount = _equip(state, P2, MOUNT_A)
    _equip(state, P1, QILIN)
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert isinstance(outcome, Victory)
    assert (outcome.side, outcome.reason) == (
        WinningSide.REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert runtime.terminal == outcome
    assert mount in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context in {QILIN_REASON}
    ]
