"""Deterministic development policy driven by structured action views.

This policy is a small ruleset-aware baseline for bounded development runs.
It reads player-visible observations, decision contexts, and the optional
``ActionView`` on each choice option; it never infers intent from localized
option labels or reaches into rule/engine state. It is not an optimized or
formal-evaluation policy.
"""

from __future__ import annotations

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation, PlayerView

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


def _player(observation: Observation, player: int) -> PlayerView | None:
    return next((view for view in observation.players if view.id == player), None)


def _int_parameter(view: ActionView, name: str) -> int | None:
    value = view.get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _str_parameter(view: ActionView, name: str) -> str | None:
    value = view.get(name)
    return value if isinstance(value, str) else None


def _int_list_parameter(view: ActionView, name: str) -> tuple[int, ...]:
    value = view.get(name)
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, int) and not isinstance(item, bool))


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
    version = "1"

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        return self._select(observation, request, choice)

    def _select(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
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
        count = min(choice.minimum, len(choice.options))
        ranked = self._ordered_options(observation, choice.options)
        chosen = sorted(ranked[:count], key=lambda item: item[0])
        return Selection("list", items=tuple(pick(option.handle) for _, option in chosen))

    def _ordered_options(
        self, observation: Observation, options: tuple[OptionView, ...]
    ) -> list[tuple[int, OptionView]]:
        intents = {
            option.action.get("intent")
            for option in options
            if option.action is not None and option.action.kind == "select_card"
        }
        ascending = bool(intents) and intents <= {"select", "discard", "reveal"}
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
        return self._action_score(observation, option.action)

    def _action_score(self, observation: Observation, action: ActionView) -> int:
        kind = action.kind
        if kind == "end_play":
            return 0
        if kind == "use_active":
            return 80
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
            return 55 + count * 5
        if kind == "judge":
            return 35
        if kind == "discard_cards":
            return 10 - (_int_parameter(action, "max_count") or 0)
        if kind == "select_card":
            card = action.get("card")
            if isinstance(card, dict):
                name = card.get("name")
                if isinstance(name, str):
                    return _card_value(name)
            return 25
        if kind == "set_chain":
            return 20
        if kind == "commit_card":
            return self._card_name_score(observation, action, _str_parameter(action, "name"))
        if kind == "use_card":
            return self._use_card_score(observation, action)
        return 30

    def _use_card_score(self, observation: Observation, action: ActionView) -> int:
        name = _str_parameter(action, "name")
        if name is None:
            return 0
        targets = _int_list_parameter(action, "targets")
        return self._card_name_score(observation, action, name, targets=targets)

    def _card_name_score(
        self,
        observation: Observation,
        action: ActionView,
        name: str | None,
        *,
        targets: tuple[int, ...] = (),
    ) -> int:
        if name is None:
            return 0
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


__all__ = ["StructuredDevelopmentPolicy"]
