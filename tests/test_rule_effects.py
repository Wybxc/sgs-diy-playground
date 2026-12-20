"""Tests for persistent rule effects, validity queries, and Qinggang lifetimes."""

from __future__ import annotations

from collections.abc import Callable

from sgs.contracts.ids import (
    CapabilityGrantId,
    CardEffectId,
    CardId,
    PlayerId,
    RuleEffectId,
    SkillId,
)
from sgs.contracts.trace import EventRecord, RuleEffectRecord, TraceDocument
from sgs.engine.events import GameEvent, TriggerHandler, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CapabilityCategory,
    DamageNature,
    DamageOutcome,
    DisableCapabilities,
    RuleContext,
    RuleEffectEvent,
    RuleEffectLedger,
    RuleEffectUntil,
    RuleViolation,
)
from sgs.rules.domain.damage import DamageEditor, typed_window
from sgs.rules.sdk import ModifierOp, ModifierSpec
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicUseStatus
from sgs.rules.standard_military.capabilities import (
    DAMAGE_FINALIZED,
    DAMAGE_PREVENTED,
    SLASH_EVADED,
    SLASH_TARGET_EFFECT_SETTLED,
    apply_qinggang_armor_disable,
)
from sgs.rules.standard_military.equipment import QINGGANG
from sgs.trace.serde import document_from_json, document_to_json
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
VINE = "藤甲"
SILVER_LION = "白银狮子"


def _equip(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _give(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


class EventProbe(TriggerSource):
    """Synchronous test trigger source bound to an optional source-card filter."""

    def __init__(
        self,
        predicate: Callable[[GameEvent], bool],
        handler: TriggerHandler,
    ) -> None:
        self.predicate = predicate
        self.handler = handler

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, state
        if not self.predicate(event):
            return ()
        return (
            TriggerInvocation(
                skill=SkillId("test.rule-effect-probe"),
                player=PlayerId(1),
                instance=None,
                order=(0, 0, 0),
                handler=self.handler,
                declaration_id="test.rule-effect-probe",
            ),
        )


def test_rule_effect_ledger_applies_signals_and_revokes_by_identity_with_trace() -> None:
    runtime, _rules, recorder, _ids = _runtime({}, seats=(1, 2))
    context = RuleContext.wrap(runtime)
    first = drive(
        runtime,
        context.apply_rule_effect(
            source="test.rule-effect/first",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
            correlation_effect=CardEffectId(1),
            until=RuleEffectUntil("probe.end", subject=P2, card_effect=CardEffectId(1)),
        ),
    )
    second = drive(
        runtime,
        context.apply_rule_effect(
            source="test.rule-effect/second",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
            correlation_effect=CardEffectId(2),
            until=RuleEffectUntil("probe.end", subject=P2, card_effect=CardEffectId(2)),
        ),
    )

    assert context.capability_disabled(P2, CapabilityCategory.ARMOR)
    assert not context.capability_disabled(P1, CapabilityCategory.ARMOR)
    assert [effect.id for effect in context.rule_effects.active] == [
        RuleEffectId(1),
        RuleEffectId(2),
    ]
    assert (
        drive(runtime, context.signal_rule_event(RuleEffectEvent("probe.other", subject=P2))) == ()
    )
    assert context.capability_disabled(P2, CapabilityCategory.ARMOR)

    revoked = drive(
        runtime,
        context.signal_rule_event(
            RuleEffectEvent("probe.end", subject=P2, card_effect=CardEffectId(1))
        ),
    )
    assert [effect.id for effect in revoked] == [RuleEffectId(1)]
    assert not context.rule_effects.is_active(first)
    assert context.rule_effects.is_active(second)
    assert context.capability_disabled(P2, CapabilityCategory.ARMOR)

    drive(runtime, context.revoke_rule_effect(second))
    assert not context.capability_disabled(P2, CapabilityCategory.ARMOR)
    assert context.rule_effects.active == ()
    try:
        drive(runtime, context.revoke_rule_effect(second))
    except RuleViolation as error:
        assert "not active" in str(error)
    else:
        raise AssertionError("revoking an already revoked effect must fail")

    records = [record for record in recorder.ordered() if isinstance(record, RuleEffectRecord)]
    assert [(record.rule_effect_id, record.action) for record in records] == [
        (RuleEffectId(1), "applied"),
        (RuleEffectId(2), "applied"),
        (RuleEffectId(1), "revoked"),
        (RuleEffectId(2), "revoked"),
    ]
    assert (records[0].source, records[0].subject, records[0].modifier_kind) == (
        "test.rule-effect/first",
        P2,
        "disable_capabilities",
    )
    assert records[0].category == "armor"
    assert records[0].correlation_effect == CardEffectId(1)
    assert records[0].correlation_use is None
    document = TraceDocument(
        game_id="rule-effect-trace",
        rules_version="not-admitted",
        seed=13,
        policies={},
        initial_state=runtime.state.snapshot(),
        records=recorder.ordered(),
        final_state=runtime.state.snapshot(),
        outcome=None,
    )
    restored = document_from_json(document_to_json(document))
    assert restored == document
    assert restored.rule_effects == tuple(records)


def test_standalone_rule_effect_ledger_reports_unknown_and_revokes_on_signal() -> None:
    ledger = RuleEffectLedger()
    effect = ledger.apply(
        source=CapabilityGrantId("test.standalone"),
        subject=P2,
        modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        until=RuleEffectUntil("done", subject=P2),
    )
    assert ledger.disables_capabilities(P2, CapabilityCategory.ARMOR)
    assert ledger.get(effect.id) == effect
    assert ledger.signal(RuleEffectEvent("done", subject=P2)) == (effect,)
    assert not ledger.disables_capabilities(P2, CapabilityCategory.ARMOR)
    assert ledger.active == ()
    try:
        ledger.get(RuleEffectId(99))
    except ValueError as error:
        assert "unknown rule effect" in str(error)
    else:
        raise AssertionError("unknown rule effect id must fail")


def test_numeric_modifier_spec_is_an_independently_revocable_rule_effect() -> None:
    runtime, _rules, recorder, _ids = _runtime({}, seats=(1, 2))
    context = RuleContext.wrap(runtime)
    modifier = ModifierSpec(
        "draw_count",
        1,
        2,
        ModifierOp.ADD,
        1,
        "temporary rated draw increment",
    )
    effect = drive(
        runtime,
        context.apply_rule_effect(
            source="test.numeric-rule-effect",
            subject=P2,
            modifier=modifier,
            until=RuleEffectUntil("probe.end", subject=P2),
        ),
    )

    assert effect.modifier == modifier and effect.modifier.kind == "numeric_modifier"
    assert context.rule_effects.numeric_modifiers("draw_count", subject=P2) == (modifier,)
    assert context.rule_effects.numeric_modifiers("draw_count", subject=P1) == ()
    assert context.rule_effects.numeric_modifiers("hand_limit", subject=P2) == ()
    assert (
        drive(runtime, context.signal_rule_event(RuleEffectEvent("probe.other", subject=P2))) == ()
    )
    assert drive(
        runtime,
        context.signal_rule_event(RuleEffectEvent("probe.end", subject=P2)),
    ) == (effect,)
    assert context.rule_effects.numeric_modifiers("draw_count", subject=P2) == ()
    records = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [(record.modifier_kind, record.action) for record in records] == [
        ("numeric_modifier", "applied"),
        ("numeric_modifier", "revoked"),
    ]


def test_disable_armor_is_subject_scoped_and_restored_after_revoke() -> None:
    from sgs.rules.standard_military.capabilities import (
        resolve_incoming_damage,
        resolve_slash_invalidation,
    )

    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3))
    state = runtime.state
    _equip(state, P2, VINE)
    _equip(state, P3, VINE)
    context = RuleContext.wrap(runtime)
    slash = next(card for card in state.cards.values() if card.name == SLASH)
    assert resolve_incoming_damage(context, P2, 1, nature=DamageNature.FIRE) == 2
    assert resolve_incoming_damage(context, P3, 1, nature=DamageNature.FIRE) == 2

    disabled = drive(
        runtime,
        context.apply_rule_effect(
            source="test.validity/probe",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        ),
    )
    assert resolve_slash_invalidation(context, P2, slash) is None
    assert resolve_slash_invalidation(context, P3, slash) == VINE
    assert resolve_incoming_damage(context, P2, 1, nature=DamageNature.FIRE) == 1
    assert resolve_incoming_damage(context, P3, 1, nature=DamageNature.FIRE) == 2
    drive(runtime, context.revoke_rule_effect(disabled))
    assert resolve_slash_invalidation(context, P2, slash) == VINE
    assert resolve_incoming_damage(context, P2, 1, nature=DamageNature.FIRE) == 2


def test_disabled_armor_loss_capability_is_skipped_by_central_move_hook() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    state = runtime.state
    lion = _equip(state, P2, SILVER_LION)
    state.players[P2].health = 2
    context = rules.context
    disabled = drive(
        runtime,
        context.apply_rule_effect(
            source="test.validity/probe",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        ),
    )

    awaitable = rules._move_cards((lion,), ZoneRef(ZoneKind.DISCARD), reason="test.disabled-loss")
    recovered = drive(runtime, awaitable)
    assert recovered == ()
    assert state.players[P2].health == 2

    state.move_cards((lion,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    drive(runtime, context.revoke_rule_effect(disabled))
    outcome = drive(
        runtime,
        rules._move_cards((lion,), ZoneRef(ZoneKind.DISCARD), reason="test.enabled-loss"),
    )
    assert len(outcome) == 1 and outcome[0].recovered == 1
    assert state.players[P2].health == 3


def test_qinggang_trace_and_revocation_at_damage_finalization_before_after_window() -> None:
    observed: list[tuple[str, bool]] = []

    async def probe(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del player, instance
        context = RuleContext.wrap(runtime)
        observed.append((event.timing, context.capability_disabled(P2, CapabilityCategory.ARMOR)))

    def predicate(event: GameEvent) -> bool:
        return event.timing in {"damage.before", "damage.after"} and P2 in event.targets

    probe_source = EventProbe(predicate, probe)
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: ()}, seats=(1, 2), triggers=probe_source
    )
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1, QINGGANG)
    _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert observed == [("damage.before", True), ("damage.after", False)]
    assert not rules.context.capability_disabled(P2, CapabilityCategory.ARMOR)
    assert rules.context.rule_effects.active == ()
    records = [record for record in recorder.ordered() if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in records] == ["applied", "revoked"]
    applied, revoked = records
    assert applied.rule_effect_id == revoked.rule_effect_id == RuleEffectId(1)
    assert applied.source.startswith("standard_military.weapon/qinggang:")
    assert (applied.subject, applied.modifier_kind, applied.category) == (
        P2,
        "disable_capabilities",
        "armor",
    )
    assert applied.correlation_effect == outcome.effects[0].id
    assert applied.correlation_use is None
    before = next(
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "damage.before"
    )
    after = next(
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    assert applied.seq < before.seq < revoked.seq < after.seq


def test_qinggang_disable_persists_through_nested_evade_skill_and_survives_source_loss() -> None:
    seen: list[bool] = []
    nested: list[DamageOutcome] = []
    holder: dict[str, CardId] = {}

    async def skill_handler(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del event, player, instance
        context = RuleContext.wrap(runtime)
        seen.append(context.capability_disabled(P2, CapabilityCategory.ARMOR))
        nested.append(await context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE))
        await runtime.move_cards(
            (holder["qinggang"],),
            ZoneRef(ZoneKind.DISCARD),
            reason="test.nested-skill removes Qinggang",
            actor=P2,
        )

    probe = EventProbe(lambda event: event.source_card == holder.get("evade"), skill_handler)
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE,)}, seats=(1, 2), triggers=probe
    )
    state = runtime.state
    slash = ids[1][0]
    evade = ids[2][0]
    holder["evade"] = evade
    qinggang = _equip(state, P1, QINGGANG)
    holder["qinggang"] = qinggang
    _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert seen == [True]
    assert len(nested) == 1
    assert (nested[0].requested, nested[0].dealt) == (1, 1)
    assert state.players[P2].health == 3
    assert qinggang in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert not rules.context.capability_disabled(P2, CapabilityCategory.ARMOR)
    assert rules.context.rule_effects.active == ()
    records = [record for record in recorder.ordered() if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in records] == ["applied", "revoked"]
    assert records[0].rule_effect_id == records[1].rule_effect_id


def test_qinggang_effect_ends_at_each_baseline_milestone_per_target() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2, 3, 4, 5))
    context = RuleContext.wrap(runtime)
    targets = (P2, PlayerId(3), PlayerId(4), PlayerId(5))
    effects = tuple(
        drive(
            runtime,
            apply_qinggang_armor_disable(
                context,
                attacker=P1,
                target=target,
                weapon_card=CardId(1),
                source_effect=CardEffectId(index),
            ),
        )
        for index, target in enumerate(targets, start=1)
    )
    assert all(context.capability_disabled(target, CapabilityCategory.ARMOR) for target in targets)
    milestones = (
        (SLASH_TARGET_EFFECT_SETTLED, targets[0], CardEffectId(1)),
        (SLASH_EVADED, targets[1], CardEffectId(2)),
        (DAMAGE_PREVENTED, targets[2], CardEffectId(3)),
        (DAMAGE_FINALIZED, targets[3], CardEffectId(4)),
    )
    for index, (timing, target, effect_id) in enumerate(milestones):
        revoked = drive(
            runtime,
            context.signal_rule_event(
                RuleEffectEvent(timing, subject=target, card_effect=effect_id)
            ),
        )
        assert [effect.id for effect in revoked] == [effects[index].id]
        assert not context.capability_disabled(target, CapabilityCategory.ARMOR)
        for remaining in targets[index + 1 :]:
            assert context.capability_disabled(remaining, CapabilityCategory.ARMOR)
    assert context.rule_effects.active == ()


def test_qinggang_damage_prevented_revokes_before_prevented_window_event() -> None:
    observed: list[tuple[str, bool]] = []

    async def prevent_or_probe(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del player, instance
        context = RuleContext.wrap(runtime)
        if event.timing == "damage.before":
            window = typed_window(event)
            assert isinstance(window, DamageEditor)
            window.prevent("test.prevent-slash-damage")
        else:
            observed.append(
                (event.timing, context.capability_disabled(P2, CapabilityCategory.ARMOR))
            )

    probe = EventProbe(
        lambda event: event.timing in {"damage.before", "damage.prevented"} and P2 in event.targets,
        prevent_or_probe,
    )
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2), triggers=probe)
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1, QINGGANG)
    _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.prevented
    assert outcome.damage.dealt == 0
    assert state.players[P2].health == 4
    assert observed == [("damage.prevented", False)]
    assert not rules.context.capability_disabled(P2, CapabilityCategory.ARMOR)
    records = [record for record in recorder.ordered() if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in records] == ["applied", "revoked"]
