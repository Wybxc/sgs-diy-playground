"""Shared private deck-top actions enforce visibility, lifetime and attribution."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, Skill
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
VIEW = SkillId("test.private-deck.view")
GIVE = SkillId("test.private-deck.give")
VIEW_AND_GIVE = SkillId("test.private-deck.view-and-give")
FORGE = SkillId("test.private-deck.forge")
STAGED: list[CardId] = []


class _PrivateDeckProbe(General):
    id = "test.private_deck_probe"
    name = "private-deck-probe"
    faction = "test"
    max_health = 4

    view_skill = Skill("查看", id=VIEW)
    give_skill = Skill("转交", id=GIVE)
    view_give_skill = Skill("查看并转交", id=VIEW_AND_GIVE)
    forge_skill = Skill("伪造转交", id=FORGE)

    @view_skill.trigger("test.private_deck.view")
    async def view(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        STAGED[:] = await self.view_deck_top(2, message="probe view deck top")

    @give_skill.trigger("test.private_deck.give")
    async def give(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        await self.give_viewed_cards(((STAGED[0], self.players[1]),), message="probe give")

    @view_give_skill.trigger("test.private_deck.view_and_give")
    async def view_and_give(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        cards = await self.view_deck_top(2, message="probe view and give")
        await self.give_viewed_cards(
            ((cards[0], self.players[1]), (cards[1], self.players[1])),
            message="probe give same recipient",
        )

    @forge_skill.trigger("test.private_deck.forge")
    async def forge(self: BoundPlayer, _event: Any) -> None:
        await self.commit_skill()
        await self.give_viewed_cards(
            ((self.hand[0], self.players[1]),),
            message="probe forged give",
        )


def _probe_runtime():
    from sgs.rules.sdk import ContentRegistry, ExtensionPackage

    class Bystander(General):
        id = "test.private_deck_bystander"
        name = "private-deck-bystander"
        faction = "test"
        max_health = 4

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.private-deck",
            version="1",
            generals=(_PrivateDeckProbe, Bystander),
        ),
        digest="7" * 64,
    )
    bundle = registry.resolve()

    runtime, _rules, recorder = build_runtime(
        generals=("private-deck-probe", "private-deck-bystander"),
        cards=None,
        hands={1: (), 2: ()},
        bundle=bundle,
        policies={
            P1: ScriptedPolicy(lambda *_args: pytest.fail("unexpected decision")),
            P2: ScriptedPolicy(lambda *_args: pytest.fail("unexpected decision")),
        },
    )
    return runtime, recorder


def test_private_deck_actions_are_not_available_from_a_root_context() -> None:
    runtime, _rules, _recorder = build_runtime(
        cards=None,
        hands={1: ()},
        policies={P1: ScriptedPolicy(lambda *_args: pytest.fail("unexpected decision"))},
    )
    from sgs.rules.domain import ViewDeckTop

    with pytest.raises(RuleViolation, match="inside a skill invocation"):
        drive(
            runtime,
            ViewDeckTop(actor=P1, count=1, reason="probe root rejection").execute(
                RuleContext(runtime)
            ),
        )


def test_private_deck_view_projects_faces_only_to_owner_and_blocks_cross_invocation_reuse() -> None:
    STAGED.clear()
    runtime, _recorder = _probe_runtime()
    state = runtime.state
    assert {VIEW, GIVE, VIEW_AND_GIVE, FORGE} == {grant.skill for grant in state.players[P1].skills}
    original_top = state.cards_in(DECK)[:2]
    drive(
        runtime,
        runtime.dispatch(
            "test.private_deck.view",
            actor=P1,
            targets=(),
            summary="probe private view",
        ),
    )
    assert list(original_top) == STAGED
    assert state.cards_in(PROCESSING) == original_top
    owner_view = build_production_observation(runtime, P1)
    other_view = build_production_observation(runtime, P2)
    assert tuple(card.id for card in owner_view.processing) == original_top
    assert other_view.processing == ()
    before = state.snapshot()
    records_before = len(_recorder.records)
    with pytest.raises(RuleViolation, match="privately viewed by this actor and invocation"):
        drive(
            runtime,
            runtime.dispatch(
                "test.private_deck.give",
                actor=P1,
                targets=(),
                summary="probe cross-invocation reuse",
            ),
        )
    assert state.snapshot() == before
    assert len(_recorder.records) > records_before
    assert state.cards_in(PROCESSING) == original_top
    assert state.invariant_violations() == []


def test_private_deck_same_invocation_distribution_releases_privacy_and_rejects_forgery() -> None:
    STAGED.clear()
    runtime, _recorder = _probe_runtime()
    state = runtime.state
    state.move_cards((state.cards_in(DECK)[0],), ZoneRef(ZoneKind.HAND, P1))
    hand_before = state.hand(P1)
    drive(
        runtime,
        runtime.dispatch(
            "test.private_deck.view_and_give",
            actor=P1,
            targets=(),
            summary="probe view and distribute",
        ),
    )
    assert state.cards_in(PROCESSING) == ()
    assert len(state.hand(P2)) == 2
    assert build_production_observation(runtime, P2).processing == ()
    assert state.invariant_violations() == []

    before = state.snapshot()
    records_before = len(_recorder.records)
    with pytest.raises(RuleViolation, match="no longer in the processing zone"):
        drive(
            runtime,
            runtime.dispatch(
                "test.private_deck.forge",
                actor=P1,
                targets=(),
                summary="probe forged give",
            ),
        )
    assert state.snapshot() == before
    assert state.hand(P1) == hand_before
    assert len(_recorder.records) > records_before


def test_external_move_releases_stale_privacy_before_a_card_returns_to_processing() -> None:
    STAGED.clear()
    runtime, _recorder = _probe_runtime()
    state = runtime.state
    drive(
        runtime,
        runtime.dispatch(
            "test.private_deck.view",
            actor=P1,
            targets=(),
            summary="probe private view",
        ),
    )
    card = STAGED[0]
    drive(runtime, runtime.move_cards((card,), DISCARD, reason="probe external move"))
    drive(runtime, runtime.move_cards((card,), PROCESSING, reason="probe public return"))
    assert tuple(item.id for item in build_production_observation(runtime, P2).processing) == (
        card,
    )
    assert state.invariant_violations() == []
