"""Explicit per-game domain session: immutable profile and owned ledgers.

The engine runtime owns mutable rules state and trace recording; this session
owns the selected domain profile and the stateful domain bookkeeping for one
game. Production composition installs it once before the first driver runs.
All contexts, interpreters and hand-written rule implementations resolve the
same session; no context constructor mutates or replaces runtime profiles.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sgs.contracts.ids import CardId, InvocationId, PlayerId
from sgs.engine.state import CardMove, ZoneKind, ZoneRef

from .carduse import CardUseLedger
from .resolution import ResolutionLedger
from .ruleeffects import (
    CapabilityCategory,
    ExpireSkillGrant,
    RuleEffect,
    RuleEffectAction,
    RuleEffectLedger,
)

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime, PostMoveHook

    from .context_profiles import ContextProfiles


@dataclass(frozen=True, slots=True)
class PrivateCardView:
    """One card physically in processing whose face only ``owner`` may observe."""

    owner: PlayerId
    invocation_id: InvocationId


@dataclass(slots=True)
class RuleSession:
    """The one domain session belonging to a game runtime."""

    runtime: GameRuntime
    profile: ContextProfiles
    card_uses: CardUseLedger
    resolutions: ResolutionLedger
    rule_effects: RuleEffectLedger
    mode_state: object | None
    _hook_keys: set[str]
    private_cards: dict[CardId, PrivateCardView]

    def __init__(self, runtime: GameRuntime, profile: ContextProfiles) -> None:
        self.runtime = runtime
        self.profile = profile
        self.card_uses = CardUseLedger(
            owner_token=runtime._effect_origin,
            terminal_probe=lambda: runtime.terminal is not None,
        )
        self.resolutions = ResolutionLedger(
            lambda resolution, action, outcome: runtime.record_resolution_frame(
                resolution.id, resolution.kind, resolution.parent, action, outcome
            ),
            terminal_probe=lambda: runtime.terminal is not None,
        )

        def observe_rule_effect(effect: RuleEffect, action: RuleEffectAction) -> None:
            category = getattr(effect.modifier, "category", None)
            category_value = category.value if isinstance(category, CapabilityCategory) else None
            runtime.record_rule_effect(
                effect.id,
                str(effect.source),
                effect.subject,
                effect.modifier.kind,
                category_value,
                effect.correlation_use,
                effect.correlation_effect,
                action,
            )
            if (
                action == "revoked"
                and isinstance(effect.modifier, ExpireSkillGrant)
                and runtime.terminal is None
            ):
                grant = runtime.state.grant_of(effect.subject, effect.modifier.instance)
                if grant is not None and grant.skill == effect.modifier.skill:
                    runtime.revoke_skill(
                        effect.subject,
                        effect.modifier.instance,
                        reason="temporary skill grant expired",
                    )

        self.rule_effects = RuleEffectLedger(
            observe_rule_effect,
            authority=runtime._authority,
        )
        self.mode_state = None
        self._hook_keys = set()
        self.private_cards = {}

    def attach_mode_state(self, state: object) -> None:
        """Attach the selected rule set's mutable state once per session."""

        if self.mode_state is None:
            self.mode_state = state
            return
        if self.mode_state is not state:
            msg = "a rule session cannot replace its mode state after installation"
            raise RuntimeError(msg)

    def ensure_post_move_hook(self, key: str, hook: PostMoveHook) -> None:
        """Register one host hook once per session using a stable key."""

        if not isinstance(key, str) or not key.strip():
            msg = "post-move hook key must be a non-empty string"
            raise ValueError(msg)
        if key in self._hook_keys:
            return
        self.runtime.add_post_move_hook(hook)
        self._hook_keys.add(key)

    def mark_private_card(
        self, card: CardId, *, owner: PlayerId, invocation_id: InvocationId
    ) -> None:
        """Bind the private face view of one processing-zone card."""

        existing = self.private_cards.get(card)
        if existing is not None and existing != PrivateCardView(owner, invocation_id):
            msg = f"card {card} already has a different private observer"
            raise ValueError(msg)
        self.private_cards[card] = PrivateCardView(owner, invocation_id)

    def release_private_cards(self, cards: tuple[CardId, ...]) -> None:
        for card in cards:
            self.private_cards.pop(card, None)


def private_card_view(runtime: GameRuntime, card: CardId) -> PrivateCardView | None:
    """Return the installed session's private face view for ``card``, if any."""

    session = getattr(runtime, "domain_session", None)
    if not isinstance(session, RuleSession) or session.runtime is not runtime:
        return None
    return session.private_cards.get(card)


def private_card_owner(runtime: GameRuntime, card: CardId) -> PlayerId | None:
    """Return the player allowed to see one privately viewed card, if any."""

    view = private_card_view(runtime, card)
    return None if view is None else view.owner


async def _release_private_cards_after_move(
    session: RuleSession, moves: tuple[CardMove, ...], _to: ZoneRef
) -> None:
    for move in moves:
        if move.from_zone.kind is ZoneKind.PROCESSING and move.from_zone != move.to_zone:
            session.private_cards.pop(move.card, None)


def ensure_session(runtime: GameRuntime, profile: ContextProfiles) -> RuleSession:
    """Create the session or verify an identical existing configuration."""

    existing = runtime.domain_session
    if existing is not None:
        if not isinstance(existing, RuleSession):
            msg = "runtime carries a non-domain session"
            raise TypeError(msg)
        if existing.runtime is not runtime:
            msg = "rule session belongs to a different runtime"
            raise ValueError(msg)
        if existing.profile != profile:
            msg = "rule profile cannot be changed after the game session is installed"
            raise ValueError(msg)
        return existing
    session = RuleSession(runtime, profile)
    runtime.bind_session(session)
    runtime.add_post_move_hook(
        lambda moves, to: _release_private_cards_after_move(session, moves, to)
    )
    return session


def get_session(runtime: GameRuntime) -> RuleSession:
    session = runtime.domain_session
    if not isinstance(session, RuleSession) or session.runtime is not runtime:
        msg = "this game has no installed RuleSession"
        raise RuntimeError(msg)
    return session


__all__ = [
    "PrivateCardView",
    "RuleSession",
    "ensure_session",
    "get_session",
    "private_card_owner",
    "private_card_view",
]
