"""Author-facing player references bound to one skill invocation.

``PlayerRef`` is a stable, serializable identity. ``BoundPlayer`` combines that
identity with a live ``SkillContext`` permission: it is a short-lived author
proxy, not a General instance and not a second source of runtime state. Once
the invocation closes, its operations raise ``InvocationClosedError``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, SkillId

from .errors import InvocationClosedError, RuleViolation

if TYPE_CHECKING:
    from sgs.engine.effects import (
        InsertExtraTurnEffect,
        RecordInvocationDecisionEffect,
        SetCounterEffect,
    )
    from sgs.engine.state import Card
    from sgs.rules.sdk.types import SelectedCards

    from .actions import ActionOption, BoundAction, PublicSourceZone
    from .cardoptions import CardIntent
    from .cardplay import CardOperation, CommittedCard, ViewAsContext
    from .carduserequest import UsePermission, UseRuleEffect
    from .damage import Damage, DamageNature, DamageOutcome
    from .effects import ApplyRuleEffect, RevokeRuleEffect, UseCardEffect
    from .recovery import RecoveryOutcome
    from .ruleeffects import RuleEffect, RuleEffectUntil, RuleModifier
    from .selection import SelectionSpec
    from .skill import ReadOnlySkillContext, SkillContext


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
    _context: SkillContext | ReadOnlySkillContext

    def _action_context(self) -> SkillContext:
        """Return full invocation permission or reject offer/view-only bindings."""

        from .skill import SkillContext

        self._context._ensure_open()
        if not isinstance(self._context, SkillContext):
            msg = "a read-only skill binding cannot decide or change game state"
            raise InvocationClosedError(msg)
        return self._context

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

    @property
    def skill(self) -> SkillId:
        self._context._ensure_open()
        return self._context.skill

    @property
    def view_as_context(self) -> ViewAsContext | None:
        """Read-only consuming context while a view-as provider is evaluated."""

        self._context._ensure_open()
        return self._context.view_as_context

    def card(self, card: CardId) -> Card:
        """Read one physical card face through this trusted author view."""

        self._context._ensure_open()
        return self._context.card(card)

    def damage_channel_cards(self, damage: Damage) -> tuple[CardId, ...]:
        """Read the physical cards of a live damage fact's channel still obtainable."""

        context = self._context
        context._ensure_open()
        from .damage import Damage as DamageFact
        from .damage import damage_channel_cards

        if not isinstance(damage, DamageFact):
            msg = "damage_channel_cards needs a Damage fact"
            raise RuleViolation(msg)
        runtime = context._query_runtime()
        if runtime is None:
            msg = "damage-channel lookup requires a runtime-backed skill binding"
            raise RuleViolation(msg)
        state = context._query_state()
        try:
            from .session import get_session

            ledger = get_session(runtime).card_uses
        except (RuntimeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        return damage_channel_cards(state, ledger, damage)

    def obtain_damage_channel_cards(
        self,
        damage: Damage,
        *,
        message: str = "获得伤害管道对应的实体牌",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Lazily obtain all physical cards of one live damage event's channel."""

        from .actions import ObtainDamageChannelCards

        context = self._action_context()
        return ObtainDamageChannelCards(
            actor=self.id,
            damage=damage,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def is_play_phase(self) -> bool:
        self._context._ensure_open()
        return self._context.is_play_phase(self.id)

    def in_attack_range(self, target: BoundPlayer | PlayerRef) -> bool:
        """Whether ``target`` is within this role's current attack range."""

        self._context._ensure_open()
        return bool(self._context.in_attack_range(self.id, _target_id(target)))

    @property
    def draw_count(self) -> int:
        """Live rated draw count, including zero overrides, for cost checks."""

        self._context._ensure_open()
        return self._context.queries.draw_count(self.id)

    def use_limit(self, name: str) -> int | None:
        """Read-only current use limit for one logical card name."""

        self._context._ensure_open()
        return self._context.use_limit(self.id, name)

    def used_in_phase(
        self,
        names: str | tuple[str, ...] | list[str],
        *,
        phase: str = "play",
    ) -> int:
        """Count formal card uses by this role in the current concrete phase."""

        self._context._ensure_open()
        return int(self._context.used_in_phase(self.id, names, phase=phase))

    def used_or_played_in_phase(
        self,
        names: str | tuple[str, ...] | list[str],
        *,
        phase: str = "play",
    ) -> bool:
        """Whether this actor used or played one named logical card this turn's phase.

        This is a scoped read-only query over recorded committed card uses and
        plays, including converted and response cards. It requires a
        runtime-backed binding and never mutates state or asks a decision.
        """

        context = self._context
        context._ensure_open()
        card_names = (names,) if isinstance(names, str) else tuple(names)
        if not card_names or any(
            not isinstance(name, str) or not name.strip() for name in card_names
        ):
            msg = "used_or_played_in_phase needs one or more non-empty card names"
            raise RuleViolation(msg)
        if not isinstance(phase, str) or not phase.strip():
            msg = "used_or_played_in_phase needs a non-empty phase"
            raise RuleViolation(msg)
        runtime = context._query_runtime()
        if runtime is None:
            msg = "card-use history query requires a runtime-backed skill binding"
            raise RuleViolation(msg)
        from .session import get_session

        state = context._query_state()
        ledger = get_session(runtime).card_uses
        return bool(
            ledger.uses_in_phase(
                player=self.id,
                turn_number=state.turn_number,
                phase=phase,
                names=card_names,
            )
        )

    def in_own_turn(self) -> bool:
        """Is this character inside the ruleset's in-turn skill window?"""

        self._context._ensure_open()
        return self._context.in_own_turn(self.id)

    def is_current_player(self) -> bool:
        """Whether this actor is the current turn player, regardless of phase."""

        self._context._ensure_open()
        return self._context.is_current_player(self.id)

    @property
    def turn_number(self) -> int:
        """Read-only concrete turn counter for phase-scoped bookkeeping."""

        self._context._ensure_open()
        return int(self._context.turn_number)

    @property
    def phase_instance(self) -> int:
        """Read-only concrete phase instance for phase-scoped bookkeeping."""

        self._context._ensure_open()
        return int(self._context.phase_instance)

    @property
    def players(self) -> tuple[BoundPlayer, ...]:
        """Read-only bound proxies for every seated player in ascending seat order."""

        self._context._ensure_open()
        return tuple(self._context.player(player) for player in self._context.player_ids())

    def counter(self, name: str) -> int:
        """Read a counter attached to this actor and the current skill grant."""

        self._context._ensure_open()
        return self._context.counter(self.id, self.instance, name)

    def set_counter(self, name: str, value: int) -> SetCounterEffect:
        return self._action_context().set_counter(self.id, self.instance, name, value)

    def commit_skill(self) -> RecordInvocationDecisionEffect:
        """Explicitly commit this entered invocation; does not imply effect or charge."""

        return self._action_context().commit_skill()

    @property
    def turned_over(self) -> bool:
        """Public general orientation, independent of cards placed on the general."""

        return self._context.is_turned_over(self.id)

    def turn_over(self) -> BoundAction[None]:
        """Toggle this living character's orientation, publishing the change."""

        from .actions import TurnOver

        return TurnOver(self.id).bind(self._action_context())

    def skip_current_phase(self, *, message: str = "跳过当前阶段") -> BoundAction[None]:
        """Skip the phase whose before-start decision window is open."""

        from .actions import SkipCurrentPhase

        context = self._action_context()
        return SkipCurrentPhase(
            actor=self.id,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    async def invoke(
        self,
        prompt: str,
        *,
        accept_label: str = "是",
        decline_label: str = "否",
        key: str | None = None,
    ) -> bool:
        """Ask whether to activate, then explicitly commit or decline once.

        This is an author-declared optional invocation, not plain ``confirm``:
        the decision is attributed to this invocation, then ``True`` records
        ``committed`` or ``False`` records ``declined`` on the same id. The
        handler is already running and still decides whether to return early.
        An accepted decision charges any limit declared on this invocation before
        the commit is recorded; a decline charges nothing. No effect or success
        is inferred from the answer.
        """

        context = self._action_context()
        context._ensure_decidable()
        accepted = await context.confirm(
            self.id,
            prompt,
            reason=self._scoped_key("invoke", key),
            accept_label=accept_label,
            decline_label=decline_label,
        )
        if accepted:
            await context.commit_skill()
        else:
            await context.decline_skill()
        return accepted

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

    def has_skill(self, skill: SkillId | str) -> bool:
        """Whether this role currently holds a grant of the declared skill."""

        self._context._ensure_open()
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        return self._context.has_skill(self.id, SkillId(skill))

    @property
    def holds_current_grant(self) -> bool:
        """Still holds the exact grant that entered this binding.

        A replacement grant of the same skill has its own counters and marks.
        Independent operations in the committed handler may still continue.
        """

        self._context._ensure_open()
        return self.id == self._context.owner and self._context.has_skill_grant(
            self.id, self.skill, self.instance
        )

    def skill_available(self, skill: SkillId | str) -> bool:
        """Whether the selected content bundle defines ``skill`` by stable id."""

        self._context._ensure_open()
        return bool(self._context.has_skill_definition(skill))

    @property
    def gender(self) -> str | None:
        """Read-only ``male``/``female`` metadata for this role, if known."""

        self._context._ensure_open()
        return self._context.gender(self.id)

    @property
    def faction(self) -> str:
        """Read-only public faction metadata for this role."""

        self._context._ensure_open()
        return self._context.faction(self.id)

    @property
    def hand(self) -> tuple[CardId, ...]:
        """Trusted rule-author view; do not forward private IDs to policies."""

        self._context._ensure_open()
        return self._context.hand(self.id)

    @property
    def view_as_hand(self) -> tuple[CardId, ...]:
        """Hand candidates for this owner's declared fixed-size conversion only.

        Extra use/play materials grant no ownership, hand count or payment
        rights. Reading another player's pool is not a conversion operation.
        """
        from .skill import ReadOnlySkillContext

        binding = self._context
        binding._ensure_open()
        if (
            not isinstance(binding, ReadOnlySkillContext)
            or self.id != binding.owner
            or binding._view_as_hand is None
        ):
            raise RuleViolation(
                f"{binding.skill}: view_as_hand requires the owner's view_as(material_count=...)"
            )
        return binding._view_as_hand

    @property
    def view_as_cards(self) -> tuple[CardId, ...]:
        """Fixed-count candidates when the skill accepts both hand and equipment."""
        return self.view_as_hand + self.equipment

    @property
    def equipment(self) -> tuple[CardId, ...]:
        """Trusted rule-author view of this role's equipment-zone cards."""

        self._context._ensure_open()
        return self._context.equipment(self.id)

    @property
    def judge_zone(self) -> tuple[CardId, ...]:
        """Trusted rule-author view of this role's judgment-area cards."""

        self._context._ensure_open()
        return self._context.judge_zone(self.id)

    def general_cards(
        self, label: str | None = None, *, beside: bool = False
    ) -> tuple[CardId, ...]:
        """Trusted read of this holder's named cards, including face-down ones."""

        return self._context.general_cards(self.id, label, beside=beside)

    def place_general_cards(
        self,
        cards: CardId | tuple[CardId, ...],
        *,
        label: str | None = None,
        beside: bool = False,
        face_down: bool = False,
    ) -> BoundAction[tuple[CardId, ...]]:
        """Place the invoking owner's hand cards on or beside this holder."""

        from .general_cards import GeneralCardTransfer

        return GeneralCardTransfer("place", self.id, _cards(cards), label, beside, face_down).bind(
            self._action_context()
        )

    def take_general_cards(
        self,
        cards: CardId | tuple[CardId, ...],
        *,
        label: str | None = None,
        beside: bool = False,
    ) -> BoundAction[tuple[CardId, ...]]:
        """Move these cards to the holder's hand after rechecking their name and zone."""

        from .general_cards import GeneralCardTransfer

        return GeneralCardTransfer("take", self.id, _cards(cards), label, beside).bind(
            self._action_context()
        )

    def discard_general_cards(
        self,
        cards: CardId | tuple[CardId, ...],
        *,
        label: str | None = None,
        beside: bool = False,
    ) -> BoundAction[tuple[CardId, ...]]:
        """Move these cards from the holder's general area to the discard pile."""

        from .general_cards import GeneralCardTransfer

        return GeneralCardTransfer("discard", self.id, _cards(cards), label, beside).bind(
            self._action_context()
        )

    def player(self, player: PlayerId) -> BoundPlayer:
        """Bind another role to the same active invocation for passing as a target."""

        return self._context.player(player)

    def can_target(self, card_name: str, target: BoundPlayer | PlayerRef) -> bool:
        """Whether this actor may choose ``target`` for logical ``card_name``.

        This pure query applies registered target-legality restrictions only;
        it does not replace the selected card rule's live distance, count and
        card-specific legality validation at commitment.
        """

        self._context._ensure_open()
        return bool(self._context.can_target(self.id, _target_id(target), card_name))

    def legal_retarget_candidates(
        self,
        card_use: CardUseId,
        *,
        within_attack_range: bool = False,
    ) -> tuple[BoundPlayer, ...]:
        """Read-only living candidates that may replace a target of ``card_use``.

        Space for a live target-transfer window is checked when the transfer
        action executes; this pure query is also safe inside a selection
        source bound to the current grant.
        """

        context = self._context
        context._ensure_open()
        runtime = context._query_runtime()
        if runtime is None:
            msg = "target-transfer candidates require a runtime-backed binding"
            raise RuleViolation(msg)
        from .actions import legal_retarget_candidates
        from .context import RuleContext

        candidates = legal_retarget_candidates(
            RuleContext(runtime),
            self.id,
            card_use,
            within_attack_range=within_attack_range,
        )
        return tuple(self._context.player(candidate) for candidate in candidates)

    def transfer_card_target(
        self,
        card_use: CardUseId,
        replacement: BoundPlayer | PlayerRef,
        *,
        discard: CardId | None = None,
        within_attack_range: bool = False,
        message: str = "转移用牌目标",
    ) -> BoundAction[None]:
        """Lazily replace this target entry during its open becoming window."""

        from .actions import TransferCardTarget

        context = self._action_context()
        return TransferCardTarget(
            actor=self.id,
            card_use=card_use,
            replacement=_target_id(replacement),
            discard=discard,
            within_attack_range=within_attack_range,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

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
        return self._action_context().damage(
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

        reason = f"令目标回复{amount}点体力" if message is None else message
        return self._action_context().recover_health(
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

        context = self._action_context()
        if not isinstance(prompt, str) or not prompt.strip():
            msg = "discard_hand needs a non-empty player prompt"
            raise RuleViolation(msg)
        visible_message = prompt if message is None else message
        nested_prompt = prompt if options_prompt is None else options_prompt
        return context.discard_hand_cards(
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

        context = self._action_context()
        if not isinstance(selected, SelectedCards):
            msg = "discard_selected needs the SelectedCards accepted before commit"
            raise RuleViolation(msg)
        return DiscardSelectedCards(
            actor=self.id,
            cards=selected.cards,
            reason=message,
        ).bind(context)

    def give_cards(
        self,
        recipient: BoundPlayer | PlayerRef,
        cards: CardId | tuple[CardId, ...],
        *,
        message: str = "将手牌交给另一名角色",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Lazily transfer selected hand cards to one distinct living role."""

        from .actions import GiveHandCards

        context = self._action_context()
        normalized = (cards,) if isinstance(cards, int) and not isinstance(cards, bool) else cards
        if not isinstance(normalized, tuple) or not normalized:
            msg = "give_cards needs one CardId or a non-empty tuple of CardIds"
            raise RuleViolation(msg)
        return GiveHandCards(
            actor=self.id,
            recipient=_target_id(recipient),
            cards=normalized,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def discard_cards(
        self,
        cards: CardId | tuple[CardId, ...],
        *,
        message: str = "弃置牌",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Lazily discard selected owned hand/equipment cards with live revalidation."""

        from .actions import DiscardSelectedCards

        normalized = (cards,) if isinstance(cards, int) and not isinstance(cards, bool) else cards
        if not isinstance(normalized, tuple) or not normalized:
            msg = "discard_cards needs one CardId or a non-empty tuple of CardIds"
            raise RuleViolation(msg)
        context = self._action_context()
        return DiscardSelectedCards(
            actor=self.id,
            cards=normalized,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def draw(self, count: int, *, message: str | None = None) -> BoundAction[tuple[CardId, ...]]:
        reason = f"{self.name}摸{count}张牌" if message is None else message
        return self._action_context().draw_with_recycle(self.id, count, reason=reason)

    async def select_hidden_hand_card(
        self,
        source: BoundPlayer | PlayerRef,
        *,
        prompt: str,
        key: str | None = None,
        intent: CardIntent = "choose",
    ) -> CardId:
        """Choose one physical card from another living player's hidden hand.

        The returned card id stays on the trusted rule side. Policies see only
        positional hidden-card options with no face, suit, rank or physical id.
        """

        from sgs.contracts.choice import Options

        from .cardoptions import select_hidden_card_option

        context = self._action_context()
        if not isinstance(prompt, str) or not prompt.strip():
            msg = "select_hidden_hand_card needs a non-empty prompt"
            raise RuleViolation(msg)
        source_id = _target_id(source)
        if source_id == self.id:
            msg = "select_hidden_hand_card requires another player's hand"
            raise RuleViolation(msg)
        state = context._engine.state
        chooser = state.players.get(self.id)
        if chooser is None or not chooser.alive:
            msg = f"unavailable chooser {self.id!r} cannot select a hidden hand card"
            raise RuleViolation(msg)
        holder = state.players.get(source_id)
        if holder is None or not holder.alive:
            msg = f"unavailable hand holder {source_id!r}"
            raise RuleViolation(msg)
        held = state.hand(source_id)
        if not held:
            msg = f"player {source_id} has no hand card to select"
            raise RuleViolation(msg)
        options = tuple(
            select_hidden_card_option(
                f"第{index}张暗置手牌",
                card,
                state=state,
                card=card,
                observer=self.id,
                intent=intent,
            )
            for index, card in enumerate(held, start=1)
        )
        chosen: CardId = await context.choose(
            self.id,
            Options(prompt, options),
            reason=self._scoped_key("hidden_hand", key),
        )
        if chosen not in state.hand(source_id):
            msg = "hidden hand choice no longer selects a card held by the source player"
            raise RuleViolation(msg)
        return chosen

    def obtain_card(
        self,
        card: CardId,
        *,
        from_player: BoundPlayer | PlayerRef | None = None,
        from_zone: PublicSourceZone | None = None,
        message: str = "获得牌",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Lazily obtain one face-up equipment/judge/discard/processing card."""

        from .actions import ObtainPublicCard, PublicSourceZone

        context = self._action_context()
        selected_zone = PublicSourceZone.EQUIPMENT if from_zone is None else from_zone
        if not isinstance(selected_zone, PublicSourceZone):
            msg = f"obtain_card needs a PublicSourceZone, got {selected_zone!r}"
            raise RuleViolation(msg)
        source_owner = None if from_player is None else _target_id(from_player)
        return ObtainPublicCard(
            actor=self.id,
            source_owner=source_owner,
            card=card,
            source_zone=selected_zone,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def obtain_hand_card(
        self,
        card: CardId,
        *,
        from_player: BoundPlayer | PlayerRef,
        message: str = "获得一张手牌",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Lazily obtain one selected hidden hand card from another player."""

        from .actions import ObtainHandCard

        context = self._action_context()
        return ObtainHandCard(
            actor=self.id,
            source=_target_id(from_player),
            card=card,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def view_deck_top(
        self,
        count: int,
        *,
        message: str = "观看牌堆顶的牌",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Move top cards to processing, privately visible to this invocation."""

        from .actions import ViewDeckTop

        context = self._action_context()
        return ViewDeckTop(
            actor=self.id,
            count=count,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def place_viewed_cards(
        self,
        *,
        top: tuple[CardId, ...] = (),
        bottom: tuple[CardId, ...] = (),
        message: str = "排列牌堆顶与牌堆底",
    ) -> BoundAction[None]:
        """Place this invocation's privately viewed cards at ordered deck ends."""

        from .actions import PlaceViewedCards

        context = self._action_context()
        return PlaceViewedCards(
            actor=self.id,
            top=top,
            bottom=bottom,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def give_viewed_cards(
        self,
        assignments: tuple[tuple[CardId, BoundPlayer | PlayerRef], ...],
        *,
        message: str = "将牌交给角色",
    ) -> BoundAction[tuple[CardId, ...]]:
        """Give this invocation's privately viewed cards to assigned living roles."""

        from .actions import GiveViewedCards

        context = self._action_context()
        if not isinstance(assignments, tuple):
            msg = "give_viewed_cards needs a tuple of (card, recipient) assignments"
            raise RuleViolation(msg)
        normalized: list[tuple[CardId, PlayerId]] = []
        for item in assignments:
            if not isinstance(item, tuple) or len(item) != 2:
                msg = "each give_viewed_cards assignment must be (card, recipient)"
                raise RuleViolation(msg)
            card, recipient = item
            normalized.append((card, _target_id(recipient)))
        return GiveViewedCards(
            actor=self.id,
            assignments=tuple(normalized),
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def reveal_hand_card(
        self,
        card: CardId,
        *,
        from_player: BoundPlayer | PlayerRef | None = None,
        message: str = "展示一张手牌",
    ) -> BoundAction[Card]:
        """Lazily reveal one held hand card, optionally from another player."""

        from .actions import RevealHandCard

        context = self._action_context()
        return RevealHandCard(
            actor=self.id,
            holder=self.id if from_player is None else _target_id(from_player),
            card=card,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def lose_health(self, amount: int, *, message: str = "失去体力") -> BoundAction[None]:
        """Lose health directly (not damage); enter dying when health reaches zero."""

        context = self._action_context()
        from .actions import LoseHealth

        return LoseHealth(
            target=self.id,
            amount=amount,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def change_max_health(self, delta: int, *, message: str = "调整体力上限") -> BoundAction[int]:
        """Lazily change this living role's maximum health by ``delta``."""

        context = self._action_context()
        from .actions import ChangeMaxHealth

        return ChangeMaxHealth(
            target=self.id,
            delta=delta,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    def apply_rule_effect(
        self,
        modifier: RuleModifier,
        *,
        target: BoundPlayer | PlayerRef | None = None,
        until: RuleEffectUntil | tuple[RuleEffectUntil, ...] | None = None,
        correlation_use: CardUseId | None = None,
        correlation_effect: CardEffectId | None = None,
    ) -> ApplyRuleEffect:
        """Request one persistent rule effect attributed to this skill grant.

        The returned effect has its own identity independent of this
        invocation and grant lifetime. Ordinary callers must await the request
        for it to take effect; revocation uses the returned handle or a
        declared ``until`` milestone.
        """

        context = self._action_context()
        subject = self.id if target is None else _target_id(target)
        source = (
            f"skill:{context.skill}#instance:{context.instance}@invocation:{context.invocation}"
        )
        return context.apply_rule_effect(
            source=source,
            subject=subject,
            modifier=modifier,
            correlation_use=correlation_use,
            correlation_effect=correlation_effect,
            until=until,
        )

    def revoke_rule_effect(self, effect: RuleEffect) -> RevokeRuleEffect:
        """Request revocation of one still-active persistent rule effect."""

        return self._action_context().revoke_rule_effect(effect)

    async def grant_skill(
        self,
        skill: SkillId | str,
        *,
        until: RuleEffectUntil | tuple[RuleEffectUntil, ...] | None = None,
    ) -> int:
        """Grant one content-defined skill and return its instance.

        Supplying ``until`` makes the grant temporary: its own grant instance
        and source attribution are real, and a companion persistent rule
        effect revokes only that instance when a matching semantic milestone
        is signaled.
        """

        context = self._action_context()
        if not self.alive:
            msg = f"dead player {self.id} cannot receive a skill"
            raise RuleViolation(msg)
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        normalized = SkillId(skill)
        lookup = getattr(context._engine.triggers, "definition", None)
        if callable(lookup):
            lookup(normalized)
        if until is None:
            return await context._engine.grant_skill_effect(self.id, normalized)
        source = (
            f"skill:{context.skill}#instance:{context.instance}@invocation:{context.invocation}"
        )
        return await context.grant_temporary_skill_effect(
            self.id,
            normalized,
            source=source,
            until=until,
        )

    async def revoke_skill(
        self, instance: int | SkillId | str, *, message: str = "失去技能"
    ) -> None:
        """Revoke one grant instance, or every active grant of a declared skill."""

        context = self._action_context()
        if isinstance(instance, int) and not isinstance(instance, bool):
            if instance <= 0:
                msg = f"invalid skill grant instance {instance!r}"
                raise RuleViolation(msg)
            if context._engine.state.grant_of(self.id, instance) is None:
                msg = f"player {self.id} does not hold skill grant instance {instance}"
                raise RuleViolation(msg)
            await context._engine.revoke_skill_effect(self.id, instance, reason=message)
            return
        if not isinstance(instance, str) or not instance.strip():
            msg = f"invalid skill grant or skill id {instance!r}"
            raise RuleViolation(msg)
        skill = SkillId(instance)
        grants = tuple(
            grant.instance
            for grant in context._engine.state.players[self.id].skills
            if grant.skill == skill
        )
        if not grants:
            msg = f"player {self.id} does not hold skill {skill}"
            raise RuleViolation(msg)
        for grant_instance in grants:
            await context._engine.revoke_skill_effect(self.id, grant_instance, reason=message)

    def schedule_extra_turn(
        self,
        target: BoundPlayer | PlayerRef | None = None,
        *,
        new_round: bool = False,
    ) -> InsertExtraTurnEffect:
        """Request one queued extra turn for this role or an explicit target."""

        context = self._action_context()
        subject = self.id if target is None else _target_id(target)
        return context.schedule_extra_turn(subject, new_round=new_round)

    def commit_card(
        self,
        name: str,
        materials: tuple[CardId, ...],
        *,
        operation: CardOperation | None = None,
        message: str | None = None,
    ) -> BoundAction[CommittedCard]:
        """Commit a converted logical card attributed to this grant.

        This is an explicit author action, not an implicit consequence of
        recording a skill fact. It revalidates this invocation's skill grant
        and exact provider offer; it neither resolves the card nor waives any
        outer use limit. The default operation is formal use (使用).
        """

        from .cardplay import CardOperation

        context = self._action_context()
        selected = CardOperation.USE if operation is None else operation
        reason = (
            f"skill {self.skill} commits {name} as {selected.value}" if message is None else message
        )
        return context.commit_card(
            self.id,
            name,
            materials,
            operation=selected,
            source_skill=self.skill,
            source_instance=self.instance,
            reason=reason,
        )

    def use_card(
        self,
        name: str,
        materials: tuple[CardId, ...],
        targets: tuple[PlayerId, ...] = (),
        *,
        operation: CardOperation | None = None,
        converted: bool = False,
        selections: tuple[PlayerId, ...] = (),
        permission: UsePermission | None = None,
        rule_effects: tuple[UseRuleEffect, ...] = (),
        reason: str | None = None,
        commit_reason: str | None = None,
    ) -> UseCardEffect:
        """Request a complete logical-card use through the selected rule packet.

        ``converted`` declares that this skill's view-as offer turns
        ``materials`` into the named logical card; attribution is then bound to
        this concrete grant and invocation. With ``converted=False`` the
        request is an ordinary physical card use. The selected rule packet
        validates legality, commits materials and resolves the card through the
        one production path. Optional ``permission`` contains only typed,
        rule-authored waiver facets and never a blanket policy-supplied bypass.
        """

        from .cardplay import CardOperation
        from .carduserequest import UseCardRequest

        context = self._action_context()
        if not isinstance(converted, bool):
            msg = "use_card converted must be a bool"
            raise RuleViolation(msg)
        selected = CardOperation.USE if operation is None else operation
        from .carduserequest import UsePermission

        selected_permission = UsePermission() if permission is None else permission
        request = UseCardRequest(
            user=self.id,
            name=name,
            targets=targets,
            materials=materials,
            operation=selected,
            source_skill=self.skill if converted else None,
            source_instance=self.instance if converted else None,
            reason=f"{self.skill}/use_card" if reason is None else reason,
            commit_reason=commit_reason,
            permission=selected_permission,
            selections=selections,
            rule_effects=rule_effects,
        )
        return context.use_card(request)

    def request_generated_card_use(
        self,
        actor: BoundPlayer | PlayerRef,
        name: str,
        targets: tuple[PlayerId, ...] = (),
        *,
        reason: str | None = None,
    ) -> UseCardEffect:
        """Request a material-less generated card use by a bound actor.

        This is a controlled skill-effect request, not an ordinary card offer:
        the selected rule packet validates the actor, card name, targets and
        resolution. No physical materials are moved or forged as a commitment.
        """

        context = self._action_context()
        actor_id = _target_id(actor)
        visible_reason = (
            f"{self.skill}/request_generated_card_use:{name}" if reason is None else reason
        )
        return context.request_generated_card_use(
            actor_id,
            name,
            targets,
            reason=visible_reason,
        )

    async def request_assistance(self, request: Any) -> CommittedCard | None:
        """Ask helpers through this active invocation's declared assistance."""

        from .cardrequest import CardRequest

        context = self._action_context()
        if not isinstance(request, CardRequest):
            msg = "request_assistance needs a CardRequest"
            raise RuleViolation(msg)
        if request.player != self.id:
            msg = "request_assistance must belong to the active skill owner"
            raise RuleViolation(msg)
        return await context.request_assistance(request)

    def complete_assisted_use(
        self,
        committed: CommittedCard,
        *,
        targets: tuple[BoundPlayer | PlayerRef, ...] = (),
        reason: str | None = None,
        permission: UsePermission | None = None,
        rule_effects: tuple[UseRuleEffect, ...] = (),
    ) -> UseCardEffect:
        """Execute a helper-committed card as this role's logical use."""

        from .cardplay import CommittedCard as CommittedCardType
        from .carduserequest import UseCardRequest
        from .carduserequest import UsePermission as PermissionType

        context = self._action_context()
        if not isinstance(committed, CommittedCardType) or committed.logical.provided_by is None:
            msg = "complete_assisted_use needs a card committed with assistance"
            raise RuleViolation(msg)
        selected_permission = PermissionType() if permission is None else permission
        if not isinstance(selected_permission, PermissionType):
            msg = "complete_assisted_use permission must be a UsePermission"
            raise RuleViolation(msg)
        if not isinstance(rule_effects, tuple) or any(
            not isinstance(item, UseRuleEffect) for item in rule_effects
        ):
            msg = "complete_assisted_use rule_effects must be UseRuleEffect values"
            raise RuleViolation(msg)
        request = UseCardRequest.for_committed(
            committed,
            user=self.id,
            targets=tuple(_target_id(target) for target in targets),
            reason=(f"{self.skill}/assisted-use" if reason is None else reason),
            permission=selected_permission,
            rule_effects=rule_effects,
        )
        return context.use_assisted_committed_card(request)

    def judge(self, *, reason: str = "判定", discard_result: bool = True) -> BoundAction[Card]:
        """Return a lazy judgment action attributed to this invocation."""

        return self._action_context().judge(
            self.id,
            reason=reason,
            discard_result=discard_result,
        )

    def replace_judgment_card(
        self,
        card: CardId,
        *,
        expected_card: CardId | None = None,
        message: str = "替换判定牌",
    ) -> BoundAction[Card]:
        """Replace the pending judgment card with one owned physical card."""

        from .actions import ReplaceJudgmentCard

        context = self._action_context()
        return ReplaceJudgmentCard(
            actor=self.id,
            card=card,
            reason=message,
            source_skill=self.skill,
            expected_card=expected_card,
        ).bind(context)

    def discard_processing_card(
        self, card: CardId, *, message: str = "将处理区的牌置入弃牌堆"
    ) -> BoundAction[CardId]:
        """Lazily discard one public card still in the processing zone."""

        from .actions import DiscardProcessingCard

        context = self._action_context()
        return DiscardProcessingCard(
            actor=self.id,
            card=card,
            reason=message,
            source_skill=self.skill,
        ).bind(context)

    async def confirm(
        self,
        prompt: str,
        *,
        accept_label: str = "是",
        decline_label: str = "否",
        key: str | None = None,
    ) -> bool:
        """Ask one explicit yes/no question without committing a skill use."""

        return await self._action_context().confirm(
            self.id,
            prompt,
            reason=self._scoped_key("confirm", key),
            accept_label=accept_label,
            decline_label=decline_label,
        )

    async def choose_one(
        self, prompt: str, *options: ActionOption[Any], auto_single: bool = False
    ) -> Any:
        return await self._action_context().choose_one(
            self.id,
            prompt,
            *options,
            reason=self._scoped_key("choose_one", None),
            auto_single=auto_single,
        )

    async def select[T](self, spec: SelectionSpec[T]) -> tuple[T, ...] | None:
        """Ask this actor to answer an in-invocation SelectionSpec.

        Required spaces return an ordered tuple; only ``optional=True`` may
        return ``None`` for explicit cancellation. Candidate values stay on the
        rule side and the choice uses the current invocation's attribution.
        Never forwards physical card IDs through the public ChoiceView.
        """

        from .selection import resolve_selection

        context = self._action_context()
        return await resolve_selection(
            context,
            self.id,
            spec,
            reason=self._scoped_key("select", spec.key),
        )


def _cards(cards: CardId | tuple[CardId, ...]) -> tuple[CardId, ...]:
    return (cards,) if isinstance(cards, int) else cards


def _target_id(target: BoundPlayer | PlayerRef) -> PlayerId:
    if isinstance(target, BoundPlayer):
        return target.id
    if isinstance(target, PlayerRef):
        return target.id
    msg = f"expected a BoundPlayer or PlayerRef, got {type(target).__name__}"
    raise RuleViolation(msg)


__all__ = ["BoundPlayer", "PlayerRef"]
