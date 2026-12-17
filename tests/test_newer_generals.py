"""First real newer-general probe: 一将成名2012 荀攸「智愚」.

The original skill text is recorded in the official sanguosha.com 2012 Xun You
article: after taking damage, you may draw one, reveal all hand cards, and if
they are all the same colour the damage source discards one hand card. This is
a non-official single-skill test fixture, not a formal ruleset implementation:
the reveal is only observed internally, and 奇策 / 界荀攸 revisions are outside
this slice. It deliberately uses a named ``Skill`` with typed trigger
qualification, explicit optional commit, dynamic hand/colour reads, and a
nested decision by another player.
"""

from __future__ import annotations

from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    Skill,
)
from sgs.rules.domain import RuleContext, is_red
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)
ZHIYU = SkillId("test.newer.xunyou.zhiyu")


def _cards() -> tuple[Card, ...]:
    # With P1 holding 7 and P2 holding 1, the first remaining card is 2 (heart).
    return (
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "桃", "heart", 3),
        Card(CardId(3), "杀", "spade", 7),
        Card(CardId(4), "闪", "diamond", 5),
        Card(CardId(5), "无中生有", "heart", 7),
        Card(CardId(6), "杀", "club", 8),
        Card(CardId(7), "杀", "club", 9),
        Card(CardId(8), "桃", "diamond", 4),
    )


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.newer-generals", version="1", generals=classes),
        digest="b" * 64,
    )
    return registry.resolve()


class _Other(General):
    id = "test.newer.other"
    name = "newer-other"
    faction = "test"
    max_health = 4


zhiyu = Skill(
    "智愚",
    id=ZHIYU,
    description=(
        "当你受到伤害后，你可以摸一张牌，然后展示所有手牌，若颜色均相同，伤害来源弃置一张手牌。"
    ),
)


class XunYou(General):
    id = "test.newer.xunyou"
    name = "荀攸"
    faction = "魏"
    max_health = 3

    zhiyu_skill = zhiyu

    @zhiyu.trigger(
        DAMAGE_AFTER.where(
            lambda self, event: bool(self.alive and event.target == self.id and event.amount > 0)
        )
    )
    async def after_damage(self: BoundPlayer, event: Damage) -> None:
        activate = await self.invoke(
            "是否发动【智愚】？",
            accept_label="发动「智愚」",
            decline_label="不发动",
            key="activate",
        )
        if not activate:
            return
        await self.draw(1, message="智愚：摸一张牌")
        # Trusted rule code may inspect the hidden hand; it is not sent to policy.
        colors = {is_red(self.card(card)) for card in self.hand}
        if len(colors) != 1 or event.source is None:
            return
        source = self.player(event.source)
        if source.alive and source.hand:
            await source.discard_hand(
                1,
                prompt="智愚：请伤害来源弃置一张手牌",
                message="智愚：伤害来源弃置一张手牌",
            )


def _runtime(
    *, cards: tuple[Card, ...], p1_hand: tuple[int, ...], p2_hand: tuple[int, ...], accept: bool
) -> tuple[Any, Any, Any, list[tuple[int, str, tuple[str, ...]]]]:
    seen: list[tuple[int, str, tuple[str, ...]]] = []

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        labels = tuple(option.label for option in view.options)
        seen.append((int(request.context.player), request.context.reason, labels))
        if request.context.reason == f"{ZHIYU}/activate":
            wanted = "发动「智愚」" if accept else "不发动"
            return pick(next(option.handle for option in view.options if option.label == wanted))
        if request.context.reason == f"{ZHIYU}/discard":
            assert view.kind == "subset" and (view.minimum, view.maximum) == (1, 1)
            return Selection("list", items=(pick(view.options[0].handle),))
        raise AssertionError(f"unexpected decision {request.context.reason}")

    runtime, rules, recorder = build_runtime(
        generals=("newer-other", "荀攸"),
        cards=cards,
        hands={1: p1_hand, 2: p2_hand},
        bundle=_bundle(_Other, XunYou),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    return runtime, rules, recorder, seen


def _stages(recorder: Any) -> list[InvocationRecord]:
    return [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.ordered() if isinstance(record, DecisionRecord)]


def test_newer_skill_metadata_and_real_named_trigger_compile_through_skill_object() -> None:
    compiled = XunYou.compile()
    assert compiled.definition.id == "test.newer.xunyou"
    assert (
        compiled.definition.name,
        compiled.definition.faction,
        compiled.definition.max_health,
    ) == (
        "荀攸",
        "魏",
        3,
    )
    assert compiled.definition.skills == (ZHIYU,)
    skill = compiled.skills[0]
    assert skill.name == "智愚" and skill.id == ZHIYU
    assert skill.description is not None and "伤害来源弃置一张手牌" in skill.description
    assert skill.tags == frozenset()
    assert len(skill.capabilities) == 1 and len(skill.triggers) == 1
    assert skill.triggers[0].pattern is not None and skill.triggers[0].counter is None


def test_zhiyu_uniform_colours_after_draw_oblige_source_to_discard_through_nested_choice() -> None:
    # P2 holds black club 6; the top remaining deck card is black club 8 (id4).
    cards = (
        Card(CardId(4), "杀", "club", 8),
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "桃", "heart", 3),
        Card(CardId(3), "杀", "spade", 7),
        Card(CardId(5), "无中生有", "heart", 7),
        Card(CardId(6), "杀", "club", 9),
        Card(CardId(7), "杀", "spade", 10),
    )
    runtime, _rules, recorder, seen = _runtime(cards=cards, p1_hand=(7,), p2_hand=(6,), accept=True)
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert outcome.dealt == 1 and runtime.player(P2).health == 2
    # Draw happened before colour inspection; source then chose its only hand.
    assert runtime.state.hand(P2) == (CardId(6), CardId(4))
    assert runtime.state.hand(P1) == ()
    assert CardId(7) in runtime.state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert seen == [
        (int(P2), f"{ZHIYU}/activate", ("发动「智愚」", "不发动")),
        (int(P1), f"{ZHIYU}/discard", ("「杀」♠10",)),
    ]
    stages = _stages(recorder)
    assert [(record.status, record.owner, record.skill) for record in stages] == [
        ("opportunity", P2, ZHIYU),
        ("started", P2, ZHIYU),
        ("committed", P2, ZHIYU),
        ("completed", P2, ZHIYU),
    ]
    assert len({record.invocation_id for record in stages}) == 1
    decisions = _decisions(recorder)
    assert [(int(record.player), record.context) for record in decisions] == [
        (int(P2), f"{ZHIYU}/activate"),
        (int(P1), f"{ZHIYU}/discard"),
    ]
    assert all(record.source_skill == ZHIYU for record in decisions)
    # The discard belongs to Xun You's invocation, but the policy decision is by P1.
    assert all(record.invocation_id == stages[0].invocation_id for record in decisions)
    assert decisions[0].seq < stages[2].seq < decisions[1].seq < stages[3].seq
    draws = [
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    ]
    assert len(draws) == 1 and draws[0].source_skill == ZHIYU
    assert draws[0].actor == P2 and draws[0].payload["count"] == 1


def test_zhiyu_mixed_colours_after_draw_do_not_discard_from_source() -> None:
    runtime, _rules, recorder, seen = _runtime(
        cards=_cards(), p1_hand=(7,), p2_hand=(3,), accept=True
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert outcome.dealt == 1 and runtime.player(P2).health == 2
    # Black spade 7 (id 3) + red heart 2 (id 1) drawn from the deck: mixed.
    assert runtime.state.hand(P2) == (CardId(3), CardId(1))
    assert runtime.state.hand(P1) == (CardId(7),)
    assert seen == [(int(P2), f"{ZHIYU}/activate", ("发动「智愚」", "不发动"))]
    assert [record.status for record in _stages(recorder)] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert len(_decisions(recorder)) == 1


def test_zhiyu_decline_does_not_draw_or_ask_source_and_source_less_still_draws() -> None:
    runtime, _rules, recorder, seen = _runtime(
        cards=_cards(), p1_hand=(7,), p2_hand=(3,), accept=False
    )
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert runtime.player(P2).health == 2
    assert runtime.state.hand(P2) == (CardId(3),) and runtime.state.hand(P1) == (CardId(7),)
    assert seen == [(int(P2), f"{ZHIYU}/activate", ("发动「智愚」", "不发动"))]
    assert [record.status for record in _stages(recorder)] == [
        "opportunity",
        "started",
        "declined",
        "completed",
    ]
    assert _decisions(recorder)[0].source_skill == ZHIYU

    # Rules/original FAQ: with no damage source, accepting still draws; there is
    # simply no player to ask for a discard even if all colours match.
    runtime2, _rules2, recorder2, seen2 = _runtime(
        cards=_cards(), p1_hand=(7,), p2_hand=(3,), accept=True
    )
    drive(runtime2, RuleContext.wrap(runtime2).damage(None, P2, 1))
    assert runtime2.state.hand(P2) == (CardId(3), CardId(1))
    assert runtime2.state.hand(P1) == (CardId(7),)
    assert seen2 == [(int(P2), f"{ZHIYU}/activate", ("发动「智愚」", "不发动"))]
    assert [record.status for record in _stages(recorder2)] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]


def test_zhiyu_pattern_excludes_damage_to_a_different_character() -> None:
    runtime, _rules, recorder, seen = _runtime(
        cards=_cards(), p1_hand=(7,), p2_hand=(3,), accept=True
    )
    # Xun You is P2 and deals this damage; only P1 is a damage target.
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P2, P1, 1))
    assert outcome.dealt == 1 and runtime.player(P1).health == 3
    assert seen == [] and _stages(recorder) == []
