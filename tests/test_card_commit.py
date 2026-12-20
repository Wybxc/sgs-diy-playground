"""Formal-kernel tests for atomic logical-card commitments.

These tests exercise a reusable ``sgs.rules.domain`` operation on real engine
state and real General view-as providers. They do not claim any card, general
or skill is formally covered: S0 remains unfrozen and no gate is changed.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest

from generals.guan_yu import WUSHENG
from sgs.contracts.action import ActionView
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer
from sgs.rules.domain import (
    CARD_COMMITTED_EVENT,
    CardFace,
    CardOperation,
    CommitCard,
    LogicalCard,
    RuleContext,
    RuleViolation,
    is_red,
)
from sgs.rules.sdk import (
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
    General,
    RuleDefinitionError,
    Skill,
    VirtualCard,
)
from tests.helpers import build_runtime, drive, enter_play

P1, P2, P9 = PlayerId(1), PlayerId(2), PlayerId(9)

FORGE_SKILL = SkillId("test.card-commit.forge")
forge_skill = Skill("铸兵试验", id=FORGE_SKILL)
AUTHOR_SKILL = SkillId("test.card-commit.author")
author_skill = Skill("作者提交试验", id=AUTHOR_SKILL)
FOREIGN_SKILL = SkillId("test.card-commit.foreign")
foreign_skill = Skill("越区试验", id=FOREIGN_SKILL)


class Other(General):
    id = "test.card-commit.other"
    name = "commit-other"
    faction = "test"
    max_health = 4


class ForgeProbe(General):
    """Test-only provider: one equipped material plus one hand card become 杀."""

    id = "test.card-commit.forge-probe"
    name = "forge-probe"
    faction = "test"
    max_health = 4

    forge = forge_skill

    @forge_skill.view_as()
    def convert(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play" or not self.equipment or not self.hand:
            return ()
        return (VirtualCard(name="杀", materials=(self.equipment[0], self.hand[0]), use=use),)


class AuthorCommitProbe(General):
    """Test-only active skill that commits a converted card through BoundPlayer."""

    id = "test.card-commit.author-probe"
    name = "author-commit-probe"
    faction = "test"
    max_health = 4

    author = author_skill

    @author_skill.view_as()
    def convertible(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use not in ("play", "respond"):
            return ()
        return tuple(
            VirtualCard(name="杀", materials=(material,), use=use)
            for material in self.hand
            if is_red(self.card(material)) and self.card(material).name != "杀"
        )

    @author_skill.active(
        offer="把一张红色非杀手牌当【杀】提交",
        when=lambda self: (
            self.is_play_phase()
            and any(is_red(self.card(card)) and self.card(card).name != "杀" for card in self.hand)
        ),
    )
    async def convert_and_commit(self: BoundPlayer) -> None:
        material = next(
            card for card in self.hand if is_red(self.card(card)) and self.card(card).name != "杀"
        )
        await self.commit_card("杀", (material,), message="作者技能提交转换牌")


class ForeignMaterialProbe(General):
    """Test-only malformed provider that offers another player's physical card."""

    id = "test.card-commit.foreign-probe"
    name = "foreign-probe"
    faction = "test"
    max_health = 4

    foreign = foreign_skill

    @foreign_skill.view_as()
    def convert(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        others = self.player(P2).hand
        if not others:
            return ()
        return (VirtualCard(name="杀", materials=(others[0],), use=use),)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.card-commit", version="1", generals=classes),
        digest="c" * 64,
    )
    return registry.resolve()


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _physical_runtime() -> tuple[Any, Any, Any]:
    cards = (
        Card(CardId(1), "杀", "spade", 7),
        Card(CardId(2), "桃", "heart", 3),
        Card(CardId(3), "闪", "diamond", 6),
    )
    return build_runtime(cards=cards, hands={P1: (1, 2), P2: (3,)})


def test_physical_commit_is_lazy_atomic_moves_only_declared_material_and_records_once() -> None:
    runtime, _rules, recorder = _physical_runtime()
    state = runtime.state
    ctx = RuleContext.wrap(runtime)
    action = ctx.commit_card(
        P1,
        "杀",
        (CardId(1),),
        reason="正式内核测试：提交手牌【杀】",
    )
    view = action.describe()
    assert view == ActionView(
        "commit_card",
        (
            ("player", 1),
            ("name", "杀"),
            ("operation", "use"),
            ("material_count", 1),
            ("virtual", False),
            ("source_skill", None),
            ("source_instance", None),
        ),
    )

    before = state.snapshot()
    assert action.available() is True
    assert state.snapshot() == before and recorder.records == []

    committed = drive(runtime, action)

    assert committed.logical == LogicalCard(
        "杀",
        CardOperation.USE,
        (CardId(1),),
        effective_face=CardFace("杀", state.cards[CardId(1)].suit, state.cards[CardId(1)].rank),
    )
    assert not committed.logical.virtual
    assert [(move.card, move.from_zone, move.to_zone) for move in committed.moves] == [
        (CardId(1), ZoneRef(ZoneKind.HAND, P1), ZoneRef(ZoneKind.PROCESSING))
    ]
    assert (committed.moves[0].from_index, committed.moves[0].to_index) == (0, 0)
    assert state.hand(P1) == (CardId(2),)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1),)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.HAND, P2)) == (CardId(3),)
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)

    events = _events(recorder)
    assert [event.timing for event in events] == ["cards_moved", CARD_COMMITTED_EVENT]
    committed_event = events[1]
    assert committed_event.id == committed.event_id
    assert (committed_event.actor, committed_event.targets) == (P1, (P1,))
    assert committed_event.source_card == CardId(1) and committed_event.source_skill is None
    assert committed_event.summary == "正式内核测试：提交手牌【杀】"
    assert committed_event.payload == {
        "player": 1,
        "name": "杀",
        "operation": "use",
        "materials": [1],
        "virtual": False,
        "source_instance": None,
    }
    assert not any(
        event.timing in ("damage.before", "damage.after", "card_used") for event in events
    )

    # Reusing the bound intent is illegal: the material was already committed.
    assert action.available() is False
    after_commit = state.snapshot()
    record_count = len(recorder.records)
    with pytest.raises(RuleViolation, match="hand"):
        drive(runtime, action)
    assert state.snapshot() == after_commit and len(recorder.records) == record_count


@pytest.mark.parametrize(
    "overrides",
    [
        {"player": True},
        {"name": ""},
        {"name": " 杀"},
        {"operation": "use"},
        {"materials": ()},
        {"materials": [CardId(1)]},
        {"materials": (CardId(1), CardId(1))},
        {"materials": (True,)},
        {"materials": (CardId(1), CardId(2)), "source_skill": WUSHENG},
        {"materials": (CardId(1), CardId(2)), "source_instance": 0},
        {"materials": (CardId(1),), "source_skill": WUSHENG},
        {"materials": (CardId(1),), "source_instance": 0},
        {
            "materials": (CardId(1),),
            "source_skill": WUSHENG,
            "source_instance": True,
        },
        {
            "materials": (CardId(1),),
            "source_skill": WUSHENG,
            "source_instance": -1,
        },
        {
            "materials": (CardId(1),),
            "source_skill": WUSHENG,
            "source_instance": 0,
            "reason": " ",
        },
        {
            "materials": (CardId(1),),
            "source_skill": "",
            "source_instance": 0,
        },
        {
            "materials": (CardId(1),),
            "on_commit": 5,
        },
    ],
)
def test_commit_card_rejects_malformed_intent_at_construction(overrides: dict[str, Any]) -> None:
    arguments: dict[str, Any] = {
        "player": P1,
        "name": "杀",
        "materials": (CardId(1),),
        "reason": "构造边界",
    }
    arguments.update(overrides)
    with pytest.raises(ValueError):
        CommitCard(**arguments)


def test_commit_point_hook_runs_after_move_and_before_events_and_failed_commit_skips_it() -> None:
    runtime, _rules, recorder = _physical_runtime()
    state = runtime.state
    ctx = RuleContext.wrap(runtime)
    seen: list[tuple[tuple[CardId, ...], tuple[CardId, ...], int]] = []

    def hook() -> None:
        events_so_far = sum(isinstance(record, EventRecord) for record in recorder.records)
        seen.append(
            (
                state.hand(P1),
                state.cards_in(ZoneRef(ZoneKind.PROCESSING)),
                events_so_far,
            )
        )

    action = ctx.commit_card(
        P1,
        "杀",
        (CardId(1),),
        reason="提交点钩子",
        on_commit=hook,
    )
    committed = drive(runtime, action)
    assert committed.logical == LogicalCard(
        "杀",
        CardOperation.USE,
        (CardId(1),),
        effective_face=CardFace("杀", state.cards[CardId(1)].suit, state.cards[CardId(1)].rank),
    )
    # The hook sees the material already moved, while no trigger window has
    # been dispatched yet.
    assert seen == [((CardId(2),), (CardId(1),), 0)]
    assert [event.timing for event in _events(recorder)] == ["cards_moved", CARD_COMMITTED_EVENT]

    plain = CommitCard(player=P1, name="杀", materials=(CardId(2),), reason="提交点钩子")
    hooked = CommitCard(
        player=P1,
        name="杀",
        materials=(CardId(2),),
        reason="提交点钩子",
        on_commit=hook,
    )
    assert plain == hooked and "on_commit" not in repr(hooked)

    failed_calls: list[int] = []
    before = state.snapshot()
    event_count = len(_events(recorder))
    failed = ctx.commit_card(
        P1,
        "杀",
        (CardId(2),),
        reason="失败提交",
        on_commit=lambda: failed_calls.append(1),
    )
    with pytest.raises(RuleViolation, match="not declared logical card"):
        drive(runtime, failed)
    assert failed_calls == []
    assert state.snapshot() == before and len(_events(recorder)) == event_count


def _invalid_runtime_case(case: str) -> tuple[Any, Any, Any]:
    runtime, _rules, recorder = _physical_runtime()
    state = runtime.state
    ctx = RuleContext.wrap(runtime)
    if case == "wrong-name":
        action = ctx.commit_card(P1, "桃", (CardId(1),), reason="错名")
    elif case == "multiple-physical":
        action = ctx.commit_card(P1, "杀", (CardId(1), CardId(2)), reason="多材料实体")
    elif case == "equipment-as-physical":
        state.move_cards((CardId(1),), ZoneRef(ZoneKind.EQUIPMENT, P1))
        action = ctx.commit_card(P1, "杀", (CardId(1),), reason="装备实体直用")
    elif case == "foreign-hand":
        action = ctx.commit_card(P2, "杀", (CardId(1),), reason="他人手牌")
    elif case == "unknown-material":
        action = ctx.commit_card(P1, "杀", (CardId(99),), reason="未知牌")
    elif case == "dead-player":
        state.players[P1].alive = False
        action = ctx.commit_card(P1, "杀", (CardId(1),), reason="死者")
    elif case == "unknown-player":
        action = ctx.commit_card(P9, "杀", (CardId(1),), reason="未知角色")
    else:  # pragma: no cover - guards the test table itself
        raise AssertionError(case)
    return runtime, recorder, action


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("wrong-name", "not declared logical card"),
        ("multiple-physical", "exactly one material"),
        ("equipment-as-physical", "requires the card in its player's hand"),
        ("foreign-hand", "requires the card in its player's hand"),
        ("unknown-material", "unknown physical material"),
        ("dead-player", "dead player"),
        ("unknown-player", "unknown player"),
    ],
)
def test_illegal_physical_or_actor_state_fails_without_mutation_or_record(
    case: str, message: str
) -> None:
    runtime, recorder, action = _invalid_runtime_case(case)
    state = runtime.state
    before = state.snapshot()
    assert action.available() is False
    assert state.snapshot() == before and recorder.records == []
    with pytest.raises(RuleViolation, match=message):
        drive(runtime, action)
    assert state.snapshot() == before and recorder.records == []


def test_real_guan_yu_provider_commits_use_and_play_with_exact_attribution_and_scope() -> None:
    cards = (
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "桃", "diamond", 3),
        Card(CardId(3), "杀", "spade", 7),
        Card(CardId(4), "闪", "club", 2),
        Card(CardId(5), "桃", "heart", 4),
    )
    runtime, rules, recorder = build_runtime(cards=cards, hands={P1: (1, 2, 3, 4, 5), P2: ()})
    state = runtime.state
    ctx = RuleContext.wrap(runtime)
    grant = next(grant for grant in state.players[P1].skills if grant.skill == WUSHENG)
    instance = grant.instance
    enter_play(runtime, 1, 1)
    assert {proposal.materials for proposal in rules.virtual_cards(state, P1, "play")} == {
        (CardId(1),),
        (CardId(2),),
        (CardId(5),),
    }

    use_action = ctx.commit_card(
        P1,
        "杀",
        (CardId(1),),
        source_skill=WUSHENG,
        source_instance=instance,
        reason="武圣：将红色牌当【杀】使用",
    )
    use_view = use_action.describe()
    assert use_view.get("virtual") is True
    assert use_view.get("operation") == "use" and use_view.get("material_count") == 1
    assert use_view.get("source_skill") == str(WUSHENG)
    assert use_view.get("source_instance") == instance
    assert "materials" not in {name for name, _value in use_view.parameters}
    before = state.snapshot()
    initial_records = len(recorder.records)
    assert use_action.available() is True and state.snapshot() == before
    assert len(recorder.records) == initial_records

    used = drive(runtime, use_action)

    assert used.logical == LogicalCard(
        "杀",
        CardOperation.USE,
        (CardId(1),),
        WUSHENG,
        instance,
        effective_face=CardFace("杀", state.cards[CardId(1)].suit, state.cards[CardId(1)].rank),
    )
    assert used.logical.virtual
    assert state.hand(P1) == (CardId(2), CardId(3), CardId(4), CardId(5))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1),)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert runtime.counter(P1, instance, "strike_count") == 0
    first_events = _events(recorder)
    assert [event.timing for event in first_events] == ["cards_moved", CARD_COMMITTED_EVENT]
    used_event = first_events[1]
    assert used_event.id == used.event_id
    assert (used_event.actor, used_event.targets) == (P1, (P1,))
    assert used_event.source_card is None and used_event.source_skill == WUSHENG
    assert used_event.payload == {
        "player": 1,
        "name": "杀",
        "operation": "use",
        "materials": [1],
        "virtual": True,
        "source_instance": instance,
    }
    assert not any(event.timing == "card_used" for event in first_events)

    # The same bound action is stale once its material left the hand.
    assert use_action.available() is False
    stale_snapshot = state.snapshot()
    stale_records = len(recorder.records)
    with pytest.raises(RuleViolation, match="must be in player 1's hand or equipment zone"):
        drive(runtime, use_action)
    assert state.snapshot() == stale_snapshot and len(recorder.records) == stale_records

    # During another player's play phase, only the provider's respond offers
    # may authorize formal PLAY (打出); formal USE of another red hand card
    # remains unavailable even though a generic provider could return it.
    runtime.set_phase_context(2, P2, "play")
    assert rules.virtual_cards(state, P1, "play") == ()
    assert {proposal.materials for proposal in rules.virtual_cards(state, P1, "respond")} == {
        (CardId(2),),
        (CardId(5),),
    }
    wrong_operation = ctx.commit_card(
        P1,
        "杀",
        (CardId(2),),
        source_skill=WUSHENG,
        source_instance=instance,
        reason="他人回合不可用武圣使用杀",
    )
    before_wrong = state.snapshot()
    assert wrong_operation.available() is False
    with pytest.raises(RuleViolation, match="not currently offered"):
        drive(runtime, wrong_operation)
    assert state.snapshot() == before_wrong

    play_action = ctx.commit_card(
        P1,
        "杀",
        (CardId(2),),
        operation=CardOperation.PLAY,
        source_skill=WUSHENG,
        source_instance=instance,
        reason="武圣：将红色牌当【杀】打出",
    )
    assert play_action.available() is True
    played = drive(runtime, play_action)

    assert played.logical == LogicalCard(
        "杀",
        CardOperation.PLAY,
        (CardId(2),),
        WUSHENG,
        instance,
        effective_face=CardFace("杀", state.cards[CardId(2)].suit, state.cards[CardId(2)].rank),
    )
    assert state.hand(P1) == (CardId(3), CardId(4), CardId(5))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1), CardId(2))
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert runtime.counter(P1, instance, "strike_count") == 0
    last_events = _events(recorder)[-2:]
    assert [event.timing for event in last_events] == ["cards_moved", CARD_COMMITTED_EVENT]
    assert last_events[1].id == played.event_id
    assert last_events[1].actor == P1 and last_events[1].source_skill == WUSHENG
    assert last_events[1].payload["operation"] == "play"
    assert last_events[1].payload["virtual"] is True


def _forged_runtime(case: str) -> tuple[Any, Any, Any, Any]:
    cards = (
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "杀", "diamond", 4),
        Card(CardId(3), "闪", "club", 2),
        Card(CardId(4), "杀", "spade", 7),
        Card(CardId(5), "闪", "heart", 8),
    )
    runtime, rules, recorder = build_runtime(cards=cards, hands={P1: (1, 2, 3, 4), P2: (5,)})
    state = runtime.state
    ctx = RuleContext.wrap(runtime)
    grant = next(grant for grant in state.players[P1].skills if grant.skill == WUSHENG)
    instance = grant.instance
    enter_play(runtime, 1, 1)
    if case == "wrong-name":
        action = ctx.commit_card(
            P1,
            "桃",
            (CardId(1),),
            source_skill=WUSHENG,
            source_instance=instance,
        )
    elif case == "printed-slash-excluded":
        action = ctx.commit_card(
            P1,
            "杀",
            (CardId(2),),
            source_skill=WUSHENG,
            source_instance=instance,
        )
    elif case == "black-material":
        action = ctx.commit_card(
            P1,
            "杀",
            (CardId(3),),
            source_skill=WUSHENG,
            source_instance=instance,
        )
    elif case == "wrong-skill":
        action = ctx.commit_card(
            P1,
            "杀",
            (CardId(1),),
            source_skill=SkillId("standard.paoxiao"),
            source_instance=instance,
        )
    elif case == "wrong-instance":
        action = ctx.commit_card(
            P1,
            "杀",
            (CardId(1),),
            source_skill=WUSHENG,
            source_instance=instance + 1,
        )
    elif case == "foreign-material":
        action = ctx.commit_card(
            P1,
            "杀",
            (CardId(5),),
            source_skill=WUSHENG,
            source_instance=instance,
        )
    elif case == "black-equipment-not-offered":
        state.move_cards((CardId(3),), ZoneRef(ZoneKind.EQUIPMENT, P1))
        action = ctx.commit_card(
            P1,
            "杀",
            (CardId(3),),
            source_skill=WUSHENG,
            source_instance=instance,
        )
    else:  # pragma: no cover - guards the test table itself
        raise AssertionError(case)
    return runtime, rules, recorder, action


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("wrong-name", "not currently offered"),
        ("printed-slash-excluded", "not currently offered"),
        ("black-material", "not currently offered"),
        ("wrong-skill", "does not hold skill"),
        ("wrong-instance", "does not hold skill"),
        ("foreign-material", "must be in player 1's hand or equipment zone"),
        ("black-equipment-not-offered", "not currently offered"),
    ],
)
def test_forged_conversion_cannot_bypass_exact_grant_material_and_offer_checks(
    case: str, message: str
) -> None:
    runtime, _rules, recorder, action = _forged_runtime(case)
    state = runtime.state
    before = state.snapshot()
    initial_records = len(recorder.records)
    assert action.available() is False
    assert state.snapshot() == before and len(recorder.records) == initial_records
    with pytest.raises(RuleViolation, match=message):
        drive(runtime, action)
    assert state.snapshot() == before and len(recorder.records) == initial_records


def test_multi_material_conversion_can_atomically_consume_equipment_and_hand() -> None:
    cards = (
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "桃", "diamond", 3),
        Card(CardId(3), "杀", "spade", 7),
        Card(CardId(4), "酒", "spade", 9),
    )
    runtime, rules, recorder = build_runtime(
        generals=("forge-probe", "commit-other"),
        bundle=_bundle(ForgeProbe, Other),
        cards=cards,
        hands={P1: (1, 2, 3)},
    )
    state = runtime.state
    state.move_cards((CardId(3),), ZoneRef(ZoneKind.EQUIPMENT, P1))
    enter_play(runtime, 1, 1)
    offered = rules.virtual_cards(state, P1, "play")
    assert [(proposal.name, proposal.materials, proposal.source_skill) for proposal in offered] == [
        ("杀", (CardId(3), CardId(1)), FORGE_SKILL)
    ]
    ctx = RuleContext.wrap(runtime)
    instance = next(
        grant.instance for grant in state.players[P1].skills if grant.skill == FORGE_SKILL
    )
    action = ctx.commit_card(
        P1,
        "杀",
        offered[0].materials,
        source_skill=FORGE_SKILL,
        source_instance=instance,
        reason="试验：装备牌与手牌一起作为【杀】提交",
    )
    assert action.describe().get("material_count") == 2
    before = state.snapshot()
    initial_records = len(recorder.records)
    assert action.available() is True and state.snapshot() == before
    assert len(recorder.records) == initial_records

    result = drive(runtime, action)

    assert result.logical == LogicalCard(
        "杀",
        CardOperation.USE,
        (CardId(3), CardId(1)),
        FORGE_SKILL,
        instance,
        effective_face=CardFace("杀", None, None),
    )
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.hand(P1) == (CardId(2),)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(3), CardId(1))
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == (CardId(4),)
    assert [
        (move.card, move.from_zone, move.to_zone, move.from_index, move.to_index)
        for move in result.moves
    ] == [
        (CardId(3), ZoneRef(ZoneKind.EQUIPMENT, P1), ZoneRef(ZoneKind.PROCESSING), 0, 0),
        (CardId(1), ZoneRef(ZoneKind.HAND, P1), ZoneRef(ZoneKind.PROCESSING), 0, 1),
    ]
    event = _events(recorder)[-1]
    assert event.timing == CARD_COMMITTED_EVENT and event.id == result.event_id
    assert event.source_skill == FORGE_SKILL and event.source_card is None
    assert event.payload["materials"] == [3, 1]
    assert event.payload["virtual"] is True and event.payload["source_instance"] == instance
    assert action.available() is False


def test_rulebook_owned_material_relaxation_still_rejects_another_players_card() -> None:
    cards = (
        Card(CardId(1), "杀", "spade", 7),
        Card(CardId(2), "桃", "heart", 3),
    )
    runtime, rules, recorder = build_runtime(
        generals=("foreign-probe", "commit-other"),
        bundle=_bundle(ForeignMaterialProbe, Other),
        cards=cards,
        hands={P1: (), P2: (2,)},
    )
    state = runtime.state
    before = state.snapshot()
    with pytest.raises(RuleDefinitionError, match="hand or equipment zone"):
        rules.virtual_cards(state, P1, "play")
    assert state.snapshot() == before and recorder.records == []


def test_author_bound_active_skill_commits_converted_card_with_own_grant_attribution() -> None:
    cards = (
        Card(CardId(1), "桃", "heart", 3),
        Card(CardId(2), "闪", "diamond", 5),
        Card(CardId(3), "杀", "spade", 7),
    )
    runtime, rules, recorder = build_runtime(
        generals=("author-commit-probe", "commit-other"),
        bundle=_bundle(AuthorCommitProbe, Other),
        cards=cards,
        hands={P1: (1, 2, 3)},
    )
    state = runtime.state
    enter_play(runtime, 1, 1)
    requests = rules.active_requests(runtime, state, P1)
    assert len(requests) == 1
    instance, definition, offer = requests[0]
    held = next(grant for grant in state.players[P1].skills if grant.skill == AUTHOR_SKILL)
    assert instance == held.instance and definition.id == AUTHOR_SKILL
    assert definition.active is not None
    assert offer.label == "把一张红色非杀手牌当【杀】提交"

    assert drive(runtime, definition.active.execute(runtime, P1, instance, offer)) is None

    assert state.hand(P1) == (CardId(2), CardId(3))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1),)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert runtime.counter(P1, instance, "strike_count") == 0
    events = _events(recorder)
    assert [event.timing for event in events if event.timing != "cards_moved"] == [
        CARD_COMMITTED_EVENT
    ]
    committed = next(event for event in events if event.timing == CARD_COMMITTED_EVENT)
    assert (committed.actor, committed.targets) == (P1, (P1,))
    assert committed.source_skill == AUTHOR_SKILL and committed.source_card is None
    assert committed.summary == "作者技能提交转换牌"
    assert committed.invocation_id is not None
    assert committed.payload == {
        "player": 1,
        "name": "杀",
        "operation": "use",
        "materials": [1],
        "virtual": True,
        "source_instance": instance,
    }
    # The first commitment does not consume the skill or its other offer: the
    # remaining red hand card can be committed by a fresh invocation.
    assert len(rules.active_requests(runtime, state, P1)) == 1
    assert drive(runtime, definition.active.execute(runtime, P1, instance, offer)) is None
    assert state.hand(P1) == (CardId(3),)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1), CardId(2))
    assert rules.active_requests(runtime, state, P1) == ()
