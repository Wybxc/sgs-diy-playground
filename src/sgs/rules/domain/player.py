"""Author-facing player references bound to one skill invocation.

``PlayerRef`` is a stable, serializable identity. ``BoundPlayer`` combines that
identity with a live ``SkillContext`` permission: it is a short-lived author
proxy, not a General instance and not a second source of runtime state. Once
the invocation closes, its operations raise ``InvocationClosedError``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sgs.contracts.ids import CardId, PlayerId

from .errors import RuleViolation

if TYPE_CHECKING:
    from sgs.engine.state import Card
    from sgs.rules.sdk.types import SelectedCards

    from .actions import ActionOption, BoundAction
    from .damage import DamageNature, DamageOutcome
    from .recovery import RecoveryOutcome
    from .skill import SkillContext


@dataclass(frozen=True, slots=True)
class PlayerRef:
    """Stable reference to one seat/role, independent of execution permission."""

    id: PlayerId

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int):
            msg = f"invalid player reference {self.id!r}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class BoundPlayer:
    """A role reference combined with the active skill scope acting through it."""

    ref: PlayerRef
    _context: SkillContext

    @property
    def id(self) -> PlayerId:
        return self.ref.id

    @property
    def name(self) -> str:
        self._context._ensure_open()
        return self._context.player_name(self.id)

    @property
    def instance(self) -> int:
        """The granted skill instance whose active execution uses this proxy."""

        self._context._ensure_open()
        return self._context.instance

    def is_play_phase(self) -> bool:
        self._context._ensure_open()
        return self._context.is_play_phase(self.id)

    def counter(self, name: str) -> int:
        """Read a counter attached to this actor and the current skill grant."""

        self._context._ensure_open()
        return self._context.counter(self.id, self.instance, name)

    def set_counter(self, name: str, value: int) -> int:
        self._context._ensure_open()
        return self._context.set_counter(self.id, self.instance, name, value)

    async def record_use(
        self, *, summary: str, details: Mapping[str, object] | None = None
    ) -> None:
        """Record a public skill-use fact for the current grant."""

        self._context._ensure_open()
        await self._context.record_use(summary=summary, details=details)

    @property
    def hp(self) -> int:
        self._context._ensure_open()
        return self._context.health(self.id)

    @property
    def max_hp(self) -> int:
        self._context._ensure_open()
        return self._context.max_health(self.id)

    @property
    def alive(self) -> bool:
        self._context._ensure_open()
        return self._context.is_alive(self.id)

    @property
    def hand(self) -> tuple[CardId, ...]:
        """Trusted rule-author view; do not forward private IDs to policies."""

        self._context._ensure_open()
        return self._context.hand(self.id)

    @property
    def equipment(self) -> tuple[CardId, ...]:
        """Trusted rule-author view of this role's equipment-zone cards."""

        self._context._ensure_open()
        return self._context.equipment(self.id)

    def player(self, player: PlayerId) -> BoundPlayer:
        """Bind another role to the same active invocation for passing as a target."""

        return self._context.player(player)

    def _scoped_key(self, kind: str, key: str | None) -> str:
        local = kind if key is None else key
        if not isinstance(local, str) or not local.strip():
            msg = "author key must be a non-empty string when provided"
            raise RuleViolation(msg)
        return f"{self._context.skill}/{local}"

    def damage(
        self,
        target: BoundPlayer | PlayerRef,
        amount: int,
        *,
        nature: DamageNature | None = None,
    ) -> BoundAction[DamageOutcome]:
        self._context._ensure_open()
        return self._context.damage(
            self.id,
            _target_id(target),
            amount,
            nature=nature,
        )

    def recover(
        self,
        target: BoundPlayer | PlayerRef,
        amount: int,
        *,
        message: str | None = None,
    ) -> BoundAction[RecoveryOutcome]:
        """Recover a bound target's health lazily, capped at its maximum."""

        self._context._ensure_open()
        reason = f"令目标回复{amount}点体力" if message is None else message
        return self._context.recover_health(
            _target_id(target),
            amount,
            reason=reason,
            actor=self.id,
        )

    def discard_hand(
        self,
        count: int | tuple[int, int],
        *,
        prompt: str,
        message: str | None = None,
        key: str | None = None,
        options_prompt: str | None = None,
    ) -> BoundAction[tuple[CardId, ...]]:
        """Discard from this player's hand with author-facing text and local key."""

        self._context._ensure_open()
        if not isinstance(prompt, str) or not prompt.strip():
            msg = "discard_hand needs a non-empty player prompt"
            raise RuleViolation(msg)
        visible_message = prompt if message is None else message
        nested_prompt = prompt if options_prompt is None else options_prompt
        return self._context.discard_hand_cards(
            self.id,
            count=count,
            prompt=prompt,
            options_prompt=nested_prompt,
            decision_reason=self._scoped_key("discard", key),
            reason=visible_message,
            actor=self.id,
        )

    def discard_selected(
        self, selected: SelectedCards, *, message: str
    ) -> BoundAction[tuple[CardId, ...]]:
        """Discard cards already accepted by an active parameter decision."""

        from sgs.rules.sdk.types import SelectedCards

        from .actions import DiscardSelectedCards

        self._context._ensure_open()
        if not isinstance(selected, SelectedCards):
            msg = "discard_selected needs the SelectedCards accepted before commit"
            raise RuleViolation(msg)
        return DiscardSelectedCards(
            actor=self.id,
            cards=selected.cards,
            reason=message,
        ).bind(self._context)

    def draw(self, count: int, *, message: str | None = None) -> BoundAction[tuple[CardId, ...]]:
        self._context._ensure_open()
        reason = f"{self.name}摸{count}张牌" if message is None else message
        return self._context.draw_with_recycle(self.id, count, reason=reason)

    async def lose_health(self, amount: int, *, message: str = "失去体力") -> None:
        """Lose health directly (not damage); enter dying when health reaches zero."""

        self._context._ensure_open()
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            msg = f"lose_health needs a positive integer, got {amount!r}"
            raise RuleViolation(msg)
        if not self.alive:
            msg = f"dead player {self.id} cannot lose health"
            raise RuleViolation(msg)
        engine = self._context._engine
        engine.change_health(self.id, -amount, reason=message)
        if self._context.health(self.id) <= 0:
            from .dying import resolve_dying

            await resolve_dying(self._context, self.id, None)
        self._context._ensure_open()

    def judge(self, *, reason: str = "判定") -> BoundAction[Card]:
        """Return a lazy judgment action attributed to this invocation."""

        self._context._ensure_open()
        return self._context.judge(self.id, reason=reason)

    async def confirm(
        self,
        prompt: str,
        *,
        accept_label: str = "是",
        decline_label: str = "否",
        key: str | None = None,
    ) -> bool:
        """Ask one explicit yes/no question without committing a skill use."""

        self._context._ensure_open()
        return await self._context.confirm(
            self.id,
            prompt,
            reason=self._scoped_key("confirm", key),
            accept_label=accept_label,
            decline_label=decline_label,
        )

    async def choose_one(
        self, prompt: str, *options: ActionOption[Any], auto_single: bool = False
    ) -> Any:
        self._context._ensure_open()
        return await self._context.choose_one(
            self.id,
            prompt,
            *options,
            reason=self._scoped_key("choose_one", None),
            auto_single=auto_single,
        )


def _target_id(target: BoundPlayer | PlayerRef) -> PlayerId:
    if isinstance(target, BoundPlayer):
        return target.id
    if isinstance(target, PlayerRef):
        return target.id
    msg = f"expected a BoundPlayer or PlayerRef, got {type(target).__name__}"
    raise RuleViolation(msg)


__all__ = ["BoundPlayer", "PlayerRef"]
