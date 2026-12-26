"""Check material overlap in a player's current response menu.

A disjoint combination is a plan to consider, never authority to submit a
second action. Each response is decided afresh from its own legal menu.
"""

from __future__ import annotations

from dataclasses import dataclass

from sgs.contracts.action import CommitCardActionView, ResponseProgress
from sgs.contracts.choice import ChoiceView, OptionView
from sgs.contracts.ids import PlayerId

MAX_PAYMENTS = 8
MAX_BRANCHES = 4096


@dataclass(frozen=True, slots=True)
class MaterialPlan:
    progress: ResponseProgress
    offered: int
    compatible: tuple[OptionView, ...]

    def counts(self) -> dict[str, int]:
        return {
            "required": self.progress.required,
            "completed": self.progress.completed,
            "offered": self.offered,
            "compatible_first": len(self.compatible),
        }


def _possible_starts(costs: list[frozenset[int]], remaining: int) -> set[int] | None:
    """Find all first moves with a disjoint continuation, or abstain if too large."""

    # Each bit is a *menu index*. Material IDs can be sparse and are not bit positions.
    if remaining > len(costs):
        return set()
    if len(costs) > MAX_BRANCHES or remaining > MAX_PAYMENTS:
        return None
    uses: dict[int, int] = {}
    for i, materials in enumerate(costs):
        for card in materials:
            uses[card] = uses.get(card, 0) | (1 << i)
    available = (1 << len(costs)) - 1
    compatible: list[int] = []
    for materials in costs:
        mask = available
        for card in materials:
            mask &= ~uses[card]
        compatible.append(mask)
    if remaining == 2:
        return {i for i, mask in enumerate(compatible) if mask}

    budget = MAX_BRANCHES

    def can_extend(mask: int, need: int) -> bool | None:
        nonlocal budget
        if need == 1:
            return bool(mask)
        while mask.bit_count() >= need:
            if not budget:
                return None
            budget -= 1
            bit = mask & -mask
            mask ^= bit
            result = can_extend(mask & compatible[bit.bit_length() - 1], need - 1)
            if result is not False:
                return result
        return False

    starts = set()
    for i, mask in enumerate(compatible):
        possible = can_extend(mask, remaining - 1)
        if possible is None:
            return None
        if possible:
            starts.add(i)
    return starts


def plan_response_materials(observer: PlayerId, choice: ChoiceView) -> MaterialPlan | None:
    """Inspect typed, optional, self-paid offers only. Never infer hidden assistance."""

    if choice.kind != "optional" or len(choice.children) != 1 or choice.opaque_constraints:
        return None
    menu = choice.children[0]
    if menu.kind != "options" or not menu.options or menu.opaque_constraints or menu.constraints:
        return None
    first: CommitCardActionView | None = None
    costs = []
    for option in menu.options:
        action = None if option.action is None else option.action.typed()
        if not isinstance(action, CommitCardActionView):
            return None
        progress = action.response_progress
        if (
            action.player != observer
            or action.beneficiary != observer
            or progress is None
            or progress.remaining < 2
            or progress.other_routes
            or not action.materials
        ):
            return None
        if first is None:
            first = action
        elif (
            progress != first.response_progress
            or action.purpose != first.purpose
            or action.source_player != first.source_player
            or action.response_to != first.response_to
        ):
            return None
        costs.append(frozenset(m.id for m in action.materials))
    assert first is not None and first.response_progress is not None
    progress = first.response_progress
    starts = _possible_starts(costs, progress.remaining)
    if starts is None:
        return None
    return MaterialPlan(
        progress,
        len(menu.options),
        tuple(option for i, option in enumerate(menu.options) if i in starts),
    )
