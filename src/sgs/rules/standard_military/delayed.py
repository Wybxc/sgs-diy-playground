"""Delayed tricks have separate initial placement and special use.

Placement ends pre-settlement with a logical card bound to a physical
judge-zone entry. Only a surviving entry at the scheduled judge-phase
step moves to processing for a userless before-effect window. A successful
negation consumes no judgment card. Lightning then relocates on cancellation
or a missed judgment. Its damage has a card channel and no damaging player.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GameState, JudgePlacement, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardUse,
    CardUseLedger,
    CardUseOpened,
    CardUseSettlement,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    LogicalCard,
    RuleViolation,
    ViewAsContext,
    describe,
    virtual_card_offers,
)
from sgs.rules.domain.judgment import perform_judgment_result

from .play import ClosedPlayRules
from .session_state import delayed_trick_logical_name
from .tricks import NullificationUse, resolve_nullification
from .usage import UseCardRequest

INDULGENCE = "乐不思蜀"
SUPPLY_SHORTAGE = "兵粮寸断"
LIGHTNING = "闪电"
LIGHTNING_DAMAGE = 3
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
DISCARD = ZoneRef(ZoneKind.DISCARD)
LIGHTNING_SUIT = "spade"
LIGHTNING_MIN_RANK = 2
LIGHTNING_MAX_RANK = 9


@dataclass(frozen=True, slots=True)
class DelayedTrickSpec:
    """One implemented delayed trick's candidate behavior."""

    name: str
    reason_prefix: str
    skip_phase: str | None = None
    avoids_skip_suit: str | None = None
    is_lightning: bool = False


DELAYED_TRICK_SPECS: dict[str, DelayedTrickSpec] = {
    INDULGENCE: DelayedTrickSpec(
        name=INDULGENCE,
        skip_phase="play",
        avoids_skip_suit="heart",
        reason_prefix="Indulgence",
    ),
    SUPPLY_SHORTAGE: DelayedTrickSpec(
        name=SUPPLY_SHORTAGE,
        skip_phase="draw",
        avoids_skip_suit="club",
        reason_prefix="Supply-Shortage",
    ),
    LIGHTNING: DelayedTrickSpec(
        name=LIGHTNING,
        reason_prefix="Lightning",
        is_lightning=True,
    ),
}
DELAYED_TRICK_NAMES: frozenset[str] = frozenset(DELAYED_TRICK_SPECS)


class DelayedTrickUseStatus(StrEnum):
    """Result status of one delayed-trick play-phase use."""

    PLACED = "placed"
    NULLIFIED = "nullified"  # pre-v16 result retained for reading old output
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class DelayedTrickUseOutcome:
    """Typed observation of one completed delayed-trick use.

    Destination is absent if the target left or the slot became unavailable
    before placement completed. No before-effect window opens at this stage.
    """

    status: DelayedTrickUseStatus
    user: PlayerId
    target: PlayerId
    card: CardId
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...] = ()
    nullifications: tuple[NullificationUse, ...] = ()
    destination: PlayerId | None = None

    @property
    def placed(self) -> bool:
        return self.status is DelayedTrickUseStatus.PLACED


@dataclass(frozen=True, slots=True)
class DelayedTrickResolution:
    """Typed observation of one delayed trick processed in a judge phase.

    ``judgment``/``judgment_suit``/``judgment_rank`` are ``None`` when an
    effective judge-phase 无懈可击 canceled the trick before judgment.
    ``skipped_phase``/``skipped_phase_id`` describe a scheduled phase skip for
    乐不思蜀/兵粮寸断. ``damage`` records the shared damage outcome for a
    successful 闪电 judgment. ``moved_to`` names the next legal judge-zone
    owner when an unsuccessful or nullified 闪电 moved there; it is ``None``
    when the trick settled to discard (or was not a 闪电). ``nullifications``
    lists every judge-phase 无懈可击 commitment outer to inner, including a
    chain that ultimately failed to cancel judgment.
    """

    card: CardId
    name: str
    player: PlayerId
    judgment: CardId | None
    judgment_suit: str | None
    judgment_rank: int | None
    skipped_phase: str | None
    skipped_phase_id: int | None
    damage: DamageOutcome | None = None
    moved_to: PlayerId | None = None
    nullifications: tuple[NullificationUse, ...] = ()

    @property
    def skipped(self) -> bool:
        return self.skipped_phase is not None

    @property
    def nullified(self) -> bool:
        return bool(self.nullifications and self.nullifications[0].effective)


def _judge_has(rules: ClosedPlayRules, player: PlayerId, name: str) -> bool:
    return any(
        delayed_trick_logical_name(rules.runtime, card) == name
        for card in rules._state.cards_in(ZoneRef(ZoneKind.JUDGE, player))
    )


def _next_legal_lightning_target(rules: ClosedPlayRules, origin: PlayerId) -> PlayerId | None:
    """Return the next living positive player without 闪电 in seat order."""

    state = rules._state
    living = tuple(
        member.id
        for member in sorted(state.players.values(), key=lambda item: item.seat)
        if member.alive and member.health > 0
    )
    if origin in living:
        index = living.index(origin)
        ordered = living[index + 1 :] + living[:index]
    else:
        ordered = living
    for target in ordered:
        if target == origin:
            continue
        if not _judge_has(rules, target, LIGHTNING):
            return target
    return None


def _lightning_reaches_judge_zone(state: GameState, card: CardId, destination: PlayerId) -> bool:
    """Whether a Lightning move actually left the card in a living judge zone."""

    member = state.players.get(destination)
    return (
        member is not None
        and member.alive
        and member.health > 0
        and state.locations.get(card) == ZoneRef(ZoneKind.JUDGE, destination)
    )


def _nullification_payloads(
    ledger: CardUseLedger,
    nullifications: tuple[NullificationUse, ...],
) -> list[dict[str, Any]]:
    return [
        {
            # Derive from the committed use, even if its grant is now gone.
            # Legacy "card" identifies only the first material.
            **CardUseOpened.from_use(ledger.use(item.effect.use)).to_payload(),
            "card_effect": item.effect.id,
            "target_effect": item.effect.target_effect,
            "effect_resolution": item.effect.resolution,
            "player": int(item.user),
            "card": int(item.card),
            "effective": item.effective,
        }
        for item in nullifications
    ]


@dataclass(frozen=True, slots=True)
class DelayedTrickUsePlan:
    """Prepared delayed-trick use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    target: PlayerId
    spec: DelayedTrickSpec

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> DelayedTrickUseOutcome:
        rules = self.rules
        user = self.request.user
        card = self.card
        targets = settlement.targets
        if len(targets) != 1:
            msg = f"{self.spec.reason_prefix} settlement must retain exactly one live target"
            raise rules.violation(msg)
        target = targets[0]
        rules._require_committed_materials_in_processing(
            settlement.committed, label=f"{self.spec.reason_prefix} card"
        )
        target_state = rules._state.players.get(target)
        if (
            target_state is None
            or not target_state.alive
            or target_state.health <= 0
            or _judge_has(rules, target, self.spec.name)
        ):
            await rules._discard_committed(
                settlement.committed,
                user,
                summary=(
                    f"{self.spec.reason_prefix} target left play or already has "
                    "the same delayed trick; settled to discard"
                ),
            )
            return DelayedTrickUseOutcome(
                status=DelayedTrickUseStatus.UNAVAILABLE,
                user=user,
                target=target,
                card=card,
                committed=settlement.committed,
                use=settlement.use,
                destination=None,
            )
        await rules.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.JUDGE, target),
            judge=JudgePlacement(settlement.use.logical.name, settlement.use.id),
            reason=f"standard_military.delayed/{self.spec.reason_prefix} placed in judge zone",
            actor=user,
        )
        target_state = rules._state.players.get(target)
        if (
            rules._state.locations.get(card) != ZoneRef(ZoneKind.JUDGE, target)
            or target_state is None
            or not target_state.alive
            or target_state.health <= 0
        ):
            return DelayedTrickUseOutcome(
                status=DelayedTrickUseStatus.UNAVAILABLE,
                user=user,
                target=target,
                card=card,
                committed=settlement.committed,
                use=settlement.use,
                destination=None,
            )
        return DelayedTrickUseOutcome(
            status=DelayedTrickUseStatus.PLACED,
            user=user,
            target=target,
            card=card,
            committed=settlement.committed,
            use=settlement.use,
            destination=target,
        )


def _other_living_target(
    rules: ClosedPlayRules, user: PlayerId, target: PlayerId, spec: DelayedTrickSpec
) -> None:
    state = rules._state
    member = state.players.get(target)
    if target == user or member is None or not member.alive or member.health <= 0:
        msg = f"{spec.reason_prefix} target must be another living player with positive health"
        raise rules.violation(msg)
    if _judge_has(rules, target, spec.name):
        msg = f"{spec.reason_prefix} target already has {spec.name} in their judge zone"
        raise rules.violation(msg)


def _self_lightning_target(
    rules: ClosedPlayRules, user: PlayerId, target: PlayerId, spec: DelayedTrickSpec
) -> None:
    if target != user:
        msg = "Lightning must target its user"
        raise rules.violation(msg)
    if _judge_has(rules, user, spec.name):
        msg = f"{spec.reason_prefix} user already has {spec.name} in their judge zone"
        raise rules.violation(msg)


@dataclass(frozen=True, slots=True)
class DelayedTrickCardRule:
    """Shared card-use rule for the delayed tricks in this slice."""

    def accepts(self, name: str) -> bool:
        return name in DELAYED_TRICK_SPECS

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        requests: list[UseCardRequest] = []
        for card in rules.context.use_or_play_cards(player):
            name = state.cards[card].name
            spec = DELAYED_TRICK_SPECS.get(name)
            if spec is None:
                continue
            if spec.is_lightning:
                if not _judge_has(rules, player, name):
                    requests.append(
                        UseCardRequest(
                            user=player,
                            name=name,
                            materials=(card,),
                            targets=(player,),
                            reason=f"standard_military.delayed/use-{spec.reason_prefix}",
                        )
                    )
                continue
            for target, target_state in state.players.items():
                if target == player or not target_state.alive or target_state.health <= 0:
                    continue
                if _judge_has(rules, target, name):
                    continue
                if spec.name == SUPPLY_SHORTAGE:
                    try:
                        limit = rules.context.queries.trick_distance_limit(player, name)
                        distance = rules.context.queries.distance(player, target)
                    except RuleViolation:
                        continue
                    if limit is not None and distance > limit:
                        continue
                requests.append(
                    UseCardRequest(
                        user=player,
                        name=name,
                        materials=(card,),
                        targets=(target,),
                        reason=f"standard_military.delayed/use-{spec.reason_prefix}",
                    )
                )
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
                spec = DELAYED_TRICK_SPECS.get(virtual.name)
                if spec is None or virtual.source_skill is None or virtual.source_instance is None:
                    continue
                if spec.is_lightning:
                    if not _judge_has(rules, player, virtual.name):
                        requests.append(
                            UseCardRequest(
                                user=player,
                                name=virtual.name,
                                materials=virtual.materials,
                                targets=(player,),
                                source_skill=virtual.source_skill,
                                source_instance=virtual.source_instance,
                                permission=virtual.permission,
                                rule_effects=virtual.rule_effects,
                                reason=(f"standard_military.delayed/use-{spec.reason_prefix}"),
                            )
                        )
                    continue
                for target, target_state in state.players.items():
                    if target == player or not target_state.alive or target_state.health <= 0:
                        continue
                    if _judge_has(rules, target, virtual.name):
                        continue
                    if spec.name == SUPPLY_SHORTAGE:
                        try:
                            limit = rules.context.queries.trick_distance_limit(player, virtual.name)
                            distance = rules.context.queries.distance(player, target)
                        except RuleViolation:
                            continue
                        if limit is not None and distance > limit:
                            continue
                    requests.append(
                        UseCardRequest(
                            user=player,
                            name=virtual.name,
                            materials=virtual.materials,
                            targets=(target,),
                            source_skill=virtual.source_skill,
                            source_instance=virtual.source_instance,
                            permission=virtual.permission,
                            rule_effects=virtual.rule_effects,
                            reason=f"standard_military.delayed/use-{spec.reason_prefix}",
                        )
                    )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> DelayedTrickUsePlan:
        spec = DELAYED_TRICK_SPECS.get(request.name)
        if spec is None:
            msg = f"no delayed-trick rule accepts {request.name!r}"
            raise rules.violation(msg)
        if request.committed is not None:
            msg = f"{spec.reason_prefix} use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = f"{spec.reason_prefix} card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = f"{spec.reason_prefix} use needs exactly one physical material"
            raise rules.violation(msg)
        if len(request.targets) != 1:
            if spec.is_lightning:
                msg = "Lightning must target its user"
            else:
                msg = f"{spec.reason_prefix} must target exactly one other living player"
            raise rules.violation(msg)
        if request.selections:
            msg = f"{spec.reason_prefix} use does not accept extra selections"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        target = request.targets[0]
        converted = request.source_skill is not None or request.source_instance is not None
        if converted:
            rules._require_converted_play_card(request, frozenset((request.name,)))
        else:
            rules._require_play_card(user, card, frozenset((request.name,)))
        if spec.is_lightning:
            _self_lightning_target(rules, user, target, spec)
        else:
            _other_living_target(rules, user, target, spec)
            if spec.name == SUPPLY_SHORTAGE:
                limit = rules.context.queries.trick_distance_limit(user, spec.name)
                distance = rules.context.queries.distance(user, target)
                if limit is not None and distance > limit:
                    msg = (
                        "Supply Shortage target must be at distance one in this slice"
                        if limit == 1
                        else (f"Supply Shortage target exceeds the active distance limit {limit}")
                    )
                    raise rules.violation(msg)
        return DelayedTrickUsePlan(rules, request, card, target, spec)


DELAYED_TRICK_CARD_RULE = DelayedTrickCardRule()


async def resolve_delayed_trick_judgment(
    rules: ClosedPlayRules, player: PlayerId, card: CardId
) -> DelayedTrickResolution:
    """Start one userless special use on a live judge-zone entry."""

    state = rules._state
    if state.locations.get(card) != ZoneRef(ZoneKind.JUDGE, player):
        raise rules.violation("delayed-trick judgment requires a card in the player's judge zone")
    entry = state.judge_placements[card]
    spec = DELAYED_TRICK_SPECS.get(entry.name)
    if spec is None:
        raise rules.violation(f"unsupported delayed trick {entry.name!r}")
    ledger = rules.context._card_uses_ledger()
    # A seeded judge zone is an existing position. Never invent a placement
    # or add a use to the current actor's history.
    placement = ledger.use(entry.use) if entry.use is not None else None
    logical = (
        placement.logical if placement else LogicalCard(entry.name, CardOperation.USE, (card,))
    )
    if logical.name != entry.name or logical.materials != (card,):
        raise rules.violation("delayed card disagrees with its original placement")
    with rules.context._resolution_ledger().frame("card_effect") as frame:
        await rules.runtime.move_cards(
            (card,),
            PROCESSING,
            reason=f"standard_military.delayed/{spec.reason_prefix} special use",
        )
        if not state.players[player].alive or state.judge_placements.get(card) is not entry:
            return await _interrupted(rules, player, card, spec, entry)
        with ledger.effect_scope(
            placement,
            delayed=logical,
            target=player,
            order=0,
            resolution=frame.id,
        ) as effect:
            await rules.runtime.dispatch(
                "delayed_trick.before_effect",
                actor=None,
                source_card=card,
                targets=(player,),
                summary=f"【{entry.name}】生效前",
                payload={
                    "name": entry.name,
                    "card": card,
                    "player": player,
                    "placement_use": entry.use,
                    "card_effect": effect.id,
                    "user": None,
                },
            )
            if not state.players[player].alive or state.judge_placements.get(card) is not entry:
                return await _interrupted(rules, player, card, spec, entry)
            return await _resolve_pending(rules, player, card, entry, spec, effect)


async def _interrupted(
    rules: ClosedPlayRules,
    player: PlayerId,
    card: CardId,
    spec: DelayedTrickSpec,
    entry: JudgePlacement,
    nullifications: tuple[NullificationUse, ...] = (),
) -> DelayedTrickResolution:
    # A live departure cleans its own zones. A pending system card has
    # already left the judge zone and must settle separately.
    if rules._state.judge_placements.get(card) is entry:
        await rules.runtime.move_cards((card,), DISCARD, reason="delayed trick lost its target")
    return DelayedTrickResolution(
        card=card,
        name=spec.name,
        player=player,
        judgment=None,
        judgment_suit=None,
        judgment_rank=None,
        skipped_phase=None,
        skipped_phase_id=None,
        nullifications=nullifications,
    )


async def _resolve_pending(
    rules: ClosedPlayRules,
    player: PlayerId,
    card: CardId,
    entry: JudgePlacement,
    spec: DelayedTrickSpec,
    effect: CardEffect,
) -> DelayedTrickResolution:
    state = rules._state
    canceled, nullifications = await resolve_nullification(rules, effect)
    if not state.players[player].alive or state.judge_placements.get(card) is not entry:
        return await _interrupted(rules, player, card, spec, entry, nullifications)
    judgment = None
    if not canceled:
        result = await perform_judgment_result(rules.context, player, reason=f"【{spec.name}】判定")
        if not result.revealed:
            return await _interrupted(rules, player, card, spec, entry, nullifications)
        judgment = result.card
        if judgment is None:
            raise rules.violation("revealed judgment lacks a card")
    damage = None
    moved_to = None
    skip_phase = None
    skip_id = None
    if state.players[player].alive:
        if (
            spec.is_lightning
            and judgment is not None
            and (
                judgment.suit == LIGHTNING_SUIT
                and LIGHTNING_MIN_RANK <= judgment.rank <= LIGHTNING_MAX_RANK
            )
        ):
            damage = (
                await rules._deal_production_damage(
                    None,
                    player,
                    LIGHTNING_DAMAGE,
                    nature=DamageNature.THUNDER,
                    card=card,
                    source_effect=effect.id,
                )
            ).outcome
        elif spec.is_lightning:
            moved_to = _next_legal_lightning_target(rules, player)
        elif judgment is not None and judgment.suit != spec.avoids_skip_suit:
            skip_phase = spec.skip_phase
    # The channel card can have been obtained during nested damage such as
    # 奸雄. Move only the original stay, never a reacquired or displaced card.
    if state.judge_placements.get(card) is entry:
        if moved_to is not None:
            reason = (
                "standard_military.delayed/Lightning nullified before judgment; "
                "moved to next legal judge zone"
                if canceled
                else "standard_military.delayed/Lightning moved to next legal judge zone"
            )
            await rules.runtime.move_cards(
                (card,), ZoneRef(ZoneKind.JUDGE, moved_to), reason=reason
            )
            if not _lightning_reaches_judge_zone(state, card, moved_to):
                moved_to = None
        else:
            await rules.runtime.move_cards(
                (card,),
                DISCARD,
                reason=f"standard_military.delayed/{spec.reason_prefix} settled to discard",
            )
    else:
        moved_to = None
    if not state.players[player].alive or state.players[player].health <= 0:
        skip_phase = None
    if skip_phase is not None:
        try:
            skip_id = rules.runtime.scheduler.schedule_turn_phase_skip(
                player,
                skip_phase,
                f"{spec.name} judgment skipped the {skip_phase} phase",
            )
        except (ValueError, RuntimeError) as error:
            raise rules.violation(str(error)) from None
    outcome = DelayedTrickResolution(
        card=card,
        name=spec.name,
        player=player,
        judgment=None if judgment is None else judgment.id,
        judgment_suit=None if judgment is None else judgment.suit,
        judgment_rank=None if judgment is None else judgment.rank,
        skipped_phase=skip_phase,
        skipped_phase_id=skip_id,
        damage=damage,
        moved_to=moved_to,
        nullifications=nullifications,
    )
    if not state.players[player].alive and damage is None:
        return outcome
    result_text = "被抵消，未判定" if judgment is None else f"判定为{describe(judgment)}"
    if damage is not None:
        result_text += f"，造成{damage.dealt}点雷电伤害"
    elif moved_to is not None:
        result_text += f"，移至{state.players[moved_to].name}的判定区"
    elif skip_phase is not None:
        result_text += f"，跳过{skip_phase}阶段"
    await rules.runtime.dispatch(
        "delayed_trick.resolved",
        actor=None,
        targets=(player,),
        source_card=card,
        summary=f"【{spec.name}】{result_text}",
        payload={
            "player": int(player),
            "card": int(card),
            "name": spec.name,
            "user": None,
            "placement_use": entry.use,
            "card_effect": effect.id,
            "judgment": outcome.judgment,
            "judgment_suit": outcome.judgment_suit,
            "judgment_rank": outcome.judgment_rank,
            "skipped": outcome.skipped,
            "skipped_phase": skip_phase,
            "skipped_phase_id": skip_id,
            "damage_dealt": None if damage is None else damage.dealt,
            "moved_to": moved_to,
            "nullified": canceled,
            "nullifications": _nullification_payloads(
                rules.context._card_uses_ledger(), nullifications
            ),
        },
    )
    return outcome


__all__ = [
    "DELAYED_TRICK_CARD_RULE",
    "DELAYED_TRICK_NAMES",
    "DELAYED_TRICK_SPECS",
    "INDULGENCE",
    "LIGHTNING",
    "LIGHTNING_DAMAGE",
    "LIGHTNING_MAX_RANK",
    "LIGHTNING_MIN_RANK",
    "LIGHTNING_SUIT",
    "SUPPLY_SHORTAGE",
    "DelayedTrickCardRule",
    "DelayedTrickResolution",
    "DelayedTrickSpec",
    "DelayedTrickUseOutcome",
    "DelayedTrickUsePlan",
    "DelayedTrickUseStatus",
    "resolve_delayed_trick_judgment",
]
