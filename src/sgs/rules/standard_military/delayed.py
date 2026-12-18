"""Production delayed-trick placement, judgment phase and phase-skipping slice.

This candidate slice implements the two skip-phase delayed tricks 【乐不思蜀】 and
【兵粮寸断】 on real target-deck cards, using the shared ``use_card`` /
play-action entry for placement and the production judge phase for judgment.
It deliberately leaves 【闪电】 and its special default-destination transfer
outside this slice, and does not freeze S0 or claim formal coverage.

A fresh play-phase use commits the physical card through ``CommitCard`` into
processing, resolves one before-effect 无懈可击 window, and then either moves
the card to discard when canceled or appends it to the target player's judge
zone. A target's judge zone cannot already contain a copy of the same delayed
trick name. 乐不思蜀 targets another living player with positive health; 兵粮寸断
additionally requires directed distance one at commitment.

During the owner's judge phase each delayed trick still in the judge zone is
processed in reverse placement order (the most recently placed card first,
"后置先判") as a candidate slice order, not a frozen timing answer. Its
judgment reveals and discards the real top deck card through the shared
domain ``judge`` operation. A 乐不思蜀 judgment that is not a heart schedules
the owner's upcoming play phase to be skipped; a 兵粮寸断 judgment that is not
a club schedules the upcoming draw phase to be skipped. The delayed trick then
moves to discard and a ``delayed_trick.resolved`` public event records the
judgment result and skip decision. The scheduler omits scheduled phases and
``run_game`` publishes ``phase.skipped`` for each consumed skip. A judge-phase
nullification window, judgment modifiers and death-triggered delayed-trick
interactions beyond low-level discard cleanup are outside this slice.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardUse,
    CardUseSettlement,
    CommittedCard,
    RuleViolation,
    describe,
)

from .play import ClosedPlayRules
from .tricks import NullificationUse, resolve_nullification
from .usage import UseCardRequest

INDULGENCE = "乐不思蜀"
SUPPLY_SHORTAGE = "兵粮寸断"


@dataclass(frozen=True, slots=True)
class DelayedTrickSpec:
    """One implemented skip-phase delayed trick's candidate behavior."""

    name: str
    skip_phase: str
    avoids_skip_suit: str
    reason_prefix: str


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
}
DELAYED_TRICK_NAMES: frozenset[str] = frozenset(DELAYED_TRICK_SPECS)


class DelayedTrickUseStatus(StrEnum):
    """Result status of one delayed-trick play-phase use."""

    PLACED = "placed"
    NULLIFIED = "nullified"


@dataclass(frozen=True, slots=True)
class DelayedTrickUseOutcome:
    """Typed observation of one completed delayed-trick use.

    ``placed`` is true only when the physical card moved from processing into
    the target player's judge zone. A canceled use moves the card to discard
    and keeps ``placed`` false.
    """

    status: DelayedTrickUseStatus
    user: PlayerId
    target: PlayerId
    card: CardId
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...] = ()
    nullifications: tuple[NullificationUse, ...] = ()

    @property
    def placed(self) -> bool:
        return self.status is DelayedTrickUseStatus.PLACED


@dataclass(frozen=True, slots=True)
class DelayedTrickResolution:
    """Typed observation of one delayed trick processed in a judge phase."""

    card: CardId
    name: str
    player: PlayerId
    judgment: CardId
    judgment_suit: str
    judgment_rank: int
    skipped_phase: str | None
    skipped_phase_id: int | None

    @property
    def skipped(self) -> bool:
        return self.skipped_phase is not None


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
        with settlement.effect(target=target) as effect:
            canceled, nullifications = await resolve_nullification(rules, effect)
        if canceled:
            await rules._discard(
                card,
                user,
                summary=f"{self.spec.reason_prefix} canceled; settled to discard",
            )
            return DelayedTrickUseOutcome(
                status=DelayedTrickUseStatus.NULLIFIED,
                user=user,
                target=target,
                card=card,
                committed=settlement.committed,
                use=settlement.use,
                effects=(effect,),
                nullifications=nullifications,
            )
        await rules._move_cards(
            (card,),
            ZoneRef(ZoneKind.JUDGE, target),
            reason=f"standard_military.delayed/{self.spec.reason_prefix} placed in judge zone",
            actor=user,
        )
        return DelayedTrickUseOutcome(
            status=DelayedTrickUseStatus.PLACED,
            user=user,
            target=target,
            card=card,
            committed=settlement.committed,
            use=settlement.use,
            effects=(effect,),
            nullifications=nullifications,
        )


def _other_living_target(
    rules: ClosedPlayRules, user: PlayerId, target: PlayerId, spec: DelayedTrickSpec
) -> None:
    state = rules._state
    member = state.players.get(target)
    if target == user or member is None or not member.alive or member.health <= 0:
        msg = f"{spec.reason_prefix} target must be another living player with positive health"
        raise rules.violation(msg)
    for existing in state.cards_in(ZoneRef(ZoneKind.JUDGE, target)):
        face = state.cards.get(existing)
        if face is not None and face.name == spec.name:
            msg = f"{spec.reason_prefix} target already has {spec.name} in their judge zone"
            raise rules.violation(msg)


@dataclass(frozen=True, slots=True)
class DelayedTrickCardRule:
    """Shared card-use rule for the skip-phase delayed tricks in this slice."""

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
            for target, target_state in state.players.items():
                if target == player or not target_state.alive or target_state.health <= 0:
                    continue
                if any(
                    state.cards.get(existing) is not None and state.cards[existing].name == name
                    for existing in state.cards_in(ZoneRef(ZoneKind.JUDGE, target))
                ):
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
            msg = f"{spec.reason_prefix} must target exactly one other living player"
            raise rules.violation(msg)
        if request.selections:
            msg = f"{spec.reason_prefix} use does not accept extra selections"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        target = request.targets[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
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
    """Perform one delayed trick's judge-phase judgment and schedule its skip."""

    state = rules._state
    face = state.cards.get(card)
    if face is None or card not in state.cards_in(ZoneRef(ZoneKind.JUDGE, player)):
        msg = "delayed-trick judgment requires a card in the player's judge zone"
        raise rules.violation(msg)
    spec = DELAYED_TRICK_SPECS.get(face.name)
    if spec is None:
        msg = f"this slice does not implement delayed trick {face.name!r}"
        raise rules.violation(msg)
    judgment = await rules.context.judge(player, reason=f"【{spec.name}】判定")
    skipped = judgment.suit != spec.avoids_skip_suit
    await rules._move_cards(
        (card,),
        ZoneRef(ZoneKind.DISCARD),
        reason=f"standard_military.delayed/{spec.reason_prefix} settled to discard",
        actor=player,
    )
    skipped_phase_id: int | None = None
    if skipped:
        try:
            skipped_phase_id = rules.runtime.scheduler.schedule_turn_phase_skip(
                player,
                spec.skip_phase,
                f"{spec.name} judgment skipped the {spec.skip_phase} phase",
            )
        except (ValueError, RuntimeError) as error:
            raise rules.violation(str(error)) from None
    summary = (
        f"【{spec.name}】判定为{describe(judgment)}，跳过{spec.skip_phase}阶段"
        if skipped
        else f"【{spec.name}】判定为{describe(judgment)}，不跳过{spec.skip_phase}阶段"
    )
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
    )


__all__ = [
    "DELAYED_TRICK_CARD_RULE",
    "DELAYED_TRICK_NAMES",
    "DELAYED_TRICK_SPECS",
    "INDULGENCE",
    "SUPPLY_SHORTAGE",
    "DelayedTrickCardRule",
    "DelayedTrickResolution",
    "DelayedTrickSpec",
    "DelayedTrickUseOutcome",
    "DelayedTrickUsePlan",
    "DelayedTrickUseStatus",
    "resolve_delayed_trick_judgment",
]
