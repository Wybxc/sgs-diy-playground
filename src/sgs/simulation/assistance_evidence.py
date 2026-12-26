"""Trace-only evidence for defensive payments and assistance with a declared attack."""

from __future__ import annotations

from typing import Any

from sgs.contracts.action import CommitCardActionView
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, TraceDocument

from .trace_integrity import identity_seats, victory_records
from .trace_report import locate_decision, locate_event


def _menu(row: DecisionRecord, invocation: InvocationRecord) -> dict[str, CommitCardActionView]:
    view = row.view
    if (
        row.source_skill != invocation.skill
        or row.player == invocation.owner
        or view.kind != "optional"
        or len(view.children) != 1
        or view.children[0].kind != "options"
        or not view.children[0].options
    ):
        raise ValueError(f"invalid assistance invitation at {row.seq}")
    menu = {}
    for option in view.children[0].options:
        action = option.action.typed() if option.action is not None else None
        if (
            not isinstance(action, CommitCardActionView)
            or action.player != row.player
            or not action.purpose
            or option.handle in menu
        ):
            raise ValueError(f"incomplete provider action at {row.seq}")
        menu[option.handle] = action
    if (
        len(
            {
                (
                    a.operation,
                    a.purpose,
                    a.beneficiary,
                    a.source_player,
                    a.response_to,
                    a.response_progress,
                    a.use_target,
                )
                for a in menu.values()
            }
        )
        != 1
    ):
        raise ValueError(f"ambiguous protection target at {row.seq}")
    return menu


def _selected(
    row: DecisionRecord, menu: dict[str, CommitCardActionView]
) -> CommitCardActionView | None:
    selected = row.selected
    if selected is not None and selected.kind == "none" and not selected.items:
        return None
    if (
        selected is None
        or selected.kind != "some"
        or len(selected.items) != 1
        or selected.items[0].kind != "option"
        or selected.items[0].handle not in menu
    ):
        raise ValueError(f"unmatched provider selection at {row.seq}")
    handle = selected.items[0].handle
    assert handle is not None
    action = menu[handle]
    if not action.materials or len(action.materials) != action.material_count:
        raise ValueError(f"unknown selected materials at {row.seq}")
    return action


def _confirm(row: dict[str, Any], action: CommitCardActionView, event: EventRecord) -> None:
    p = event.payload
    targeted = "declared_target" in row
    if (
        event.actor != row["beneficiary"]
        or p.get("player") != row["beneficiary"]
        or p.get("provided_by") != row["player"]
        or p.get("assisting_skill") != row["skill"]
        or p.get("assisting_instance") != row["instance"]
        or p.get("operation") != ("use" if targeted else "play")
        or (targeted and p.get("declared_target") != row["declared_target"])
        or p.get("name") != action.name
        or p.get("materials") != row["selected_materials"]
        or p.get("virtual") is not action.virtual
        or event.source_skill != action.source_skill
        or p.get("source_instance") != action.source_instance
        or p.get("source_equipment") != action.source_equipment
        or row["move_seq"] is None
    ):
        raise ValueError(f"provider commitment differs from selection or move at {event.seq}")
    row["materials"] = list(p["materials"])


def _collect(document: TraceDocument, *, targeted: bool = False) -> list[dict[str, Any]]:
    roles, players, generals = identity_seats(document)
    active: dict[int, InvocationRecord] = {}
    pending: dict[int, tuple[dict[str, Any], CommitCardActionView]] = {}
    paid: set[int] = set()
    opening: dict[int, tuple[dict[str, Any], CommitCardActionView]] = {}
    targets: dict[int, int] = {}
    declined: dict[int, list[dict[str, Any]]] = {}
    invitations: set[tuple[int, int]] = set()
    outside: set[int] = set()
    rows: list[dict[str, Any]] = []
    for record, frame in victory_records(document):
        if isinstance(record, InvocationRecord):
            key = record.invocation_id
            if record.status == "started":
                if key in active:
                    raise ValueError(f"duplicate invocation at {record.seq}")
                active[key] = record
            elif record.status in ("completed", "terminated", "failed"):
                if key in pending or key in opening:
                    raise ValueError(f"missing provider commitment before {record.seq}")
                active.pop(key, None)
            continue
        if isinstance(record, DecisionRecord) and record.context.endswith("/assist"):
            key = record.invocation_id
            if key is None or key not in active or key in pending or key in paid:
                raise ValueError(f"missing or reused assistance invocation at {record.seq}")
            invocation = active[key]
            if (key, record.player) in invitations:
                raise ValueError(f"repeated provider invitation in one invocation at {record.seq}")
            invitations.add((key, record.player))
            if record.context != f"{invocation.skill}/assist":
                raise ValueError(f"invalid assistance origin at {record.seq}")
            menu = _menu(record, invocation)
            offered = next(iter(menu.values()))
            eligible = ("slash_use",) if targeted else ("evade", "slash_play")
            if offered.purpose not in eligible:
                if key in declined:
                    raise ValueError(f"assistance purpose changed at {record.seq}")
                outside.add(key)
                continue
            if (
                offered.operation != "play"
                or offered.beneficiary != invocation.owner
                or record.player not in roles
                or invocation.owner not in roles
                or key in outside
            ):
                raise ValueError(f"inconsistent assistance at {record.seq}")
            choice = _selected(record, menu)
            player = players[str(record.player)]
            seat = player["seat"]
            row: dict[str, Any] = {
                "locator": locate_decision(document, record).to_dict(),
                "resolution_id": frame.resolution_id if frame else None,
                "player": record.player,
                "role": roles[record.player],
                "seat": seat,
                "general": generals[seat - 1] if generals else player["name"],
                "beneficiary": invocation.owner,
                "beneficiary_role": roles[invocation.owner],
                "skill": invocation.skill,
                "instance": invocation.instance,
                "purpose": offered.purpose,
                "response_to": offered.response_to,
                "source_player": offered.source_player,
                "offered": len(menu),
                "selected": choice is not None,
                "selected_materials": [m.id for m in (choice.materials or ())] if choice else [],
                "later_payment_seq": None,
                "move_seq": None,
                "commit": None,
                "materials": [],
            }
            if targeted:
                target = offered.use_target
                if (
                    target is None
                    or target not in roles
                    or target == invocation.owner
                    or targets.setdefault(key, target) != target
                ):
                    raise ValueError(f"missing or inconsistent use target at {record.seq}")
                row.update(
                    declared_target=target,
                    target_role=roles[target],
                    target_general=generals[players[str(target)]["seat"] - 1]
                    if generals
                    else players[str(target)]["name"],
                    opened=None,
                )
            rows.append(row)
            if choice is not None:
                pending[key] = row, choice
            else:
                declined.setdefault(key, []).append(row)
            continue
        if not isinstance(record, EventRecord):
            continue
        key = record.invocation_id
        if record.timing == "cards_moved" and key is not None and key in pending:
            row, _ = pending[key]
            moved = [m["card"] for m in record.payload["moves"] if m["to_kind"] == "processing"]
            if moved and record.actor == row["player"]:
                if row["move_seq"] is not None or moved != row["selected_materials"]:
                    raise ValueError(f"provider movement differs at {record.seq}")
                row["move_seq"] = record.seq
        if record.timing == "card_committed" and record.payload.get("provided_by") is not None:
            if key is not None and key in outside:
                continue
            if key is None or key not in pending:
                raise ValueError(f"unlinked provider commitment at {record.seq}")
            row, action = pending.pop(key)
            _confirm(row, action, record)
            row["commit"] = locate_event(document, record).to_dict()
            paid.add(key)
            if targeted:
                opening[key] = row, action
            for earlier in declined.pop(key, []):
                earlier["later_payment_seq"] = record.seq
        if (
            targeted
            and record.timing == "card_use.opened"
            and record.payload.get("provided_by") is not None
            and key not in outside
        ):
            if key is None or key not in opening:
                raise ValueError(f"unlinked assisted use at {record.seq}")
            row, action = opening.pop(key)
            payload = record.payload
            if (
                payload.get("provided_by") != row["player"]
                or payload.get("user") != row["beneficiary"]
                or payload.get("operation") != "use"
                or payload.get("name") != action.name
                or payload.get("materials") != row["materials"]
                or payload.get("targets") != [row["declared_target"]]
                or type(payload.get("card_use")) is not int
            ):
                raise ValueError(f"assisted use differs from declared payment at {record.seq}")
            row["opened"] = locate_event(document, record).to_dict()
            row["card_use"] = payload["card_use"]
    if pending or opening:
        raise ValueError("unterminated provider choice")
    return rows


def assistance_metrics(rows: list[dict[str, Any]]) -> dict[str, int]:
    paid = [row for row in rows if row["commit"] is not None]
    rebel = [row for row in paid if row["role"] == "rebel" and row["beneficiary_role"] == "lord"]
    return {
        "opportunities": len(rows),
        "selected": sum(int(r["selected"]) for r in rows),
        "committed": len(paid),
        "declined_then_covered": sum(r["later_payment_seq"] is not None for r in rows),
        "materials": sum(len(r["materials"]) for r in paid),
        "answer_own_attack": sum(r["player"] == r["source_player"] for r in paid),
        "rebel_to_lord": len(rebel),
        "rebel_to_lord_own_attack": sum(r["player"] == r["source_player"] for r in rebel),
    }


def declared_metrics(rows: list[dict[str, Any]]) -> dict[str, int]:
    """One opportunity per offered payment. A later helper may cover a refusal."""
    paid = [row for row in rows if row["commit"] is not None]
    own = [row for row in rows if row["player"] == row["declared_target"]]
    paid_own = [row for row in own if row["commit"] is not None]
    return {
        "opportunities": len(rows),
        "offered_against_self": len(own),
        "paid_against_self": len(paid_own),
        "self_materials": sum(len(r["materials"]) for r in paid_own),
        "declined_self_then_covered": sum(r["later_payment_seq"] is not None for r in own),
        "paid_against_others": len(paid) - len(paid_own),
        "materials": sum(len(r["materials"]) for r in paid),
    }


def declared_assistance_report(document: TraceDocument) -> dict[str, Any]:
    """Link the disclosed recipient to the provider, commitment and initial use."""
    return _report(document, targeted=True)


def defensive_assistance_report(document: TraceDocument) -> dict[str, Any]:
    return _report(document, targeted=False)


def _report(document: TraceDocument, *, targeted: bool) -> dict[str, Any]:
    """Expose the observed opportunity denominator separately from payment."""

    base = {
        "schema": "sgs.declared-assistance/1" if targeted else "sgs.defensive-assistance/1",
        "game_id": document.game_id,
        "seed": document.seed,
    }
    try:
        rows = _collect(document, targeted=targeted)
    except (ValueError, KeyError, TypeError, IndexError) as error:
        return {
            **base,
            "status": "unavailable",
            "reason": str(error),
            "metrics": None,
            "windows": [],
        }
    metrics = declared_metrics(rows) if targeted else assistance_metrics(rows)
    return {**base, "status": "observed", "metrics": metrics, "windows": rows}


def render_assistance(reports: list[dict[str, Any]]) -> str:
    """Markdown links use stable numbers from the recorded game, never a row offset."""

    lines = ["## 防御协助", "", "按提供者实际收到的询问计数。同一次发动可能询问多名角色。", ""]
    for report in reports:
        lines.append(f"### {report['game_id']} · {report['seed']}")
        lines.append("")
        metrics = report["metrics"]
        if metrics is None:
            lines.extend([f"未计入（{report['reason']}）", ""])
            continue
        lines.extend(
            [
                f"询问 {metrics['opportunities']} 次，选择支付 {metrics['selected']} 次，"
                f"实际承诺 {metrics['committed']} 次，共 {metrics['materials']} 张材料。",
                "",
            ]
        )
        for row in report["windows"]:
            loc = row["locator"]
            commit = row["commit"]
            result = (
                "拒绝"
                if commit is None
                else (f"移牌 #{row['move_seq']} → 承诺 #{commit['seq']}，实体 {row['materials']}")
            )
            if row["later_payment_seq"] is not None:
                result += f"，同次调用由他人在 #{row['later_payment_seq']} 支付"
            lines.append(
                f"- #{loc['seq']} 决策 {loc['decision_id']} · 调用 {loc['invocation_id']} "
                f"· {row['player']} 号（{row['role']}）为 {row['beneficiary']} 号响应，{result}"
            )
        lines.append("")
    return "\n".join(lines)
