"""Typed dying outcomes, profile injection and target-deck lethal resolution.

The prototype profile below is explicitly nonofficial. These tests verify
mechanics and the prototype's stated hypotheses, not official rescue order.
"""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import SkillGrant
from sgs.rules.domain import (
    DamageNature,
    DamageOutcome,
    DyingOutcome,
    DyingRescue,
    RecoveryOutcome,
    RuleContext,
    RuleViolation,
    SkillContext,
    describe,
)
from sgs.rules.domain.context_profiles import ContextProfiles
from sgs.rules.domain.session import ensure_session
from sgs.rules.fixture.cards import fixture_deck
from sgs.rules.fixture.rules import make_rulebook, make_scheduler, make_state
from sgs.rules.sdk import ContentBundle, RuleBook, SkillDef
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.runner import build_observation
from sgs.simulation.standard_military_basic_use import (
    INSIGHT,
    PEACH,
    SLASH,
    alive_distance,
    resolve_basic_dying,
)
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, build_runtime, drive
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    _decisions,
    _discard,
    _give,
    _named,
    _one,
    _processing,
    _table,
    _timings,
)


def test_lethal_slash_uses_prototype_dying_and_self_peach_rescues_once() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    peaches = _named(deck, PEACH)
    first, second = peaches[0], peaches[1]
    seen: list[tuple[Observation, DecisionRequest, ChoiceView, Selection]] = []

    def self_rescue(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert view.kind == "optional" and len(view.children) == 1
        inner = view.children[0]
        assert inner.kind == "options"
        assert [option.label for option in inner.options] == [
            f"使用{describe(first)}",
            f"使用{describe(second)}",
        ]
        selected = Selection("some", items=(pick(inner.options[0].handle),))
        seen.append((observation, request, view, selected))
        return selected

    table = _table(self_rescue)
    _give(table, P1, slash)
    _give(table, P2, first, second)
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged" and result.response_card is None
    expected_dying = DyingOutcome(
        target=P2,
        source=P1,
        entered_at_health=0,
        rescues=(DyingRescue(P2, first.id, RecoveryOutcome(P2, 1, 0, 1, 1)),),
        died=False,
        health_after=1,
    )
    assert result.damage == DamageOutcome(
        requested=1,
        dealt=1,
        prevented=False,
        nature=DamageNature.NORMAL,
        hp_before=1,
        hp_after_application=0,
        hp_after_resolution=1,
        alive_after_resolution=True,
        dying=expected_dying,
        hp_reduced=1,
    )
    assert result.damage is not None and result.damage.dying == expected_dying
    assert expected_dying.rescued and not expected_dying.died
    assert table.state.players[P2].alive and table.state.players[P2].health == 1
    assert table.state.hand(P1) == () and table.state.hand(P2) == (second.id,)
    assert _discard(table) == (first.id, slash.id) and _processing(table) == ()
    assert _timings(table) == [
        "cards_moved",
        "health.changed",
        "dying.enter",
        "cards_moved",
        "health.changed",
        "healed",
        "damage.after",
        "damage.before",
        "cards_moved",
    ]
    [(observation, request, view, selected)] = seen
    assert observation.observer == P2
    assert request.context.player == P2 and request.context.reason == (
        "standard_military.prototype/dying_rescue"
    )
    assert (request.context.turn, request.context.phase) == (1, "play")
    assert request.context.source_skill is None and request.context.invocation_id is None
    own = next(player for player in observation.players if player.id == P2)
    assert own.health == 0 and own.alive and own.hand is not None and len(own.hand) == 2
    [decision] = _decisions(table)
    assert decision.accepted and decision.selected == selected and decision.view == view
    assert not any(isinstance(record, InvocationRecord) for record in table.recorder.records)


def test_lethal_slash_offers_peaches_in_prototype_order_and_preserves_declines() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    peaches = _named(deck, PEACH)
    source_peach, rescuer_peach = peaches[0], peaches[1]
    asked: list[tuple[PlayerId, ChoiceView, Selection]] = []

    def decline_source_rescue_by_third(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard_military.prototype/dying_rescue"
        assert view.kind == "optional" and len(view.children[0].options) == 1
        observer = observation.observer
        selected = (
            Selection("some", items=(pick(view.children[0].options[0].handle),))
            if observer == P3
            else Selection("none")
        )
        asked.append((observer, view, selected))
        return selected

    table = _table(decline_source_rescue_by_third)
    _give(table, P1, slash, source_peach)
    _give(table, P3, rescuer_peach)
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged" and result.damage is not None
    dying = result.damage.dying
    assert dying == DyingOutcome(
        target=P2,
        source=P1,
        entered_at_health=0,
        rescues=(DyingRescue(P3, rescuer_peach.id, RecoveryOutcome(P2, 1, 0, 1, 1)),),
        died=False,
        health_after=1,
    )
    assert [observer for observer, _view, _selected in asked] == [P1, P3]
    assert [selected.kind for _observer, _view, selected in asked] == ["none", "some"]
    assert table.state.players[P2].alive and table.state.players[P2].health == 1
    assert table.state.hand(P1) == (source_peach.id,)
    assert table.state.hand(P3) == () and table.state.players[P3].health == 4
    assert _discard(table) == (rescuer_peach.id, slash.id)
    decisions = _decisions(table)
    assert len(decisions) == 2 and all(record.accepted for record in decisions)
    assert [record.player for record in decisions] == [P1, P3]
    assert not any(timing == "death" for timing in _timings(table))


def test_lethal_slash_declined_by_every_rescuer_kills_and_discards_only_dead_hand() -> None:
    deck = build_target_deck()
    slash = _named(deck, SLASH)[0]
    peaches = _named(deck, PEACH)
    target_peach, source_peach, third_peach = peaches[0], peaches[1], peaches[2]
    insight = _one(deck, INSIGHT)
    asked: list[PlayerId] = []

    def decline_all(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard_military.prototype/dying_rescue"
        assert view.kind == "optional" and view.children[0].kind == "options"
        asked.append(observation.observer)
        return Selection("none")

    table = _table(decline_all)
    _give(table, P1, slash, source_peach)
    _give(table, P2, target_peach, insight)
    _give(table, P3, third_peach)
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.status == "damaged" and result.damage is not None
    assert result.damage.dying == DyingOutcome(
        target=P2,
        source=P1,
        entered_at_health=0,
        rescues=(),
        died=True,
        health_after=0,
    )
    dying = result.damage.dying
    assert dying is not None and dying.died and not dying.rescued
    assert (result.damage.hp_before, result.damage.hp_after_application) == (1, 0)
    assert (result.damage.hp_after_resolution, result.damage.alive_after_resolution) == (0, False)
    # Current turn player P1 responds first, then seat order reaches P2 and P3.
    assert asked == [P1, P2, P3]
    assert not table.state.players[P2].alive and table.state.players[P2].health == 0
    assert table.state.hand(P2) == ()
    assert table.state.hand(P1) == (source_peach.id,) and table.state.hand(P3) == (third_peach.id,)
    assert set(_discard(table)) == {target_peach.id, insight.id, slash.id}
    assert len(_discard(table)) == 3 and _processing(table) == ()
    assert _timings(table) == [
        "cards_moved",
        "health.changed",
        "dying.enter",
        # sn=118 O: nonterminal death runs its death-time and before-leave
        # windows before leave-field cleanup and the death-after event.
        "death.time",
        "death.before_leave",
        "cards_moved",
        "death",
        "damage.after",
        "damage.before",
        "cards_moved",
    ]
    death = next(
        record
        for record in table.recorder.records
        if isinstance(record, EventRecord) and record.timing == "death"
    )
    assert death.actor == P1 and death.targets == (P2,)
    assert death.payload == {"target": int(P2), "source": int(P1)}
    decisions = _decisions(table)
    assert [record.player for record in decisions] == [P1, P2, P3]
    assert all(record.accepted and record.selected == Selection("none") for record in decisions)
    assert all(record.context == "standard_military.prototype/dying_rescue" for record in decisions)


def test_basic_dying_profile_restarts_window_at_committed_rescuer_for_negative_health() -> None:
    deck = build_target_deck()
    peaches = _named(deck, PEACH)
    first, second, third = peaches[0], peaches[1], peaches[2]
    asked: list[PlayerId] = []

    def repeated_target_rescue(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard_military.prototype/dying_rescue"
        assert view.kind == "optional" and view.children[0].kind == "options"
        observer = observation.observer
        asked.append(observer)
        if observer == P2:
            options = view.children[0].options
            assert len(options) in (1, 2)
            return Selection("some", items=(pick(options[0].handle),))
        return Selection("none")

    table = _table(repeated_target_rescue)
    _give(table, P2, first, second)
    _give(table, P3, third)
    table.runtime.change_health(P2, -5, reason="test setup: negative health")
    assert table.state.players[P2].health == -1 and table.state.players[P2].alive
    table.enter_play(1, P1)
    snapshot_before = table.state.snapshot()

    outcome = drive(table.runtime, resolve_basic_dying(table.context, P2, P1))

    assert outcome == DyingOutcome(
        target=P2,
        source=P1,
        entered_at_health=-1,
        rescues=(
            DyingRescue(P2, first.id, RecoveryOutcome(P2, 1, -1, 0, 1)),
            DyingRescue(P2, second.id, RecoveryOutcome(P2, 1, 0, 1, 1)),
        ),
        died=False,
        health_after=1,
    )
    # Responser order begins with current turn player P1 (no Peach, no ask).
    # P2's first Peach -1 -> 0 starts a new window at that rescuer P2, who can
    # commit the second Peach immediately; P3 is never reached in this window.
    assert asked == [P2, P2]
    assert table.state.players[P2].alive and table.state.players[P2].health == 1
    assert table.state.hand(P2) == () and table.state.hand(P3) == (third.id,)
    assert _discard(table) == (first.id, second.id)
    assert table.state.snapshot() != snapshot_before
    assert _timings(table) == [
        "dying.enter",
        "cards_moved",
        "health.changed",
        "healed",
        "cards_moved",
        "health.changed",
        "healed",
    ]
    decisions = _decisions(table)
    selected_kinds = [
        None if record.selected is None else record.selected.kind for record in decisions
    ]
    assert [
        (record.player, record.accepted, selected_kind)
        for record, selected_kind in zip(decisions, selected_kinds, strict=True)
    ] == [
        (P2, True, "some"),
        (P2, True, "some"),
    ]


def test_dying_window_after_partial_rescue_wraps_to_next_living_seat() -> None:
    deck = build_target_deck()
    peaches = _named(deck, PEACH)
    first, second = peaches[0], peaches[1]
    asked: list[PlayerId] = []

    def source_begins_rescue(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard_military.prototype/dying_rescue"
        assert view.kind == "optional" and view.children[0].kind == "options"
        asked.append(observation.observer)
        option = view.children[0].options[0]
        return Selection("some", items=(pick(option.handle),))

    table = _table(source_begins_rescue)
    _give(table, P1, first)
    _give(table, P2, second)
    table.runtime.change_health(P2, -5, reason="test setup: negative health")
    table.enter_play(1, P1)

    outcome = drive(table.runtime, resolve_basic_dying(table.context, P2, P1))

    assert outcome == DyingOutcome(
        target=P2,
        source=P1,
        entered_at_health=-1,
        rescues=(
            DyingRescue(P1, first.id, RecoveryOutcome(P2, 1, -1, 0, 1)),
            DyingRescue(P2, second.id, RecoveryOutcome(P2, 1, 0, 1, 1)),
        ),
        died=False,
        health_after=1,
    )
    # The new window starts at P1 again; with no second Peach P1 is not asked
    # and the seat cursor advances to P2, who closes the window with a rescue.
    assert asked == [P1, P2]
    assert table.state.players[P2].alive and table.state.players[P2].health == 1
    assert table.state.hand(P1) == () and table.state.hand(P2) == ()
    assert _discard(table) == (first.id, second.id)


def test_dying_profile_requires_entered_turn_anchor_before_emitting_events() -> None:
    table = _table()
    table.runtime.change_health(P2, -4, reason="test setup: zero health")
    before = table.state.snapshot()
    recorded_events = [record for record in table.recorder.records if record.kind != "resolution"]
    with pytest.raises(RuleViolation, match="requires a current turn player"):
        drive(table.runtime, table.context.resolve_dying(P2, P1))
    assert table.state.snapshot() == before
    assert [record for record in table.recorder.records if record.kind != "resolution"] == (
        recorded_events
    )
    assert [
        (record.action, record.frame_kind)
        for record in table.recorder.records
        if record.kind == "resolution"
    ] == [("opened", "dying"), ("closed", "dying")]


def test_basic_dying_profile_rejects_invalid_entry_without_records_or_mutation() -> None:
    table = _table()
    snapshot = table.state.snapshot()
    with pytest.raises(RuleViolation, match="cannot start above zero health"):
        drive(table.runtime, resolve_basic_dying(table.context, P1, None))
    assert table.state.snapshot() == snapshot and table.recorder.records == []
    with pytest.raises(RuleViolation, match="living target"):
        drive(table.runtime, resolve_basic_dying(table.context, PlayerId(99), None))
    assert table.state.snapshot() == snapshot and table.recorder.records == []


def test_rule_context_rejects_profile_outcome_inconsistent_with_state() -> None:
    async def claims_rescued_without_recovery(
        ctx: RuleContext, target: PlayerId, source: PlayerId | None
    ) -> DyingOutcome:
        del ctx
        return DyingOutcome(target, source, 0, (), False, 0)

    rules = make_rulebook()
    state = make_state(fixture_deck(), generals=("关羽", "张飞"), rules=rules)
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="test-dying-profile",
        rules_version=rules.version,
        seed=7,
        state=state,
        scheduler=make_scheduler(state),
        triggers=rules,
        decision_oracle=PolicyDecisionOracle({}),
        chance_oracle=SeededChanceOracle(7),
        recorder=recorder,
        observer=build_observation,
    )
    ensure_session(runtime, ContextProfiles(dying=claims_rescued_without_recovery))
    runtime.change_health(P2, -4, reason="test setup: zero health without dying")
    assert state.players[P2].alive and state.players[P2].health == 0

    custom = RuleContext(runtime)
    before = state.snapshot()
    recorded_events = [record for record in recorder.records if record.kind != "resolution"]
    with pytest.raises(RuleViolation, match="surviving dying outcome must end at positive health"):
        drive(runtime, custom.resolve_dying(P2, P1))
    assert state.snapshot() == before
    assert [record for record in recorder.records if record.kind != "resolution"] == (
        recorded_events
    )
    assert [
        (record.action, record.frame_kind)
        for record in recorder.records
        if record.kind == "resolution"
    ] == [("opened", "dying"), ("closed", "dying")]


def test_fixture_default_profile_still_returns_typed_dying_outcome() -> None:
    deck = fixture_deck()
    peach = next(card for card in deck if card.name == PEACH)
    views: list[ChoiceView] = []

    def rescue_with_peach(
        _observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        views.append(view)
        return Selection("some", items=(pick(view.children[0].options[0].handle),))

    policy = ScriptedPolicy(rescue_with_peach)
    runtime, _rules, recorder = build_runtime(
        generals=("关羽", "张飞"),
        cards=deck,
        hands={2: (int(peach.id),)},
        policies={P1: ScriptedPolicy(lambda *_args: Selection("none")), P2: policy},
    )
    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 4))

    assert outcome.requested == 4 and outcome.dealt == 4 and outcome.dying is not None
    dying = outcome.dying
    assert dying.target == P2 and dying.source == P1 and dying.entered_at_health == 0
    assert dying.rescued and not dying.died and dying.health_after == 1
    assert len(dying.rescues) == 1
    rescue = dying.rescues[0]
    assert (rescue.rescuer, rescue.card, rescue.recovery) == (
        P2,
        peach.id,
        RecoveryOutcome(P2, 1, 0, 1, 1),
    )
    assert views and views[0].kind == "optional"
    assert (outcome.hp_after_application, outcome.hp_after_resolution) == (0, 1)
    assert runtime.player(P2).alive and runtime.player(P2).health == 1
    assert peach.id not in runtime.state.hand(P2)
    events = [record.timing for record in recorder.ordered() if isinstance(record, EventRecord)]
    assert "dying.enter" in events and "death" not in events and "healed" in events


def test_custom_profile_is_inherited_by_bound_skill_context() -> None:
    table = _table(lambda *_args: Selection("none"))
    runtime = table.runtime
    skill = SkillId("test.prototype.profile_probe")
    instance = 1
    runtime.triggers = RuleBook(
        ContentBundle(
            packages=(),
            skills=(SkillDef(skill, "profile-probe"),),
            generals=(),
            cards=(),
        )
    )
    runtime.state.players[P2].skills.append(SkillGrant(instance, skill))
    table.runtime.change_health(P2, -3, reason="test setup: target at one health")
    table.enter_play(1, P1)

    async def program() -> DamageOutcome:
        async with runtime.invocation(skill=skill, owner=P2, instance=instance) as scope:
            bound = SkillContext(
                table.context,
                owner=P2,
                skill=skill,
                instance=instance,
                invocation=scope.id,
            )
            await bound.commit_skill()
            return await bound.damage(P1, P2, 1)

    outcome = drive(runtime, program())

    assert outcome.dying == DyingOutcome(P2, P1, 0, (), True, 0)
    assert not runtime.player(P2).alive and runtime.state.hand(P2) == ()
    assert runtime.state.players[P1].skills == []
    # The injected nonofficial profile ran inside the bound skill invocation.
    started = next(
        record
        for record in table.recorder.records
        if isinstance(record, InvocationRecord) and record.status == "started"
    )
    assert started.skill == skill and started.instance == instance
    assert any(
        record.timing == "death" and record.invocation_id == started.invocation_id
        for record in table.recorder.records
        if isinstance(record, EventRecord)
    )
    # Distance remains a pure separate rule helper and is unaffected by dying state.
    assert alive_distance(table.state, P1, P3) == 1
