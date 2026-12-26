"""Production play-action space derived from registered card-use rules.

``ActionSpace`` is an immutable, deterministic collection of legal actions
with ordered iteration, membership checks and caller-supplied random sampling.
``generate_play_actions`` builds the current player's play-phase space from
``EndPlay``, candidate requests proposed by every registered card-use rule and
accepted by that rule's side-effect-free ``plan_card_use`` validation,
registered recast requests accepted by ``plan_recast``, and active-skill offers
enumerated by the runtime's rule content.
"""

from __future__ import annotations

import contextlib
import random
from collections.abc import Iterator
from dataclasses import dataclass

from sgs.contracts.action import ActionView, UseActiveActionView, UseCardActionView
from sgs.contracts.choice import ChoiceOption
from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.domain import RuleViolation, describe
from sgs.rules.domain.cardoptions import material_view
from sgs.rules.sdk.types import ActiveRequest

from .play import ClosedPlayRules
from .usage import (
    RecastRequest,
    UseCardRequest,
    plan_card_use,
    plan_recast,
    recast_card,
    registered_card_use_rules,
    registered_recast_rules,
    use_card,
)
from .warehouse import StoreCard, storage_offers, store_card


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


@dataclass(frozen=True, slots=True)
class UseActive:
    """Player decision to execute one currently offered active skill use."""

    player: PlayerId
    instance: int
    skill: SkillId
    offer: ActiveRequest

    def __post_init__(self) -> None:
        if not _is_positive_int(self.player):
            msg = f"invalid UseActive player {self.player!r}"
            raise ValueError(msg)
        if (
            not isinstance(self.instance, int)
            or isinstance(self.instance, bool)
            or self.instance < 0
        ):
            msg = f"invalid UseActive instance {self.instance!r}"
            raise ValueError(msg)
        if not isinstance(self.skill, str) or not self.skill:
            msg = f"invalid UseActive skill {self.skill!r}"
            raise ValueError(msg)
        if not isinstance(self.offer, ActiveRequest):
            msg = "UseActive offer must be an ActiveRequest"
            raise TypeError(msg)


type PlayAction = EndPlay | UseCardRequest | RecastRequest | UseActive | StoreCard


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
    if isinstance(action, UseActive):
        return action.offer.label
    if isinstance(action, StoreCard):
        return f"木牛流马 · 将{describe(rules._state.cards[action.material])}入仓"
    state = rules._state
    if isinstance(action, RecastRequest):
        card = state.cards.get(action.card)
        return f"重铸{describe(card)}" if card is not None else f"重铸【{action.name}】"
    if action.source_skill is not None:
        provider = str(action.source_skill)
        lookup = getattr(rules.runtime.triggers, "definition", None)
        if callable(lookup):
            with contextlib.suppress(Exception):
                provider = lookup(action.source_skill).display_name
        materials = "、".join(
            describe(state.cards[card]) for card in action.materials if card in state.cards
        )
        label = f"{provider}：将{materials}当【{action.name}】使用"
    elif action.source_equipment is not None:
        source = state.cards.get(action.source_equipment)
        provider = source.name if source is not None else f"装备#{int(action.source_equipment)}"
        materials = "、".join(
            describe(state.cards[card]) for card in action.materials if card in state.cards
        )
        label = f"{provider}：将{materials}当【{action.name}】使用"
    else:
        material = action.materials[0] if action.materials else None
        if material is not None and material in state.cards:
            card_text = describe(state.cards[material])
        else:
            card_text = f"【{action.name}】"
        label = f"使用{card_text}"
    if action.targets and action.targets != (action.user,):
        names = "、".join(
            state.players[target].name for target in action.targets if target in state.players
        )
        if names:
            label = f"{label} → {names}"
    if action.selections:
        names = "、".join(
            state.players[selection].name
            for selection in action.selections
            if selection in state.players
        )
        if names:
            label = f"{label}（选择：{names}）"
    return label


def describe_play_action_view(rules: ClosedPlayRules, action: PlayAction) -> ActionView:
    """Describe one play action with stable, structured, JSON-native semantics.

    Play options are offered to the acting player and contain only that
    player's authorized materials. Their visible faces and locations may therefore be
    included to let policies reason without parsing localized option labels.
    The view contains no executable closure and no rule-side predicate.
    """

    state = rules._state
    if isinstance(action, EndPlay):
        return ActionView(
            "end_play",
            (("player", int(action.player)),),
        )
    if isinstance(action, StoreCard):
        return ActionView(
            "store_card",
            (
                ("player", int(action.player)),
                ("equipment", int(action.charge.card)),
                ("instance", action.charge.instance),
                ("phase_instance", action.charge.phase),
                (
                    "materials",
                    [material_view(state, action.material, observer=action.player).to_dict()],
                ),
            ),
        )
    if isinstance(action, UseActive):
        return UseActiveActionView(
            player=int(action.player),
            skill=str(action.skill),
            instance=action.instance,
            offer_key=action.offer.key,
            steps=action.offer.steps,
        )
    if isinstance(action, RecastRequest):
        return ActionView(
            "recast_card",
            (
                ("user", int(action.user)),
                ("name", action.name),
                (
                    "materials",
                    [material_view(state, action.card, observer=action.user).to_dict()],
                ),
            ),
        )
    return UseCardActionView(
        user=int(action.user),
        name=action.name,
        operation="use" if action.operation.value == "use" else "play",
        materials=tuple(
            material_view(state, card, observer=action.user, context=rules.context)
            for card in action.materials
        ),
        targets=tuple(int(target) for target in action.targets),
        selections=tuple(int(selection) for selection in action.selections),
        source_skill=None if action.source_skill is None else str(action.source_skill),
        source_instance=action.source_instance,
        source_equipment=None if action.source_equipment is None else int(action.source_equipment),
        waivers=tuple(sorted(waiver.value for waiver in action.permission.waivers)),
    )


def _active_actions(rules: ClosedPlayRules, player: PlayerId) -> tuple[UseActive, ...]:
    triggers = rules.runtime.triggers
    requests = getattr(triggers, "active_requests", None)
    if not callable(requests):
        return ()
    actions: list[UseActive] = []
    for instance, definition, offer in requests(rules.runtime, rules._state, player):
        actions.append(
            UseActive(
                player=player,
                instance=instance,
                skill=definition.id,
                offer=offer,
            )
        )
    return tuple(actions)


def _require_play_phase(rules: ClosedPlayRules, player: PlayerId) -> None:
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


async def execute_play_action(rules: ClosedPlayRules, player: PlayerId, action: PlayAction) -> None:
    """Execute one non-EndPlay action from a generated play action space."""

    rules._require_active_identity_game()
    if isinstance(action, StoreCard):
        await store_card(rules, player, action)
        return
    if isinstance(action, UseCardRequest):
        if action.user != player:
            msg = "a play card action must target its owning actor"
            raise rules.violation(msg)
        await use_card(rules, action)
        return
    if isinstance(action, RecastRequest):
        if action.user != player:
            msg = "a recast action must belong to the acting player"
            raise rules.violation(msg)
        await recast_card(rules, action)
        return
    if isinstance(action, UseActive):
        if action.player != player:
            msg = "an active skill action must belong to the acting player"
            raise rules.violation(msg)
        _require_play_phase(rules, player)
        triggers = rules.runtime.triggers
        requests = getattr(triggers, "active_requests", None)
        definition_lookup = getattr(triggers, "definition", None)
        if not callable(requests) or not callable(definition_lookup):
            msg = "selected rule content cannot execute active skills"
            raise rules.violation(msg)
        definition = definition_lookup(action.skill)
        if definition.active is None:
            msg = f"skill {action.skill} has no active capability"
            raise rules.violation(msg)
        current = requests(rules.runtime, rules._state, player)
        if not any(
            instance == action.instance and defn.id == action.skill and offer == action.offer
            for instance, defn, offer in current
        ):
            msg = "active skill offer is no longer legal"
            raise rules.violation(msg)
        await definition.active.execute(rules.runtime, player, action.instance, action.offer)
        return
    msg = "EndPlay is not executed through execute_play_action"
    raise rules.violation(msg)


def generate_play_actions(rules: ClosedPlayRules, player: PlayerId) -> ActionSpace[PlayAction]:
    """Build the legal play-phase action space for the current player."""

    _require_play_phase(rules, player)
    rules._require_active_identity_game()
    rules.table.validate()
    actions: list[PlayAction] = [EndPlay(player)]
    for rule in registered_card_use_rules(rules):
        for request in rule.propose(rules, player):
            try:
                plan_card_use(rules, request)
            except RuleViolation:
                continue
            actions.append(request)
    for recast_rule in registered_recast_rules(rules):
        for recast in recast_rule.propose_recasts(rules, player):
            try:
                plan_recast(rules, recast)
            except RuleViolation:
                continue
            actions.append(recast)
    actions.extend(storage_offers(rules, player))
    actions.extend(_active_actions(rules, player))
    return ActionSpace(tuple(actions))


def action_choice_options(
    rules: ClosedPlayRules, space: ActionSpace[PlayAction]
) -> tuple[ChoiceOption[PlayAction], ...]:
    """Label and structurally describe every action in one opaque engine choice."""

    return tuple(
        ChoiceOption(
            describe_play_action(rules, action),
            action,
            action=describe_play_action_view(rules, action),
        )
        for action in space.iter_actions()
    )


__all__ = [
    "ActionSpace",
    "EndPlay",
    "PlayAction",
    "UseActive",
    "action_choice_options",
    "describe_play_action",
    "describe_play_action_view",
    "execute_play_action",
    "generate_play_actions",
]
