"""Three-Kingdoms-Kill domain operations offered to trusted rule authors.

A ``RuleContext`` is a short-lived view over one ``GameRuntime``. Skills and
cards call its operations instead of manipulating the runtime, effect handler,
zones, or event payloads directly. The engine remains unaware of this domain
layer. State may only change through the operations below; ``_engine`` is an
internal escape hatch for other modules of this domain package and is not part
of the authoring API.

This is the first controlled facade over the non-official fixture profile. It
centralizes the operations used by the existing four generals; official rules
and richer action semantics will extend it behind the same boundary.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar, cast

from sgs.contracts.choice import Choice, ChoiceOption, Options
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, SkillId
from sgs.engine.state import Card

from .cards import describe
from .errors import RuleViolation

if TYPE_CHECKING:
    from sgs.engine.effects import HealthOrigin, InsertExtraTurnEffect, SetCounterEffect
    from sgs.engine.runtime import GameRuntime

    from .actions import ActionOption, BoundAction
    from .cardplay import CardOperation, CommittedCard, ViewAsContext
    from .cardrequest import CardRequest
    from .carduse import CardUseLedger
    from .carduserequest import UseCardRequest
    from .damage import DamageNature, DamageOutcome, DamageResolver
    from .dying import DirectDeathOutcome, DyingOutcome
    from .effects import (
        ApplyRuleEffect,
        GrantTemporarySkillEffect,
        RevokeRuleEffect,
        SignalRuleEventEffect,
        UseCardEffect,
    )
    from .recovery import RecoveryOutcome
    from .resolution import ResolutionLedger
    from .responsequery import ResponsePurpose
    from .ruleeffects import (
        CapabilityCategory,
        RuleEffect,
        RuleEffectEvent,
        RuleEffectLedger,
        RuleEffectUntil,
        RuleModifier,
    )
    from .rulequery import RuleQuery
    from .targetquery import TargetPurpose


_T = TypeVar("_T")


def _normalize_card_names(names: str | tuple[str, ...] | list[str]) -> tuple[str, ...]:
    selected = (names,) if isinstance(names, str) else tuple(names)
    if not selected or any(not isinstance(name, str) or not name.strip() for name in selected):
        msg = "card-name query needs one or more non-empty card names"
        raise RuleViolation(msg)
    return selected


class _DomainQueryView:
    """Shared pure read-only queries for active and availability bindings.

    ``RuleContext`` and ``ReadOnlySkillContext`` differ only in which backing
    state/runtime they expose and whether an active lifetime guard applies.
    Keeping the query implementations here prevents availability predicates,
    view-as providers and invocation code from drifting apart.
    """

    __slots__ = ()

    def _query_guard(self) -> None:
        raise NotImplementedError

    def _query_state(self) -> Any:
        raise NotImplementedError

    def _query_runtime(self) -> Any | None:
        raise NotImplementedError

    @property
    def current_player(self) -> PlayerId | None:
        self._query_guard()
        return self._query_state().current_player

    @property
    def current_phase(self) -> str | None:
        self._query_guard()
        return self._query_state().current_phase

    @property
    def turn_number(self) -> int:
        """Read-only concrete turn counter for phase-scoped bookkeeping."""

        self._query_guard()
        return int(self._query_state().turn_number)

    @property
    def phase_instance(self) -> int:
        """Read-only concrete phase instance incremented on each phase entry."""

        self._query_guard()
        runtime = self._query_runtime()
        if runtime is None:
            msg = "phase_instance query requires a runtime-backed rule binding"
            raise RuleViolation(msg)
        return int(runtime.phase_instance)

    def is_turned_over(self, player: PlayerId) -> bool:
        from sgs.contracts.observation import TURNED_OVER_MARK

        self._query_guard()
        return self._query_state().marks.get((player, *TURNED_OVER_MARK), 0) == 1

    def is_alive(self, player: PlayerId) -> bool:
        self._query_guard()
        return bool(self._query_state().players[player].alive)

    def health(self, player: PlayerId) -> int:
        self._query_guard()
        return int(self._query_state().players[player].health)

    def max_health(self, player: PlayerId) -> int:
        self._query_guard()
        return int(self._query_state().players[player].max_health)

    def player_name(self, player: PlayerId) -> str:
        self._query_guard()
        return str(self._query_state().players[player].name)

    def gender(self, player: PlayerId) -> str | None:
        """Return one seated player's optional ``male``/``female`` metadata."""

        self._query_guard()
        value = self._query_state().players[player].gender
        return None if value is None else str(value)

    def faction(self, player: PlayerId) -> str:
        """Return one seated player's public faction metadata."""

        self._query_guard()
        return str(self._query_state().players[player].faction or "")

    def player_ids(self) -> tuple[PlayerId, ...]:
        """Return every seated player id in ascending seat order."""

        self._query_guard()
        return tuple(
            player.id
            for player in sorted(self._query_state().players.values(), key=lambda item: item.seat)
        )

    def in_own_turn(self, player: PlayerId) -> bool:
        self._query_guard()
        state = self._query_state()
        return bool(state.current_player == player and state.turn_scope_active)

    def is_current_player(self, player: PlayerId) -> bool:
        self._query_guard()
        return bool(self._query_state().current_player == player)

    def has_skill(self, player: PlayerId, skill: SkillId | str) -> bool:
        """Whether a role currently holds at least one grant of ``skill``."""

        self._query_guard()
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        member = self._query_state().players.get(player)
        if member is None:
            return False
        normalized = SkillId(skill)
        return any(grant.skill == normalized for grant in member.skills)

    def has_skill_grant(self, player: PlayerId, skill: SkillId, instance: int) -> bool:
        """Test this precise membership, including during an unfinished invocation."""

        self._query_guard()
        grant = self._query_state().grant_of(player, instance)
        return grant is not None and grant.skill == skill

    def has_skill_definition(self, skill: SkillId | str) -> bool:
        """Whether the configured rule source defines ``skill`` by stable id."""

        self._query_guard()
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        runtime = self._query_runtime()
        if runtime is None:
            return False
        from .rulequery import skill_definition_available

        return skill_definition_available(runtime.triggers, SkillId(skill))

    def is_play_phase(self, player: PlayerId) -> bool:
        self._query_guard()
        state = self._query_state()
        return (
            state.players[player].alive
            and self.in_own_turn(player)
            and state.current_phase == "play"
        )

    @property
    def queries(self) -> RuleQuery:
        """Return the read-only shared rule-query view over the live state."""

        self._query_guard()
        runtime = self._query_runtime()
        if runtime is None:
            msg = "rule query requires a runtime-backed skill binding"
            raise RuleViolation(msg)
        from .context_profiles import current_profiles
        from .rulequery import RuleQuery

        profiles = current_profiles(runtime)
        provider = None if profiles is None else profiles.query_provider
        return RuleQuery(self._query_state(), provider)

    def _rule_query(self) -> RuleQuery:
        return self.queries

    def can_target(
        self,
        source: PlayerId,
        target: PlayerId,
        name: str,
        *,
        purpose: TargetPurpose | None = None,
        source_skill: SkillId | None = None,
    ) -> bool:
        """Pure target-permission query for ``source`` using logical ``name``."""

        self._query_guard()
        from .targetquery import TargetPurpose, build_target_query

        selected_purpose = TargetPurpose.CARD_USE if purpose is None else purpose
        try:
            query = build_target_query(
                self._query_state(),
                source=source,
                target=target,
                name=name,
                purpose=selected_purpose,
                source_skill=source_skill,
            )
        except (TypeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        return self.queries.can_target(query).allowed

    def in_attack_range(self, source: PlayerId, target: PlayerId) -> bool:
        """Pure shared query for final distance within the source's attack range."""

        return self.queries.in_attack_range(source, target)

    def use_limit(self, player: PlayerId, name: str) -> int | None:
        """Pure shared query for one player's current use limit of ``name``."""

        return self.queries.use_limit(player, name)

    def per_name_use_limit(self, player: PlayerId) -> int | None:
        """Pure shared query for one player's per-card-name play-phase cap."""

        return self.queries.per_name_use_limit(player)

    def card_use_limit_reached(
        self,
        player: PlayerId,
        name: str,
        operation: CardOperation,
    ) -> bool:
        """Whether another formal use of ``name`` exceeds the active name cap.

        The cap is checked only for ``USE`` during ``player``'s own play
        phase. It counts actual committed ``CardUse`` history in the current
        concrete play phase, so losing and regaining the granting skill does
        not erase already-performed uses.
        """

        from .cardplay import CardOperation

        self._query_guard()
        state = self._query_state()
        member = state.players.get(player)
        if member is None or not member.alive:
            return False
        if operation is not CardOperation.USE:
            return False
        if state.current_player != player or state.current_phase != "play":
            return False
        limit = self.queries.per_name_use_limit(player)
        if limit is None:
            return False
        if limit <= 0:
            return True
        used = self.used_in_phase(player, (name,), phase="play")
        return used >= limit

    def used_in_phase(
        self,
        player: PlayerId,
        names: str | tuple[str, ...] | list[str],
        *,
        phase: str = "play",
    ) -> int:
        """Count formal card uses by ``player`` in this turn's concrete phase."""

        from .cardplay import CardOperation
        from .session import get_session

        self._query_guard()
        runtime = self._query_runtime()
        if runtime is None:
            msg = "card-use history query requires a runtime-backed skill binding"
            raise RuleViolation(msg)
        card_names = _normalize_card_names(names)
        if not isinstance(phase, str) or not phase.strip():
            msg = "used_in_phase needs a non-empty phase"
            raise RuleViolation(msg)
        try:
            ledger = get_session(runtime).card_uses
        except (RuntimeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        uses = ledger.uses_in_phase(
            player=player,
            turn_number=self._query_state().turn_number,
            phase=phase,
            names=card_names,
            operation=CardOperation.USE,
            phase_instance=self.phase_instance,
        )
        return len(uses)

    def hand(self, player: PlayerId) -> tuple[CardId, ...]:
        self._query_guard()
        return self._query_state().hand(player)

    def equipment(self, player: PlayerId) -> tuple[CardId, ...]:
        """Return this player's equipped cards as a trusted rule-author read."""

        from sgs.engine.state import ZoneKind, ZoneRef

        self._query_guard()
        return self._query_state().cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))

    def general_cards(
        self, player: PlayerId, label: str | None = None, *, beside: bool = False
    ) -> tuple[CardId, ...]:
        """Trusted rule query. Names belong to this holder and zone, across grants."""
        from sgs.engine.state import ZoneKind, ZoneRef

        self._query_guard()
        if type(beside) is not bool or (
            label is not None and (not isinstance(label, str) or not label.strip())
        ):
            raise RuleViolation("invalid general card query")
        state = self._query_state()
        zone = ZoneRef(ZoneKind.BESIDE if beside else ZoneKind.GENERAL, player)
        return tuple(
            card
            for card in state.cards_in(zone)
            if label is None or state.general_placements[card].label == label
        )

    def judge_zone(self, player: PlayerId) -> tuple[CardId, ...]:
        """Return cards in this player's judgment area as a trusted read."""

        from sgs.engine.state import ZoneKind, ZoneRef

        self._query_guard()
        return self._query_state().cards_in(ZoneRef(ZoneKind.JUDGE, player))

    def card(self, card: CardId) -> Card:
        """Return the immutable physical card face for an id held by the caller."""

        self._query_guard()
        return cast("Card", self._query_state().cards[card])

    def describe_card(self, card: CardId) -> str:
        return describe(self.card(card))

    def counter(self, player: PlayerId, instance: int, name: str) -> int:
        self._query_guard()
        return int(self._query_state().counters.get((player, instance, name), 0))


class RuleContext(_DomainQueryView):
    """Domain operations bound to one running game, not a second game state."""

    __slots__ = ("_engine",)

    def __init__(self, runtime: GameRuntime) -> None:
        self._engine = runtime

    @classmethod
    def wrap(cls, runtime: GameRuntime | RuleContext) -> RuleContext:
        """Return the existing context or bind one to an engine runtime."""

        if isinstance(runtime, RuleContext):
            return runtime
        from .context_profiles import wrap_runtime_context

        return wrap_runtime_context(runtime)

    # -- internal action/attribution hooks ------------------------------

    def _ensure_open(self) -> None:
        """Base contexts remain usable; SkillContext narrows this lifetime."""

    def _query_guard(self) -> None:
        """Read-only base queries do not need an invocation lifetime."""

    def _query_state(self) -> Any:
        return self._engine.state

    def _query_runtime(self) -> Any | None:
        return self._engine

    def _bound_source_skill(self) -> SkillId | None:
        return None

    # -- read-only queries ----------------------------------------------

    def storage_materials(self, player: PlayerId) -> tuple[CardId, ...]:
        """Current rights for fixed-size use or play, never ownership or costs."""

        from .context_profiles import current_profiles

        self._query_guard()
        profile = current_profiles(self._engine)
        if profile is None or profile.storage_materials is None:
            return ()
        return profile.storage_materials(self._engine, player)

    def use_or_play_cards(self, player: PlayerId) -> tuple[CardId, ...]:
        """Physical use/play pool in stable order. All-hand checks use hand()."""

        return self.hand(player) + self.storage_materials(player)

    @property
    def card_uses(self) -> CardUseLedger:
        """Return this runtime's domain card-use and pending-effect ledger."""

        return self._card_uses_ledger()

    def _card_uses_ledger(self) -> CardUseLedger:
        from .carduse import card_use_ledger

        return card_use_ledger(self._engine)

    @property
    def resolutions(self) -> ResolutionLedger:
        """Return this runtime's active settlement-frame stack and history."""

        return self._resolution_ledger()

    def _resolution_ledger(self) -> ResolutionLedger:
        from .resolution import resolution_ledger

        return resolution_ledger(self._engine)

    @property
    def rule_effects(self) -> RuleEffectLedger:
        """Return this runtime's persistent rule-effect ledger."""

        from .ruleeffects import rule_effect_ledger

        return rule_effect_ledger(self._engine)

    def apply_rule_effect(
        self,
        *,
        source: str,
        subject: PlayerId,
        modifier: RuleModifier,
        correlation_use: CardUseId | None = None,
        correlation_effect: CardEffectId | None = None,
        until: RuleEffectUntil | tuple[RuleEffectUntil, ...] | None = None,
    ) -> ApplyRuleEffect:
        """Return an interpreter request for one persistent rule effect."""

        from sgs.contracts.ids import CapabilityGrantId

        from .effects import ApplyRuleEffect
        from .errors import RuleViolation
        from .ruleeffects import RuleEffectUntil

        self._ensure_open()
        if not isinstance(source, str) or not source.strip():
            msg = "a rule effect needs a non-empty source capability grant id"
            raise RuleViolation(msg)
        if subject not in self._engine.state.players:
            msg = f"unknown rule-effect subject {subject!r}"
            raise RuleViolation(msg)
        if until is None:
            conditions: tuple[RuleEffectUntil, ...] = ()
        elif isinstance(until, RuleEffectUntil):
            conditions = (until,)
        elif isinstance(until, tuple) and all(isinstance(item, RuleEffectUntil) for item in until):
            conditions = until
        else:
            msg = "rule-effect until must be a RuleEffectUntil, tuple of them, or None"
            raise RuleViolation(msg)
        try:
            normalized_source = CapabilityGrantId(source)
        except (TypeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        return ApplyRuleEffect(
            normalized_source,
            subject,
            modifier,
            correlation_use,
            correlation_effect,
            conditions,
            _origin=self._engine._effect_origin,
        )

    def grant_temporary_skill_effect(
        self,
        player: PlayerId,
        skill: SkillId,
        *,
        source: str,
        until: RuleEffectUntil | tuple[RuleEffectUntil, ...],
    ) -> GrantTemporarySkillEffect:
        """Return an interpreter request granting a skill with expiry effects."""

        from sgs.contracts.ids import CapabilityGrantId

        from .effects import GrantTemporarySkillEffect
        from .errors import RuleViolation
        from .ruleeffects import RuleEffectUntil

        self._ensure_open()
        if player not in self._engine.state.players:
            msg = f"unknown temporary-skill player {player!r}"
            raise RuleViolation(msg)
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        try:
            normalized_source = CapabilityGrantId(source)
        except (TypeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        if isinstance(until, RuleEffectUntil):
            conditions: tuple[RuleEffectUntil, ...] = (until,)
        elif (
            isinstance(until, tuple)
            and until
            and all(isinstance(item, RuleEffectUntil) for item in until)
        ):
            conditions = until
        else:
            msg = "temporary skill expiry needs one or more RuleEffectUntil conditions"
            raise RuleViolation(msg)
        return GrantTemporarySkillEffect(
            player,
            SkillId(skill),
            str(normalized_source),
            conditions,
            _origin=self._engine._effect_origin,
        )

    def revoke_rule_effect(self, effect: RuleEffect) -> RevokeRuleEffect:
        """Return an interpreter request to revoke one active rule effect."""

        from .effects import RevokeRuleEffect
        from .errors import RuleViolation
        from .ruleeffects import RuleEffect

        self._ensure_open()
        if not isinstance(effect, RuleEffect):
            msg = "revoke_rule_effect needs a RuleEffect handle"
            raise RuleViolation(msg)
        return RevokeRuleEffect(effect, _origin=self._engine._effect_origin)

    def signal_rule_event(self, event: RuleEffectEvent) -> SignalRuleEventEffect:
        """Return an interpreter request for one semantic rule milestone."""

        from .effects import SignalRuleEventEffect
        from .errors import RuleViolation
        from .ruleeffects import RuleEffectEvent

        self._ensure_open()
        if not isinstance(event, RuleEffectEvent):
            msg = "signal_rule_event needs a RuleEffectEvent"
            raise RuleViolation(msg)
        return SignalRuleEventEffect(event, _origin=self._engine._effect_origin)

    def schedule_extra_turn(
        self, player: PlayerId, *, new_round: bool = False
    ) -> InsertExtraTurnEffect:
        """Return an interpreter request to queue ``player``'s extra turn."""

        self._ensure_open()
        if not isinstance(new_round, bool):
            msg = "extra-turn new_round must be a bool"
            raise RuleViolation(msg)
        return self._engine.insert_extra_turn_effect(player, new_round=new_round)

    def capability_disabled(self, player: PlayerId, category: CapabilityCategory) -> bool:
        """Unified validity query for capability categories on one player."""

        from .errors import RuleViolation
        from .ruleeffects import CapabilityCategory

        if not isinstance(category, CapabilityCategory):
            msg = f"unknown capability category {category!r}"
            raise RuleViolation(msg)
        return self.rule_effects.disables_capabilities(player, category)

    def set_counter(
        self, player: PlayerId, instance: int, name: str, value: int
    ) -> SetCounterEffect:
        """Return one interpreter-mediated counter update."""

        self._ensure_open()
        return self._engine.set_counter_effect(player, instance, name, value)

    async def resolve_dying(self, target: PlayerId, source: PlayerId | None = None) -> DyingOutcome:
        """Settle nonpositive health using this context's explicit dying profile.

        Uses the one immutable profile installed on the game's ``RuleSession``.
        Profiles are trusted rule code; this method performs no eligibility or
        death checks itself before delegating.
        """

        from .context_profiles import current_profiles
        from .dying import DyingOutcome

        state = self._engine.state
        entered_at = state.players[target].health
        profiles = current_profiles(self._engine)
        profile = None if profiles is None else profiles.dying
        if profile is None:
            msg = "no dying resolver is configured for this game session"
            raise RuleViolation(msg)
        with self._resolution_ledger().frame("dying"):
            outcome = await profile(self, target, source)
            if not isinstance(outcome, DyingOutcome):
                msg = "dying profile must return a DyingOutcome"
                raise RuleViolation(msg)
            current = state.players[target]
            if (outcome.target, outcome.source) != (target, source):
                msg = "dying outcome changed the target or source identity"
                raise RuleViolation(msg)
            if outcome.entered_at_health != entered_at:
                msg = "dying outcome entered_at_health disagrees with the starting health"
                raise RuleViolation(msg)
            if outcome.health_after != current.health:
                msg = "dying outcome health_after disagrees with final state"
                raise RuleViolation(msg)
            if outcome.died == current.alive:
                msg = "dying outcome died flag disagrees with final alive state"
                raise RuleViolation(msg)
            from .context_profiles import settlement_is_closed

            if outcome.aborted_by_terminal and (
                not settlement_is_closed(self._engine) or outcome.died or outcome.health_after > 0
            ):
                msg = (
                    "terminal-aborted dying outcome requires closed settlement and "
                    "a living target at nonpositive health"
                )
                raise RuleViolation(msg)
            if not outcome.died and outcome.health_after <= 0 and not outcome.aborted_by_terminal:
                msg = "surviving dying outcome must end at positive health"
                raise RuleViolation(msg)
            return outcome

    async def resolve_direct_death(self, target: PlayerId, reason: str) -> DirectDeathOutcome:
        """Settle an unrescuable death using the session's explicit profile."""

        from .context_profiles import current_profiles
        from .dying import DirectDeathOutcome

        profiles = current_profiles(self._engine)
        profile = None if profiles is None else profiles.direct_death
        if profile is None:
            msg = "no direct-death resolver is configured for this game session"
            raise RuleViolation(msg)
        state = self._engine.state
        with self._resolution_ledger().frame("death"):
            outcome = await profile(self, target, reason)
            if not isinstance(outcome, DirectDeathOutcome):
                msg = "direct-death profile must return a DirectDeathOutcome"
                raise RuleViolation(msg)
            if (outcome.target, outcome.reason) != (target, reason):
                msg = "direct-death outcome changed its target or reason"
                raise RuleViolation(msg)
            current = state.players.get(target)
            if current is None:
                msg = "direct-death outcome names an unknown target"
                raise RuleViolation(msg)
            if outcome.died == current.alive:
                msg = "direct-death outcome died flag disagrees with final alive state"
                raise RuleViolation(msg)
            from .context_profiles import settlement_is_closed

            if outcome.aborted_by_terminal and (
                not settlement_is_closed(self._engine) or outcome.died or not current.alive
            ):
                msg = (
                    "terminal-aborted direct-death outcome requires closed settlement "
                    "and a living target"
                )
                raise RuleViolation(msg)
            if not outcome.died and not outcome.aborted_by_terminal:
                msg = "an unrescuable direct-death outcome cannot survive"
                raise RuleViolation(msg)
            return outcome

    def _effective_damage_resolver(self) -> DamageResolver | None:
        from .context_profiles import current_profiles

        profiles = current_profiles(self._engine)
        return None if profiles is None else profiles.damage_resolver

    async def resolve_damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
        source_effect: CardEffectId | None = None,
    ) -> DamageOutcome:
        """Resolve one complete damage instance through the installed profile.

        Without an installed profile this uses the base domain damage
        settlement. Rule sets install a :class:`DamageResolver` so every caller
        — card slices and skill actions alike — gets the same primary
        modifiers, caps, prevention and follow-up semantics. ``source_effect``
        optionally identifies the card effect whose execution caused this
        damage so damage-prevented/finalized rule milestones can be correlated.
        """

        from .damage import DamageNature

        actual_nature = DamageNature.NORMAL if nature is None else nature
        resolver = self._effective_damage_resolver()
        if resolver is None:
            msg = "no damage resolver is configured for this game session"
            raise RuleViolation(msg)
        return await resolver(
            self,
            source,
            target,
            amount,
            nature=actual_nature,
            card=card,
            source_skill=source_skill,
            source_effect=source_effect,
        )

    async def apply_damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
        source_effect: CardEffectId | None = None,
    ) -> DamageOutcome:
        """Low-level base damage settlement bypassing any installed profile.

        Intended for rule infrastructure such as resolver follow-ups; ordinary
        card and skill code uses :meth:`resolve_damage` or ``damage()``.
        """

        from .damage import DamageNature, deal_damage

        return await deal_damage(
            self,
            source,
            target,
            amount,
            nature=DamageNature.NORMAL if nature is None else nature,
            card=card,
            source_skill=source_skill,
            source_effect=source_effect,
        )

    # -- decisions -------------------------------------------------------

    async def choose[T](
        self,
        player: PlayerId,
        choice: Choice[T],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> T:
        """Ask ``player`` to answer a declarative choice; validate via the engine."""

        self._ensure_open()
        attributed = self._bound_source_skill() if source_skill is None else source_skill
        answer: T = await self._engine.choose(
            player, choice, reason=reason, source_skill=attributed
        )
        return answer

    # -- card operations -------------------------------------------------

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
    ) -> BoundAction[tuple[CardId, ...]]:
        """Return a lazy atomic discard action; legality is checked when queried/executed."""

        self._ensure_open()
        from .actions import DiscardHandCards

        return DiscardHandCards(
            player=player,
            count=count,
            prompt=prompt,
            reason=reason,
            decision_reason=decision_reason,
            source_skill=source_skill,
            actor=actor,
            options_prompt=options_prompt,
        ).bind(self)

    # -- card-flow domain operations ------------------------------------

    def draw_with_recycle(
        self,
        player: PlayerId,
        count: int,
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> BoundAction[tuple[CardId, ...]]:
        """Return a lazy draw action with the fixture recycle policy."""

        self._ensure_open()
        from .actions import DrawCards

        return DrawCards(player=player, count=count, reason=reason, source_skill=source_skill).bind(
            self
        )

    def give_hand_cards(
        self,
        actor: PlayerId,
        recipient: PlayerId,
        cards: tuple[CardId, ...],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> BoundAction[tuple[CardId, ...]]:
        """Return a lazy atomic hand transfer between two living roles."""

        from .actions import GiveHandCards

        return GiveHandCards(
            actor=actor,
            recipient=recipient,
            cards=cards,
            reason=reason,
            source_skill=source_skill,
        ).bind(self)

    def legal_retarget_candidates(
        self,
        actor: PlayerId,
        card_use: CardUseId,
        *,
        within_attack_range: bool = False,
    ) -> tuple[PlayerId, ...]:
        """Pure query for legal replacement targets of an active card use."""

        from .actions import legal_retarget_candidates

        return legal_retarget_candidates(
            self,
            actor,
            card_use,
            within_attack_range=within_attack_range,
        )

    def transfer_card_target(
        self,
        actor: PlayerId,
        card_use: CardUseId,
        replacement: PlayerId,
        *,
        discard: CardId | None = None,
        within_attack_range: bool = False,
        message: str = "转移用牌目标",
        source_skill: SkillId | None = None,
    ) -> BoundAction[None]:
        """Return a lazy, live-revalidated target-transfer action."""

        from .actions import TransferCardTarget

        return TransferCardTarget(
            actor=actor,
            card_use=card_use,
            replacement=replacement,
            discard=discard,
            within_attack_range=within_attack_range,
            reason=message,
            source_skill=source_skill,
        ).bind(self)

    async def request_card(self, request: CardRequest) -> CommittedCard | None:
        """Ask one player for an optional matching held physical card response."""

        from .cardrequest import request_card

        return await request_card(self, request)

    def commit_card(
        self,
        player: PlayerId,
        name: str,
        materials: tuple[CardId, ...],
        *,
        operation: CardOperation | None = None,
        source_skill: SkillId | None = None,
        source_instance: int | None = None,
        source_equipment: CardId | None = None,
        reason: str = "commit logical card",
        on_commit: Callable[[], None] | None = None,
        view_as_context: ViewAsContext | None = None,
    ) -> BoundAction[CommittedCard]:
        """Return a lazy atomic commitment of physical or converted cards.

        ``operation`` defaults to :class:`CardOperation.USE`; passing another
        type is rejected by the immutable action's validation. Converted-card
        attribution is explicit here: a root or skill context does not infer
        it from who called. This keeps physical use distinct from conversion
        while still revalidating any supplied skill grant and provider offer.
        """

        from .cardplay import CardOperation, CommitCard

        selected = CardOperation.USE if operation is None else operation
        return CommitCard(
            player=player,
            name=name,
            materials=materials,
            operation=selected,
            source_skill=source_skill,
            source_instance=source_instance,
            source_equipment=source_equipment,
            reason=reason,
            on_commit=on_commit,
            _view_as_context=view_as_context,
        ).bind(self)

    def use_card(self, request: UseCardRequest) -> UseCardEffect:
        """Request one complete logical-card use from the selected rule packet.

        Base contexts carry no skill attribution; converted card requests must
        come through an active :class:`SkillContext`.
        """

        from .carduserequest import UseCardRequest as RequestType
        from .effects import UseCardEffect

        self._ensure_open()
        if not isinstance(request, RequestType):
            msg = "use_card needs a UseCardRequest"
            raise RuleViolation(msg)
        if (
            request.source_skill is not None
            or request.source_instance is not None
            or request.source_equipment is not None
            or request.generated_by is not None
        ):
            msg = "virtual card-use attribution requires an active skill invocation"
            raise RuleViolation(msg)
        return UseCardEffect(request, None, _origin=self._engine._effect_origin)

    def judge(
        self,
        player: PlayerId,
        *,
        reason: str,
        source_skill: SkillId | None = None,
        discard_result: bool = True,
    ) -> BoundAction[Card]:
        self._ensure_open()
        from .actions import Judge

        return Judge(
            player=player,
            reason=reason,
            source_skill=source_skill,
            discard_result=discard_result,
        ).bind(self)

    async def reveal_hand_card(
        self,
        player: PlayerId,
        card: CardId,
        *,
        reason: str,
        source_skill: SkillId | None = None,
        actor: PlayerId | None = None,
    ) -> Card:
        """Reveal one held hand card publicly without moving it."""

        from .actions import RevealHandCard

        return await RevealHandCard(
            actor=player if actor is None else actor,
            holder=player,
            card=card,
            reason=reason,
            source_skill=source_skill,
        ).bind(self)

    # -- combat domain operation ----------------------------------------

    def damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
    ) -> BoundAction[DamageOutcome]:
        self._ensure_open()
        from .actions import DealDamage
        from .damage import DamageNature

        return DealDamage(
            source=source,
            target=target,
            amount=amount,
            nature=DamageNature.NORMAL if nature is None else nature,
            card=card,
            source_skill=source_skill,
        ).bind(self)

    def recover_health(
        self,
        target: PlayerId,
        amount: int,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        card_name: str | None = None,
        purpose: ResponsePurpose | None = None,
        origin: HealthOrigin | None = None,
    ) -> BoundAction[RecoveryOutcome]:
        """Return a lazy bounded recovery action; legality is rechecked on execution."""

        self._ensure_open()
        from .actions import RecoverHealth

        return RecoverHealth(
            origin=origin,
            target=target,
            amount=amount,
            reason=reason,
            actor=actor,
            source_skill=source_skill,
            card_name=card_name,
            purpose=purpose,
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
        """Ask one explicit yes/no decision; this does not commit a skill use."""

        self._ensure_open()
        from sgs.contracts.choice import ChoiceOption, Options

        if not prompt.strip() or not accept_label.strip() or not decline_label.strip():
            msg = "confirm needs a prompt and two non-empty player-visible labels"
            raise RuleViolation(msg)
        if accept_label == decline_label:
            msg = "confirm labels must be distinguishable"
            raise RuleViolation(msg)
        answer: bool = await self.choose(
            player,
            Options(
                prompt,
                (ChoiceOption(accept_label, True), ChoiceOption(decline_label, False)),
            ),
            reason=reason,
            source_skill=source_skill,
        )
        return answer

    async def choose_one(
        self,
        player: PlayerId,
        prompt: str,
        *options: ActionOption[Any],
        reason: str = "choose_one",
        source_skill: SkillId | None = None,
        auto_single: bool = False,
    ) -> Any:
        """Offer only currently available domain actions, then execute the chosen one.

        Availability does not promise eventual effect. The selected action is
        revalidated before execution; cancelled/declined choices are explicit
        options supplied by the caller, not inferred by the engine.
        """

        self._ensure_open()
        from .actions import Action, ActionOption, BoundAction

        available: list[ActionOption[Any]] = []
        for item in options:
            if not isinstance(item, ActionOption) or not isinstance(
                item.action, (Action, BoundAction)
            ):
                msg = "choose_one accepts only ActionOption values built with option()"
                raise RuleViolation(msg)
            if isinstance(item.action, BoundAction):
                if item.action.context is not self:
                    msg = "an action bound to another execution scope cannot be offered here"
                    raise RuleViolation(msg)
                action = item.action
            else:
                action = item.action.bind(self)
            checked = ActionOption(item.label, action, item.detail)
            if action.available():
                available.append(checked)
        if not available:
            msg = f"no legal action is available for {prompt!r}"
            raise RuleViolation(msg)
        if auto_single and len(available) == 1:
            only = cast(BoundAction[Any], available[0].action)
            if not only.available():
                msg = f"the only action for {prompt!r} is no longer available"
                raise RuleViolation(msg)
            return await only.execute()
        items = tuple(
            ChoiceOption(
                item.label,
                item.action,
                item.detail,
                action=item.action.describe(),
            )
            for item in available
        )
        chosen = cast(
            BoundAction[Any],
            await self.choose(
                player,
                Options(prompt, items),
                reason=reason,
                source_skill=source_skill,
            ),
        )
        if not chosen.available():
            msg = f"chosen action for {prompt!r} is no longer available"
            raise RuleViolation(msg)
        return await chosen.execute()
