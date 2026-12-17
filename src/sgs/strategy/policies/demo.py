from __future__ import annotations

import random

from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation, PlayerView
from sgs.strategy.sdk.view import sample_view

_CARD_PRIORITY = {"桃": 0, "闪": 1, "无中生有": 2, "杀": 3}


def discard_rank(option: OptionView) -> tuple[int, int]:
    """Prefer discarding cards the demo policy values least."""

    for name, rank in _CARD_PRIORITY.items():
        if f"「{name}」" in option.label:
            return (-rank, 0)
    return (-10, 0)


class DemoPolicy:
    """A small hand-written policy for the fixture, using only public values.

    It is deliberately simple and fixture-aware through visible labels. It is a
    demonstration and test driver, not evidence about human play or strength.
    """

    policy_id = "fixture-demo"
    version = "1"

    def __init__(self, seed: int = 0) -> None:
        self._rng = random.Random(seed)

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == "play_action" and choice.kind == "options":
            return self._play(choice)
        if reason == "evade" and choice.kind == "optional":
            return self._take_first(choice)
        if reason == "dying_rescue" and choice.kind == "optional":
            me = self._me(observation)
            if me is not None and me.name in choice.prompt:
                return self._take_first(choice)
            return Selection("none")
        if reason == "standard.ganglie/activate" and choice.kind == "options":
            for option in choice.options:
                if option.label.startswith("发动"):
                    return pick(option.handle)
            return pick(choice.options[-1].handle)
        if reason == "standard.ganglie/choose_one" and choice.kind == "options":
            for option in choice.options:
                if "受到" in option.label:
                    return pick(option.handle)
            return pick(choice.options[-1].handle)
        if reason == "standard.zhiheng/discard" and choice.kind == "subset":
            count = min(2, len(choice.options))
            return self._pick_cheapest(choice, count)
        if reason in ("discard", "standard.ganglie/discard") and choice.kind == "subset":
            return self._pick_cheapest(choice, choice.minimum)
        return sample_view(choice, self._rng)

    @staticmethod
    def _pick_cheapest(choice: ChoiceView, count: int) -> Selection:
        ranked = sorted(
            enumerate(choice.options), key=lambda pair: (discard_rank(pair[1]), pair[0])
        )
        chosen = sorted(ranked[:count], key=lambda pair: pair[0])
        return Selection("list", items=tuple(pick(option.handle) for _, option in chosen))

    @staticmethod
    def _me(observation: Observation) -> PlayerView | None:
        for player in observation.players:
            if player.id == observation.observer:
                return player
        return None

    @staticmethod
    def _take_first(choice: ChoiceView) -> Selection:
        child = choice.children[0]
        if child.kind == "options" and child.options:
            return Selection("some", items=(pick(child.options[0].handle),))
        return Selection("none")

    @staticmethod
    def _play(choice: ChoiceView) -> Selection:
        options = choice.options
        priorities = (
            lambda label: label.startswith("使用「无中生有」"),
            lambda label: "回复1点体力" in label,
            lambda label: label.startswith("武圣："),
            lambda label: label.startswith("使用「杀」"),
            lambda label: label.startswith("制衡"),
        )
        for wanted in priorities:
            for option in options:
                if wanted(option.label):
                    return pick(option.handle)
        for option in options:
            if option.label == "结束出牌":
                return pick(option.handle)
        return pick(options[0].handle)
