"""Trusted operations on named cards on or beside a general."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from sgs.contracts.action import ActionView
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GeneralPlacement, GrantSource, ZoneKind, ZoneRef

from .actions import Action
from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext


@dataclass(frozen=True, slots=True)
class GeneralCardTransfer(Action[tuple[CardId, ...]]):
    """One atomic batch. Only rule code sees the identities of the material."""

    operation: Literal["place", "take", "discard"]
    holder: PlayerId
    cards: tuple[CardId, ...]
    label: str | None
    beside: bool
    face_down: bool = False

    def __post_init__(self) -> None:
        if self.operation not in ("place", "take", "discard"):
            raise RuleViolation("unknown general card operation")
        if type(self.holder) is not int or self.holder <= 0:
            raise RuleViolation("expected a general card holder")
        if (
            not isinstance(self.cards, tuple)
            or not self.cards
            or any(type(c) is not int or c <= 0 for c in self.cards)
            or len(set(self.cards)) != len(self.cards)
        ):
            raise RuleViolation("expected distinct physical cards")
        if self.label is not None and (not isinstance(self.label, str) or not self.label.strip()):
            raise RuleViolation("expected a public card label")
        if type(self.beside) is not bool or type(self.face_down) is not bool:
            raise RuleViolation("beside and face_down must be boolean")
        if self.operation != "place" and self.face_down:
            raise RuleViolation("only a placement can set the face orientation")

    @property
    def zone(self) -> ZoneRef:
        return ZoneRef(ZoneKind.BESIDE if self.beside else ZoneKind.GENERAL, self.holder)

    def _source(self, ctx: RuleContext) -> GrantSource:
        from .skill import SkillContext

        if not isinstance(ctx, SkillContext):
            raise RuleViolation("general card transfer requires a skill context")
        ctx._ensure_open()
        scope = ctx._engine.current_invocation
        if scope is None or (scope.id, scope.owner, scope.skill, scope.instance) != (
            ctx.invocation,
            ctx.owner,
            ctx.skill,
            ctx.instance,
        ):
            raise RuleViolation("general card source is not the current invocation")
        return GrantSource(ctx.owner, ctx.skill, ctx.instance)

    def _is_available(self, ctx: RuleContext) -> None:
        source = self._source(ctx)
        state = ctx._engine.state
        holder = state.players.get(self.holder)
        if holder is None or not holder.alive:
            raise RuleViolation("general card holder must be alive")
        if self.operation == "place":
            grant = state.grant_of(source.actor, source.instance)
            if (
                grant is None
                or grant.skill != source.skill
                or not state.players[source.actor].alive
            ):
                raise RuleViolation("placement needs a living owner with the current grant")
            allowed = state.hand(source.actor)
        else:
            allowed = ctx.general_cards(self.holder, self.label, beside=self.beside)
        if not set(self.cards).issubset(allowed):
            raise RuleViolation("selected general card material is no longer available")

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        return ActionView(
            "general_cards",
            (
                ("operation", self.operation),
                ("holder", int(self.holder)),
                ("zone", self.zone.kind.value),
                ("label", self.label),
                ("face_down", self.face_down if self.operation == "place" else None),
                ("card_count", len(self.cards)),
                ("source_skill", None if ctx is None else ctx._bound_source_skill()),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        self._is_available(ctx)
        source = self._source(ctx)
        placement = None
        if self.operation == "place":
            destination = self.zone
            placement = GeneralPlacement(source, self.label, self.face_down)
        elif self.operation == "take":
            destination = ZoneRef(ZoneKind.HAND, self.holder)
        else:
            destination = ZoneRef(ZoneKind.DISCARD)
        await ctx._engine.move_cards(
            self.cards,
            destination,
            reason=f"general cards: {self.operation}",
            actor=source.actor,
            source_skill=source.skill,
            general=placement,
        )
        return self.cards
