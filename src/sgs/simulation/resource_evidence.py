"""Trace-only accounting of owner resource sequences, including unchosen offers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sgs.contracts.action import SelfResourceStep, UseActiveActionView
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    StateRecord,
    TraceDocument,
)

from .trace_integrity import identity_seats, victory_frames
from .trace_report import locate_decision


@dataclass
class _Activation:
    row: dict[str, Any]
    action: UseActiveActionView
    commit: int | None = None
    started: bool = False
    cursor: int = 0
    moved: list[int] = field(default_factory=list)
    old_health: int | None = None
    old_deck: set[int] = field(default_factory=set)
    charged: tuple[int, int] | None = None
    gained: set[int] = field(default_factory=set)

    def state_change(self, state: dict[str, Any], *, direct: bool) -> None:
        player = self.action.player
        hp = state["players"][str(player)]["health"]
        zones = state["zones"]
        if direct:
            if self.old_health is not None and self.old_health > hp:
                self.charged = self.old_health, hp
            self.gained.update(self.old_deck.intersection(zones[f"hand:{player}"]))
        self.old_health = hp
        self.old_deck = set(zones["deck:"])

    def lifecycle(self, rec: InvocationRecord, member: dict[str, Any]) -> bool:
        if (rec.skill, rec.owner, rec.instance) != (
            self.action.skill,
            self.action.player,
            self.action.instance,
        ):
            raise ValueError(f"activation binding mismatch at {rec.seq}")
        if rec.status == "committed" and self.commit is None:
            self.commit = rec.invocation_id
            self.row.update(invocation_id=self.commit, commit_seq=rec.seq)
        elif self.commit is None or self.commit != rec.invocation_id:
            raise ValueError(f"activation id mismatch at {rec.seq}")
        elif rec.status == "started" and not self.started:
            self.started = True
        elif rec.status in {"completed", "terminated"} and self.started:
            if (
                self.moved
                or self.gained
                or self.charged
                or (member["alive"] and self.cursor != len(self.action.steps))
            ):
                raise ValueError(f"missing direct effect at {rec.seq}")
            if bool(self.row["death_seq"]) == member["alive"]:
                raise ValueError(f"inconsistent departure at {rec.seq}")
            self.row["end_seq"] = rec.seq
            return True
        else:
            raise ValueError(f"unexpected {rec.status} at {rec.seq}")
        return False

    def observe(self, rec: EventRecord, member: dict[str, Any], hand: list[int]) -> None:
        if not self.started or rec.status == "failed":
            raise ValueError(f"event outside a live invocation at {rec.seq}")
        owner = self.action.player
        payload = rec.payload
        if rec.targets == (owner,):
            if rec.timing == "dying.enter":
                self.row["dying"].append(rec.seq)
            elif rec.timing == "healed" and self.row["dying"] and payload.get("before") == 0:
                self.row["rescues"].append({"seq": rec.seq, "actor": rec.actor})
            elif rec.timing == "death":
                self.row["death_seq"] = rec.seq
        if rec.source_skill != self.action.skill or rec.actor != owner:
            return
        if rec.timing == "cards_moved":
            moves = payload["moves"]
            if not isinstance(moves, list):
                raise ValueError(f"missing moves at {rec.seq}")
            for move in moves:
                if (
                    not isinstance(move, dict)
                    or move.get("from_kind") != "deck"
                    or move.get("to_kind") != "hand"
                ):
                    continue
                card = move["card"]
                if (
                    type(card) is not int
                    or move["to_owner"] != owner
                    or card not in hand
                    or card not in self.gained
                    or card in self.moved
                ):
                    raise ValueError(f"draw movement mismatch at {rec.seq}")
                self.gained.remove(card)
                self.moved.append(card)
            return
        if rec.timing not in ("cards_drawn", "health.changed"):
            return
        if self.cursor >= len(self.action.steps) or rec.targets != (owner,):
            raise ValueError(f"extra or misdirected step at {rec.seq}")
        step = self.action.steps[self.cursor]
        effect: dict[str, Any] = {"seq": rec.seq, "event_id": rec.id, **step.to_dict()}
        if step.kind == "draw_cards":
            if (
                rec.timing != "cards_drawn"
                or payload["count"] != step.amount
                or payload["player"] != owner
                or len(self.moved) != step.amount
            ):
                raise ValueError(f"draw count or material mismatch at {rec.seq}")
            effect["materials"] = self.moved
            self.moved = []
        else:
            before, after = payload.get("health_before"), payload.get("health_after")
            if (
                rec.timing != "health.changed"
                or type(before) is not int
                or type(after) is not int
                or payload.get("target") != owner
                or after != member["health"]
                or self.charged != (before, after)
                or before <= 0
                or before - after != min(before, step.amount)
                or payload["health_delta"] != after - before
            ):
                raise ValueError(f"health payment mismatch at {rec.seq}")
            self.charged = None
            effect.update(before=before, after=after)
        self.row["effects"].append(effect)
        self.cursor += 1


def _menu(
    doc: TraceDocument,
    record: DecisionRecord,
    member: dict[str, Any],
    skill: str,
    steps: tuple[SelfResourceStep, ...],
) -> list[tuple[dict[str, Any], UseActiveActionView]]:
    options = record.view.options
    selected = record.selected
    if (
        record.view.kind != "options"
        or selected is None
        or selected.kind != "option"
        or len({o.handle for o in options}) != len(options)
        or selected.handle not in {o.handle for o in options}
    ):
        raise ValueError(f"invalid play selection at {record.seq}")
    result = []
    instances: set[int] = set()
    for option in options:
        action = option.action.typed() if option.action else None
        if not isinstance(action, UseActiveActionView) or action.skill != skill:
            continue
        if (
            action.player != record.player
            or not member["alive"]
            or action.steps != steps
            or [action.instance, skill] not in member["skills"]
            or action.instance in instances
        ):
            raise ValueError(f"unverified, legacy or stale active offer at {record.seq}")
        instances.add(action.instance)
        result.append(
            (
                {
                    "locator": locate_decision(doc, record).to_dict(),
                    "handle": option.handle,
                    "selected": option.handle == selected.handle,
                    "instance": action.instance,
                    "health": member["health"],
                    "effects": [],
                    "dying": [],
                    "rescues": [],
                    "death_seq": None,
                },
                action,
            )
        )
    return result


def _windows(
    doc: TraceDocument, player: int, skill: str, steps: tuple[SelfResourceStep, ...]
) -> list[dict[str, Any]]:
    rows = []
    had_grant = False
    current: _Activation | None = None
    seen: set[int] = set()
    for record, _, state in victory_frames(doc):
        member = state["players"][str(player)]
        if not had_grant:
            had_grant = any(entry[1] == skill for entry in member["skills"])
        if (
            isinstance(record, DecisionRecord)
            and record.player == player
            and record.context == "standard_military.play_action"
        ):
            if current is not None:
                raise ValueError(f"unresolved choice at {record.seq}")
            for row, action in _menu(doc, record, member, skill, steps):
                rows.append(row)
                if row["selected"]:
                    current = _Activation(row, action)
                    current.state_change(state, direct=False)
        elif isinstance(record, StateRecord) and current is not None:
            current.state_change(
                state, direct=current.commit is not None and current.commit == record.invocation_id
            )
        elif (
            isinstance(record, InvocationRecord)
            and record.owner == player
            and record.skill == skill
        ):
            if current is None or (record.status == "committed" and record.invocation_id in seen):
                raise ValueError(f"unbound invocation at {record.seq}")
            seen.add(record.invocation_id)
            if current.lifecycle(record, member):
                current = None
        elif (
            isinstance(record, EventRecord)
            and current is not None
            and current.commit is not None
            and record.invocation_id == current.commit
        ):
            current.observe(record, member, state["zones"][f"hand:{player}"])
    if not had_grant:
        raise ValueError("the specified player never held this skill")
    if current is not None:
        raise ValueError("unfinished selected activation")
    return rows


def _allies(role: str, other: str) -> bool:
    court = ("loyalist", "lord")
    return (role in court and other in court) or role == other == "rebel"


def resource_metrics(
    rows: list[dict[str, Any]], player: int, roles: dict[int, str]
) -> dict[str, int]:
    paid = [w for w in rows if w["selected"]]
    losses = [e for w in paid for e in w["effects"] if e["kind"] == "lose_health"]
    critical = [
        w
        for w in paid
        if any(e["kind"] == "lose_health" and e["before"] <= e["amount"] for e in w["effects"])
    ]
    rescues = [e for w in critical for e in w["rescues"]]
    for w in critical:
        if not w["dying"] or (not w["death_seq"] and not w["rescues"]):
            raise ValueError("cannot attribute outcome of a critical payment")
    return {
        "offered": len(rows),
        "selected": len(paid),
        "offered_above_two": sum(w["health"] > 2 for w in rows),
        "selected_above_two": sum(w["health"] > 2 for w in paid),
        "hp_paid": sum(e["before"] - e["after"] for e in losses),
        "actual_draws": sum(
            len(e["materials"]) for w in paid for e in w["effects"] if e["kind"] == "draw_cards"
        ),
        "critical_payments": len(critical),
        "death_during_critical": sum(bool(w["death_seq"]) for w in critical),
        "self_rescues": sum(e["actor"] == player for e in rescues),
        "ally_rescues": sum(
            e["actor"] != player and _allies(roles[player], roles[e["actor"]]) for e in rescues
        ),
        "other_rescues": sum(
            e["actor"] != player and not _allies(roles[player], roles[e["actor"]]) for e in rescues
        ),
    }


def active_resource_report(
    doc: TraceDocument, *, player: int, skill: str, steps: tuple[SelfResourceStep, ...]
) -> dict[str, Any]:
    """Study one specified sequence on a recorded seat, never inspect policy beliefs.

    Require an explicit expectation. Mixed trigger/active uses of this same skill,
    missing payment evidence or an older unannotated offer are not imputable.
    """
    if not steps:
        raise ValueError("an expected step sequence is required")
    base = {
        "schema": "sgs.active-resource/1",
        "game_id": doc.game_id,
        "seed": doc.seed,
        "player": player,
        "skill": skill,
        "steps": [s.to_dict() for s in steps],
    }
    try:
        roles, players, generals = identity_seats(doc)
        if skill not in doc.scenario.get("skill_catalog", {}):
            raise ValueError("missing registered skill")
        seat = players[str(player)]["seat"]
        rows = _windows(doc, player, skill, steps)
        metrics = resource_metrics(rows, player, roles)
        return {
            **base,
            "status": "observed",
            "role": roles[player],
            "seat": seat,
            "general": generals[seat - 1] if generals else None,
            "metrics": metrics,
            "windows": rows,
        }
    except (KeyError, ValueError, IndexError, TypeError) as error:
        return {
            **base,
            "status": "unavailable",
            "reason": str(error),
            "metrics": None,
            "windows": [],
        }
