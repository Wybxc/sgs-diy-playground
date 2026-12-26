"""Reusable paired scenario blocks and block-level development inference.

The helpers here define legal, explicit identity allocations and analyze one
predeclared primary outcome per independent scenario block. They reuse the
production trace/report formats and never upgrade development simulations to
formal-admitted evidence.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from sgs.contracts.ids import PlayerId
from sgs.rules.identity import (
    IdentityContractError,
    Role,
    validate_role_assignment,
)

_SUCCESS_STATUSES = frozenset({"development-terminal", "capped"})
_NON_LORD_ROLES = (
    Role.LOYALIST,
    Role.LOYALIST,
    Role.REBEL,
    Role.REBEL,
    Role.REBEL,
    Role.REBEL,
    Role.RENEGADE,
)


@dataclass(frozen=True, slots=True)
class ResearchQuestion:
    """Predeclared question, treatment factor, primary metric, and inclusion rule."""

    question_id: str
    description: str
    factor: str
    primary_metric: Literal["focus_seat_win"] = "focus_seat_win"
    primary_metric_description: str = (
        "Binary focus-seat declared-winner indicator on completed identity terminal runs; "
        "draw, capped, failed and unclassified runs are reported separately."
    )
    inclusion_rule: str = (
        "Include every planned scenario block in status and sensitivity summaries. "
        "Primary paired estimates use only blocks where both arms complete in a classified "
        "non-draw terminal outcome; capped, failed and draw blocks are never wins or losses. "
        "Report worst/best bounds over all planned blocks for missing or censored arms."
    )

    def __post_init__(self) -> None:
        for label, value in (
            ("question_id", self.question_id),
            ("description", self.description),
            ("factor", self.factor),
            ("primary_metric_description", self.primary_metric_description),
            ("inclusion_rule", self.inclusion_rule),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"research question needs a non-empty {label}")
        if self.primary_metric != "focus_seat_win":
            raise ValueError("only the declared focus_seat_win primary metric is supported")

    def to_dict(self) -> dict[str, str]:
        return {
            "question_id": self.question_id,
            "description": self.description,
            "factor": self.factor,
            "primary_metric": self.primary_metric,
            "primary_metric_description": self.primary_metric_description,
            "inclusion_rule": self.inclusion_rule,
        }


@dataclass(frozen=True, slots=True)
class ScenarioBlock:
    """One legal identity/seat/roster assignment used by every compared arm."""

    block_id: str
    seed: int
    roles: Mapping[PlayerId, Role]
    generals: tuple[str, ...]
    focus_seat: PlayerId | None = None
    allocation: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.block_id, str) or not self.block_id.strip():
            raise ValueError("scenario block needs a non-empty block_id")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("scenario block seed must be an integer")
        if not isinstance(self.roles, Mapping):
            raise ValueError("scenario block roles must be a mapping")
        normalized_roles = dict(self.roles)
        try:
            lord = validate_role_assignment(normalized_roles)
        except IdentityContractError as error:
            raise ValueError(str(error)) from error
        if lord != PlayerId(1):
            raise ValueError("scenario block must keep the lord in the first seat")
        if tuple(sorted(normalized_roles)) != tuple(PlayerId(seat) for seat in range(1, 9)):
            raise ValueError("scenario block must map exactly seats 1 through 8 to roles")
        if not isinstance(self.generals, tuple) or len(self.generals) != 8:
            raise ValueError("scenario block needs a tuple of eight general names")
        if any(not isinstance(name, str) or not name.strip() for name in self.generals):
            raise ValueError("scenario block general names must be non-empty strings")
        if self.focus_seat is not None and self.focus_seat not in normalized_roles:
            raise ValueError("scenario block focus_seat must be a seated player")
        if not isinstance(self.allocation, Mapping):
            raise ValueError("scenario block allocation must be a mapping")
        object.__setattr__(self, "roles", normalized_roles)
        object.__setattr__(self, "allocation", dict(self.allocation))

    @property
    def focus_role(self) -> Role | None:
        if self.focus_seat is None:
            return None
        return self.roles[self.focus_seat]

    @property
    def focus_general(self) -> str | None:
        if self.focus_seat is None:
            return None
        return self.generals[int(self.focus_seat) - 1]

    def to_dict(self) -> dict[str, Any]:
        return {
            "block_id": self.block_id,
            "seed": self.seed,
            "roles": {
                str(int(player)): role.value
                for player, role in sorted(self.roles.items(), key=lambda item: int(item[0]))
            },
            "generals": list(self.generals),
            "focus_seat": None if self.focus_seat is None else int(self.focus_seat),
            "focus_role": None if self.focus_role is None else self.focus_role.value,
            "focus_general": self.focus_general,
            "allocation": dict(self.allocation),
        }


def rotated_identity_roles(layer: int) -> dict[PlayerId, Role]:
    """The existing legal block rotation, independent of general sampling."""
    if type(layer) is not int or layer < 0:
        raise ValueError("rotation layer must be a non-negative integer")
    shift = layer % len(_NON_LORD_ROLES)
    roles = {PlayerId(1): Role.LORD}
    for seat, role in enumerate(_NON_LORD_ROLES[shift:] + _NON_LORD_ROLES[:shift], start=2):
        roles[PlayerId(seat)] = role
    return roles


def balanced_identity_blocks(
    seeds: Sequence[int],
    reference_generals: tuple[str, ...],
    *,
    prefix: str = "block",
    rotate_rosters: bool = False,
) -> tuple[ScenarioBlock, ...]:
    """Predefine balanced legal identity blocks across the eight focus seats.

    Every group of eight blocks focuses each seat once and therefore gives the
    focus seat the legal role multiset once (one lord, two loyalists, four
    rebels, one renegade). The lord remains at seat one. Non-lord roles rotate
    across seats in successive layers, and an optional roster rotation balances
    named generals across seats without treating identity and seat as freely
    independent random factors.
    """

    raw_seeds = tuple(seeds)
    if not raw_seeds or any(
        isinstance(seed, bool) or not isinstance(seed, int) for seed in raw_seeds
    ):
        raise ValueError("balanced identity blocks need a non-empty integer seed sequence")
    if len(raw_seeds) != len(set(raw_seeds)):
        raise ValueError("balanced identity block seeds must be unique")
    if not isinstance(reference_generals, tuple) or len(reference_generals) != 8:
        raise ValueError("balanced identity blocks need eight reference general names")
    if any(not isinstance(name, str) or not name.strip() for name in reference_generals):
        raise ValueError("reference general names must be non-empty strings")
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError("balanced identity block prefix must be non-empty")
    if not isinstance(rotate_rosters, bool):
        raise ValueError("rotate_rosters must be a bool")

    blocks: list[ScenarioBlock] = []
    for index, seed in enumerate(raw_seeds):
        layer = index // 8
        focus_seat = PlayerId((index % 8) + 1)
        roles = rotated_identity_roles(layer)
        roster = reference_generals
        if rotate_rosters:
            roster_shift = layer % 8
            roster = roster[roster_shift:] + roster[:roster_shift]
        allocation = {
            "focus_seat": int(focus_seat),
            "focus_role": roles[focus_seat].value,
            "focus_general": roster[int(focus_seat) - 1],
            "role_rotation_layer": layer,
            "roster_rotation": rotate_rosters,
        }
        blocks.append(
            ScenarioBlock(
                block_id=f"{prefix}-{index + 1:02d}-seed-{seed}",
                seed=seed,
                roles=roles,
                generals=roster,
                focus_seat=focus_seat,
                allocation=allocation,
            )
        )
    return tuple(blocks)


def _wilson_interval(successes: int, total: int) -> list[float] | None:
    if total <= 0:
        return None
    z = 1.959963984540054
    observed = successes / total
    denominator = 1 + z * z / total
    center = (observed + z * z / (2 * total)) / denominator
    radius = z * math.sqrt((observed * (1 - observed) + z * z / (4 * total)) / total) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def _stable_seed(seed: int, label: str) -> int:
    digest = hashlib.sha256(f"{seed}:{label}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _bootstrap_mean_ci(
    differences: Sequence[int],
    *,
    seed: int,
    resamples: int,
) -> list[float] | None:
    if not differences:
        return None
    rng = random.Random(seed)
    count = len(differences)
    means: list[float] = []
    for _ in range(resamples):
        means.append(sum(differences[rng.randrange(count)] for _ in range(count)) / count)
    means.sort()
    low_index = int(0.025 * (resamples - 1))
    high_index = int(0.975 * (resamples - 1))
    return [means[low_index], means[high_index]]


def _focus_win_state(entry: Mapping[str, Any], focus_seat: PlayerId) -> tuple[int | None, str]:
    status = str(entry.get("status", "missing"))
    if status == "capped":
        return None, "capped"
    if status != "development-terminal":
        return None, "failed"
    outcome = entry.get("outcome")
    if not isinstance(outcome, Mapping):
        return None, "unclassified_terminal"
    victory = outcome.get("victory")
    if isinstance(victory, Mapping):
        winners = victory.get("winners")
        if not isinstance(winners, list):
            return None, "unclassified_terminal"
        normalized = {
            int(player)
            for player in winners
            if isinstance(player, int) and not isinstance(player, bool)
        }
        return (1 if int(focus_seat) in normalized else 0), "observed_terminal"
    if isinstance(outcome.get("draw"), Mapping):
        return None, "draw"
    return None, "unclassified_terminal"


def _pair_summary(
    rows: Sequence[Mapping[str, Any]],
    *,
    bootstrap_seed: int,
    resamples: int,
) -> dict[str, Any]:
    planned = len(rows)
    complete = [
        row
        for row in rows
        if row["baseline_value"] is not None and row["treatment_value"] is not None
    ]
    differences = [int(row["treatment_value"]) - int(row["baseline_value"]) for row in complete]
    baseline_wins = sum(int(row["baseline_value"]) for row in complete)
    treatment_wins = sum(int(row["treatment_value"]) for row in complete)
    mean_difference = sum(differences) / len(differences) if differences else None
    lower_sum = 0
    upper_sum = 0
    for row in rows:
        baseline_known = row["baseline_sensitivity_value"]
        treatment_known = row["treatment_sensitivity_value"]
        if baseline_known is not None and treatment_known is not None:
            difference = int(treatment_known) - int(baseline_known)
            lower_sum += difference
            upper_sum += difference
        elif baseline_known is not None:
            lower_sum -= int(baseline_known)
            upper_sum += 1 - int(baseline_known)
        elif treatment_known is not None:
            lower_sum += int(treatment_known) - 1
            upper_sum += int(treatment_known)
        else:
            lower_sum -= 1
            upper_sum += 1
    return {
        "planned_blocks": planned,
        "complete_primary_pairs": len(complete),
        "baseline_wins": baseline_wins,
        "treatment_wins": treatment_wins,
        "treatment_only_win_blocks": sum(value == 1 for value in differences),
        "control_only_win_blocks": sum(value == -1 for value in differences),
        "tied_complete_blocks": sum(value == 0 for value in differences),
        "draw_pairs": sum(row["has_draw"] for row in rows),
        "censored_pairs": sum(row["is_censored"] for row in rows),
        "capped_pairs": sum(row["has_capped"] for row in rows),
        "failed_pairs": sum(row["has_failed"] for row in rows),
        "mean_paired_difference": mean_difference,
        "paired_ci_95": _bootstrap_mean_ci(
            differences,
            seed=bootstrap_seed,
            resamples=resamples,
        ),
        "worst_case_mean_difference_all_planned": (lower_sum / planned if planned else None),
        "best_case_mean_difference_all_planned": (upper_sum / planned if planned else None),
    }


def analyze_paired_blocks(
    blocks: Sequence[ScenarioBlock],
    baseline_entries: Sequence[Mapping[str, Any]],
    treatment_entries: Sequence[Mapping[str, Any]],
    *,
    baseline: str,
    treatment: str,
    bootstrap_seed: int = 0,
    bootstrap_resamples: int = 2000,
) -> dict[str, Any]:
    """Analyze one predeclared binary focus-seat outcome at block granularity."""

    if not blocks:
        raise ValueError("paired block analysis needs at least one scenario block")
    if (
        isinstance(bootstrap_resamples, bool)
        or not isinstance(bootstrap_resamples, int)
        or bootstrap_resamples <= 0
    ):
        raise ValueError("bootstrap_resamples must be a positive integer")
    if isinstance(bootstrap_seed, bool) or not isinstance(bootstrap_seed, int):
        raise ValueError("bootstrap_seed must be an integer")
    block_ids = [block.block_id for block in blocks]
    if len(block_ids) != len(set(block_ids)):
        raise ValueError("paired block analysis needs unique block ids")
    baseline_by_block = {str(entry["block_id"]): entry for entry in baseline_entries}
    treatment_by_block = {str(entry["block_id"]): entry for entry in treatment_entries}
    rows: list[dict[str, Any]] = []
    for block in blocks:
        if block.focus_seat is None:
            raise ValueError(f"block {block.block_id!r} needs a focus_seat for focus_seat_win")
        base_entry = baseline_by_block.get(block.block_id, {"status": "missing"})
        treat_entry = treatment_by_block.get(block.block_id, {"status": "missing"})
        base_value, base_reason = _focus_win_state(base_entry, block.focus_seat)
        treat_value, treat_reason = _focus_win_state(treat_entry, block.focus_seat)
        complete = base_reason == "observed_terminal" and treat_reason == "observed_terminal"
        base_sensitivity = base_value if base_reason in {"observed_terminal", "draw"} else None
        treat_sensitivity = treat_value if treat_reason in {"observed_terminal", "draw"} else None
        if base_reason == "draw":
            base_sensitivity = 0
        if treat_reason == "draw":
            treat_sensitivity = 0
        statuses = (
            str(base_entry.get("status", "missing")),
            str(treat_entry.get("status", "missing")),
        )
        rows.append(
            {
                "block_id": block.block_id,
                "seed": block.seed,
                "focus_seat": int(block.focus_seat),
                "focus_role": block.focus_role.value if block.focus_role is not None else None,
                "focus_general": block.focus_general,
                "allocation": dict(block.allocation),
                "baseline": {
                    "game_id": base_entry.get("game_id"),
                    "status": statuses[0],
                    "primary_reason": base_reason,
                    "primary_value": base_value,
                    "trace_path": base_entry.get("trace_path"),
                    "policy_versions": base_entry.get("policy_versions", {}),
                },
                "treatment": {
                    "game_id": treat_entry.get("game_id"),
                    "status": statuses[1],
                    "primary_reason": treat_reason,
                    "primary_value": treat_value,
                    "trace_path": treat_entry.get("trace_path"),
                    "policy_versions": treat_entry.get("policy_versions", {}),
                },
                "baseline_value": base_value if complete else None,
                "treatment_value": treat_value if complete else None,
                "baseline_sensitivity_value": base_sensitivity,
                "treatment_sensitivity_value": treat_sensitivity,
                "difference": (
                    int(treat_value) - int(base_value)
                    if complete and base_value is not None and treat_value is not None
                    else None
                ),
                "has_draw": base_reason == "draw" or treat_reason == "draw",
                "has_capped": "capped" in statuses,
                "has_failed": any(status not in _SUCCESS_STATUSES for status in statuses),
                "is_censored": base_sensitivity is None or treat_sensitivity is None,
            }
        )

    status_counts: dict[str, dict[str, int]] = {}
    terminal_probability: dict[str, Any] = {}
    for label, entries in (("baseline", baseline_entries), ("treatment", treatment_entries)):
        counts = Counter(str(entry.get("status", "missing")) for entry in entries)
        status_counts[label] = dict(sorted(counts.items()))
        terminal_count = counts["development-terminal"]
        total = len(blocks)
        terminal_probability[label] = {
            "terminal_blocks": terminal_count,
            "planned_blocks": total,
            "probability": terminal_count / total,
            "wilson_95": _wilson_interval(terminal_count, total),
        }

    strata: dict[str, dict[str, Any]] = {}
    for dimension in ("focus_role", "focus_general", "focus_seat"):
        grouped: dict[str, list[Mapping[str, Any]]] = {}
        for row in rows:
            key = str(row[dimension])
            grouped.setdefault(key, []).append(row)
        strata[dimension] = {
            key: _pair_summary(
                group,
                bootstrap_seed=_stable_seed(bootstrap_seed, f"{dimension}:{key}"),
                resamples=bootstrap_resamples,
            )
            for key, group in sorted(grouped.items())
        }
    primary = _pair_summary(
        rows,
        bootstrap_seed=bootstrap_seed,
        resamples=bootstrap_resamples,
    )
    return {
        "baseline": baseline,
        "treatment": treatment,
        "pairing_key": "block_id+seed",
        "primary_metric": "focus_seat_win",
        "analysis_unit": "independent scenario block (one focus-seat outcome per block)",
        "status_counts": status_counts,
        "terminal_probability": terminal_probability,
        **primary,
        "bootstrap": {
            "method": "paired percentile bootstrap over complete blocks",
            "seed": bootstrap_seed,
            "resamples": bootstrap_resamples,
        },
        "strata": strata,
        "blocks": rows,
        "interpretation": (
            "block-level paired development estimate for the predeclared focus-seat outcome; "
            "one outcome per independent scenario block, not per pooled seat; "
            "capped/failed/draw outcomes are reported separately, and worst/best bounds "
            "cover all planned blocks without treating censoring as a win or loss"
        ),
    }


__all__ = [
    "ResearchQuestion",
    "ScenarioBlock",
    "analyze_paired_blocks",
    "balanced_identity_blocks",
]
