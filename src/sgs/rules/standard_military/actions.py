"""Production play-action space derived from registered card-use rules.

``ActionSpace`` is an immutable, deterministic collection of legal actions
with ordered iteration, membership checks and caller-supplied random sampling.
``generate_play_actions`` builds the current player's play-phase space from
``EndPlay`` plus candidate requests proposed by every registered card-use rule
and accepted by that rule's side-effect-free ``plan_card_use`` validation.
The initial production slice only has the shared Slash rule registered; other
implemented cards are added to this space as they migrate to ``use_card``.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass

from sgs.contracts.choice import ChoiceOption
from sgs.contracts.ids import PlayerId
from sgs.rules.domain import RuleViolation, describe

from .play import ClosedPlayRules
from .usage import (
    UseCardRequest,
    plan_card_use,
    registered_card_use_rules,
)


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


@dataclass(frozen=True, slots=True)
class EndPlay:
    """Player decision to finish their current play phase."""

    player: PlayerId

    def __post_init__(self) -> None:
        if not _is_positive_int(self.player):
            msg = f"invalid EndPlay player {self.player!r}"
            raise ValueError(msg)


type PlayAction = EndPlay | UseCardRequest


@dataclass(frozen=True, slots=True)
class ActionSpace[T]:
    """Immutable legal-action set with stable order and private-RNG sampling."""

    actions: tuple[T, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.actions, tuple):
            msg = "ActionSpace actions must be a tuple"
            raise TypeError(msg)

    def iter_actions(self) -> Iterator[T]:
        return iter(self.actions)

    def contains(self, action: T) -> bool:
        return any(existing == action for existing in self.actions)

    def sample(self, rng: random.Random) -> T:
        if not isinstance(rng, random.Random):
            msg = "ActionSpace.sample needs a random.Random instance"
            raise TypeError(msg)
        if not self.actions:
            msg = "cannot sample an empty action space"
            raise ValueError(msg)
        return rng.choice(self.actions)

    def __iter__(self) -> Iterator[T]:
        return self.iter_actions()

    def __len__(self) -> int:
        return len(self.actions)

    def __bool__(self) -> bool:
        return bool(self.actions)


def describe_play_action(rules: ClosedPlayRules, action: PlayAction) -> str:
    """Return a policy-visible label for one play action."""

    if isinstance(action, EndPlay):
        return "结束出牌"
    state = rules._state
    material = action.materials[0] if action.materials else None
    if material is not None and material in state.cards:
        card_text = describe(state.cards[material])
    else:
        card_text = f"【{action.name}】"
    if action.targets and action.targets != (action.user,):
        names = "、".join(
            state.players[target].name for target in action.targets if target in state.players
        )
        if names:
            return f"使用{card_text} → {names}"
    return f"使用{card_text}"


def generate_play_actions(rules: ClosedPlayRules, player: PlayerId) -> ActionSpace[PlayAction]:
    """Build the legal play-phase action space for the current player."""

    state = rules._state
    actor = state.players.get(player)
    if (
        actor is None
        or not actor.alive
        or actor.health <= 0
        or state.current_player != player
        or state.current_phase != "play"
    ):
        msg = "play actions require the current player's entered play phase"
        raise rules.violation(msg)
    rules.table.validate()
    actions: list[PlayAction] = [EndPlay(player)]
    for rule in registered_card_use_rules():
        for request in rule.propose(rules, player):
            try:
                plan_card_use(rules, request)
            except RuleViolation:
                continue
            actions.append(request)
    return ActionSpace(tuple(actions))


def action_choice_options(
    rules: ClosedPlayRules, space: ActionSpace[PlayAction]
) -> tuple[ChoiceOption[PlayAction], ...]:
    """Label every action in a space for one opaque engine choice."""

    return tuple(
        ChoiceOption(describe_play_action(rules, action), action) for action in space.iter_actions()
    )


__all__ = [
    "ActionSpace",
    "EndPlay",
    "PlayAction",
    "action_choice_options",
    "describe_play_action",
    "generate_play_actions",
]
