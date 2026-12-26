"""Read consecutive response costs and direct damage from saved semantic frames.

The analysis has no policy or rules dependency. A selected card is not a cost
until a matching commitment exists. Health loss is attributed only inside a
direct damage child of the same card effect and under its damage event.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from sgs.contracts.action import CommitCardActionView
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    ResolutionRecord,
    StateRecord,
    TraceDocument,
    apply_operations,
)

from .trace_report import TraceLocator, _player_roles, locate_decision


@dataclass(slots=True)
class _Run:
    start: TraceLocator
    frame: int
    player: int
    purpose: str
    responding_to: str | None
    offered: int
    choices: list[int] = field(default_factory=list)
    commits: list[int] = field(default_factory=list)
    materials: list[int] = field(default_factory=list)
    pending: CommitCardActionView | None = None
    loss: int = 0
    health_seq: int | None = None
    source_effect: int | None = None
    declined: bool = False
    prevented_seq: int | None = None
    direct_discards: list[dict[str, int]] = field(default_factory=list)

    def decide(self, record: DecisionRecord, actions: dict[str, CommitCardActionView]) -> None:
        if self.pending is not None or self.declined or not record.accepted:
            raise ValueError(f"unreconciled response at {record.seq}")
        self.choices.append(record.seq)
        choice = record.selected
        if choice is not None and choice.kind == "none":
            self.declined = True
        elif (
            choice is not None
            and choice.kind == "some"
            and len(choice.items) == 1
            and choice.items[0].kind == "option"
            and choice.items[0].handle in actions
        ):
            self.pending = actions[str(choice.items[0].handle)]
        else:
            raise ValueError(f"missing response selection at {record.seq}")

    def commit(self, record: EventRecord) -> None:
        action = self.pending
        if action is None:
            return
        data = record.payload
        if data.get("player") != self.player or data.get("operation") != "play":
            return
        materials = [card.id for card in action.materials or ()]
        if data.get("materials") != materials or data.get("name") != action.name:
            raise ValueError(f"unmatched response commitment at {record.seq}")
        self.commits.append(record.seq)
        self.materials.extend(materials)
        self.pending = None

    def as_row(self, document: TraceDocument) -> dict[str, Any]:
        if self.pending is not None:
            raise ValueError(f"missing commitment after {self.choices[-1]}")
        if len(self.commits) == 2:
            result = "complete"
        elif self.loss:
            result = "partial_then_loss" if self.commits else "declined_then_loss"
        else:
            result = "partial_no_direct_loss" if self.commits else "declined_no_direct_loss"
        generals = document.scenario.get("general_ids", [])
        return {
            "locator": self.start.to_dict(),
            "frame": self.frame,
            "player": self.player,
            "general": generals[self.player - 1]
            if isinstance(generals, list) and 1 <= self.player <= len(generals)
            else None,
            "role": _player_roles(document).get(self.player),
            "purpose": self.purpose,
            "response_to": self.responding_to,
            "first_options": self.offered,
            "choices": self.choices,
            "commitments": self.commits,
            "materials": self.materials,
            "lost_health": self.loss,
            "health_seq": self.health_seq,
            "prevented_seq": self.prevented_seq,
            "direct_discards": self.direct_discards,
            "source_effect": self.source_effect,
            "result": result,
        }


def _menu(record: DecisionRecord) -> dict[str, CommitCardActionView]:
    view = record.view
    if view.kind != "optional" or len(view.children) != 1 or view.children[0].kind != "options":
        return {}
    options = view.children[0].options
    actions = {}
    for option in options:
        a = None if option.action is None else option.action.typed()
        if not isinstance(a, CommitCardActionView) or a.response_progress is None:
            return {}
        if a.player != record.player or a.beneficiary != record.player:
            return {}
        actions[option.handle] = a
    if (
        len(actions) != len(options)
        or len({(a.purpose, a.response_to, a.response_progress) for a in actions.values()}) > 1
    ):
        raise ValueError(f"inconsistent response menu at {record.seq}")
    return actions


def _collect(document: TraceDocument) -> tuple[list[dict[str, Any]], Counter[str]]:
    stack: list[ResolutionRecord] = []
    seen: set[int] = set()
    runs: list[_Run] = []
    current: dict[int, _Run] = {}
    damage: dict[int, EventRecord] = {}
    excluded: Counter[str] = Counter()
    reconstructed = deepcopy(document.initial_state)
    victory = False
    for seq, r in enumerate(document.records, 1):
        if r.seq != seq:
            raise ValueError(f"record gap at {seq}")
        if isinstance(r, StateRecord):
            apply_operations(reconstructed, r.operations)
        if isinstance(r, EventRecord) and r.timing == "identity.victory":
            victory = True
        top = stack[-1] if stack else None
        if isinstance(r, ResolutionRecord):
            if r.action == "opened":
                if r.resolution_id in seen or r.parent != (
                    None if top is None else top.resolution_id
                ):
                    raise ValueError(f"invalid resolution ancestry at {seq}")
                stack.append(r)
                seen.add(r.resolution_id)
            else:
                if (
                    top is None
                    or r.resolution_id != top.resolution_id
                    or r.frame_kind != top.frame_kind
                    or r.parent != top.parent
                    or r.outcome not in {"settled", "terminated"}
                ):
                    raise ValueError(f"invalid resolution closure at {seq}")
                current.pop(r.resolution_id, None)
                damage.pop(r.resolution_id, None)
                stack.pop()
            continue
        if isinstance(r, DecisionRecord):
            if not r.accepted:
                raise ValueError(f"rejected decision at {seq}")
            menu = _menu(r)
            if not menu:
                continue
            first = next(iter(menu.values()))
            progress = first.response_progress
            assert progress is not None
            if progress.required != 2 or progress.other_routes:
                if progress.completed == 0:
                    excluded["other_routes" if progress.other_routes else "other_count"] += 1
                continue
            if top is None or top.frame_kind != "card_effect":
                raise ValueError(f"unbound response at {seq}")
            frame = top.resolution_id
            if progress.completed == 0:
                run = _Run(
                    locate_decision(document, r),
                    frame,
                    r.player,
                    str(first.purpose),
                    first.response_to,
                    len(menu),
                )
                current[frame] = run
                runs.append(run)
            else:
                if frame not in current:
                    # A non-card route may already have supplied the first response.
                    excluded["prior_payment_not_observed"] += 1
                    continue
                run = current[frame]
                if (
                    run.player != r.player
                    or run.purpose != first.purpose
                    or run.responding_to != first.response_to
                    or len(run.commits) != 1
                ):
                    raise ValueError(f"invalid consecutive response at {seq}")
            run.decide(r, menu)
        elif isinstance(r, EventRecord) and top is not None:
            if top.frame_kind == "card_effect" and r.timing == "card_committed":
                active = current.get(top.resolution_id)
                if active is not None:
                    active.commit(r)
                    if len(active.commits) == 2:
                        del current[top.resolution_id]
            elif top.frame_kind == "damage" and top.parent in current:
                if r.timing == "damage.before":
                    damage[top.resolution_id] = r
                elif r.timing in {"health.changed", "damage.prevented", "cards_moved"}:
                    cause = damage.get(top.resolution_id)
                    if cause is None or cause.id != r.parent:
                        continue
                    active = current[top.parent]
                    if cause.payload.get("target") != active.player:
                        continue
                    if r.timing == "cards_moved":
                        for move in r.payload["moves"]:
                            if (
                                move.get("from_owner") == active.player
                                and move.get("from_kind") in {"hand", "equipment"}
                                and move.get("to_kind") == "discard"
                            ):
                                active.direct_discards.append({"seq": seq, "card": move["card"]})
                        continue
                    if r.payload.get("target") != active.player:
                        continue
                    if cause.payload.get("source_effect") is None:
                        raise ValueError(f"unknown source of response damage at {seq}")
                    if r.timing == "damage.prevented":
                        active.prevented_seq = seq
                        active.source_effect = cause.payload["source_effect"]
                        del current[top.parent]
                        continue
                    change = r.payload["health_after"] - r.payload["health_before"]
                    if change != r.payload["health_delta"]:
                        raise ValueError(f"inconsistent health change at {seq}")
                    if change < 0:
                        active.loss = -change
                        active.health_seq = seq
                        active.source_effect = cause.payload["source_effect"]
                        del current[top.parent]
    if stack:
        raise ValueError("unclosed resolution frames")
    if not victory or reconstructed != document.final_state:
        raise ValueError("missing victory event or inconsistent final snapshot")
    return [r.as_row(document) for r in runs], excluded


def response_payment_report(document: TraceDocument) -> dict[str, Any]:
    """Summarize personal double-payment windows. Missing evidence never means zero."""

    base = {"game_id": document.game_id, "seed": document.seed, "schema": "sgs.response-payments/1"}
    try:
        if document.schema_version < 13:
            raise ValueError("trace predates response progress")
        outcome = document.outcome or {}
        if (
            outcome.get("status") != "development-terminal"
            or not outcome.get("victory")
            or document.final_state is None
        ):
            raise ValueError("not a classified complete development victory")
        rows, excluded = _collect(document)
    except (ValueError, KeyError, TypeError) as exc:
        return {**base, "status": "unavailable", "reason": str(exc), "metrics": None, "windows": []}
    results = Counter(row["result"] for row in rows)
    metrics = {
        "opportunities": len(rows),
        "materials": sum(len(row["materials"]) for row in rows),
        "direct_hp_loss": sum(row["lost_health"] for row in rows),
        "direct_discards": sum(len(row["direct_discards"]) for row in rows),
        "damage_prevented": sum(row["prevented_seq"] is not None for row in rows),
        **{
            name: results[name]
            for name in (
                "partial_then_loss",
                "complete",
                "partial_no_direct_loss",
                "declined_then_loss",
                "declined_no_direct_loss",
            )
        },
    }
    return {
        **base,
        "status": "observed",
        "metrics": metrics,
        "excluded": dict(excluded),
        "windows": rows,
    }


def render_response_payments(reports: list[dict[str, Any]]) -> str:
    """Keep the first decision as the entry point for every observed window."""

    lines = [
        "## 连续个人支付",
        "",
        "只统计同一目标结算中可核对的双次个人支付机会。其他公开响应路径单列排除。"
        "材料按实际提交计，直接掉血不等于净收益。",
        "",
    ]
    for report in reports:
        lines.append(f"### `{report['game_id']}`")
        lines.append("")
        if report["status"] != "observed":
            lines.extend([f"证据不足，`{report['reason']}`。", ""])
            continue
        metrics = report["metrics"]
        lines.extend(
            [
                f"可核对 {metrics['opportunities']} 次，完整支付 {metrics['complete']} 次，"
                f"只付一次后直接掉血 {metrics['partial_then_loss']} 次，"
                f"有其他公开响应路径排除 {report['excluded'].get('other_routes', 0)} 次。",
                "",
            ]
        )
        if not report["windows"]:
            continue
        lines.extend(
            [
                "| 起始记录 | 角色 | 帧 | 决策 | 提交 | 材料 | 掉血 | 防止记录 | 弃牌 |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in report["windows"]:
            locator = row["locator"]
            lines.append(
                f"| #{locator['seq']} | {row['player']} | {row['frame']} "
                f"| {locator['decision_id']} "
                f"| {row['commitments']} | {row['materials']} | {row['lost_health']} "
                f"| {row['prevented_seq'] or '—'} | {[x['card'] for x in row['direct_discards']]} |"
            )
        lines.append("")
    return "\n".join(lines)
