"""Typed identity for a logical-card use and its per-target effects.

A :class:`CardUse` records one player's use (使用) or play (打出) of a
:class:`LogicalCard` with its own stable identifier. A :class:`CardEffect` is
one pending effect of that use: normally a per-target effect, or a negation
effect such as 无懈可击's that opposes another pending effect. Effect-level
rules therefore act on effect identities instead of on a physical card, which
also covers converted or virtual cards and multi-target tricks whose effects
settle separately.

The per-runtime :class:`CardUseLedger` allocates deterministic identifiers and
tracks which effects are still pending. It is domain bookkeeping alongside
``GameState``, not a second copy of it: materials, zones, health and players
remain in the engine state, and closing an effect never moves cards.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING

from sgs.contracts.ids import (
    CardEffectId,
    CardId,
    CardUseId,
    EventId,
    PlayerId,
    ResolutionId,
    SkillId,
)
from sgs.effects import StopExecution
from sgs.engine.state import ZoneKind, ZoneRef

from .cardplay import (
    CardOperation,
    CommitAssistedCard,
    CommitCard,
    CommittedCard,
    LogicalCard,
    ViewAsContext,
    material_supplied_by,
)
from .errors import RuleViolation

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime

    from .context import RuleContext


CARD_USE_OPENED_EVENT = "card_use.opened"
# Semantic boundary after one card-use plan has finished resolving. Persistent
# rule effects scoped to a card use can terminate here without depending on the
# source edge's host-language scope or continued ownership of the source grant.
CARD_USE_CLOSED_EVENT = "card_use.closed"


@dataclass(frozen=True, slots=True)
class CardUse:
    """One logical-card use or play with its own identity and lifecycle.

    ``logical`` is the effective card and the exact materials it consumed;
    ``user`` is the committing player; ``targets`` are the chosen player
    targets in settlement order (empty when the use has no player target, as
    for a response 无懈可击). ``resolution`` identifies the containing
    :class:`~sgs.rules.domain.resolution.Resolution` frame when rule code
    opened one; causal parent links live on those frames.
    """

    id: CardUseId
    logical: LogicalCard
    user: PlayerId
    targets: tuple[PlayerId, ...] = ()
    resolution: ResolutionId | None = None
    turn_number: int = 0
    phase: str | None = None
    phase_instance: int = 0
    declared_name: str | None = None
    face_changed_by: str | None = None

    @property
    def history_name(self) -> str:
        """Already-used history is fixed before declaration-after conversions."""

        return self.declared_name or self.logical.name


@dataclass(frozen=True, slots=True)
class CardUseOpened:
    """Read-only fact for one formal card use that opened its settlement frame.

    The event fires once after the physical or generated logical card has been
    committed and its ``CardUse`` identity allocated, before target effects or
    nullification windows run. It covers formal USE (使用), not PLAY (打出).
    """

    card_use: CardUseId
    user: PlayerId
    name: str
    operation: CardOperation
    materials: tuple[CardId, ...]
    targets: tuple[PlayerId, ...]
    source_skill: SkillId | None = None
    source_instance: int | None = None
    source_equipment: CardId | None = None
    generated_by: str | None = None
    provided_by: PlayerId | None = None

    @classmethod
    def from_use(cls, use: CardUse) -> CardUseOpened:
        if not isinstance(use, CardUse):
            msg = "card-use opened fact needs a CardUse"
            raise TypeError(msg)
        logical = use.logical
        return cls(
            card_use=use.id,
            user=use.user,
            name=logical.name,
            operation=logical.operation,
            materials=logical.materials,
            targets=use.targets,
            source_skill=logical.source_skill,
            source_instance=logical.source_instance,
            source_equipment=logical.source_equipment,
            generated_by=logical.generated_by,
            provided_by=logical.provided_by,
        )

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "card_use": int(self.card_use),
            "user": int(self.user),
            "name": self.name,
            "operation": self.operation.value,
            "materials": [int(card) for card in self.materials],
            "targets": [int(player) for player in self.targets],
            "source_skill": None if self.source_skill is None else str(self.source_skill),
            "source_instance": self.source_instance,
            "generated_by": self.generated_by,
        }
        if self.source_equipment is not None:
            payload["source_equipment"] = int(self.source_equipment)
        if self.provided_by is not None:
            payload["provided_by"] = int(self.provided_by)
        return payload

    @classmethod
    def from_payload(cls, payload: dict[str, object]) -> CardUseOpened:
        def positive_int(key: str) -> int:
            value = payload.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                msg = f"card_use.opened has invalid {key!r}: {value!r}"
                raise RuleViolation(msg)
            return value

        def int_tuple(key: str) -> tuple[int, ...]:
            raw = payload.get(key)
            if not isinstance(raw, (list, tuple)) or any(
                isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in raw
            ):
                msg = f"card_use.opened has invalid {key!r}: {raw!r}"
                raise RuleViolation(msg)
            return tuple(raw)

        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            msg = f"card_use.opened has invalid 'name': {name!r}"
            raise RuleViolation(msg)
        raw_operation = payload.get("operation")
        if not isinstance(raw_operation, str):
            msg = f"card_use.opened has invalid 'operation': {raw_operation!r}"
            raise RuleViolation(msg)
        try:
            operation = CardOperation(raw_operation)
        except ValueError as error:
            msg = f"card_use.opened has unknown operation {raw_operation!r}"
            raise RuleViolation(msg) from error
        raw_skill = payload.get("source_skill")
        if raw_skill is not None and (not isinstance(raw_skill, str) or not raw_skill.strip()):
            msg = f"card_use.opened has invalid 'source_skill': {raw_skill!r}"
            raise RuleViolation(msg)
        raw_instance = payload.get("source_instance")
        if raw_instance is not None and (
            isinstance(raw_instance, bool) or not isinstance(raw_instance, int) or raw_instance < 0
        ):
            msg = f"card_use.opened has invalid 'source_instance': {raw_instance!r}"
            raise RuleViolation(msg)
        raw_equipment = payload.get("source_equipment")
        if raw_equipment is not None and (
            isinstance(raw_equipment, bool)
            or not isinstance(raw_equipment, int)
            or raw_equipment < 1
        ):
            msg = f"card_use.opened has invalid 'source_equipment': {raw_equipment!r}"
            raise RuleViolation(msg)
        raw_generated = payload.get("generated_by")
        if raw_generated is not None and (
            not isinstance(raw_generated, str) or not raw_generated.strip()
        ):
            msg = f"card_use.opened has invalid 'generated_by': {raw_generated!r}"
            raise RuleViolation(msg)
        materials = tuple(CardId(card) for card in int_tuple("materials"))
        targets = tuple(PlayerId(player) for player in int_tuple("targets"))
        skill = None if raw_skill is None else SkillId(raw_skill)
        if (skill is None) != (raw_instance is None):
            msg = "card_use.opened needs both source_skill and source_instance or neither"
            raise RuleViolation(msg)
        if raw_equipment is not None and (
            skill is not None or raw_instance is not None or raw_generated is not None
        ):
            msg = "card_use.opened cannot combine source_equipment with another virtual source"
            raise RuleViolation(msg)
        if raw_equipment is not None and not materials:
            msg = "card_use.opened source_equipment requires physical materials"
            raise RuleViolation(msg)
        if raw_generated is not None and (
            materials or skill is not None or raw_instance is not None
        ):
            msg = "generated card_use.opened cannot carry materials or skill attribution"
            raise RuleViolation(msg)
        raw_provider = payload.get("provided_by")
        if raw_provider is not None and (
            isinstance(raw_provider, bool) or not isinstance(raw_provider, int) or raw_provider <= 0
        ):
            msg = f"card_use.opened has invalid 'provided_by': {raw_provider!r}"
            raise RuleViolation(msg)
        return cls(
            card_use=CardUseId(positive_int("card_use")),
            user=PlayerId(positive_int("user")),
            name=name,
            operation=operation,
            materials=materials,
            targets=targets,
            source_skill=skill,
            source_instance=raw_instance,
            source_equipment=None if raw_equipment is None else CardId(raw_equipment),
            generated_by=raw_generated,
            provided_by=None if raw_provider is None else PlayerId(raw_provider),
        )


@dataclass(frozen=True, slots=True)
class CardEffect:
    """One pending card effect, including a delayed card with no current user.

    A normal card effect names the ``target`` player it applies to and its
    zero-based ``order`` among that use's targets. A negation effect (for
    example 无懈可击's) has no player target; it names the ``target_effect`` it
    opposes instead. Exactly one of ``target`` and ``target_effect`` is set.
    """

    id: CardEffectId
    use: CardUseId | None
    target: PlayerId | None = None
    order: int = 0
    target_effect: CardEffectId | None = None
    resolution: ResolutionId | None = None
    # A delayed effect has no current card user. The optional use is the
    # original placement, absent for a pre-existing judge-zone position.
    delayed: LogicalCard | None = None

    @property
    def current_use(self) -> CardUseId | None:
        return self.use if self.delayed is None else None


@dataclass(frozen=True, slots=True)
class CardTargetEntry:
    """One live target-list entry for a card use during pre-settlement.

    A character may correspond to more than one entry (for example when a
    transferred target duplicates an existing target). ``id`` therefore
    identifies the entry independently of the target player.
    """

    id: int
    target: PlayerId


@dataclass(frozen=True, slots=True)
class CardTargetWindow:
    """The currently open target-designation opportunity for one entry."""

    use: CardUseId
    entry: CardTargetEntry
    phase: str


class CardEffectStatus(StrEnum):
    """Lifecycle state of one opened card effect in the session ledger.

    ``PENDING`` means the effect can still participate in settlement (for
    example as a nullification target). ``SETTLED`` is normal close regardless
    of domain result such as nullification; ``TERMINATED`` is normal terminal
    absorption; ``ABORTED`` is failure or cancellation interruption.
    """

    PENDING = "pending"
    SETTLED = "settled"
    TERMINATED = "terminated"
    ABORTED = "aborted"


@dataclass(frozen=True, slots=True)
class CommitAuthorization:
    """One session-issued commit instance, before or after its one-shot use."""

    event_id: EventId
    operator: PlayerId
    user: PlayerId
    committed: CommittedCard
    runtime_token: object = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class VirtualUseAuthorization:
    """Traceable session record for one material-less generated virtual use."""

    use_id: CardUseId
    user: PlayerId
    generated_by: str
    logical: LogicalCard
    runtime_token: object = field(repr=False, compare=False)


class CardUseLedger:
    """Per-runtime allocator and pending-effect registry for card uses."""

    def __init__(
        self,
        *,
        owner_token: object | None = None,
        terminal_probe: Callable[[], bool] | None = None,
    ) -> None:
        self._owner_token = owner_token
        self._terminal_probe = terminal_probe
        self._next_use = 0
        self._next_effect = 0
        self._reserved: dict[tuple[CardUseId, int, PlayerId], CardEffectId] = {}
        self._uses: dict[CardUseId, CardUse] = {}
        self._effects: dict[CardEffectId, CardEffect] = {}
        self._effect_status: dict[CardEffectId, CardEffectStatus] = {}
        self._pending: set[CardEffectId] = set()
        self._commit_authorizations: dict[object, CommitAuthorization] = {}
        self._commit_event_tokens: dict[EventId, object] = {}
        self._committed_uses: dict[EventId, CardUseId] = {}
        self._virtual_use_authorizations: dict[CardUseId, VirtualUseAuthorization] = {}
        self._next_target_entry = 0
        self._target_lists: dict[CardUseId, tuple[CardTargetEntry, ...]] = {}
        self._active_target_windows: dict[CardUseId, CardTargetWindow] = {}

    def _require_ledger_owner(self, runtime_token: object) -> None:
        if self._owner_token is not None and runtime_token is not self._owner_token:
            msg = "card-use authorization ledger belongs to a different game session"
            raise RuleViolation(msg)

    def _authorized_commit(self, committed: CommittedCard) -> CommitAuthorization:
        if not isinstance(committed, CommittedCard):
            msg = "commit authorization requires a CommittedCard"
            raise TypeError(msg)
        token = committed._authorization_token
        try:
            authorization = self._commit_authorizations.get(token)
        except TypeError:
            authorization = None
        if authorization is None:
            if committed.event_id in self._commit_event_tokens:
                msg = (
                    f"committed card event {committed.event_id!r} does not carry this "
                    "game session's authorization instance"
                )
                raise RuleViolation(msg)
            msg = (
                f"committed card event {committed.event_id!r} is not authorized for "
                "this game session"
            )
            raise RuleViolation(msg)
        if authorization.runtime_token is not self._owner_token:
            msg = "commit authorization belongs to a different game session"
            raise RuleViolation(msg)
        if authorization.committed != committed:
            msg = "committed card record does not match its authorized commit instance"
            raise RuleViolation(msg)
        return authorization

    def issue_commit_authorization(
        self,
        committed: CommittedCard,
        *,
        operator: PlayerId,
        action: CommitCard | CommitAssistedCard,
        runtime_token: object,
    ) -> object:
        """Bind one interpreter-executed CommitCard result to this game session."""

        self._require_ledger_owner(runtime_token)
        if not isinstance(committed, CommittedCard) or not isinstance(
            action, (CommitCard, CommitAssistedCard)
        ):
            msg = "commit authorization needs a CommitCard action and CommittedCard result"
            raise TypeError(msg)
        direct = isinstance(action, CommitCard)
        user = action.player if direct else action.user
        action_operator = action.player if direct else action.provider
        if action_operator != operator:
            msg = "commit operator must match the CommitCard actor"
            raise RuleViolation(msg)
        if committed.event_id in self._commit_event_tokens:
            msg = f"commit event {committed.event_id!r} is already authorized"
            raise RuleViolation(msg)
        if tuple(move.card for move in committed.moves) != action.materials:
            msg = "committed card moves do not match the declared materials"
            raise RuleViolation(msg)
        if any(not material_supplied_by(move, operator) for move in committed.moves):
            msg = "committed card materials must originate from the committing player"
            raise RuleViolation(msg)
        if any(move.to_zone != ZoneRef(ZoneKind.PROCESSING) for move in committed.moves):
            msg = "committed card materials must be moved to processing"
            raise RuleViolation(msg)
        logical = committed.logical
        if (
            logical.name,
            logical.operation,
            logical.materials,
            logical.source_skill,
            logical.source_instance,
            logical.source_equipment,
            logical.provided_by,
        ) != (
            action.name,
            action.operation,
            action.materials,
            action.source_skill,
            action.source_instance,
            action.source_equipment,
            None if direct else action.provider,
        ):
            msg = "committed card logical identity does not match the CommitCard action"
            raise RuleViolation(msg)
        hook_applied = action.on_commit is not None if direct else False
        if committed.commit_hook_applied != hook_applied:
            msg = "committed card hook state does not match the CommitCard action"
            raise RuleViolation(msg)
        token = object()
        authorization = CommitAuthorization(
            committed.event_id,
            operator,
            user,
            committed,
            runtime_token,
        )
        self._commit_event_tokens[committed.event_id] = token
        self._commit_authorizations[token] = authorization
        return token

    def require_commit_authorization(
        self,
        committed: CommittedCard,
        *,
        user: PlayerId,
        runtime_token: object,
    ) -> CommitAuthorization:
        """Validate game, record instance, operator, hook state, and one-shot use."""

        self._require_ledger_owner(runtime_token)
        authorization = self._authorized_commit(committed)
        if authorization.user != user:
            msg = (
                f"committed card event {committed.event_id!r} belongs to player "
                f"{authorization.user}, not {user}"
            )
            raise RuleViolation(msg)
        if committed.event_id in self._committed_uses:
            msg = f"committed card event {committed.event_id!r} already has a CardUse"
            raise RuleViolation(msg)
        if committed.commit_hook_applied:
            msg = "committed card already applied a rule commit hook and cannot be used again"
            raise RuleViolation(msg)
        return authorization

    def open_use(
        self,
        logical: LogicalCard,
        user: PlayerId,
        *,
        targets: tuple[PlayerId, ...] = (),
        resolution: ResolutionId | None = None,
        turn_number: int = 0,
        phase: str | None = None,
        phase_instance: int = 0,
    ) -> CardUse:
        """Record one use of a committed logical card and return its identity."""

        if not isinstance(logical, LogicalCard):
            msg = "a card use needs a LogicalCard"
            raise TypeError(msg)
        if not isinstance(user, int) or isinstance(user, bool):
            msg = f"invalid card-use player {user!r}"
            raise ValueError(msg)
        if not isinstance(targets, tuple) or any(
            not isinstance(target, int) or isinstance(target, bool) for target in targets
        ):
            msg = "card-use targets must be a tuple of player ids"
            raise ValueError(msg)
        if resolution is not None and (
            not isinstance(resolution, int) or isinstance(resolution, bool) or resolution < 1
        ):
            msg = f"invalid card-use resolution {resolution!r}"
            raise ValueError(msg)
        if isinstance(turn_number, bool) or not isinstance(turn_number, int) or turn_number < 0:
            msg = f"invalid card-use turn number {turn_number!r}"
            raise ValueError(msg)
        if phase is not None and (not isinstance(phase, str) or not phase.strip()):
            msg = f"invalid card-use phase {phase!r}"
            raise ValueError(msg)
        if (
            isinstance(phase_instance, bool)
            or not isinstance(phase_instance, int)
            or phase_instance < 0
        ):
            msg = f"invalid card-use phase instance {phase_instance!r}"
            raise ValueError(msg)
        self._next_use += 1
        use = CardUse(
            CardUseId(self._next_use),
            logical,
            user,
            targets,
            resolution,
            turn_number,
            phase,
            phase_instance,
        )
        self._uses[use.id] = use
        self._target_lists[use.id] = tuple(self._new_target_entry(target) for target in targets)
        return use

    def _new_target_entry(self, target: PlayerId) -> CardTargetEntry:
        self._next_target_entry += 1
        return CardTargetEntry(self._next_target_entry, target)

    def target_entries(self, use_id: CardUseId) -> tuple[CardTargetEntry, ...]:
        """Return the current ordered target list for one use."""

        try:
            return self._target_lists[use_id]
        except KeyError:
            msg = f"unknown card use {use_id!r}"
            raise ValueError(msg) from None

    def current_targets(self, use_id: CardUseId) -> tuple[PlayerId, ...]:
        """Return the current target players in settlement order."""

        return tuple(entry.target for entry in self.target_entries(use_id))

    def replace_target(
        self,
        use: CardUse,
        entry_id: int,
        replacement: PlayerId,
        *,
        order: tuple[PlayerId, ...],
    ) -> CardTargetEntry:
        """Replace one live target entry in place, then stable-sort all entries.

        The old entry is removed and a fresh entry identity is created for the
        replacement so later target windows can be processed as a new target.
        Stable sorting by ``order`` preserves the relative order of duplicate
        target characters, matching the historical target-list examples.
        """

        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise RuleViolation(msg)
        entries = self._target_lists.get(use.id)
        if entries is None:
            msg = f"card use {use.id!r} has no live target list"
            raise RuleViolation(msg)
        index = next((i for i, entry in enumerate(entries) if entry.id == entry_id), None)
        if index is None:
            msg = f"target entry {entry_id!r} is not live in card use {use.id!r}"
            raise RuleViolation(msg)
        if not isinstance(replacement, int) or isinstance(replacement, bool):
            msg = f"invalid replacement target {replacement!r}"
            raise RuleViolation(msg)
        ranks = {player: offset for offset, player in enumerate(order)}
        fallback = len(order)
        new_entry = self._new_target_entry(replacement)
        updated = (
            *entries[:index],
            new_entry,
            *entries[index + 1 :],
        )
        sorted_entries = tuple(sorted(updated, key=lambda entry: ranks.get(entry.target, fallback)))
        self._target_lists[use.id] = sorted_entries
        return new_entry

    @contextmanager
    def target_window(
        self, use: CardUse, entry: CardTargetEntry, *, phase: str
    ) -> Generator[CardTargetWindow, None, None]:
        """Mark one target entry as the currently open designation window."""

        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise RuleViolation(msg)
        if entry not in self._target_lists.get(use.id, ()):
            msg = f"target entry {entry.id!r} is not live in card use {use.id!r}"
            raise RuleViolation(msg)
        if use.id in self._active_target_windows:
            msg = f"card use {use.id!r} already has an open target window"
            raise RuleViolation(msg)
        window = CardTargetWindow(use.id, entry, phase)
        self._active_target_windows[use.id] = window
        try:
            yield window
        finally:
            if self._active_target_windows.get(use.id) == window:
                del self._active_target_windows[use.id]

    def active_target_window(self, use_id: CardUseId) -> CardTargetWindow:
        """Return the open target-designation window for ``use_id``."""

        try:
            return self._active_target_windows[use_id]
        except KeyError:
            msg = f"card use {use_id!r} has no open target-designation window"
            raise RuleViolation(msg) from None

    def uses_in_phase(
        self,
        *,
        player: PlayerId,
        turn_number: int,
        phase: str,
        names: tuple[str, ...] | None = None,
        operation: CardOperation | None = None,
        phase_instance: int | None = None,
    ) -> tuple[CardUse, ...]:
        """Return recorded uses/plays by ``player`` in one concrete turn phase."""

        return tuple(
            use
            for use in self._uses.values()
            if use.user == player
            and use.turn_number == turn_number
            and use.phase == phase
            and (phase_instance is None or use.phase_instance == phase_instance)
            and (names is None or use.history_name in names)
            and (operation is None or use.logical.operation is operation)
        )

    def reserve_target_effect(self, use: CardUse, order: int) -> CardEffectId:
        """Identify a future target effect without opening a pending response window.

        Tickets belong to entries, not players. A target transfer may leave
        several distinct entries for the same player in the final list.
        """

        if self._uses.get(use.id) != use:
            msg = "target effect needs a registered use"
            raise ValueError(msg)
        targets = self.current_targets(use.id)
        if isinstance(order, bool) or not isinstance(order, int) or not 0 <= order < len(targets):
            msg = "target effect needs a current entry"
            raise ValueError(msg)
        key = (use.id, order, targets[order])
        if key not in self._reserved:
            self._next_effect += 1
            self._reserved[key] = CardEffectId(self._next_effect)
        return self._reserved[key]

    def open_effect(
        self,
        use: CardUse | None,
        *,
        delayed: LogicalCard | None = None,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
        resolution: ResolutionId | None = None,
    ) -> CardEffect:
        """Open one pending effect of ``use``.

        A normal effect targets a player with a non-negative ``order``. A
        negation effect instead names another currently pending ``target_effect``
        and has no player target.
        """

        if use is None and delayed is None:
            raise ValueError("an effect requires a registered use or a delayed logical card")
        if use is not None and self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise ValueError(msg)
        if delayed is not None and (
            target is None
            or not isinstance(delayed, LogicalCard)
            or delayed.operation is not CardOperation.USE
            or len(delayed.materials) != 1
            or (use is not None and use.logical != delayed)
        ):
            raise ValueError("delayed effect needs a target and matching placement")
        if (target is None) == (target_effect is None):
            msg = "a card effect needs exactly one of player target or target effect"
            raise ValueError(msg)
        if target is not None and (not isinstance(target, int) or isinstance(target, bool)):
            msg = f"invalid card-effect target {target!r}"
            raise ValueError(msg)
        if isinstance(order, bool) or not isinstance(order, int) or order < 0:
            msg = f"invalid card-effect order {order!r}"
            raise ValueError(msg)
        if target_effect is not None and target_effect not in self._pending:
            msg = f"target effect {target_effect!r} is not pending in this ledger"
            raise ValueError(msg)
        if resolution is not None and (
            not isinstance(resolution, int) or isinstance(resolution, bool) or resolution < 1
        ):
            msg = f"invalid card-effect resolution {resolution!r}"
            raise ValueError(msg)
        reserved = (
            None
            if target is None or use is None or delayed is not None
            else self._reserved.pop((use.id, order, target), None)
        )
        if reserved is None:
            self._next_effect += 1
            reserved = CardEffectId(self._next_effect)
        effect = CardEffect(
            reserved,
            use.id if use is not None else None,
            target,
            order,
            target_effect,
            resolution,
            delayed,
        )
        self._effects[effect.id] = effect
        self._effect_status[effect.id] = CardEffectStatus.PENDING
        self._pending.add(effect.id)
        return effect

    def close_effect(
        self,
        effect: CardEffect,
        *,
        status: CardEffectStatus = CardEffectStatus.SETTLED,
    ) -> None:
        """Close one pending effect with its honest lifecycle outcome."""

        if effect.id not in self._pending or self._effects.get(effect.id) != effect:
            msg = f"card effect {effect.id!r} is not pending in this ledger"
            raise ValueError(msg)
        if not isinstance(status, CardEffectStatus) or status is CardEffectStatus.PENDING:
            msg = f"invalid card-effect close status {status!r}"
            raise ValueError(msg)
        self._pending.discard(effect.id)
        self._effect_status[effect.id] = status

    @contextmanager
    def effect_scope(
        self,
        use: CardUse | None,
        *,
        delayed: LogicalCard | None = None,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
        resolution: ResolutionId | None = None,
    ) -> Generator[CardEffect, None, None]:
        """Open one effect and close it with normal/terminal/abort lifecycle."""

        effect = self.open_effect(
            use,
            delayed=delayed,
            target=target,
            order=order,
            target_effect=target_effect,
            resolution=resolution,
        )
        try:
            yield effect
        except BaseException as error:
            if self.is_pending(effect):
                status = (
                    CardEffectStatus.TERMINATED
                    if isinstance(error, StopExecution)
                    or (self._terminal_probe is not None and self._terminal_probe())
                    else CardEffectStatus.ABORTED
                )
                self.close_effect(effect, status=status)
            raise
        else:
            self.close_effect(effect, status=CardEffectStatus.SETTLED)

    def bind_commit(self, committed: CommittedCard, use: CardUse) -> None:
        """Associate one authorized commit with its sole CardUse identity."""

        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise RuleViolation(msg)
        if committed.event_id in self._committed_uses:
            msg = f"committed card event {committed.event_id!r} already has a CardUse"
            raise RuleViolation(msg)
        authorization = self._authorized_commit(committed)
        if committed.declared_target is not None and use.targets != (committed.declared_target,):
            raise RuleViolation("card use differs from the declared target")
        if authorization.user != use.user:
            msg = (
                f"committed card event {committed.event_id!r} belongs to player "
                f"{authorization.user}, not {use.user}"
            )
            raise RuleViolation(msg)
        if use.logical != committed.logical:
            msg = "card use logical identity does not match its committed card"
            raise RuleViolation(msg)
        self._committed_uses[committed.event_id] = use.id

    def _change_declared_face(
        self, settlement: CardUseSettlement, name: str, *, source: str
    ) -> None:
        """Trusted declaration edge. Preserve the paid record and its history name."""

        use = settlement.use
        if (
            not name.strip()
            or not source.strip()
            or settlement.context.card_uses is not self
            or self.use_for_commit(settlement.committed.event_id) is not use
            or use.logical.operation is not CardOperation.USE
            or use.logical != settlement.committed.logical
            or settlement.effects
            or use.declared_name is not None
            or use.resolution is None
            or not settlement.context.resolutions.is_active(use.resolution)
        ):
            msg = "effective face needs a live, unmodified committed declaration"
            raise RuleViolation(msg)
        logical = replace(
            use.logical, name=name, effective_face=replace(use.logical.face, name=name)
        )
        updated = replace(
            use, logical=logical, declared_name=use.logical.name, face_changed_by=source
        )
        self._uses[use.id] = updated
        settlement.use = updated

    def active_materials(self, frames: frozenset[ResolutionId]) -> frozenset[CardId]:
        """Physical materials bound to paid uses on the live resolution stack."""

        return frozenset(
            card
            for identity in self._committed_uses.values()
            if (use := self._uses[identity]).resolution in frames
            for card in use.logical.materials
        )

    def has_commit_use(self, event_id: EventId) -> bool:
        """Whether a committed-card event has already entered a CardUse."""

        return event_id in self._committed_uses

    def use_for_commit(self, event_id: EventId) -> CardUse | None:
        """Return the one CardUse associated with a commitment, when opened."""

        use_id = self._committed_uses.get(event_id)
        return None if use_id is None else self._uses[use_id]

    def authorize_generated_use(
        self,
        use: CardUse,
        *,
        runtime_token: object,
    ) -> VirtualUseAuthorization:
        """Record traceable session authorization for a generated virtual use."""

        self._require_ledger_owner(runtime_token)
        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise RuleViolation(msg)
        if use.logical.generated_by is None or use.logical.materials:
            msg = "a generated virtual use needs generated_by and no physical materials"
            raise RuleViolation(msg)
        if use.id in self._virtual_use_authorizations:
            msg = f"virtual use {use.id!r} is already authorized"
            raise RuleViolation(msg)
        authorization = VirtualUseAuthorization(
            use.id,
            use.user,
            use.logical.generated_by,
            use.logical,
            runtime_token,
        )
        self._virtual_use_authorizations[use.id] = authorization
        return authorization

    def generated_use_authorization(self, use_id: CardUseId) -> VirtualUseAuthorization:
        try:
            return self._virtual_use_authorizations[use_id]
        except KeyError:
            msg = f"virtual use {use_id!r} has no generated-use authorization"
            raise ValueError(msg) from None

    def is_pending(self, effect: CardEffect) -> bool:
        return (
            effect.id in self._pending
            and self._effects.get(effect.id) == effect
            and self._effect_status.get(effect.id) is CardEffectStatus.PENDING
        )

    def effect_status(self, effect: CardEffect) -> CardEffectStatus:
        if self._effects.get(effect.id) != effect:
            msg = f"card effect {effect.id!r} is not registered in this ledger"
            raise ValueError(msg)
        return self._effect_status[effect.id]

    def effect_card(self, effect: CardEffect) -> LogicalCard:
        if self._effects.get(effect.id) != effect:
            raise ValueError("unknown card effect")
        if effect.delayed is not None:
            return effect.delayed
        return self.use(effect.use).logical

    def use(self, use_id: CardUseId | None) -> CardUse:
        if use_id is None:
            raise ValueError("card effect has no originating use")
        try:
            return self._uses[use_id]
        except KeyError:
            msg = f"unknown card use {use_id!r}"
            raise ValueError(msg) from None

    def effect(self, effect_id: CardEffectId) -> CardEffect:
        try:
            return self._effects[effect_id]
        except KeyError:
            msg = f"unknown card effect {effect_id!r}"
            raise ValueError(msg) from None


def card_use_ledger(runtime: GameRuntime) -> CardUseLedger:
    """Return the card-use ledger owned by the runtime's explicit session."""

    from .session import get_session

    return get_session(runtime).card_uses


@dataclass(slots=True)
class CardUseSettlement:
    """One committed use/play opened inside its ``card_use`` resolution frame.

    The executor opens the resolution frame and registers the ``CardUse``
    identity *before* the shared ``CommitCard`` kernel moves materials and
    dispatches ``cards_moved``/``card_committed``, so both the identity and the
    causal frame already exist when commit windows run. ``effects`` collects
    the per-target ``CardEffect`` identities opened through :meth:`effect`.
    """

    context: RuleContext
    committed: CommittedCard
    use: CardUse
    effects: list[CardEffect] = field(default_factory=list)

    @property
    def targets(self) -> tuple[PlayerId, ...]:
        """Current target characters after any pre-settlement redistribution."""

        return self.context._card_uses_ledger().current_targets(self.use.id)

    @contextmanager
    def effect(
        self,
        *,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
    ) -> Generator[CardEffect, None, None]:
        """Open a pending effect under a nested ``card_effect`` frame.

        The effect is appended to :attr:`effects` and closed when the block
        exits normally, before the frame itself closes. An exception unwinds
        the frame but leaves the effect pending, matching the existing rule
        code behavior for failed settlement attempts.
        """

        ledger = self.context._card_uses_ledger()
        with (
            self.context._resolution_ledger().frame("card_effect") as frame,
            ledger.effect_scope(
                self.use,
                target=target,
                order=order,
                target_effect=target_effect,
                resolution=frame.id,
            ) as effect,
        ):
            self.effects.append(effect)
            yield effect


@dataclass(slots=True)
class GeneratedCardUseSettlement:
    """One material-less generated use opened inside its ``card_use`` frame."""

    context: RuleContext
    use: CardUse
    effects: list[CardEffect] = field(default_factory=list)

    @property
    def targets(self) -> tuple[PlayerId, ...]:
        """Current target characters after any pre-settlement redistribution."""

        return self.context._card_uses_ledger().current_targets(self.use.id)

    @contextmanager
    def effect(
        self,
        *,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
    ) -> Generator[CardEffect, None, None]:
        """Open a pending effect under a nested ``card_effect`` frame."""

        ledger = self.context._card_uses_ledger()
        with (
            self.context._resolution_ledger().frame("card_effect") as frame,
            ledger.effect_scope(
                self.use,
                target=target,
                order=order,
                target_effect=target_effect,
                resolution=frame.id,
            ) as effect,
        ):
            self.effects.append(effect)
            yield effect


@contextmanager
def open_committed_use(
    ctx: RuleContext,
    committed: CommittedCard,
    user: PlayerId,
    *,
    targets: tuple[PlayerId, ...] = (),
    ignore_use_limit: bool = False,
) -> Generator[CardUseSettlement, None, None]:
    """Open a ``card_use`` frame and identity for an already committed card.

    Response ``PLAY``/``USE`` commitments and forced Slash uses are committed
    by earlier request code; this helper still gives them one standard frame
    and identity lifecycle with optional nested effects. The caller moves the
    committed materials to their final destination inside the block.
    """

    ledger = ctx._card_uses_ledger()
    runtime_token = ctx._engine._effect_origin
    ledger.require_commit_authorization(
        committed,
        user=user,
        runtime_token=runtime_token,
    )
    if committed.declared_target is not None and targets != (committed.declared_target,):
        raise RuleViolation("card use differs from the declared target")
    if not ignore_use_limit and ctx.card_use_limit_reached(
        user,
        committed.logical.name,
        committed.logical.operation,
    ):
        msg = (
            f"{committed.logical.name} exceeds the active per-card-name use limit "
            "in this play phase"
        )
        raise RuleViolation(msg)
    with ctx._resolution_ledger().frame("card_use") as frame:
        use = ledger.open_use(
            committed.logical,
            user,
            targets=targets,
            resolution=frame.id,
            turn_number=ctx._engine.state.turn_number,
            phase=ctx._engine.state.current_phase,
            phase_instance=ctx._engine.phase_instance,
        )
        ledger.bind_commit(committed, use)
        yield CardUseSettlement(ctx, committed, use)


@contextmanager
def open_virtual_use(
    ctx: RuleContext,
    logical: LogicalCard,
    user: PlayerId,
    *,
    targets: tuple[PlayerId, ...] = (),
    ignore_use_limit: bool = False,
) -> Generator[CardUse, None, None]:
    """Open a ``card_use`` frame and return the generated virtual ``CardUse``."""

    if logical.generated_by is None or logical.materials:
        msg = "a virtual generated use needs generated_by and no physical materials"
        raise ValueError(msg)
    if not ignore_use_limit and ctx.card_use_limit_reached(
        user,
        logical.name,
        logical.operation,
    ):
        msg = f"{logical.name} exceeds the active per-card-name use limit in this play phase"
        raise RuleViolation(msg)
    ledger = ctx._card_uses_ledger()
    with ctx._resolution_ledger().frame("card_use") as frame:
        use = ledger.open_use(
            logical,
            user,
            targets=targets,
            resolution=frame.id,
            turn_number=ctx._engine.state.turn_number,
            phase=ctx._engine.state.current_phase,
            phase_instance=ctx._engine.phase_instance,
        )
        ledger.authorize_generated_use(
            use,
            runtime_token=ctx._engine._effect_origin,
        )
        yield use


@contextmanager
def open_generated_card_use(
    ctx: RuleContext,
    logical: LogicalCard,
    user: PlayerId,
    *,
    targets: tuple[PlayerId, ...] = (),
    ignore_use_limit: bool = False,
) -> Generator[GeneratedCardUseSettlement, None, None]:
    """Open a material-less generated use inside its settlement frame."""

    with open_virtual_use(
        ctx,
        logical,
        user,
        targets=targets,
        ignore_use_limit=ignore_use_limit,
    ) as use:
        yield GeneratedCardUseSettlement(ctx, use)


@asynccontextmanager
async def settle_card_use(
    ctx: RuleContext,
    *,
    player: PlayerId,
    name: str,
    materials: tuple[CardId, ...],
    targets: tuple[PlayerId, ...] = (),
    operation: CardOperation = CardOperation.USE,
    source_skill: SkillId | None = None,
    source_instance: int | None = None,
    source_equipment: CardId | None = None,
    reason: str,
    commit_reason: str | None = None,
    on_commit: Callable[[], None] | None = None,
    view_as_context: ViewAsContext | None = None,
    ignore_use_limit: bool = False,
) -> AsyncGenerator[CardUseSettlement]:
    """Commit one logical card inside an already-open ``card_use`` frame.

    Legality is prechecked before any frame or identity exists, so a rejected
    commit leaves neither trace records nor a ledger entry. Once valid, the
    ``card_use`` resolution frame and ``CardUse`` identity are opened first,
    then the shared :class:`CommitCard` kernel performs material validation,
    moves cards, runs the commit-point hook and dispatches the public commit
    events. Callers settle effects through :meth:`CardUseSettlement.effect` and
    move the committed card to its final destination before leaving the block.
    """

    action = CommitCard(
        player=player,
        name=name,
        materials=materials,
        operation=operation,
        source_skill=source_skill,
        source_instance=source_instance,
        source_equipment=source_equipment,
        reason=reason if commit_reason is None else commit_reason,
        _view_as_context=view_as_context,
    )
    logical = action.preview(ctx)
    if not ignore_use_limit and ctx.card_use_limit_reached(player, name, operation):
        msg = f"{name} exceeds the active per-card-name use limit in this play phase"
        raise RuleViolation(msg)
    ledger = ctx._card_uses_ledger()
    with ctx._resolution_ledger().frame("card_use") as frame:
        use = ledger.open_use(
            logical,
            player,
            targets=targets,
            resolution=frame.id,
            turn_number=ctx._engine.state.turn_number,
            phase=ctx._engine.state.current_phase,
            phase_instance=ctx._engine.phase_instance,
        )
        committed = await ctx.commit_card(
            player,
            name,
            materials,
            operation=operation,
            source_skill=source_skill,
            source_instance=source_instance,
            source_equipment=source_equipment,
            reason=reason if commit_reason is None else commit_reason,
            on_commit=on_commit,
            view_as_context=view_as_context,
        )
        ledger.bind_commit(committed, use)
        if committed.logical != logical:
            msg = "card commitment produced a different logical card"
            raise ValueError(msg)
        yield CardUseSettlement(ctx, committed, use)


async def notify_card_use_opened(ctx: RuleContext, use: CardUse) -> CardUseOpened | None:
    """Publish one formal USE after its frame opens and before effects resolve."""

    if use.logical.operation is not CardOperation.USE:
        return None
    opened = CardUseOpened.from_use(use)
    engine = ctx._engine
    user_name = engine.state.players[use.user].name
    materials = use.logical.materials
    payload = opened.to_payload()
    if use.declared_name is not None:
        payload["declared_name"] = use.declared_name
        payload["changed_by"] = use.face_changed_by
    await engine.dispatch(
        CARD_USE_OPENED_EVENT,
        actor=use.user,
        targets=use.targets,
        source_card=materials[0] if len(materials) == 1 else None,
        source_skill=use.logical.source_skill,
        summary=f"{user_name} uses {use.logical.name}",
        payload=payload,
    )
    return opened


__all__ = [
    "CARD_USE_CLOSED_EVENT",
    "CARD_USE_OPENED_EVENT",
    "CardEffect",
    "CardEffectStatus",
    "CardUse",
    "CardUseLedger",
    "CardUseOpened",
    "CardUseSettlement",
    "CommitAuthorization",
    "GeneratedCardUseSettlement",
    "VirtualUseAuthorization",
    "card_use_ledger",
    "notify_card_use_opened",
    "open_committed_use",
    "open_generated_card_use",
    "open_virtual_use",
    "settle_card_use",
]
