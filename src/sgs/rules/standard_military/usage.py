"""Unified logical-card use requests, permissions, and execution entry.

A :class:`UseCardRequest` describes one card use or play independently of the
caller's convenience method: normal play, a forced use initiated by another
card (such as 借刀杀人 requiring a Slash), or a future converted/virtual use.
:class:`UsePermission` lists ordinary use restrictions waived by the invoking
rule, rather than turning off all legality or effect semantics; card-specific
handlers remain responsible for the card's own requirements and resolution.

:func:`use_card` is the shared execution entry. It dispatches the request to a
registered card-use rule, lets that rule plan legality and commit-time
bookkeeping, then opens either a fresh ``settle_card_use`` commitment or an
``open_committed_use`` wrapper for an already committed response card. The
handler resolves inside the resulting :class:`CardUseSettlement` so all callers
share one use identity, resolution-frame, and effect lifecycle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from sgs.contracts.ids import CapabilityGrantId, CardId, PlayerId, SkillId
from sgs.rules.domain import (
    CARD_TARGET_BECOMING_EVENT,
    CARD_TARGET_EVENT,
    CARD_TARGET_SPECIFIED_EVENT,
    CARD_USE_CLOSED_EVENT,
    CARD_USE_DECLARED_EVENT,
    CardOperation,
    CardUseOpened,
    LogicalCard,
    RuleEffect,
    RuleEffectEvent,
    RuleViolation,
    ViewAsContext,
    is_black,
    notify_card_use_opened,
    open_committed_use,
    open_generated_card_use,
    settle_card_use,
    virtual_card_offers,
)
from sgs.rules.domain.cardrules import (
    CardRecastPlan,
    CardRecastRule,
    CardUsePlan,
    CardUseRule,
    GeneratedCardUsePlan,
    RecastRequest,
)
from sgs.rules.domain.carduserequest import (
    CardUseExecution,
    CardUseInvocation,
    GeneratedCardUseExecution,
    UseCardRequest,
    UsePermission,
    UseRuleEffect,
    UseWaiver,
)
from sgs.rules.domain.targetquery import (
    TargetPurpose,
    TargetRuleOp,
    build_target_query,
)

if TYPE_CHECKING:
    from sgs.rules.domain import CardUseSettlement, GeneratedCardUseSettlement

    from .play import ClosedPlayRules


@dataclass(frozen=True, slots=True)
class LogicalUseOffer:
    """One physical or converted logical card offered for play-phase use."""

    name: str
    materials: tuple[CardId, ...]
    source_skill: SkillId | None = None
    source_instance: int | None = None
    source_equipment: CardId | None = None
    permission: UsePermission = field(default_factory=UsePermission)
    rule_effects: tuple[UseRuleEffect, ...] = ()

    def request(
        self,
        user: PlayerId,
        targets: tuple[PlayerId, ...] = (),
        *,
        selections: tuple[PlayerId, ...] = (),
        reason: str,
        commit_reason: str | None = None,
    ) -> UseCardRequest:
        return UseCardRequest(
            user=user,
            name=self.name,
            materials=self.materials,
            targets=targets,
            source_skill=self.source_skill,
            source_instance=self.source_instance,
            source_equipment=self.source_equipment,
            permission=self.permission,
            rule_effects=self.rule_effects,
            selections=selections,
            reason=reason,
            commit_reason=commit_reason,
        )


def logical_use_offers(
    rules: ClosedPlayRules,
    player: PlayerId,
    names: frozenset[str],
) -> tuple[LogicalUseOffer, ...]:
    """Collect matching physical hand cards and proactive view-as offers.

    Offers preserve deterministic ordering: physical hand cards first in hand
    order, then authorized storage in placement order, then provider offers
    in rule-source order. Legality, target
    constraints and commit-time offer revalidation remain with the selected
    card-use rule and the shared ``CommitCard`` kernel.
    """

    state = rules._state
    offers: list[LogicalUseOffer] = [
        LogicalUseOffer(state.cards[card].name, (card,))
        for card in rules.context.use_or_play_cards(player)
        if state.cards[card].name in names
    ]
    triggers = rules.runtime.triggers
    if callable(getattr(triggers, "virtual_cards", None)) or callable(
        getattr(triggers, "virtual_cards_with_context", None)
    ):
        for virtual in virtual_card_offers(
            triggers,
            state,
            player,
            "play",
            context=rules.context,
            view_as=ViewAsContext.proactive(),
        ):
            if virtual.name not in names:
                continue
            if virtual.source_equipment is None:
                if virtual.source_skill is None or virtual.source_instance is None:
                    continue
            elif virtual.source_skill is not None or virtual.source_instance is not None:
                continue
            offers.append(
                LogicalUseOffer(
                    name=virtual.name,
                    materials=virtual.materials,
                    source_skill=virtual.source_skill,
                    source_instance=virtual.source_instance,
                    source_equipment=virtual.source_equipment,
                    permission=virtual.permission,
                    rule_effects=virtual.rule_effects,
                )
            )
    return tuple(offers)


@dataclass(frozen=True, slots=True)
class CardRecastExecution[T]:
    """A completed recast card paired with its rule-specific outcome."""

    card: CardId
    outcome: T


def registered_recast_rules(
    rules: ClosedPlayRules | None = None,
) -> tuple[CardRecastRule, ...]:
    """Return selected recast rules: standard production plus bundle additions."""

    from .tricks import IRON_CHAIN_RECAST_RULE

    standard: tuple[CardRecastRule, ...] = (IRON_CHAIN_RECAST_RULE,)
    if rules is None:
        return standard
    triggers = cast("Any", rules.runtime.triggers)
    additions = getattr(triggers, "card_recast_rules", ())
    if not isinstance(additions, tuple) or any(
        not callable(getattr(rule, "accepts_recast", None))
        or not callable(getattr(rule, "propose_recasts", None))
        or not callable(getattr(rule, "plan_recast", None))
        for rule in additions
    ):
        msg = "selected rule source has invalid card recast rules"
        raise rules.violation(msg)
    return (*standard, *additions)


def _recast_rule_for(name: str, rules: ClosedPlayRules) -> CardRecastRule:
    matches = [rule for rule in registered_recast_rules(rules) if rule.accepts_recast(name)]
    if len(matches) > 1:
        msg = f"multiple card recast rules accept {name!r}"
        raise rules.violation(msg)
    if matches:
        return matches[0]
    msg = f"no production recast rule is registered for {name!r}"
    raise rules.violation(msg)


def plan_recast(rules: ClosedPlayRules, request: RecastRequest) -> CardRecastPlan:
    """Validate a recast request and return its side-effect-free plan."""

    if not isinstance(request, RecastRequest):
        msg = "plan_recast needs a RecastRequest"
        raise ValueError(msg)
    return _recast_rule_for(request.name, rules).plan_recast(rules, request)


async def recast_card(rules: ClosedPlayRules, request: RecastRequest) -> CardRecastExecution[Any]:
    """Execute one logical card recast through the shared production entry."""

    plan = plan_recast(rules, request)
    outcome = await plan.resolve()
    return CardRecastExecution(request.card, outcome)


def registered_card_use_rules(
    rules: ClosedPlayRules | None = None,
) -> tuple[CardUseRule, ...]:
    """Return selected use rules: standard production plus bundle additions."""

    from .basic import PEACH_CARD_RULE, SLASH_CARD_RULE, WINE_CARD_RULE
    from .delayed import DELAYED_TRICK_CARD_RULE
    from .equipment import EQUIP_CARD_RULE
    from .tricks import (
        AREA_RESPONSE_CARD_RULE,
        AREA_TARGET_CARD_RULE,
        BORROW_SWORD_CARD_RULE,
        DUEL_CARD_RULE,
        FIRE_ATTACK_CARD_RULE,
        HARVEST_CARD_RULE,
        INSIGHT_CARD_RULE,
        IRON_CHAIN_CARD_RULE,
        PEACH_GARDEN_CARD_RULE,
    )

    standard: tuple[CardUseRule, ...] = (
        SLASH_CARD_RULE,
        WINE_CARD_RULE,
        PEACH_CARD_RULE,
        EQUIP_CARD_RULE,
        INSIGHT_CARD_RULE,
        DUEL_CARD_RULE,
        PEACH_GARDEN_CARD_RULE,
        AREA_RESPONSE_CARD_RULE,
        AREA_TARGET_CARD_RULE,
        FIRE_ATTACK_CARD_RULE,
        HARVEST_CARD_RULE,
        IRON_CHAIN_CARD_RULE,
        BORROW_SWORD_CARD_RULE,
        DELAYED_TRICK_CARD_RULE,
    )
    if rules is None:
        return standard
    triggers = cast("Any", rules.runtime.triggers)
    additions = getattr(triggers, "card_use_rules", ())
    if not isinstance(additions, tuple) or any(
        not callable(getattr(rule, "accepts", None))
        or not callable(getattr(rule, "propose", None))
        or not callable(getattr(rule, "plan", None))
        for rule in additions
    ):
        msg = "selected rule source has invalid card use rules"
        raise rules.violation(msg)
    return (*standard, *additions)


def _rule_for(name: str, rules: ClosedPlayRules) -> CardUseRule:
    matches = [rule for rule in registered_card_use_rules(rules) if rule.accepts(name)]
    if len(matches) > 1:
        msg = f"multiple card use rules accept {name!r}"
        raise rules.violation(msg)
    if matches:
        return matches[0]
    msg = f"no production card-use rule is registered for {name!r}"
    raise rules.violation(msg)


def plan_card_use(rules: ClosedPlayRules, request: UseCardRequest) -> CardUsePlan:
    """Validate a request and return its side-effect-free card-use plan."""

    if not isinstance(request, UseCardRequest):
        msg = "plan_card_use needs a UseCardRequest"
        raise ValueError(msg)
    if request.generated_by is not None:
        msg = "material-less generated card use must go through plan_generated_card_use"
        raise rules.violation(msg)
    plan = _rule_for(request.name, rules).plan(rules, request)
    _require_legal_target_rules(rules, request)
    _require_card_use_limit(rules, request)
    return plan


def plan_generated_card_use(
    rules: ClosedPlayRules, request: UseCardRequest
) -> GeneratedCardUsePlan:
    """Validate a material-less generated request against its registered rule."""

    if not isinstance(request, UseCardRequest):
        msg = "plan_generated_card_use needs a UseCardRequest"
        raise ValueError(msg)
    if request.generated_by is None:
        msg = "plan_generated_card_use requires generated_by"
        raise rules.violation(msg)
    rule = _rule_for(request.name, rules)
    planner = getattr(rule, "plan_generated", None)
    if not callable(planner):
        msg = f"card rule {request.name!r} does not support material-less generated use"
        raise rules.violation(msg)
    plan = planner(rules, request)
    _require_legal_target_rules(rules, request)
    _require_card_use_limit(rules, request)
    return plan


def _require_card_use_limit(rules: ClosedPlayRules, request: UseCardRequest) -> None:
    """Enforce an active per-card-name play-phase cap before commit."""

    if request.permission.waives(UseWaiver.USE_LIMIT):
        return
    if not rules.context.card_use_limit_reached(
        request.user,
        request.name,
        request.operation,
    ):
        return
    limit = rules.context.queries.per_name_use_limit(request.user)
    detail = "" if limit is None else f" ({limit} per play phase)"
    msg = f"{request.name} exceeds the active per-card-name use limit{detail}"
    raise rules.violation(msg)


def _require_legal_target_rules(rules: ClosedPlayRules, request: UseCardRequest) -> None:
    """Revalidate pure target-legality contributions for every requested target."""

    if request.committed is not None and request.committed.declared_target is not None:
        # This immutable session-issued commitment has already checked the
        # designation. Payment itself can make its target empty-handed.
        try:
            rules.context._card_uses_ledger().require_commit_authorization(
                request.committed,
                user=request.user,
                runtime_token=rules.context._engine._effect_origin,
            )
        except RuleViolation as error:
            raise rules.violation(str(error)) from None
        if request.targets != (request.committed.declared_target,):
            raise rules.violation("card use differs from the declared target")
        return
    for target in request.targets:
        try:
            query = build_target_query(
                rules._state,
                source=request.user,
                target=target,
                name=request.name,
                operation=request.operation,
                purpose=TargetPurpose.CARD_USE,
                source_skill=request.source_skill,
                generated_by=request.generated_by,
            )
        except (TypeError, ValueError) as error:
            raise rules.violation(str(error)) from error
        result = rules.context.queries.can_target(query)
        if result.allowed:
            continue
        denial = next(
            (
                contribution
                for contribution in result.contributions
                if contribution.op is TargetRuleOp.FORBID
            ),
            result.last_contribution,
        )
        reason = "" if denial is None else denial.reason
        suffix = f": {reason}" if reason else ""
        msg = f"{request.name} target {target!r} is prohibited by a live target rule{suffix}"
        raise rules.violation(msg)


async def _apply_use_rule_effects(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: CardUseSettlement | GeneratedCardUseSettlement,
    invocation: CardUseInvocation | None,
) -> tuple[RuleEffect, ...]:
    if not request.rule_effects:
        return ()
    declared: list[tuple[PlayerId, Any, CapabilityGrantId]] = []
    for declaration in request.rule_effects:
        subject = request.user if declaration.subject is None else declaration.subject
        if subject not in rules._state.players:
            msg = f"use-bound rule-effect subject {subject!r} is not seated"
            raise rules.violation(msg)
        if invocation is not None:
            source = CapabilityGrantId(
                f"skill:{invocation.skill}#instance:{invocation.instance}"
                f"@invocation:{invocation.invocation_id}@use:{int(settlement.use.id)}"
            )
        elif request.source_skill is not None and request.source_instance is not None:
            source = CapabilityGrantId(
                f"skill:{request.source_skill}#instance:{request.source_instance}"
                f"@use:{int(settlement.use.id)}"
            )
        else:
            source = CapabilityGrantId(f"use:{int(settlement.use.id)}")
        declared.append((subject, declaration.modifier, source))
    effects: list[RuleEffect] = []
    for subject, modifier, source in declared:
        effects.append(
            await rules.context.apply_rule_effect(
                source=source,
                subject=subject,
                modifier=modifier,
                correlation_use=settlement.use.id,
            )
        )
    return tuple(effects)


async def _revoke_use_rule_effects(rules: ClosedPlayRules, effects: tuple[RuleEffect, ...]) -> None:
    for effect in effects:
        await rules.context.revoke_rule_effect(effect)


async def _signal_card_use_closed(rules: ClosedPlayRules, use_id: Any) -> None:
    if rules.runtime.terminal is not None:
        return
    await rules.context.signal_rule_event(RuleEffectEvent(CARD_USE_CLOSED_EVENT, card_use=use_id))


async def _dispatch_declaration(
    rules: ClosedPlayRules,
    settlement: CardUseSettlement | GeneratedCardUseSettlement,
    plan: CardUsePlan | GeneratedCardUsePlan,
) -> None:
    """Resolve declaration-after changes once, before observers of the effective use."""

    use = settlement.use
    if use.logical.operation is not CardOperation.USE:
        return
    checker = getattr(rules.runtime.triggers, "has_granted_trigger", None)
    factory = getattr(plan, "declaration_step", None)
    step = None
    if callable(factory) and rules._state.players[use.user].alive:
        step = factory(settlement)
    if not (
        (callable(checker) and checker(CARD_USE_DECLARED_EVENT, rules._state))
        or (step is not None and step.eligible())
    ):
        return
    materials = use.logical.materials
    await rules.runtime.dispatch(
        CARD_USE_DECLARED_EVENT,
        actor=use.user,
        actor_step=step,
        targets=use.targets,
        source_card=materials[0] if len(materials) == 1 else None,
        source_skill=use.logical.source_skill,
        summary=f"{rules._state.players[use.user].name} declares {use.logical.name}",
        payload=CardUseOpened.from_use(use).to_payload(),
    )


async def _resolve_plan_with_use_effects(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: CardUseSettlement,
    plan: CardUsePlan,
    invocation: CardUseInvocation | None,
) -> Any:
    await _dispatch_declaration(rules, settlement, plan)
    await notify_card_use_opened(rules.context, settlement.use)
    effects = await _apply_use_rule_effects(rules, request, settlement, invocation)
    try:
        plan = await _dispatch_card_targets(rules, settlement, plan)
        outcome = await plan.resolve(settlement)
    except Exception:
        await _revoke_use_rule_effects(rules, effects)
        await _signal_card_use_closed(rules, settlement.use.id)
        raise
    await _revoke_use_rule_effects(rules, effects)
    await _signal_card_use_closed(rules, settlement.use.id)
    return outcome


async def _resolve_generated_plan_with_use_effects(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: GeneratedCardUseSettlement,
    plan: GeneratedCardUsePlan,
    invocation: CardUseInvocation | None,
) -> Any:
    await _dispatch_declaration(rules, settlement, plan)
    await notify_card_use_opened(rules.context, settlement.use)
    effects = await _apply_use_rule_effects(rules, request, settlement, invocation)
    try:
        plan = await _dispatch_card_targets(rules, settlement, plan)
        outcome = await plan.resolve(settlement)
    except Exception:
        await _revoke_use_rule_effects(rules, effects)
        await _signal_card_use_closed(rules, settlement.use.id)
        raise
    await _revoke_use_rule_effects(rules, effects)
    await _signal_card_use_closed(rules, settlement.use.id)
    return outcome


async def _dispatch_card_targets[Plan](
    rules: ClosedPlayRules,
    settlement: CardUseSettlement | GeneratedCardUseSettlement,
    plan: Plan,
) -> Plan:
    """Publish target windows over the live, transferable target list."""

    use = settlement.use
    logical = use.logical
    materials = logical.materials
    face = logical.face
    suit = face.suit if face.suit_resolved else None
    color = face.color
    color_resolved = face.color_resolved is not False
    black = is_black(face)
    state = rules._state
    ledger = settlement.context._card_uses_ledger()
    source_card = materials[0] if len(materials) == 1 else None

    def payload(entry: Any, order: int) -> dict[str, Any]:
        target = entry.target
        return {
            "target": int(target),
            "user": int(use.user),
            "name": logical.name,
            "suit": suit,
            "black": black,
            "color": None if color is None or not color_resolved else color.value,
            "color_resolved": color_resolved,
            "virtual": logical.virtual,
            "materials": [int(card) for card in materials],
            "card_use": int(use.id),
            "order": order,
        }

    checker = getattr(rules.runtime.triggers, "has_granted_trigger", None)
    has_becoming_trigger = callable(checker) and bool(checker(CARD_TARGET_BECOMING_EVENT, state))
    if has_becoming_trigger:
        processed: set[int] = set()
        while True:
            entries = ledger.target_entries(use.id)
            entry = next(
                (
                    candidate
                    for candidate in entries
                    if candidate.id not in processed
                    and candidate.target in state.players
                    and state.players[candidate.target].alive
                ),
                None,
            )
            if entry is None:
                break
            processed.add(entry.id)
            order = entries.index(entry)
            event_payload = payload(entry, order)
            event_payload["target_entry"] = entry.id
            with ledger.target_window(use, entry, phase="becoming"):
                await rules.runtime.dispatch(
                    CARD_TARGET_BECOMING_EVENT,
                    actor=use.user,
                    targets=(entry.target,),
                    source_card=source_card,
                    source_skill=logical.source_skill,
                    summary=f"{logical.name} becomes target for {state.players[entry.target].name}",
                    payload=event_payload,
                )

    # 指定目标后 is a separate opportunity for each entry. Only an actual
    # invocation can establish a triggered response requirement.
    def update(updated: Plan) -> None:
        nonlocal plan
        plan = updated

    for order, entry in enumerate(ledger.target_entries(use.id)):
        if entry.target not in state.players or not state.players[entry.target].alive:
            continue
        step_factory = getattr(plan, "specification_step", None)
        step = None
        if callable(step_factory) and state.players[use.user].alive:
            step = step_factory(settlement, order, update)
        if not (
            (callable(checker) and checker(CARD_TARGET_SPECIFIED_EVENT, state))
            or (step is not None and step.eligible())
        ):
            continue
        facts = payload(entry, order)
        facts["target_entry"] = entry.id
        if getattr(plan, "effect_per_target", False):
            facts["card_effect"] = int(ledger.reserve_target_effect(use, order))
        await rules.runtime.dispatch(
            CARD_TARGET_SPECIFIED_EVENT,
            actor=use.user,
            actor_step=step,
            targets=(entry.target,),
            source_card=source_card,
            source_skill=logical.source_skill,
            summary=f"{logical.name} specifies {state.players[entry.target].name}",
            payload=facts,
        )

    for order, entry in enumerate(ledger.target_entries(use.id)):
        target = entry.target
        if target not in state.players or not state.players[target].alive:
            continue
        await rules.runtime.dispatch(
            CARD_TARGET_EVENT,
            actor=use.user,
            targets=(target,),
            source_card=source_card,
            source_skill=logical.source_skill,
            summary=f"{logical.name} targets {state.players[target].name}",
            payload=payload(entry, order),
        )
    return plan


async def use_card(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    *,
    invocation: CardUseInvocation | None = None,
) -> CardUseExecution[Any]:
    """Execute one logical card use through the shared production entry.

    The selected card rule validates the request and computes commit-point
    bookkeeping before any state changes. A fresh request is then committed
    through ``settle_card_use``; a precommitted request opens its existing
    identity through ``open_committed_use``. Both paths run the same
    ``resolve`` implementation inside the resulting settlement.
    """

    if request.generated_by is not None:
        msg = "material-less generated card use must go through use_generated_card"
        raise rules.violation(msg)
    if request.committed is not None:
        try:
            rules.context._card_uses_ledger().require_commit_authorization(
                request.committed,
                user=request.user,
                runtime_token=rules.context._engine._effect_origin,
            )
        except RuleViolation as error:
            raise rules.violation(str(error)) from None
    plan = plan_card_use(rules, request)
    if request.committed is None:
        async with settle_card_use(
            rules.context,
            player=request.user,
            name=request.name,
            materials=request.materials,
            targets=request.targets,
            operation=request.operation,
            source_skill=request.source_skill,
            source_instance=request.source_instance,
            source_equipment=request.source_equipment,
            reason=request.reason,
            commit_reason=request.commit_reason,
            on_commit=plan.on_commit,
            view_as_context=request.view_as_context,
            ignore_use_limit=request.permission.waives(UseWaiver.USE_LIMIT),
        ) as settlement:
            outcome = await _resolve_plan_with_use_effects(
                rules, request, settlement, plan, invocation
            )
        return CardUseExecution(
            settlement.committed,
            settlement.use,
            tuple(settlement.effects),
            outcome,
        )
    assisted_commit = (
        request.committed is not None and request.committed.logical.provided_by is not None
    )
    if plan.on_commit is not None and not assisted_commit:
        raise rules.violation(
            "precommitted card use has unsettled rule costs; commit through use_card "
            "or grant an explicit rule-side waiver"
        )
    with open_committed_use(
        rules.context,
        request.committed,
        request.user,
        targets=request.targets,
        ignore_use_limit=request.permission.waives(UseWaiver.USE_LIMIT),
    ) as settlement:
        if plan.on_commit is not None:
            plan.on_commit()
        outcome = await _resolve_plan_with_use_effects(rules, request, settlement, plan, invocation)
    return CardUseExecution(
        request.committed,
        settlement.use,
        tuple(settlement.effects),
        outcome,
    )


async def use_generated_card(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    *,
    invocation: CardUseInvocation | None = None,
) -> GeneratedCardUseExecution[Any]:
    """Execute one skill-caused material-less virtual card use."""

    if not isinstance(request, UseCardRequest):
        msg = "use_generated_card needs a UseCardRequest"
        raise ValueError(msg)
    if request.generated_by is None:
        msg = "use_generated_card requires a generated_by attribution"
        raise rules.violation(msg)
    plan = plan_generated_card_use(rules, request)
    logical = LogicalCard(
        request.name,
        request.operation,
        (),
        generated_by=request.generated_by,
    )
    with open_generated_card_use(
        rules.context,
        logical,
        request.user,
        targets=request.targets,
        ignore_use_limit=request.permission.waives(UseWaiver.USE_LIMIT),
    ) as settlement:
        outcome = await _resolve_generated_plan_with_use_effects(
            rules, request, settlement, plan, invocation
        )
    return GeneratedCardUseExecution(
        settlement.use,
        tuple(settlement.effects),
        outcome,
    )


__all__ = [
    "CardUseExecution",
    "CardUsePlan",
    "CardUseRule",
    "GeneratedCardUseExecution",
    "GeneratedCardUsePlan",
    "UseCardRequest",
    "UsePermission",
    "UseWaiver",
    "plan_card_use",
    "plan_generated_card_use",
    "registered_card_use_rules",
    "use_card",
    "use_generated_card",
]
