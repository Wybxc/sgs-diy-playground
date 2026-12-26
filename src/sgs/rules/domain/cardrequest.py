"""Unified response request for one physical or converted card commitment.

The production card slices previously searched a player's hand and built the
optional choice separately for Evade, Nullification, Duel Slashes and dying
rescues. :class:`CardRequest` and :func:`request_card` centralize that shape:
only the requested player is asked, their own held physical cards whose
printed face name is in ``names`` are offered first, followed by any currently
legal view-as conversions that the selected rule source offers for the
requested name and operation. An actual selection is revalidated and committed
through the shared :class:`CommitCard` kernel with the exact skill-grant or
equipped-card attribution of a converted offer.

Converted offers come from the rule source's ``virtual_cards`` protocol for
the player's existing skill grants (the same offers :class:`CommitCard`
revalidates); no rule source or provider means physical candidates only.

``ResponseOffer`` and :func:`request_response` generalize attempt-style
responses (such as an armor judgment that may succeed, fail or produce a
virtual card): each offer checks availability, executes its own decisions and
returns a typed outcome. The calling rule decides offer order and whether an
unsuccessful attempt continues to later offers; ``CardResponseOffer`` adapts
the physical/converted request above into that protocol.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol

from sgs.contracts.action import ActionView, CommitCardActionView, ResponseProgress
from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, SkillId
from sgs.engine.state import ZoneKind, ZoneRef

from .cardoptions import material_view
from .cardplay import (
    _PROVIDER_ARGUMENT,
    CardOperation,
    CommitAssistedCard,
    CommitCard,
    CommittedCard,
    ViewAsContext,
    ViewAsOrigin,
    virtual_card_offers,
)
from .cards import describe
from .carduserequest import UsePermission
from .context_profiles import settlement_is_closed
from .errors import RuleViolation
from .responsequery import (
    PublicActorState,
    ResponsePurpose,
    ResponseQuery,
)

if TYPE_CHECKING:
    from sgs.engine.state import GameState

    from .carduse import CardUse
    from .context import RuleContext


@dataclass(frozen=True, slots=True)
class CardRequest:
    """Request for one optional matching card response from one player.

    ``names`` is the set of accepted effective card names. ``operation`` is the
    formal operation of the resulting commitment (``USE`` for 无懈可击 or
    rescue cards, ``PLAY`` for 闪 or Duel Slashes). The public optional choice
    offers each matching physical hand card as
    ``{label_prefix}{describe(card)}``, then each matching converted offer as
    ``{label_prefix}{material}+...（视为{name}）``, with the given prompts;
    ``reason`` is the decision reason and ``commit_reason`` (defaulting to
    ``reason``) is attached to the resulting ``CommitCard``.

    ``purpose`` names why the response is requested and lets offers decide
    applicability from context instead of card names alone. Production callers
    also fill the optional causal fields when known: ``source_card`` is the
    physical card causing the request, ``source_use``/``source_effect`` name
    the pending domain identities being responded to, and ``beneficiary`` is
    the player protected by the response. All context fields default to
    ``None``/``OTHER`` so low-level callers remain compatible.
    """

    player: PlayerId
    names: frozenset[str]
    operation: CardOperation
    prompt: str
    options_prompt: str
    label_prefix: str
    reason: str
    commit_reason: str | None = None
    purpose: ResponsePurpose = ResponsePurpose.OTHER
    source_card: CardId | None = None
    source_use: CardUseId | None = None
    source_effect: CardEffectId | None = None
    beneficiary: PlayerId | None = None
    allow_assistance: bool = True
    response_progress: ResponseProgress | None = None
    use_target: PlayerId | None = None
    """Fixed recipient of a requested USE. Independent of the provider or beneficiary."""

    def __post_init__(self) -> None:
        if isinstance(self.player, bool) or not isinstance(self.player, int):
            msg = f"invalid card-request player {self.player!r}"
            raise ValueError(msg)
        if not isinstance(self.names, frozenset) or not self.names:
            msg = "a card request needs a non-empty frozenset of card names"
            raise ValueError(msg)
        if any(not isinstance(name, str) or not name.strip() for name in self.names):
            msg = "card-request names must be non-empty strings"
            raise ValueError(msg)
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown card-request operation {self.operation!r}"
            raise ValueError(msg)
        for field_name, value in (
            ("prompt", self.prompt),
            ("options prompt", self.options_prompt),
            ("label prefix", self.label_prefix),
            ("reason", self.reason),
        ):
            if not isinstance(value, str) or not value.strip():
                msg = f"a card request needs a non-empty {field_name}"
                raise ValueError(msg)
        if self.commit_reason is not None and (
            not isinstance(self.commit_reason, str) or not self.commit_reason.strip()
        ):
            msg = "a card request commit reason must be a non-empty string or None"
            raise ValueError(msg)
        if not isinstance(self.purpose, ResponsePurpose):
            msg = f"unknown card-request purpose {self.purpose!r}"
            raise ValueError(msg)
        if self.use_target is not None and self.operation is not CardOperation.USE:
            raise ValueError("a declared target requires a USE request")
        if self.response_progress is not None and (
            not isinstance(self.response_progress, ResponseProgress)
            or self.operation is not CardOperation.PLAY
            or self.beneficiary is None
        ):
            raise ValueError("response_progress needs a play request with a beneficiary")
        if not isinstance(self.allow_assistance, bool):
            msg = "card-request allow_assistance must be a bool"
            raise ValueError(msg)
        for field_name, value in (
            ("source card", self.source_card),
            ("source use", self.source_use),
            ("source effect", self.source_effect),
            ("beneficiary", self.beneficiary),
            ("use target", self.use_target),
        ):
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                msg = f"a card request {field_name} must be a positive integer or None"
                raise ValueError(msg)

    def allows_target(
        self, ctx: RuleContext, name: str, source_skill: SkillId | None = None
    ) -> bool:
        return self.use_target is None or ctx.can_target(
            self.player, self.use_target, name, source_skill=source_skill
        )

    def for_provider(
        self, provider: PlayerId, names: frozenset[str], operation: CardOperation
    ) -> CardRequest:
        """Keep the original source and beneficiary under the provider's operation."""

        return replace(
            self,
            player=provider,
            use_target=None,
            names=names,
            operation=operation,
            allow_assistance=False,
            response_progress=self.response_progress if operation is CardOperation.PLAY else None,
        )

    @property
    def view_as_context(self) -> ViewAsContext:
        """Typed consuming context used for offers and commit revalidation."""

        if self.operation is CardOperation.PLAY:
            origin = ViewAsOrigin.RESPONSE
        elif self.purpose is ResponsePurpose.SLASH_USE:
            origin = ViewAsOrigin.FORCED
        else:
            origin = ViewAsOrigin.REQUESTED
        return ViewAsContext(
            operation=self.operation,
            origin=origin,
            purpose=self.purpose,
            source_card=self.source_card,
            source_use=self.source_use,
            source_effect=self.source_effect,
            beneficiary=self.beneficiary,
            use_target=self.use_target,
        )


@dataclass(frozen=True, slots=True)
class _Offer:
    name: str
    materials: tuple[CardId, ...]
    source_skill: SkillId | None = None
    source_instance: int | None = None
    source_equipment: CardId | None = None


@dataclass(frozen=True, slots=True)
class _AssistPlan:
    skill: SkillId
    instance: int
    spec_index: int
    display_name: str
    allowed_names: frozenset[str]
    provider_operation: CardOperation
    helpers: tuple[PlayerId, ...]


def _response_order(state: GameState) -> tuple[PlayerId, ...]:
    players = tuple(sorted(state.players.values(), key=lambda player: player.seat))
    living = tuple(player.id for player in players if player.alive)
    current = state.current_player
    if current is None or current not in state.players or not living:
        return living
    anchor = current
    if not state.players[current].alive:
        seats = tuple(player.id for player in players)
        start = seats.index(current)
        anchor = next(
            seats[(start + offset) % len(seats)]
            for offset in range(1, len(seats) + 1)
            if state.players[seats[(start + offset) % len(seats)]].alive
        )
    start = living.index(anchor)
    return living[start:] + living[:start]


def _assistance_plans(
    ctx: RuleContext,
    request: CardRequest,
    *,
    grant_filter: tuple[SkillId, int] | None = None,
) -> tuple[_AssistPlan, ...]:
    if not request.allow_assistance or not response_permitted(ctx, request):
        return ()
    state = ctx._engine.state
    owner = state.players[request.player]
    triggers = ctx._engine.triggers
    lookup = getattr(triggers, "definition", None)
    if not callable(lookup):
        return ()
    order = _response_order(state)
    plans: list[_AssistPlan] = []
    for grant in owner.skills:
        if grant_filter is not None and (grant.skill, grant.instance) != grant_filter:
            continue
        try:
            definition = lookup(grant.skill)
        except (KeyError, ValueError):
            continue
        for spec_index, spec in enumerate(getattr(definition, "response_assists", ())):
            # No provider hand is consulted to determine the owner's invitation.
            allowed = frozenset(
                n for n in spec.names & request.names if request.allows_target(ctx, n)
            )
            if not allowed or request.operation not in spec.operations:
                continue
            helper_request = replace(request, names=frozenset(allowed), allow_assistance=False)
            helpers = tuple(
                helper
                for helper in order
                if helper != request.player
                and state.players[helper].alive
                and spec.when(
                    state,
                    request.player,
                    grant.instance,
                    helper,
                    helper_request,
                )
            )
            if helpers:
                plans.append(
                    _AssistPlan(
                        skill=grant.skill,
                        instance=grant.instance,
                        spec_index=spec_index,
                        display_name=definition.display_name,
                        allowed_names=frozenset(allowed),
                        provider_operation=(
                            request.operation
                            if spec.provider_operation is None
                            else spec.provider_operation
                        ),
                        helpers=helpers,
                    )
                )
    return tuple(plans)


def _assist_view(request: CardRequest, plan: _AssistPlan) -> ActionView:
    progress = request.response_progress
    return ActionView(
        "assist_response",
        (
            ("player", int(request.player)),
            ("skill", str(plan.skill)),
            ("instance", plan.instance),
            ("names", sorted(plan.allowed_names)),
            ("operation", "use" if request.operation is CardOperation.USE else "play"),
            ("purpose", request.purpose.value),
        )
        + (() if request.use_target is None else (("use_target", int(request.use_target)),))
        + (() if progress is None else (("response_progress", progress.to_dict()),)),
    )


def _assist_label(plan: _AssistPlan) -> str:
    names = "／".join(f"【{name}】" for name in sorted(plan.allowed_names))
    return f"发动【{plan.display_name}】令其他角色提供{names}"


def _converted_offers(ctx: RuleContext, request: CardRequest, providers: Any) -> tuple[_Offer, ...]:
    state = ctx._engine.state
    use = _PROVIDER_ARGUMENT[request.operation]
    available = set(ctx.use_or_play_cards(request.player)) | set(
        state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, request.player))
    )
    offers: list[_Offer] = []
    seen: set[_Offer] = set()
    for candidate in virtual_card_offers(
        providers,
        state,
        request.player,
        use,
        view_as=request.view_as_context,
        context=ctx,
    ):
        name = getattr(candidate, "name", None)
        materials = getattr(candidate, "materials", None)
        source_skill = getattr(candidate, "source_skill", None)
        source_instance = getattr(candidate, "source_instance", None)
        source_equipment = getattr(candidate, "source_equipment", None)
        if getattr(candidate, "use", None) != use:
            msg = "response provider returned a converted offer for another operation"
            raise RuleViolation(msg)
        if not isinstance(name, str) or not name.strip():
            msg = "response provider returned a converted offer without a card name"
            raise RuleViolation(msg)
        if (
            not isinstance(materials, tuple)
            or not materials
            or any(
                isinstance(card, bool) or not isinstance(card, int) or card not in available
                for card in materials
            )
            or len(set(materials)) != len(materials)
        ):
            msg = "response provider returned malformed converted materials"
            raise RuleViolation(msg)
        has_skill_source = source_skill is not None or source_instance is not None
        has_equipment_source = source_equipment is not None
        if has_skill_source == has_equipment_source:
            msg = "response provider returned a converted offer without one source kind"
            raise RuleViolation(msg)
        offer: _Offer
        if has_skill_source:
            if (
                not isinstance(source_skill, str)
                or not source_skill.strip()
                or isinstance(source_instance, bool)
                or not isinstance(source_instance, int)
                or source_instance < 0
            ):
                msg = "response provider returned a converted offer without grant attribution"
                raise RuleViolation(msg)
            offer = _Offer(name, materials, SkillId(source_skill), source_instance)
        else:
            if (
                isinstance(source_equipment, bool)
                or not isinstance(source_equipment, int)
                or source_equipment <= 0
            ):
                msg = "response provider returned an offer without an equipped physical source"
                raise RuleViolation(msg)
            equipment_card = CardId(source_equipment)
            if equipment_card not in state.cards or state.locations.get(equipment_card) != ZoneRef(
                ZoneKind.EQUIPMENT, request.player
            ):
                msg = "response provider returned an offer without an equipped physical source"
                raise RuleViolation(msg)
            offer = _Offer(name, materials, source_equipment=equipment_card)
        if name not in request.names:
            continue
        if getattr(candidate, "rule_effects", ()) or getattr(candidate, "permission", None) not in (
            None,
            UsePermission(),
        ):
            msg = "converted response offers cannot carry proactive use permissions or rule effects"
            raise RuleViolation(msg)
        if offer not in seen:
            seen.add(offer)
            offers.append(offer)
    return tuple(offers)


def _offers(ctx: RuleContext, request: CardRequest) -> tuple[_Offer, ...]:
    state = ctx._engine.state
    offers = [
        _Offer(state.cards[card].name, (card,))
        for card in ctx.use_or_play_cards(request.player)
        if state.cards[card].name in request.names
    ]
    triggers = ctx._engine.triggers
    if callable(getattr(triggers, "virtual_cards", None)) or callable(
        getattr(triggers, "virtual_cards_with_context", None)
    ):
        offers.extend(_converted_offers(ctx, request, triggers))
    return tuple(o for o in offers if request.allows_target(ctx, o.name, o.source_skill))


def _label(state: GameState, request: CardRequest, offer: _Offer) -> str:
    if offer.source_skill is None and offer.source_equipment is None:
        return f"{request.label_prefix}{describe(state.cards[offer.materials[0]])}"
    rendered = "+".join(describe(state.cards[card]) for card in offer.materials)
    return f"{request.label_prefix}{rendered}（视为{offer.name}）"


def _offer_view(
    ctx: RuleContext,
    request: CardRequest,
    offer: _Offer,
    *,
    source_player: int | None = None,
    response_to: str | None = None,
    beneficiary: int | None = None,
    use_target: PlayerId | None = None,
) -> CommitCardActionView:
    return CommitCardActionView(
        player=int(request.player),
        name=offer.name,
        operation="use" if request.operation is CardOperation.USE else "play",
        material_count=len(offer.materials),
        materials=tuple(
            material_view(ctx._engine.state, card, observer=request.player, context=ctx)
            for card in offer.materials
        ),
        virtual=offer.source_skill is not None or offer.source_equipment is not None,
        source_skill=None if offer.source_skill is None else str(offer.source_skill),
        source_instance=offer.source_instance,
        source_equipment=None if offer.source_equipment is None else int(offer.source_equipment),
        purpose=request.purpose.value,
        beneficiary=beneficiary,
        use_target=use_target,
        source_player=source_player,
        response_to=response_to,
        response_progress=request.response_progress,
    )


def _public_response_context(
    ctx: RuleContext,
    request: CardRequest,
) -> tuple[int | None, str | None, int | None]:
    """Describe the publicly pending effect a response is answering.

    This only enriches policy-visible action semantics; response legality
    continues to use the existing typed ``ResponseQuery`` path.
    """

    state = ctx._engine.state
    ledger = ctx._card_uses_ledger()
    source_player: int | None = None
    response_to: str | None = None
    beneficiary = None if request.beneficiary is None else int(request.beneficiary)
    if request.source_use is not None:
        try:
            source_use = ledger.use(request.source_use)
        except ValueError:
            source_use = None
        if source_use is not None:
            source_player = int(source_use.user)
            response_to = source_use.logical.name
    if request.source_effect is not None:
        try:
            effect = ledger.effect(request.source_effect)
            logical = ledger.effect_card(effect)
        except ValueError:
            pass
        else:
            source_player = (
                None if effect.current_use is None else int(ledger.use(effect.current_use).user)
            )
            response_to = logical.name
            if beneficiary is None and effect.target is not None:
                beneficiary = int(effect.target)
    if response_to is None and request.source_card is not None:
        physical = state.cards.get(request.source_card)
        if physical is not None:
            response_to = physical.name
    return source_player, response_to, beneficiary


def _public_actor(state: GameState, player: PlayerId) -> PublicActorState | None:
    member = state.players.get(player)
    if member is None:
        return None
    return PublicActorState(player, member.health, member.max_health, member.alive)


def _response_query(ctx: RuleContext, request: CardRequest) -> ResponseQuery | None:
    state = ctx._engine.state
    responder = _public_actor(state, request.player)
    if responder is None:
        return None
    source_use = None
    if request.source_use is not None:
        try:
            source_use = ctx._card_uses_ledger().use(request.source_use)
        except ValueError:
            source_use = None
    source = None if source_use is None else _public_actor(state, source_use.user)
    target = None if request.beneficiary is None else _public_actor(state, request.beneficiary)
    return ResponseQuery(
        responder=responder,
        source=source,
        target=target,
        purpose=request.purpose,
        operation=request.operation,
        names=request.names,
        card_use=request.source_use,
        card_effect=request.source_effect,
        source_skill=None if source_use is None else source_use.logical.source_skill,
        source_instance=None if source_use is None else source_use.logical.source_instance,
    )


def response_permitted(ctx: RuleContext, request: CardRequest) -> bool:
    """Check the live responder and the same typed permissions after nested work.

    Do not require positive health. Dying actors may still answer a rescue.
    A completed declaration is a separate fact and must not be undone here.
    """

    if settlement_is_closed(ctx._engine):
        return False
    query = _response_query(ctx, request)
    return query is not None and query.responder.alive and ctx.queries.can_respond(query).allowed


async def _ask_assistance_helpers(
    ctx: Any, request: CardRequest, plan: _AssistPlan
) -> CommittedCard | None:
    """Ask eligible helpers in current turn order within one skill invocation."""

    state = ctx._engine.state
    owner = state.players.get(request.player)
    if owner is None or not owner.alive:
        return None
    for helper in plan.helpers:
        if settlement_is_closed(ctx._engine):
            return None
        helper_state = state.players.get(helper)
        if helper_state is None or not helper_state.alive:
            continue
        verb = "打出" if plan.provider_operation is CardOperation.PLAY else "提供"
        helper_request = replace(
            request.for_provider(helper, plan.allowed_names, plan.provider_operation),
            prompt=(
                f"{owner.name}发动【{plan.display_name}】，"
                f"是否{verb}一张"
                f"{'或'.join(f'【{name}】' for name in sorted(plan.allowed_names))}？"
            ),
            options_prompt=f"请选择{verb}给{owner.name}的牌",
            label_prefix=verb,
            reason=f"{plan.skill}/assist",
            commit_reason=request.commit_reason or request.reason,
        )
        if not response_permitted(ctx, helper_request):
            continue
        offers = tuple(
            offer
            for offer in _offers(ctx, helper_request)
            if request.allows_target(ctx, offer.name, offer.source_skill)
            and not ctx.card_use_limit_reached(request.player, offer.name, request.operation)
        )
        if not offers:
            continue
        source_player, response_to, beneficiary = _public_response_context(ctx, helper_request)
        options = tuple(
            ChoiceOption(
                _label(state, helper_request, offer),
                offer,
                action=_offer_view(
                    ctx,
                    helper_request,
                    offer,
                    source_player=source_player,
                    response_to=response_to,
                    beneficiary=beneficiary,
                    use_target=request.use_target,
                ),
            )
            for offer in offers
        )
        chosen: _Offer | None = await ctx.choose(
            helper,
            Optional(helper_request.prompt, Options(helper_request.options_prompt, options)),
            reason=helper_request.reason,
        )
        if chosen is None:
            continue
        if not isinstance(chosen, _Offer) or chosen not in offers:
            msg = "assisted response no longer selects an offered card"
            raise RuleViolation(msg)
        if ctx.card_use_limit_reached(request.player, chosen.name, request.operation):
            msg = "assisted response exceeds the active per-card-name use limit"
            raise RuleViolation(msg)
        action = CommitAssistedCard(
            user=request.player,
            provider=helper,
            assist_skill=plan.skill,
            assist_instance=plan.instance,
            assist_spec_index=plan.spec_index,
            request=request,
            name=chosen.name,
            materials=chosen.materials,
            operation=request.operation,
            offer_operation=plan.provider_operation,
            source_skill=chosen.source_skill,
            source_instance=chosen.source_instance,
            source_equipment=chosen.source_equipment,
            reason=request.commit_reason or request.reason,
            _view_as_context=helper_request.view_as_context,
        )
        return await action.bind(ctx)
    return None


async def _request_assisted_card(
    ctx: RuleContext, request: CardRequest, plan: _AssistPlan
) -> CommittedCard | None:
    """Open one committed assistance invocation and ask helpers in order."""

    result: CommittedCard | None = None

    async def run_handler(scope: Any) -> None:
        nonlocal result
        from .skill import SkillContext

        skill_ctx = SkillContext(
            ctx,
            owner=request.player,
            skill=plan.skill,
            instance=plan.instance,
            invocation=scope.id,
        )
        result = await _ask_assistance_helpers(skill_ctx, request, plan)

    await ctx._engine.run_committed_invocation_effect(
        skill=plan.skill,
        owner=request.player,
        instance=plan.instance,
        counter=None,
        counter_scope="turn",
        run_handler=run_handler,
    )
    return result


async def request_assistance(ctx: RuleContext, request: CardRequest) -> CommittedCard | None:
    """Ask helpers through the active invocation's declared assistance capability.

    This is the explicit-use counterpart of response assistance: an active
    skill handler already owns the committed invocation and asks eligible
    helpers in order for a physical or converted card. The resulting card uses
    the owner's requested operation while retaining the provider's material
    and conversion attribution. A provider-side operation may differ (for
    example, helpers play a Slash while supplying it to the owner's Slash use).
    """

    from .skill import SkillContext

    if not isinstance(ctx, SkillContext):
        msg = "request_assistance requires an active skill invocation"
        raise RuleViolation(msg)
    ctx._ensure_open()
    scope = ctx._engine.current_invocation
    if scope is None or (
        scope.id != ctx.invocation
        or scope.owner != ctx.owner
        or scope.skill != ctx.skill
        or scope.instance != ctx.instance
    ):
        msg = "request_assistance requires the current skill invocation"
        raise RuleViolation(msg)
    if not isinstance(request, CardRequest):
        msg = "request_assistance needs a CardRequest"
        raise RuleViolation(msg)
    if request.player != ctx.owner:
        msg = "assistance request must belong to the active skill owner"
        raise RuleViolation(msg)
    if settlement_is_closed(ctx._engine):
        return None
    normalized = replace(request, allow_assistance=True)
    plans = _assistance_plans(
        ctx,
        normalized,
        grant_filter=(ctx.skill, ctx.instance),
    )
    for plan in plans:
        if settlement_is_closed(ctx._engine):
            return None
        committed = await _ask_assistance_helpers(ctx, normalized, plan)
        if committed is not None:
            return committed
    return None


def with_response_routes(
    ctx: RuleContext, request: CardRequest, *, equipment: bool = False
) -> CardRequest:
    """Project only public capabilities, never helper eligibility or possession.

    A later payment may again have a skill or equipment window. Checking the
    declaration deliberately avoids evaluating any helper's private predicate.
    """

    progress = request.response_progress
    if progress is None or progress.other_routes:
        return request
    lookup = getattr(ctx._engine.triggers, "definition", None)
    if equipment or (
        callable(lookup)
        and any(
            spec.names & request.names and request.operation in spec.operations
            for grant in ctx._engine.state.players[request.player].skills
            for spec in lookup(grant.skill).response_assists
        )
    ):
        return replace(request, response_progress=replace(progress, other_routes=True))
    return request


async def request_card(ctx: RuleContext, request: CardRequest) -> CommittedCard | None:
    """Ask the requested player whether to commit or assist one matching response.

    Candidate offers are the player's held physical cards whose printed face
    name is in ``request.names``, followed by view-as conversions offered by
    the rule source for the matching operation and grant. A grant-declared
    response-assistance capability can add an explicit option to ask eligible
    other players in turn for a provided card; if none provides it, the owner
    may still choose their own remaining offer. Returns ``None`` without any
    decision when no offer exists, and ``None`` after an accepted decline. An
    accepted selection is revalidated and committed with the declared
    operation and exact provider attribution. A malformed or stale selection
    raises without moving a card; an accepted response is never rolled back
    by a later failure.
    """

    state = ctx._engine.state
    if settlement_is_closed(ctx._engine):
        msg = "card response settlement is closed after game termination"
        raise RuleViolation(msg)
    player = state.players.get(request.player)
    if player is None or not player.alive:
        msg = f"cannot request a card response from unavailable player {request.player!r}"
        raise RuleViolation(msg)
    if not response_permitted(ctx, request):
        return None
    request = with_response_routes(ctx, request)
    while True:
        offers = tuple(
            offer
            for offer in _offers(ctx, request)
            if not ctx.card_use_limit_reached(request.player, offer.name, request.operation)
        )
        plans = _assistance_plans(ctx, request)
        if not offers and not plans:
            return None
        source_player, response_to, beneficiary = _public_response_context(ctx, request)
        options: list[ChoiceOption[Any]] = [
            ChoiceOption(
                _label(state, request, offer),
                offer,
                action=_offer_view(
                    ctx,
                    request,
                    offer,
                    source_player=source_player,
                    response_to=response_to,
                    beneficiary=beneficiary,
                    use_target=request.use_target,
                ),
            )
            for offer in offers
        ]
        options.extend(
            ChoiceOption(
                _assist_label(plan),
                plan,
                action=_assist_view(request, plan),
            )
            for plan in plans
        )
        chosen: _Offer | _AssistPlan | None = await ctx.choose(
            request.player,
            Optional(request.prompt, Options(request.options_prompt, tuple(options))),
            reason=request.reason,
        )
        if chosen is None:
            return None
        if isinstance(chosen, _Offer):
            if chosen not in offers:
                msg = "card response no longer selects an offered physical or converted card"
                raise RuleViolation(msg)
            if ctx.card_use_limit_reached(request.player, chosen.name, request.operation):
                msg = "selected card response exceeds the active per-card-name use limit"
                raise RuleViolation(msg)
            return await CommitCard(
                player=request.player,
                name=chosen.name,
                materials=chosen.materials,
                operation=request.operation,
                source_skill=chosen.source_skill,
                source_instance=chosen.source_instance,
                source_equipment=chosen.source_equipment,
                reason=request.reason if request.commit_reason is None else request.commit_reason,
                _view_as_context=request.view_as_context,
                _declared_target=request.use_target,
            ).bind(ctx)
        if not isinstance(chosen, _AssistPlan) or chosen not in plans:
            msg = "card response selected an offer that is no longer available"
            raise RuleViolation(msg)
        committed = await _request_assisted_card(ctx, request, chosen)
        if committed is not None:
            return committed
        if not response_permitted(ctx, request):
            return None
        request = replace(request, allow_assistance=False)


async def request_response_assistance(
    ctx: RuleContext, request: CardRequest
) -> CommittedCard | None:
    """Offers only response-assistance skills at the higher rule category.

    A player may decline a skill-category offer and continue to lower
    categories (equipment, then cards). If one assistance plan fails to find a
    provider, remaining same-category plans are offered; once the skill
    category is exhausted or declined, the caller must disable assistance
    before offering lower categories. This prevents an equipment/card choice
    from reopening a higher-category skill later in the same response.
    """

    if not request.allow_assistance or settlement_is_closed(ctx._engine):
        return None
    state = ctx._engine.state
    owner = state.players.get(request.player)
    if owner is None or not owner.alive:
        return None
    tried: set[tuple[SkillId, int, int]] = set()
    while True:
        if settlement_is_closed(ctx._engine):
            return None
        plans = tuple(
            plan
            for plan in _assistance_plans(ctx, request)
            if (plan.skill, plan.instance, plan.spec_index) not in tried
        )
        if not plans:
            return None
        options = tuple(
            ChoiceOption(
                _assist_label(plan),
                plan,
                action=_assist_view(request, plan),
            )
            for plan in plans
        )
        chosen: _AssistPlan | None = await ctx.choose(
            request.player,
            Optional(
                request.prompt,
                Options(request.options_prompt, options),
            ),
            reason=request.reason,
        )
        if chosen is None:
            return None
        if not isinstance(chosen, _AssistPlan) or chosen not in plans:
            msg = "card response selected an offer that is no longer available"
            raise RuleViolation(msg)
        committed = await _request_assisted_card(ctx, request, chosen)
        if committed is not None:
            return committed
        if settlement_is_closed(ctx._engine):
            return None
        tried.add((chosen.skill, chosen.instance, chosen.spec_index))


class ResponseStatus(StrEnum):
    """Outcome kind of one response offer or the full response pipeline."""

    COMMITTED = "committed"
    GENERATED = "generated"
    ATTEMPT_FAILED = "attempt_failed"
    DECLINED = "declined"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class ResponseOutcome:
    """Typed result of a response offer attempt.

    ``COMMITTED`` carries a physical/converted ``CommittedCard``;
    ``GENERATED`` carries a material-less virtual ``CardUse``; ``ATTEMPT_FAILED``
    means the offer ran but did not produce a response and later offers may be
    tried; ``DECLINED`` means the player explicitly declined a usable response;
    ``UNAVAILABLE`` means no offered response was available.
    """

    status: ResponseStatus
    committed: CommittedCard | None = None
    virtual_use: CardUse | None = None


class ResponseOffer(Protocol):
    """One ordered response capability for a :class:`CardRequest`."""

    def available(self, ctx: RuleContext, request: CardRequest) -> bool: ...

    async def offer(self, ctx: RuleContext, request: CardRequest) -> ResponseOutcome: ...


@dataclass(frozen=True, slots=True)
class CardResponseOffer:
    """Physical/converted hand-card offer backed by :func:`request_card`."""

    def available(self, ctx: RuleContext, request: CardRequest) -> bool:
        return response_permitted(ctx, request) and (
            bool(_offers(ctx, request)) or bool(_assistance_plans(ctx, request))
        )

    async def offer(self, ctx: RuleContext, request: CardRequest) -> ResponseOutcome:
        committed = await request_card(ctx, request)
        if committed is None:
            return ResponseOutcome(ResponseStatus.DECLINED)
        return ResponseOutcome(ResponseStatus.COMMITTED, committed=committed)


async def request_response(
    ctx: RuleContext,
    request: CardRequest,
    offers: tuple[ResponseOffer, ...],
) -> ResponseOutcome:
    """Try offers in caller-provided order until one responds or declines.

    Unavailable offers are skipped. An ``ATTEMPT_FAILED`` result continues to
    the next offer; a committed, generated, declined or final exhausted result
    ends the pipeline. If settlement closes before or during an offer, no
    later offer is tried: a closed entry returns ``UNAVAILABLE``, while a
    closure triggered by an offer returns that offer's factual outcome. The
    caller remains responsible for offer ordering and checking terminal
    closure before applying any returned outcome.
    """

    if not isinstance(offers, tuple):
        msg = "response offers must be a tuple"
        raise ValueError(msg)
    for offer in offers:
        if not response_permitted(ctx, request):
            return ResponseOutcome(ResponseStatus.UNAVAILABLE)
        if not offer.available(ctx, request):
            continue
        outcome = await offer.offer(ctx, request)
        if outcome.status is ResponseStatus.ATTEMPT_FAILED:
            continue
        if outcome.status is ResponseStatus.UNAVAILABLE:
            continue
        return outcome
    return ResponseOutcome(ResponseStatus.UNAVAILABLE)


__all__ = [
    "CardRequest",
    "CardResponseOffer",
    "ResponseOffer",
    "ResponseOutcome",
    "ResponsePurpose",
    "ResponseStatus",
    "request_card",
    "request_response",
    "request_response_assistance",
    "response_permitted",
    "with_response_routes",
]
