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

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from sgs.contracts.ids import CapabilityGrantId, CardId, PlayerId, SkillId
from sgs.rules.domain import (
    CARD_TARGET_BECOMING_EVENT,
    CARD_TARGET_EVENT,
    LogicalCard,
    RuleEffect,
    RuleViolation,
    ViewAsContext,
    is_black,
    notify_card_use_opened,
    open_committed_use,
    open_generated_card_use,
    settle_card_use,
    virtual_card_offers,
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
    order, then provider offers in rule-source order. Legality, target
    constraints and commit-time offer revalidation remain with the selected
    card-use rule and the shared ``CommitCard`` kernel.
    """

    state = rules._state
    offers: list[LogicalUseOffer] = [
        LogicalUseOffer(state.cards[card].name, (card,))
        for card in state.hand(player)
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
class RecastRequest:
    """One logical card recast request (not a card use or play).

    Recast moves one physical hand card to discard and performs the card's
    recast action without opening ``CardUse``/``CardEffect`` identities.
    """

    user: PlayerId
    name: str
    card: CardId
    reason: str

    def __post_init__(self) -> None:
        if isinstance(self.user, bool) or not isinstance(self.user, int) or self.user <= 0:
            msg = f"invalid recast user {self.user!r}"
            raise ValueError(msg)
        if not isinstance(self.name, str) or not self.name.strip():
            msg = "a recast request needs a non-empty card name"
            raise ValueError(msg)
        if isinstance(self.card, bool) or not isinstance(self.card, int) or self.card <= 0:
            msg = f"invalid recast card {self.card!r}"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            msg = "a recast request needs a non-empty reason"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class CardRecastExecution[T]:
    """A completed recast card paired with its rule-specific outcome."""

    card: CardId
    outcome: T


class CardUsePlan(Protocol):
    """Rule-specific plan produced before commitment and resolved inside it."""

    @property
    def on_commit(self) -> Callable[[], None] | None: ...

    async def resolve(self, settlement: CardUseSettlement) -> Any: ...


class GeneratedCardUsePlan(Protocol):
    """Rule-specific plan for a skill-caused material-less virtual use."""

    async def resolve(self, settlement: GeneratedCardUseSettlement) -> Any: ...


class CardUseRule(Protocol):
    """Card-specific legality, proposal and resolution rule selected by name."""

    def accepts(self, name: str) -> bool: ...

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]: ...

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> CardUsePlan: ...


class CardRecastPlan(Protocol):
    """Rule-specific plan resolved through the recast action entry."""

    async def resolve(self) -> Any: ...


class CardRecastRule(Protocol):
    """Card-specific recast proposal, legality and resolution rule."""

    def accepts_recast(self, name: str) -> bool: ...

    def propose_recasts(
        self, rules: ClosedPlayRules, player: PlayerId
    ) -> tuple[RecastRequest, ...]: ...

    def plan_recast(self, rules: ClosedPlayRules, request: RecastRequest) -> CardRecastPlan: ...


def registered_recast_rules() -> tuple[CardRecastRule, ...]:
    """Return the production card-recast rules currently registered."""

    from .tricks import IRON_CHAIN_RECAST_RULE

    return (IRON_CHAIN_RECAST_RULE,)


def _recast_rule_for(name: str, rules: ClosedPlayRules) -> CardRecastRule:
    for rule in registered_recast_rules():
        if rule.accepts_recast(name):
            return rule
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


def registered_card_use_rules() -> tuple[CardUseRule, ...]:
    """Return the production card-use rules currently registered in this slice."""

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

    return (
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


def _rule_for(name: str, rules: ClosedPlayRules) -> CardUseRule:
    for rule in registered_card_use_rules():
        if rule.accepts(name):
            return rule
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


async def _resolve_plan_with_use_effects(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: CardUseSettlement,
    plan: CardUsePlan,
    invocation: CardUseInvocation | None,
) -> Any:
    await notify_card_use_opened(rules.context, settlement.use)
    effects = await _apply_use_rule_effects(rules, request, settlement, invocation)
    try:
        await _dispatch_card_targets(rules, settlement)
        outcome = await plan.resolve(settlement)
    except Exception:
        await _revoke_use_rule_effects(rules, effects)
        raise
    await _revoke_use_rule_effects(rules, effects)
    return outcome


async def _resolve_generated_plan_with_use_effects(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: GeneratedCardUseSettlement,
    plan: GeneratedCardUsePlan,
    invocation: CardUseInvocation | None,
) -> Any:
    await notify_card_use_opened(rules.context, settlement.use)
    effects = await _apply_use_rule_effects(rules, request, settlement, invocation)
    try:
        await _dispatch_card_targets(rules, settlement)
        outcome = await plan.resolve(settlement)
    except Exception:
        await _revoke_use_rule_effects(rules, effects)
        raise
    await _revoke_use_rule_effects(rules, effects)
    return outcome


async def _dispatch_card_targets(
    rules: ClosedPlayRules,
    settlement: CardUseSettlement | GeneratedCardUseSettlement,
) -> None:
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
