"""Independent evidence for the phase-start delayed-trick membership snapshot."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import INDULGENCE, LIGHTNING, SUPPLY_SHORTAGE
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_delayed_tricks import (
    P1,
    _deck_card,
    _enter_judge,
    _put_judge,
    _set_top,
    _top_matching,
)


@dataclass(frozen=True, slots=True)
class JudgeMembershipObservation:
    initial_newest_first: tuple[int, ...]
    removed_pending: tuple[int, ...]
    newly_added: tuple[int, ...]
    judged: tuple[int, ...]
    resolved_cards: tuple[int, ...]
    judge_zone_after: tuple[int, ...]
    newly_added_retained: bool
    removed_move_recorded: bool
    judgment_event_count: int
    resolved_event_cards: tuple[int, ...]


def _judge_membership_violations(observation: JudgeMembershipObservation) -> set[str]:
    """Check sn=115's fixed phase-start set plus nested removal revalidation."""

    violations: set[str] = set()
    expected = tuple(
        card for card in observation.initial_newest_first if card not in observation.removed_pending
    )
    if observation.judged != expected or observation.resolved_cards != expected:
        violations.add("JM1")
    if (
        any(card in observation.judged for card in observation.newly_added)
        or any(card in observation.resolved_cards for card in observation.newly_added)
        or not observation.newly_added_retained
    ):
        violations.add("JM2")
    if (
        any(card in observation.judged for card in observation.removed_pending)
        or any(card in observation.resolved_cards for card in observation.removed_pending)
        or not observation.removed_move_recorded
    ):
        violations.add("JM3")
    if (
        observation.judgment_event_count != len(observation.judged)
        or observation.resolved_event_cards != observation.judged
    ):
        violations.add("JM4")
    return violations


class _RemoveOldestAndAddNewDuringJudgment(TriggerSource):
    """Mutate the live judge zone after the first judgment starts."""

    def __init__(self, *, remove_card: CardId, add_card: CardId) -> None:
        self.remove_card = remove_card
        self.add_card = add_card
        self.applied = False

    async def mutate(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, player, instance
        self.applied = True
        await runtime.move_cards(
            (self.remove_card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="test evidence: nested judgment removes an initially pending trick",
            actor=None,
        )
        await runtime.move_cards(
            (self.add_card,),
            ZoneRef(ZoneKind.JUDGE, P1),
            reason="test evidence: nested judgment inserts a new delayed trick",
            actor=None,
        )

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if self.applied or timing != "judgment" or event.targets != (P1,):
            return ()
        return (
            TriggerInvocation(
                skill=SkillId("test.evidence/delayed-membership"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=self.mutate,
                declaration_id="test.evidence/delayed-membership",
            ),
        )


def _inspect(
    outcome: Any,
    state: GameState,
    recorder: Any,
    *,
    initial_newest_first: tuple[int, ...],
    removed_pending: tuple[int, ...],
    newly_added: tuple[int, ...],
) -> JudgeMembershipObservation:
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judge_after = tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)))
    return JudgeMembershipObservation(
        initial_newest_first=initial_newest_first,
        removed_pending=removed_pending,
        newly_added=newly_added,
        judged=tuple(int(card) for card in outcome.judged),
        resolved_cards=tuple(int(item.card) for item in outcome.resolutions),
        judge_zone_after=judge_after,
        newly_added_retained=all(card in judge_after for card in newly_added),
        removed_move_recorded=any(
            event.timing == "cards_moved"
            and event.payload.get("reason")
            == "test evidence: nested judgment removes an initially pending trick"
            for event in events
        ),
        judgment_event_count=sum(1 for event in events if event.timing == "judgment"),
        resolved_event_cards=tuple(
            int(event.source_card)
            for event in events
            if event.timing == "delayed_trick.resolved" and event.source_card is not None
        ),
    )


def test_production_judge_phase_uses_phase_start_membership_and_skips_removed_member() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    supply = _deck_card(state, SUPPLY_SHORTAGE)
    lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, indulgence)
    _put_judge(state, P1, supply)
    judgment = _top_matching(
        state,
        lambda card: (
            card.id not in {indulgence, supply, lightning}
            and card.name not in {INDULGENCE, SUPPLY_SHORTAGE, LIGHTNING}
        ),
    )
    _set_top(state, judgment)
    trigger = _RemoveOldestAndAddNewDuringJudgment(
        remove_card=indulgence,
        add_card=lightning,
    )
    runtime.triggers = trigger
    _scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    observation = _inspect(
        outcome,
        state,
        recorder,
        initial_newest_first=(int(supply), int(indulgence)),
        removed_pending=(int(indulgence),),
        newly_added=(int(lightning),),
    )
    assert trigger.applied
    assert _judge_membership_violations(observation) == set(), observation
    assert observation.judged == (int(supply),)
    assert observation.judge_zone_after == (int(lightning),)
    assert int(indulgence) in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert int(judgment) in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.invariant_violations() == []


def test_delayed_judge_membership_counterfactuals_are_rejected_by_same_oracle() -> None:
    correct = JudgeMembershipObservation(
        initial_newest_first=(5, 4),
        removed_pending=(4,),
        newly_added=(6,),
        judged=(5,),
        resolved_cards=(5,),
        judge_zone_after=(6,),
        newly_added_retained=True,
        removed_move_recorded=True,
        judgment_event_count=1,
        resolved_event_cards=(5,),
    )
    assert _judge_membership_violations(correct) == set()
    assert "JM1" in _judge_membership_violations(replace(correct, judged=(4,)))
    assert "JM2" in _judge_membership_violations(
        replace(
            correct,
            judged=(5, 6),
            resolved_cards=(5, 6),
            judge_zone_after=(),
            newly_added_retained=False,
            judgment_event_count=2,
            resolved_event_cards=(5, 6),
        )
    )
    assert "JM3" in _judge_membership_violations(replace(correct, removed_move_recorded=False))
    assert "JM4" in _judge_membership_violations(
        replace(correct, resolved_event_cards=(4, 5), judgment_event_count=2)
    )
