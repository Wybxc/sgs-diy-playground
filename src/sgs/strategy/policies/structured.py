"""Deterministic development policy driven by structured action views.

This policy is a small ruleset-aware baseline for bounded development runs.
It reads player-visible observations, decision contexts, and the optional
``ActionView`` on each choice option; it never infers intent from localized
option labels or reaches into rule/engine state. It is not an optimized or
formal-evaluation policy.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from sgs.contracts.action import (
    ActionView,
    CommitCardActionView,
    SelectCardActionView,
    UseActiveActionView,
    UseCardActionView,
)
from sgs.contracts.choice import ChoiceView, OptionView, Selection, legal_selection, pick
from sgs.contracts.observation import DecisionRequest, Observation, PlayerView

from ..valuation import (
    DEFAULT_PUBLIC_RESOURCE_MODEL,
    PublicResourceModel,
    ResourceEstimate,
    draw_priority,
)

_SLASH_NAMES = frozenset({"杀", "火杀", "雷杀"})
_EQUIPMENT_NAMES = frozenset(
    {
        "八卦阵",
        "仁王盾",
        "藤甲",
        "白银狮子",
        "古锭刀",
        "诸葛连弩",
        "寒冰剑",
        "青龙偃月刀",
        "雌雄双股剑",
        "方天画戟",
        "贯石斧",
        "青釭剑",
        "麒麟弓",
        "朱雀羽扇",
        "赤兔",
        "大宛",
        "紫骍",
        "的卢",
        "绝影",
        "爪黄飞电",
        "骅骝",
    }
)
KNOWN_STRUCTURED_ACTION_KINDS = frozenset(
    {
        "change_max_health",
        "commit_card",
        "deal_damage",
        "discard_cards",
        "draw_cards",
        "end_play",
        "judge",
        "lose_health",
        "obtain_public_card",
        "recast_card",
        "recover_health",
        "select_card",
        "set_chain",
        "use_active",
        "use_card",
    }
)


def _player(observation: Observation, player: int) -> PlayerView | None:
    return next((view for view in observation.players if view.id == player), None)


def _int_parameter(view: ActionView, name: str) -> int | None:
    value = view.get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _vulnerability(observation: Observation, targets: tuple[int, ...]) -> int:
    """Prefer a single wounded, low-health opposing target without using names."""

    candidates = [
        _player(observation, target) for target in targets if target != observation.observer
    ]
    alive = [player for player in candidates if player is not None and player.alive]
    if not alive:
        return 0
    weakest = min(alive, key=lambda player: (player.health, player.id))
    return max(0, 20 - weakest.health * 3)


def _card_value(name: str) -> int:
    if name == "桃":
        return 100
    if name == "无中生有":
        return 95
    if name == "闪":
        return 85
    if name in {"南蛮入侵", "万箭齐发", "决斗", "过河拆桥", "顺手牵羊", "五谷丰登"}:
        return 75
    if name in _SLASH_NAMES:
        return 70
    if name == "酒":
        return 65
    if name in _EQUIPMENT_NAMES:
        return 60
    return 45


@dataclass(slots=True)
class _PlayAttempts:
    """Only visible information from this observer's last open play menu."""

    observation: Observation
    menu: tuple[ActionView | None, ...]
    decision_id: int
    attempts: dict[ActionView, int] = field(default_factory=dict)


class StructuredDevelopmentPolicy:
    """A deterministic legal-choice baseline that understands ``ActionView``.

    Play choices are ranked by stable action kind, card name, targets, and the
    observer's public view. Unstructured decisions use structure-preserving
    deterministic choices instead of parsing labels: subsets select their
    minimum, products recurse, ordinary option lists take the first legal
    option, and optional choices accept except when the public context is a
    Nullification window.
    """

    policy_id = "structured-development"
    version = "3"

    def __init__(self) -> None:
        self._play_attempts: _PlayAttempts | None = None
        self._resource_model: PublicResourceModel | None = DEFAULT_PUBLIC_RESOURCE_MODEL
        self._skipped_retries: tuple[tuple[str, int], ...] = ()

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        return self._decide_current(observation, request, choice)

    def _decide_current(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        # A legal, unpaid active ability can return to exactly the same menu.
        # Do not infer who had a response. Only remember what we tried, using
        # stable actions, never the localized labels or decision-scoped handles.
        self._skipped_retries = ()
        if (
            choice.kind != "options"
            or choice.opaque_constraints
            or observation.active_player != observation.observer
            or not any(
                opt.action is not None and opt.action.kind == "end_play" for opt in choice.options
            )
        ):
            return self._select(observation, request, choice)
        menu = tuple(opt.action for opt in choice.options)
        decision = request.context.decision_id
        previous = self._play_attempts
        if (
            previous is None
            or decision <= previous.decision_id
            or previous.observation != observation
            or previous.menu != menu
        ):
            previous = _PlayAttempts(observation, menu, decision)
            self._play_attempts = previous
        previous.decision_id = decision
        self._skipped_retries = tuple(
            (opt.handle, previous.attempts[opt.action])
            for opt in choice.options
            if opt.action is not None and opt.action in previous.attempts
        )
        if self._skipped_retries:
            choice = replace(
                choice,
                options=tuple(o for o in choice.options if o.action not in previous.attempts),
            )
        selected = self._select(observation, request, choice)
        for option in choice.options:
            if option.handle == selected.handle and option.action is not None:
                action = option.action.typed()
                if (
                    isinstance(action, UseActiveActionView)
                    and action.player == observation.observer
                ):
                    previous.attempts[action] = decision
                break
        return selected

    def _select(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        if choice.opaque_constraints and choice.kind in ("options", "subset"):
            return legal_selection()
        if choice.kind == "optional":
            if request.context.reason.endswith("/nullify"):
                return Selection("none")
            inner = self._select(observation, request, choice.children[0])
            return Selection("some", items=(inner,))
        if choice.kind == "subset":
            return self._select_subset(observation, choice)
        if choice.kind == "product":
            return Selection(
                "tuple",
                items=tuple(self._select(observation, request, child) for child in choice.children),
            )
        return self._select_option(observation, choice)

    def _select_option(self, observation: Observation, choice: ChoiceView) -> Selection:
        if not choice.options:
            msg = "structured policy received an option choice without options"
            raise ValueError(msg)
        ranked = self._ordered_options(observation, choice.options)
        return pick(ranked[0][1].handle)

    def _select_subset(self, observation: Observation, choice: ChoiceView) -> Selection:
        if choice.opaque_constraints:
            return legal_selection()
        if choice.constraints:
            return self._select_constrained_subset(observation, choice)
        count = min(choice.minimum, len(choice.options))
        ranked = self._ordered_options(observation, choice.options)
        chosen = sorted(ranked[:count], key=lambda item: item[0])
        return Selection("list", items=tuple(pick(option.handle) for _, option in chosen))

    def _select_constrained_subset(self, observation: Observation, choice: ChoiceView) -> Selection:
        groups: dict[tuple[object, ...], list[tuple[int, OptionView]]] = {}
        for index, option in enumerate(choice.options):
            properties = {item.name: item.value for item in option.properties}
            key: list[object] = []
            for constraint in choice.constraints:
                property_name = constraint.property
                if property_name not in properties:
                    msg = f"choice option is missing public property {property_name!r}"
                    raise ValueError(msg)
                key.append(properties[property_name])
            groups.setdefault(tuple(key), []).append((index, option))
        valid_groups = [group for group in groups.values() if len(group) >= choice.minimum]
        if not valid_groups:
            msg = "no visible option group satisfies the public choice constraints"
            raise ValueError(msg)
        ascending = self._uses_ascending_order(choice.options)
        candidates: list[tuple[int, int, list[tuple[int, OptionView]]]] = []
        for group_index, group in enumerate(valid_groups):
            group_count = min(choice.minimum, len(group))
            if ascending:
                ranked = sorted(
                    group,
                    key=lambda item: (
                        self._option_score(observation, item[1]),
                        item[0],
                    ),
                )
            else:
                ranked = sorted(
                    group,
                    key=lambda item: (
                        -self._option_score(observation, item[1]),
                        item[0],
                    ),
                )
            selected = sorted(ranked[:group_count], key=lambda item: item[0])
            score = sum(self._option_score(observation, option) for _, option in selected)
            candidates.append((score, group_index, selected))
        if ascending:
            _, _, best = min(candidates, key=lambda item: (item[0], item[1]))
        else:
            _, _, best = max(candidates, key=lambda item: (item[0], -item[1]))
        return Selection(
            "list",
            items=tuple(pick(option.handle) for _, option in best),
        )

    def _uses_ascending_order(self, options: tuple[OptionView, ...]) -> bool:
        intents: set[str] = set()
        for option in options:
            if option.action is None:
                continue
            action = option.action.typed()
            if isinstance(action, SelectCardActionView):
                intents.add(action.intent)
        return bool(intents) and intents <= {"select", "discard", "reveal"}

    def _ordered_options(
        self, observation: Observation, options: tuple[OptionView, ...]
    ) -> list[tuple[int, OptionView]]:
        ascending = self._uses_ascending_order(options)
        if ascending:
            return sorted(
                enumerate(options),
                key=lambda item: (self._option_score(observation, item[1]), item[0]),
            )
        return sorted(
            enumerate(options),
            key=lambda item: (-self._option_score(observation, item[1]), item[0]),
        )

    def _option_score(self, observation: Observation, option: OptionView) -> int:
        if option.action is None:
            return 0
        return self._action_score(observation, option.action.typed())

    def _active_estimate(
        self, observation: Observation, action: UseActiveActionView
    ) -> ResourceEstimate | None:
        if self._resource_model is None:
            return None
        return self._resource_model.active_resources(observation, action)

    def _action_score(self, observation: Observation, action: ActionView) -> int:
        if isinstance(action, UseCardActionView):
            return self._card_name_score(
                observation,
                action.name,
                targets=action.targets,
            )
        if isinstance(action, CommitCardActionView):
            return self._card_name_score(observation, action.name)
        if isinstance(action, SelectCardActionView):
            return 25 if action.card is None else _card_value(action.card.name)
        kind = action.kind
        if kind == "end_play":
            return 0
        if isinstance(action, UseActiveActionView):
            estimate = self._active_estimate(observation, action)
            return 80 if estimate is None else estimate.score
        if kind == "recast_card":
            return 20
        if kind == "deal_damage":
            target = _int_parameter(action, "target")
            if target is None:
                return 0
            if target == int(observation.observer):
                return -100
            amount = _int_parameter(action, "amount") or 0
            return 100 + amount * 5 + _vulnerability(observation, (target,))
        if kind == "recover_health":
            target = _int_parameter(action, "target")
            if target is None:
                return 0
            subject = _player(observation, target)
            if subject is None or not subject.alive:
                return -100
            missing = max(0, subject.max_health - subject.health)
            if missing == 0:
                return 0
            return (110 if target == int(observation.observer) else 65) + min(missing, 3)
        if kind == "draw_cards":
            count = _int_parameter(action, "count") or 0
            return draw_priority(count)
        if kind == "judge":
            return 35
        if kind == "discard_cards":
            return 10 - (_int_parameter(action, "max_count") or 0)
        if kind == "set_chain":
            return 20
        return 30

    def _card_name_score(
        self,
        observation: Observation,
        name: str,
        *,
        targets: tuple[int, ...] = (),
    ) -> int:
        me = _player(observation, int(observation.observer))
        if name == "桃":
            if me is None or me.health >= me.max_health:
                return -100
            return 125
        if name == "无中生有":
            return 110
        if name == "酒":
            if me is None:
                return 0
            has_slash = any(card.name in _SLASH_NAMES for card in me.hand or ())
            return 90 if has_slash else 5
        if name in _SLASH_NAMES:
            return 85 + _vulnerability(observation, targets)
        if name == "决斗":
            return 75 + _vulnerability(observation, targets)
        if name == "桃园结义":
            wounded = any(
                player.alive and player.health < player.max_health for player in observation.players
            )
            return 90 if wounded else 10
        if name in {"南蛮入侵", "万箭齐发"}:
            return 70
        if name in {"过河拆桥", "顺手牵羊"}:
            return 65 + _vulnerability(observation, targets)
        if name == "火攻":
            return 60 + _vulnerability(observation, targets)
        if name == "乐不思蜀" or name == "兵粮寸断":
            return 70 + _vulnerability(observation, targets)
        if name == "借刀杀人":
            return 55 + _vulnerability(observation, targets)
        if name == "五谷丰登":
            return 60
        if name == "铁索连环":
            return 35
        if name == "闪电":
            return 5
        if name in _EQUIPMENT_NAMES:
            if me is not None and any(card.name == name for card in me.equipment):
                return 15
            return 65
        return 40


__all__ = ["KNOWN_STRUCTURED_ACTION_KINDS", "StructuredDevelopmentPolicy"]
