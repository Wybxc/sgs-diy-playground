"""Skill-bound author context with automatic attribution and scope enforcement.

``SkillContext`` is a short-lived ``RuleContext`` for one invoked skill grant.
It adds identity, not state: the same engine, zones, decision oracle and random
streams are used. A retained context is read-only metadata after its invocation
ends; operations that decide or mutate raise ``InvocationClosedError``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from sgs.contracts.choice import Choice
from sgs.contracts.ids import CardId, InvocationId, PlayerId, SkillId

from .context import RuleContext
from .errors import InvocationClosedError

if TYPE_CHECKING:
    from sgs.engine.state import Card

    from .actions import Action, ActionOption
    from .damage import DamageNature, DamageOutcome


class SkillContext(RuleContext):
    """Domain operations bound to ``owner``'s ``skill`` grant and invocation."""

    __slots__ = ("_instance", "_invocation", "_owner", "_skill")

    def __init__(
        self,
        runtime: RuleContext,
        *,
        owner: PlayerId,
        skill: SkillId,
        instance: int,
        invocation: InvocationId,
    ) -> None:
        super().__init__(runtime._engine)
        self._owner = owner
        self._skill = skill
        self._instance = instance
        self._invocation = invocation

    @property
    def owner(self) -> PlayerId:
        return self._owner

    @property
    def skill(self) -> SkillId:
        return self._skill

    @property
    def instance(self) -> int:
        return self._instance

    @property
    def invocation(self) -> InvocationId:
        return self._invocation

    @property
    def open(self) -> bool:
        return self._engine.invocation_is_active(self._invocation)

    def _ensure_open(self) -> None:
        if not self.open:
            msg = (
                f"{self._skill} invocation {self._invocation} has ended; "
                "this skill context cannot make further decisions or changes"
            )
            raise InvocationClosedError(msg)

    def _attribute(self, source_skill: SkillId | None) -> SkillId:
        return self._skill if source_skill is None else source_skill

    def set_counter(self, player: PlayerId, instance: int, name: str, value: int) -> int:
        self._ensure_open()
        return super().set_counter(player, instance, name, value)

    async def choose[T](
        self,
        player: PlayerId,
        choice: Choice[T],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> T:
        self._ensure_open()
        return await super().choose(
            player, choice, reason=reason, source_skill=self._attribute(source_skill)
        )

    async def skill_used(
        self,
        player: PlayerId,
        instance: int,
        skill: SkillId,
        *,
        summary: str,
        details: Mapping[str, object] | None = None,
    ) -> None:
        self._ensure_open()
        await super().skill_used(player, instance, skill, summary=summary, details=details)

    async def record_use(
        self, *, summary: str, details: Mapping[str, object] | None = None
    ) -> None:
        """Publish the use of this bound skill with identity filled automatically."""

        self._ensure_open()
        await super().skill_used(
            self._owner, self._instance, self._skill, summary=summary, details=details
        )

    def discard_hand_cards(
        self,
        player: PlayerId,
        *,
        count: int | tuple[int, int],
        prompt: str,
        reason: str,
        decision_reason: str | None = None,
        source_skill: SkillId | None = None,
        actor: PlayerId | None = None,
        options_prompt: str = "选择要弃置的手牌",
    ) -> Action[tuple[CardId, ...]]:
        self._ensure_open()
        from .actions import DiscardHandCards

        return DiscardHandCards(
            player=player,
            count=count,
            prompt=prompt,
            reason=reason,
            decision_reason=decision_reason,
            source_skill=self._attribute(source_skill),
            actor=actor,
            options_prompt=options_prompt,
        ).bind(self)

    def draw_with_recycle(
        self,
        player: PlayerId,
        count: int,
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> Action[tuple[CardId, ...]]:
        self._ensure_open()
        from .actions import DrawCards

        return DrawCards(
            player=player,
            count=count,
            reason=reason,
            source_skill=self._attribute(source_skill),
        ).bind(self)

    def judge(
        self, player: PlayerId, *, reason: str, source_skill: SkillId | None = None
    ) -> Action[Card]:
        self._ensure_open()
        from .actions import Judge

        return Judge(player=player, reason=reason, source_skill=self._attribute(source_skill)).bind(
            self
        )

    def damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
    ) -> Action[DamageOutcome]:
        self._ensure_open()
        from .actions import DealDamage
        from .damage import DamageNature

        return DealDamage(
            source=source,
            target=target,
            amount=amount,
            nature=DamageNature.NORMAL if nature is None else nature,
            card=card,
            source_skill=self._attribute(source_skill),
        ).bind(self)

    async def confirm(
        self,
        player: PlayerId,
        prompt: str,
        *,
        reason: str = "confirm",
        source_skill: SkillId | None = None,
        accept_label: str = "是",
        decline_label: str = "否",
    ) -> bool:
        self._ensure_open()
        return await super().confirm(
            player,
            prompt,
            reason=reason,
            source_skill=self._attribute(source_skill),
            accept_label=accept_label,
            decline_label=decline_label,
        )

    async def choose_one(
        self,
        player: PlayerId,
        prompt: str,
        *options: ActionOption[Any],
        reason: str = "choose_one",
        source_skill: SkillId | None = None,
        auto_single: bool = False,
    ) -> Any:
        self._ensure_open()
        return await super().choose_one(
            player,
            prompt,
            *options,
            reason=reason,
            source_skill=self._attribute(source_skill),
            auto_single=auto_single,
        )


__all__ = ["SkillContext"]
