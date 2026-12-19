"""Production delayed-trick placement, judgment phase and phase-skipping slice.

This candidate slice implements all three target-deck delayed tricks —
【乐不思蜀】, 【兵粮寸断】 and 【闪电】 — on real physical cards, using the shared
``use_card`` / play-action entry for placement and the production judge phase
for judgment. It does not freeze S0 or claim formal coverage.

A fresh play-phase use commits the physical card through ``CommitCard`` into
processing, resolves one before-effect 无懈可击 window, and then either places
the card in the appropriate judge zone or settles it for cancellation. A
player's judge zone cannot contain two copies of the same delayed trick name.
乐不思蜀 targets another living player with positive health; 兵粮寸断 additionally
requires directed distance one at commitment; 闪电 targets its user themself
and requires that their judge zone does not already contain 闪电. When a
闪电 use is canceled by an effective nullification, this candidate slice
applies the manifest's special default-destination note rather than a plain
discard: the canceled card moves to the next legal living target's judge zone
in seat order after its user (skipping players that already contain 闪电), or
to discard if no such target exists.

During the owner's judge phase each delayed trick still in the judge zone is
processed in reverse placement order (the most recently placed card first,
"后置先判") as a candidate slice order, not a frozen timing answer. Its
judgment reveals and discards the real top deck card through the shared
domain ``judge`` operation. A 乐不思蜀 judgment that is not a heart schedules
the owner's upcoming play phase to be skipped; a 兵粮寸断 judgment that is not
a club schedules the upcoming draw phase to be skipped. A 闪电 judgment that is
a spade of rank 2–9 deals three points of thunder damage with no damage source
to the owner (through the shared production damage resolver, so chained
propagation and dying apply) and then settles to discard; any other judgment
moves the physical 闪电 to the next legal living target's judge zone in seat
order (skipping dead players and players that already contain 闪电), or
discards it if no such target exists. Before judgment each delayed trick opens a
pending judge-phase card effect and the same nested 无懈可击 window used for
ordinary tricks. An effective nullification cancels that judgment without
consuming a deck card: 乐不思蜀/兵粮寸断 settle to discard with no skip, while
闪电 uses the same special default-destination move to the next legal judge
zone (or discard when none exists). A nullification chain that ultimately
fails is recorded but does not stop judgment. Each processed delayed trick
publishes a ``delayed_trick.resolved`` public event with judgment and
nullification details. A lethal 闪电 stops further judge-phase processing
after the shared low-level death cleanup discards the dead player's remaining
judge-zone cards. The scheduler omits scheduled phases and ``run_game``
publishes ``phase.skipped`` for each consumed skip. Judgment modifiers and
formal death windows remain outside this slice.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, cast

from sgs.contracts.ids import CardId, CardUseId, PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardUse,
    CardUseSettlement,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    LogicalCard,
    RuleViolation,
    describe,
)
from sgs.rules.domain.context_profiles import settlement_is_closed
from sgs.rules.domain.judgment import perform_judgment_result

from .play import ClosedPlayRules
from .tricks import NullificationUse, resolve_nullification
from .usage import UseCardRequest

INDULGENCE = "乐不思蜀"
SUPPLY_SHORTAGE = "兵粮寸断"
LIGHTNING = "闪电"
LIGHTNING_DAMAGE = 3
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
    NULLIFIED = "nullified"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class DelayedTrickUseOutcome:
    """Typed observation of one completed delayed-trick use.

    ``destination`` is the judge-zone owner receiving the physical card: the
    request target for a placed card, the relocated next legal target for a
    canceled 闪电, or ``None`` when a canceled card settled to discard. An
    ``UNAVAILABLE`` use means the target left play, settlement closed, or the
    target judge zone already gained the same delayed trick during the
    commitment or nested nullification window, so the card settled to discard
    instead of entering the judge zone.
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
        return self.judgment is None


def _judge_has(state: GameState, player: PlayerId, name: str) -> bool:
    return any(
        state.cards.get(card) is not None and state.cards[card].name == name
        for card in state.cards_in(ZoneRef(ZoneKind.JUDGE, player))
    )


def _next_legal_lightning_target(state: GameState, origin: PlayerId) -> PlayerId | None:
    """Return the next living positive player without 闪电 in seat order."""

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
        if not _judge_has(state, target, LIGHTNING):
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


_DELAYED_USES_ATTR = "_domain_delayed_trick_uses"


def _delayed_trick_uses(runtime: Any) -> dict[CardId, CardUseId]:
    mapping = getattr(runtime, _DELAYED_USES_ATTR, None)
    if mapping is None:
        mapping = {}
        setattr(runtime, _DELAYED_USES_ATTR, mapping)
    return cast("dict[CardId, CardUseId]", mapping)


def _remember_delayed_use(runtime: Any, card: CardId, use_id: CardUseId) -> None:
    _delayed_trick_uses(runtime)[card] = use_id


def _forget_delayed_use(runtime: Any, card: CardId) -> None:
    _delayed_trick_uses(runtime).pop(card, None)


def _delayed_effect_use(rules: ClosedPlayRules, card: CardId, player: PlayerId) -> CardUse:
    """Return the original placement CardUse, or a synthetic judge-phase one.

    Cards placed through the shared ``use_card`` path keep their real placement
    ``CardUse`` identity in a runtime map so the judge-phase effect and any
    targeted 无懈可击 refer back to that use. Tests or tables that seeded a
    delayed trick directly into a judge zone have no recorded placement use;
    this creates one ordinary physical-card use identity for the owner so the
    pending effect and nullification window still have a valid typed target.
    """

    ledger = rules.context.card_uses
    mapping = _delayed_trick_uses(rules.runtime)
    use_id = mapping.get(card)
    if use_id is not None:
        try:
            return ledger.use(use_id)
        except ValueError:
            pass
    face = rules._state.cards[card]
    use = ledger.open_use(
        LogicalCard(face.name, CardOperation.USE, (card,)),
        player,
        targets=(player,),
    )
    mapping[card] = use.id
    return use


def _nullification_payloads(
    nullifications: tuple[NullificationUse, ...],
) -> list[dict[str, Any]]:
    return [
        {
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
        target = self.target
        if settlement_is_closed(rules.runtime):
            return DelayedTrickUseOutcome(
                DelayedTrickUseStatus.UNAVAILABLE,
                user,
                target,
                card,
                settlement.committed,
                settlement.use,
            )
        rules._require_committed_materials_in_processing(
            settlement.committed, label=f"{self.spec.reason_prefix} card"
        )
        with settlement.effect(target=target) as effect:
            canceled, nullifications = await resolve_nullification(rules, effect)
        if settlement_is_closed(rules.runtime):
            return DelayedTrickUseOutcome(
                DelayedTrickUseStatus.UNAVAILABLE,
                user,
                target,
                card,
                settlement.committed,
                settlement.use,
                (effect,),
                nullifications,
            )
        rules._require_committed_materials_in_processing(
            settlement.committed, label=f"{self.spec.reason_prefix} card"
        )
        if canceled:
            destination: PlayerId | None = None
            if self.spec.is_lightning:
                destination = _next_legal_lightning_target(rules._state, user)
                if destination is None:
                    await rules._discard_committed(
                        settlement.committed,
                        user,
                        summary="Lightning canceled; no legal next judge zone; settled to discard",
                    )
                    _forget_delayed_use(rules.runtime, card)
                else:
                    await rules._move_cards(
                        (card,),
                        ZoneRef(ZoneKind.JUDGE, destination),
                        reason=(
                            "standard_military.delayed/Lightning canceled; "
                            "moved to next legal judge zone"
                        ),
                        actor=user,
                    )
                    if not _lightning_reaches_judge_zone(rules._state, card, destination):
                        _forget_delayed_use(rules.runtime, card)
                        destination = None
                    else:
                        _remember_delayed_use(rules.runtime, card, settlement.use.id)
            else:
                await rules._discard_committed(
                    settlement.committed,
                    user,
                    summary=f"{self.spec.reason_prefix} canceled; settled to discard",
                )
                _forget_delayed_use(rules.runtime, card)
            return DelayedTrickUseOutcome(
                status=DelayedTrickUseStatus.NULLIFIED,
                user=user,
                target=target,
                card=card,
                committed=settlement.committed,
                use=settlement.use,
                effects=(effect,),
                nullifications=nullifications,
                destination=destination,
            )
        target_state = rules._state.players.get(target)
        if (
            settlement_is_closed(rules.runtime)
            or (target_state is None or not target_state.alive or target_state.health <= 0)
            or _judge_has(rules._state, target, self.spec.name)
        ):
            await rules._discard_committed(
                settlement.committed,
                user,
                summary=(
                    f"{self.spec.reason_prefix} target left play or already has "
                    "the same delayed trick; settled to discard"
                ),
            )
            _forget_delayed_use(rules.runtime, card)
            return DelayedTrickUseOutcome(
                status=DelayedTrickUseStatus.UNAVAILABLE,
                user=user,
                target=target,
                card=card,
                committed=settlement.committed,
                use=settlement.use,
                effects=(effect,),
                nullifications=nullifications,
                destination=None,
            )
        await rules._move_cards(
            (card,),
            ZoneRef(ZoneKind.JUDGE, target),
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
            _forget_delayed_use(rules.runtime, card)
            return DelayedTrickUseOutcome(
                status=DelayedTrickUseStatus.UNAVAILABLE,
                user=user,
                target=target,
                card=card,
                committed=settlement.committed,
                use=settlement.use,
                effects=(effect,),
                nullifications=nullifications,
                destination=None,
            )
        _remember_delayed_use(rules.runtime, card, settlement.use.id)
        return DelayedTrickUseOutcome(
            status=DelayedTrickUseStatus.PLACED,
            user=user,
            target=target,
            card=card,
            committed=settlement.committed,
            use=settlement.use,
            effects=(effect,),
            nullifications=nullifications,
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
    if _judge_has(state, target, spec.name):
        msg = f"{spec.reason_prefix} target already has {spec.name} in their judge zone"
        raise rules.violation(msg)


def _self_lightning_target(
    rules: ClosedPlayRules, user: PlayerId, target: PlayerId, spec: DelayedTrickSpec
) -> None:
    if target != user:
        msg = "Lightning must target its user"
        raise rules.violation(msg)
    if _judge_has(rules._state, user, spec.name):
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
        for card in state.hand(player):
            name = state.cards[card].name
            spec = DELAYED_TRICK_SPECS.get(name)
            if spec is None:
                continue
            if spec.is_lightning:
                if not _judge_has(state, player, name):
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
                if _judge_has(state, target, name):
                    continue
                if spec.name == SUPPLY_SHORTAGE:
                    try:
                        distance = rules.context.queries.distance(player, target)
                    except RuleViolation:
                        continue
                    if distance != 1:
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
        rules._require_play_card(user, card, frozenset((request.name,)))
        if spec.is_lightning:
            _self_lightning_target(rules, user, target, spec)
        else:
            _other_living_target(rules, user, target, spec)
            if spec.name == SUPPLY_SHORTAGE:
                distance = rules.context.queries.distance(user, target)
                if distance != 1:
                    msg = "Supply Shortage target must be at distance one in this slice"
                    raise rules.violation(msg)
        return DelayedTrickUsePlan(rules, request, card, target, spec)


DELAYED_TRICK_CARD_RULE = DelayedTrickCardRule()


async def resolve_delayed_trick_judgment(
    rules: ClosedPlayRules, player: PlayerId, card: CardId
) -> DelayedTrickResolution:
    """Perform one delayed trick's judge-phase nullification window and judgment."""

    state = rules._state
    face = state.cards.get(card)
    if face is None or card not in state.cards_in(ZoneRef(ZoneKind.JUDGE, player)):
        msg = "delayed-trick judgment requires a card in the player's judge zone"
        raise rules.violation(msg)
    spec = DELAYED_TRICK_SPECS.get(face.name)
    if spec is None:
        msg = f"this slice does not implement delayed trick {face.name!r}"
        raise rules.violation(msg)
    ledger = rules.context.card_uses
    effect_use = _delayed_effect_use(rules, card, player)
    with rules.context.resolutions.frame("card_effect") as frame:
        effect = ledger.open_effect(effect_use, target=player, order=0, resolution=frame.id)
        canceled, nullifications = await resolve_nullification(rules, effect)
        ledger.close_effect(effect)
    if settlement_is_closed(rules.runtime):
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
    if not state.players[player].alive:
        _forget_delayed_use(rules.runtime, card)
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
    if canceled:
        moved_to: PlayerId | None = None
        if spec.is_lightning:
            moved_to = _next_legal_lightning_target(state, player)
            if moved_to is None:
                await rules._discard(
                    card,
                    player,
                    summary=(
                        "Lightning nullified before judgment; "
                        "no legal next judge zone; settled to discard"
                    ),
                )
                _forget_delayed_use(rules.runtime, card)
                summary = f"【{spec.name}】被【无懈可击】抵消，无合法转移目标"
            else:
                await rules._move_cards(
                    (card,),
                    ZoneRef(ZoneKind.JUDGE, moved_to),
                    reason=(
                        "standard_military.delayed/Lightning nullified before judgment; "
                        "moved to next legal judge zone"
                    ),
                    actor=player,
                )
                if _lightning_reaches_judge_zone(state, card, moved_to):
                    _remember_delayed_use(rules.runtime, card, effect_use.id)
                    summary = f"【{spec.name}】被【无懈可击】抵消，移动到下一名合法目标"
                else:
                    _forget_delayed_use(rules.runtime, card)
                    moved_to = None
                    summary = f"【{spec.name}】被【无懈可击】抵消，转移目标在移动中离场，闪电已弃置"
        else:
            await rules._discard(
                card,
                player,
                summary=f"{spec.reason_prefix} nullified before judgment; settled to discard",
            )
            _forget_delayed_use(rules.runtime, card)
            summary = f"【{spec.name}】被【无懈可击】抵消，未执行判定"
        if not settlement_is_closed(rules.runtime):
            await rules.runtime.dispatch(
                "delayed_trick.resolved",
                actor=player,
                targets=(player,),
                source_card=card,
                summary=summary,
                payload={
                    "player": int(player),
                    "card": int(card),
                    "name": spec.name,
                    "judgment": None,
                    "judgment_suit": None,
                    "judgment_rank": None,
                    "skipped": False,
                    "skipped_phase": None,
                    "skipped_phase_id": None,
                    "damage_dealt": None,
                    "moved_to": None if moved_to is None else int(moved_to),
                    "nullified": True,
                    "nullifications": _nullification_payloads(nullifications),
                },
            )
        return DelayedTrickResolution(
            card=card,
            name=spec.name,
            player=player,
            judgment=None,
            judgment_suit=None,
            judgment_rank=None,
            skipped_phase=None,
            skipped_phase_id=None,
            moved_to=moved_to,
            nullifications=nullifications,
        )
    judgment_result = await perform_judgment_result(
        rules.context,
        player,
        reason=f"【{spec.name}】判定",
    )
    if not judgment_result.revealed:
        if not state.players[player].alive:
            _forget_delayed_use(rules.runtime, card)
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
    judgment = judgment_result.card
    if judgment is None:  # pragma: no cover - revealed implies a concrete card
        msg = f"{spec.name} judgment was revealed without a card"
        raise rules.violation(msg)
    if settlement_is_closed(rules.runtime):
        return DelayedTrickResolution(
            card=card,
            name=spec.name,
            player=player,
            judgment=judgment.id,
            judgment_suit=judgment.suit,
            judgment_rank=judgment.rank,
            skipped_phase=None,
            skipped_phase_id=None,
            nullifications=nullifications,
        )
    if not state.players[player].alive:
        _forget_delayed_use(rules.runtime, card)
        return DelayedTrickResolution(
            card=card,
            name=spec.name,
            player=player,
            judgment=judgment.id,
            judgment_suit=judgment.suit,
            judgment_rank=judgment.rank,
            skipped_phase=None,
            skipped_phase_id=None,
            nullifications=nullifications,
        )
    skipped = False
    skipped_phase_id: int | None = None
    damage: DamageOutcome | None = None
    moved_to = None
    if spec.is_lightning:
        success = (
            judgment.suit == LIGHTNING_SUIT
            and LIGHTNING_MIN_RANK <= judgment.rank <= LIGHTNING_MAX_RANK
        )
        if success:
            damage = await rules._deal_production_damage(
                None,
                player,
                LIGHTNING_DAMAGE,
                nature=DamageNature.THUNDER,
                card=card,
            )
            if card in state.cards_in(ZoneRef(ZoneKind.JUDGE, player)):
                await rules._move_cards(
                    (card,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason="standard_military.delayed/Lightning resolved to discard",
                    actor=player,
                )
            _forget_delayed_use(rules.runtime, card)
            summary = f"【{spec.name}】判定为{describe(judgment)}，造成{damage.dealt}点雷电伤害"
        else:
            moved_to = _next_legal_lightning_target(state, player)
            if moved_to is None:
                await rules._discard(
                    card,
                    player,
                    summary="Lightning has no legal next judge zone; settled to discard",
                )
                _forget_delayed_use(rules.runtime, card)
                summary = f"【{spec.name}】判定为{describe(judgment)}，无合法转移目标"
            else:
                await rules._move_cards(
                    (card,),
                    ZoneRef(ZoneKind.JUDGE, moved_to),
                    reason=("standard_military.delayed/Lightning moved to next legal judge zone"),
                    actor=player,
                )
                if _lightning_reaches_judge_zone(state, card, moved_to):
                    _remember_delayed_use(rules.runtime, card, effect_use.id)
                    summary = f"【{spec.name}】判定为{describe(judgment)}，移动到下一名合法目标"
                else:
                    _forget_delayed_use(rules.runtime, card)
                    moved_to = None
                    summary = (
                        f"【{spec.name}】判定为{describe(judgment)}，"
                        "转移目标在移动中离场，闪电已弃置"
                    )
    else:
        should_skip = judgment.suit != spec.avoids_skip_suit
        await rules._move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason=f"standard_military.delayed/{spec.reason_prefix} settled to discard",
            actor=player,
        )
        _forget_delayed_use(rules.runtime, card)
        if settlement_is_closed(rules.runtime) or not (
            state.players[player].alive and state.players[player].health > 0
        ):
            # Terminal closure or death during the discard move ends this
            # delayed trick's remaining work: no skip is scheduled and no
            # delayed_trick.resolved result is published for a departed owner.
            skipped = False
            return DelayedTrickResolution(
                card=card,
                name=spec.name,
                player=player,
                judgment=judgment.id,
                judgment_suit=judgment.suit,
                judgment_rank=judgment.rank,
                skipped_phase=None,
                skipped_phase_id=None,
                nullifications=nullifications,
            )
        elif should_skip:
            skipped = True
            skip_phase = spec.skip_phase
            if skip_phase is None:
                msg = f"delayed trick {spec.name!r} has no configured skip phase"
                raise rules.violation(msg)
            try:
                skipped_phase_id = rules.runtime.scheduler.schedule_turn_phase_skip(
                    player,
                    skip_phase,
                    f"{spec.name} judgment skipped the {skip_phase} phase",
                )
            except (ValueError, RuntimeError) as error:
                raise rules.violation(str(error)) from None
            summary = f"【{spec.name}】判定为{describe(judgment)}，跳过{skip_phase}阶段"
        else:
            skipped = False
            summary = f"【{spec.name}】判定为{describe(judgment)}，不跳过{spec.skip_phase}阶段"
    if not settlement_is_closed(rules.runtime):
        await rules.runtime.dispatch(
            "delayed_trick.resolved",
            actor=player,
            targets=(player,),
            source_card=card,
            summary=summary,
            payload={
                "player": int(player),
                "card": int(card),
                "name": spec.name,
                "judgment": int(judgment.id),
                "judgment_suit": judgment.suit,
                "judgment_rank": judgment.rank,
                "skipped": skipped,
                "skipped_phase": spec.skip_phase if skipped else None,
                "skipped_phase_id": skipped_phase_id,
                "damage_dealt": None if damage is None else damage.dealt,
                "moved_to": None if moved_to is None else int(moved_to),
                "nullified": False,
                "nullifications": _nullification_payloads(nullifications),
            },
        )
    return DelayedTrickResolution(
        card=card,
        name=spec.name,
        player=player,
        judgment=judgment.id,
        judgment_suit=judgment.suit,
        judgment_rank=judgment.rank,
        skipped_phase=spec.skip_phase if skipped else None,
        skipped_phase_id=skipped_phase_id,
        damage=damage,
        moved_to=moved_to,
        nullifications=nullifications,
    )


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
