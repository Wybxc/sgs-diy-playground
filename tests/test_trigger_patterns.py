from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    DAMAGE_BEFORE,
    BoundPlayer,
    Damage,
    DamageEditor,
    DamageNature,
    DamageProposal,
    EventPattern,
    General,
    InvocationClosedError,
    trigger,
)
from sgs.rules.domain import ReadOnlySkillContext, RuleContext
from sgs.rules.sdk import ContentBundle, ContentError, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.trigger-patterns", version="1", generals=classes),
        digest="d" * 64,
    )
    return registry.resolve()


def _invocations(recorder: Any) -> list[InvocationRecord]:
    return [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]


def _always(owner: BoundPlayer, event: Damage) -> bool:
    del owner, event
    return True


class _Bystander(General):
    id = "test.patterns.plain_bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


class BeforeWatcherForValidation(General):
    id = "test.patterns.validation"
    name = "validation"
    faction = "test"
    max_health = 4

    @trigger(SkillId("test.patterns.validation"), "validation-watch", DAMAGE_AFTER.where(_always))
    async def watch(self: BoundPlayer, event: Damage) -> None:
        del self, event


def test_composable_typed_after_pattern_filters_before_any_opportunity() -> None:
    skill = SkillId("test.patterns.damage_watch")
    received: list[Damage] = []
    observers: list[BoundPlayer] = []

    def enough(owner: BoundPlayer, event: Damage) -> bool:
        observers.append(owner)
        return event.amount >= 2

    pattern = (
        DAMAGE_AFTER.where(enough)
        .where(lambda owner, event: event.target == owner.id)
        .where(lambda owner, event: event.source is not None)
    )

    class Watcher(General):
        id = "test.patterns.watcher"
        name = "watcher"
        faction = "test"
        max_health = 4

        @trigger(skill, "watch serious damage", pattern)
        async def watch(self: BoundPlayer, event: Damage) -> None:
            received.append(event)

    # where() returns new values; the catalog object stays unpredicated.
    assert DAMAGE_AFTER._predicate is None
    assert pattern._predicate is not None
    assert pattern.timing == DAMAGE_AFTER.timing

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "watcher"), bundle=_bundle(Watcher, _Bystander)
    )
    damage = RuleContext.wrap(runtime).damage

    # Amount fails the first narrowing: an ordinary damage event still settles.
    outcome = drive(runtime, damage(P1, P2, 1))
    assert outcome.dealt == 1 and runtime.state.players[P2].health == 3
    assert received == [] and _invocations(recorder) == []
    assert len(observers) == 1

    # The owner is the source, not the target of this damage.
    outcome = drive(runtime, damage(P2, P1, 2))
    assert outcome.dealt == 2 and runtime.state.players[P1].health == 2
    assert received == [] and _invocations(recorder) == []
    assert len(observers) == 2

    # A source-less event fails the final narrowing.
    outcome = drive(runtime, damage(None, P2, 2))
    assert outcome.dealt == 2 and runtime.state.players[P2].health == 1
    assert received == [] and _invocations(recorder) == []
    assert len(observers) == 3

    runtime.change_health(P2, 3, reason="test: restore health before qualifying damage")
    outcome = drive(runtime, damage(P1, P2, 2))
    assert outcome.dealt == 2 and outcome.hp_after_application == 2
    assert len(received) == 1
    assert received[0] == Damage(
        source=P1,
        target=P2,
        amount=2,
        nature=DamageNature.NORMAL,
        card=None,
        source_skill=None,
        health_after=2,
        target_alive=True,
    )
    # Recollecting after the handler evaluates the live predicate once more;
    # the executed invocation is then suppressed by its identity key.
    assert len(observers) == 5
    invocations = _invocations(recorder)
    assert [(item.status, item.owner, item.skill, item.instance) for item in invocations] == [
        ("opportunity", P2, skill, 1),
        ("started", P2, skill, 1),
        ("completed", P2, skill, 1),
    ]
    assert invocations[0].event_id is not None
    damage_after = [
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.id == invocations[0].event_id
    ]
    assert len(damage_after) == 1 and damage_after[0].timing == "damage.after"

    # Qualification receives reads only while the actual grant is installed.
    assert all(isinstance(owner._context, ReadOnlySkillContext) for owner in observers)
    with pytest.raises(InvocationClosedError, match="read-only skill binding"):
        observers[0].draw(1)
    runtime.revoke_skill(P2, 1, reason="test: remove watched skill")
    with pytest.raises(InvocationClosedError, match="no longer active"):
        _ = observers[0].alive


def test_before_pattern_narrows_on_the_immutable_initial_proposal() -> None:
    skill = SkillId("test.patterns.incoming")
    recorder_skill = SkillId("test.patterns.recorder")
    seen: list[DamageProposal] = []
    handled: list[DamageEditor] = []
    editor_open_during_handler: list[bool] = []

    # An independent observer predicate captures the immutable value it sees.
    def record_proposal(owner: BoundPlayer, event: DamageProposal) -> bool:
        assert isinstance(owner._context, ReadOnlySkillContext)
        seen.append(event)
        return event.target == owner.id and not event.prevented

    probe_pattern = DAMAGE_BEFORE.where(record_proposal)

    class BeforeWatcher(General):
        id = "test.patterns.before_watcher"
        name = "before-watcher"
        faction = "test"
        max_health = 4

        @trigger(
            skill,
            "watch incoming heavy damage",
            DAMAGE_BEFORE.where(
                lambda owner, event: (
                    event.target == owner.id and event.amount >= 2 and not event.prevented
                )
            ),
        )
        async def before(self: BoundPlayer, event: DamageEditor) -> None:
            handled.append(event)
            editor_open_during_handler.append(event.open)

        @trigger(recorder_skill, "record proposal", probe_pattern)
        async def observe(self: BoundPlayer, event: DamageEditor) -> None:
            del event

    # The actual watcher compiled its own public declarations above.
    compiled = BeforeWatcher.compile()
    assert [item.id for item in compiled.skills] == [skill, recorder_skill]
    assert compiled.skills[0].triggers[0].pattern is not None
    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "before-watcher"), bundle=_bundle(BeforeWatcher, _Bystander)
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert outcome.dealt == 1 and runtime.state.players[P2].health == 3
    # Predicates run on initial collection and again after the recorder
    # finishes; the executed skill is not dispatched a second time.
    assert handled == [] and len(seen) == 2
    assert [item.amount for item in seen] == [1, 1]
    assert seen[0] == DamageProposal(source=P1, target=P2, amount=1)
    # Only the recorder skill qualified for the small hit; BeforeWatcher did not.
    first = _invocations(recorder)
    assert [(item.status, item.owner, item.skill) for item in first] == [
        ("opportunity", P2, recorder_skill),
        ("started", P2, recorder_skill),
        ("completed", P2, recorder_skill),
    ]
    with pytest.raises(FrozenInstanceError):
        cast(Any, seen[0]).amount = 99

    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 2))
    assert outcome.dealt == 2 and runtime.state.players[P2].health == 1
    assert len(handled) == 1 and handled[0].proposal.amount == 2
    # Predicate saw only a proposal; the handler still receives the open editor.
    assert editor_open_during_handler == [True]
    assert not handled[0].open and handled[0].proposal.amount == 2
    assert len(seen) == 5 and [item.amount for item in seen] == [1, 1, 2, 2, 2]
    assert all(item == DamageProposal(source=P1, target=P2, amount=item.amount) for item in seen)
    started_skills = [item.skill for item in _invocations(recorder) if item.status == "started"]
    assert started_skills == [recorder_skill, skill, recorder_skill]


def test_pattern_predicate_error_fails_dispatch_instead_of_becoming_ineligible() -> None:
    skill = SkillId("test.patterns.raising")
    handled: list[Damage] = []

    def broken(owner: BoundPlayer, event: Damage) -> bool:
        del owner, event
        raise RuntimeError("qualification exploded")

    class Broken(General):
        id = "test.patterns.broken"
        name = "broken-watcher"
        faction = "test"
        max_health = 4

        @trigger(skill, "broken qualification", DAMAGE_AFTER.where(broken))
        async def watch(self: BoundPlayer, event: Damage) -> None:
            handled.append(event)

    runtime, _rules, recorder = build_runtime(
        generals=("bystander", "broken-watcher"), bundle=_bundle(Broken, _Bystander)
    )
    with pytest.raises(RuntimeError, match="qualification exploded"):
        drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert runtime.state.players[P2].health == 3
    assert handled == [] and _invocations(recorder) == []
    failed = [
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    ]
    assert len(failed) == 1 and failed[0].status == "failed"


def test_pattern_validation_rejects_non_callables_and_bad_declarations() -> None:
    assert isinstance(DAMAGE_BEFORE, EventPattern)
    assert isinstance(DAMAGE_AFTER, EventPattern)
    with pytest.raises(ValueError, match="where needs a callable predicate"):
        DAMAGE_AFTER.where(cast(Any, None))
    with pytest.raises(ValueError, match="timing must be a non-empty string"):
        EventPattern(cast(Any, ""), cast(Any, _always))
    with pytest.raises(ValueError, match="needs an event decoder"):
        EventPattern(DAMAGE_AFTER.timing, cast(Any, 7))
    with pytest.raises(ValueError, match="predicate must be callable"):
        EventPattern(DAMAGE_AFTER.timing, _decode_probe, cast(Any, "yes"))
    with pytest.raises(ContentError, match="trigger timing"):
        trigger(SkillId("test.patterns.bad"), "bad", cast(Any, 123))

    compiled = BeforeWatcherForValidation.compile().skills[0]
    assert compiled.display_name == "validation-watch"
    pattern = compiled.triggers[0].pattern
    assert pattern is not None and pattern.timing == DAMAGE_AFTER.timing
    assert compiled.triggers[0].timing == DAMAGE_AFTER.timing


def _decode_probe(event: Any) -> Any:
    return event
