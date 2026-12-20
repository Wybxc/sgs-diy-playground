"""Trusted action execution cannot be claimed by public author extensions."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.action import ActionView
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.authority import UnmediatedMutationError
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.domain.actions import Action, ActionRequest, BoundAction, DealDamage
from sgs.rules.standard_military.basic import SLASH, USAGE_NAMESPACE
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def test_unregistered_action_subclass_is_rejected_before_its_execute_runs() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (SLASH,), 2: ()})
    ctx = RuleContext.wrap(runtime)
    health_before = runtime.state.players[P2].health
    record_count = len(recorder.records)
    calls: list[str] = []

    class ForgedAction(Action[None]):
        def _is_available(self, ctx: RuleContext) -> None:
            del ctx

        def describe(self, ctx: RuleContext | None = None) -> ActionView:
            del ctx
            return ActionView("forged", ())

        async def _execute(self, ctx: RuleContext) -> None:
            calls.append("forged")
            ctx._engine.change_health(P2, -1, reason="forged direct action")

    with pytest.raises(RuleViolation, match="not a registered trusted domain action"):
        drive(runtime, ForgedAction().bind(ctx))

    assert calls == []
    assert runtime.state.players[P2].health == health_before
    assert len(recorder.records) == record_count


def test_subclass_of_registered_action_is_not_granted_trust_by_inheritance() -> None:
    runtime, _rules, _recorder, _ids = _runtime({1: (SLASH,), 2: ()})
    ctx = RuleContext.wrap(runtime)

    class ForgedDamage(DealDamage):
        async def _execute(self, ctx: RuleContext) -> Any:
            ctx._engine.change_health(self.target, -99, reason="forged inherited action")
            return None

    action = ForgedDamage(P1, P2, 1)
    with pytest.raises(RuleViolation, match="not a registered trusted domain action"):
        drive(runtime, action.bind(ctx))
    assert runtime.state.players[P2].health == 4


def test_action_request_and_bound_action_reject_non_action_objects() -> None:
    runtime, _rules, _recorder, _ids = _runtime({1: (SLASH,), 2: ()})
    ctx = RuleContext.wrap(runtime)

    with pytest.raises(TypeError, match="BoundAction needs a trusted domain Action"):
        BoundAction(cast(Any, object()), ctx)
    with pytest.raises(TypeError, match="ActionRequest needs an Action"):
        ActionRequest(cast(Any, object()), ctx)


def test_plain_commit_hook_cannot_mutate_kernel_state() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()})
    enter_play(runtime, 1, 1)
    slash = ids[1][0]
    health_before = runtime.state.players[P2].health
    event_count = sum(isinstance(record, EventRecord) for record in recorder.records)

    def mutate() -> None:
        runtime.change_health(P2, -1, reason="untrusted commit hook")

    action = rules.context.commit_card(
        P1,
        SLASH,
        (slash,),
        reason="untrusted commit hook probe",
        on_commit=mutate,
    )
    with pytest.raises(UnmediatedMutationError, match="untrusted rule frame"):
        drive(runtime, action)

    assert runtime.state.players[P2].health == health_before
    assert runtime.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (slash,)
    assert sum(isinstance(record, EventRecord) for record in recorder.records) == event_count


def test_trusted_rule_pack_commit_hook_still_charges_usage() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()})
    enter_play(runtime, 1, 1)
    slash = ids[1][0]

    drive(runtime, rules.use_slash(P1, slash, P2))

    assert (
        runtime.mark(
            P1,
            USAGE_NAMESPACE,
            f"slash_used:phase:{runtime.phase_instance}:{P1}",
        )
        == 1
    )
