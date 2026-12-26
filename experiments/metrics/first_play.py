"""Did a seat ever see a play choice other than ending its play phase?"""

from __future__ import annotations

from typing import Any

from sgs.contracts.trace import DecisionRecord, EventRecord, SetValue, StateRecord, TraceDocument
from sgs.simulation.trace_integrity import identity_seats, victory_frames
from sgs.simulation.trace_report import MetricObservation, TraceMetric, locate_record


def _seats(document: TraceDocument) -> MetricObservation:
    roles, players, generals = identity_seats(document)
    seats: dict[int, dict[str, Any]] = {
        seat: {
            "seat": seat,
            "role": role,
            "general_id": generals[seat - 1] if generals else None,
            "first_menu": None,
            "first_alternative": None,
            "first_skip": None,
            "death": None,
            "other_prompts_before_first_alternative": 0,
        }
        for seat, role in sorted(roles.items())
    }
    evidence = []
    for record, _, _ in victory_frames(document):
        if isinstance(record, StateRecord):
            for op in record.operations:
                if (
                    len(op.path) == 3
                    and op.path[0] == "players"
                    and op.path[2] == "alive"
                    and isinstance(op, SetValue)
                    and op.value is False
                ):
                    row = seats[int(op.path[1])]
                    if row["death"] is not None:
                        raise ValueError("repeated death outside the supported scope")
                    row["death"] = record.seq
                    evidence.append(locate_record(document, record))
        elif (
            isinstance(record, EventRecord)
            and record.timing == "phase.skipped"
            and record.payload.get("phase") == "play"
        ):
            row = seats[record.payload["player"]]
            if row["first_skip"] is None and row["first_alternative"] is None:
                row["first_skip"] = record.seq
                evidence.append(locate_record(document, record))
        elif isinstance(record, DecisionRecord):
            row = seats[int(record.player)]
            if row["first_alternative"] is not None or row["death"] is not None:
                continue
            if record.context != "standard_military.play_action":
                if record.context != "standard_military.identity/select-general":
                    row["other_prompts_before_first_alternative"] += 1
                continue
            view = record.view
            if (
                view.kind != "options"
                or view.opaque_constraints
                or not view.options
                or any(opt.action is None for opt in view.options)
            ):
                raise ValueError("incomplete play menu")
            non_end = any(
                opt.action is not None and opt.action.kind != "end_play" for opt in view.options
            )
            if row["first_menu"] is None or non_end:
                evidence.append(locate_record(document, record))
            if row["first_menu"] is None:
                row["first_menu"] = record.seq
            if non_end:
                row["first_alternative"] = record.seq

    for seat, row in seats.items():
        if bool(players[str(seat)]["alive"]) != (row["death"] is None):
            raise ValueError("missing death transition or unsupported revival")
        row["result"] = (
            "offered"
            if row["first_alternative"] is not None
            else "died_before_offer"
            if row["death"] is not None
            else "ended_alive_without_offer"
        )
    return MetricObservation(list(seats.values()), unit="seat_histories", evidence=tuple(evidence))


def diagnostic(document: TraceDocument) -> MetricObservation:
    try:
        return _seats(document)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        return MetricObservation(None, unavailable_reason=str(exc))


SGS_METRICS = (
    TraceMetric(
        "first_play",
        "仅决胜局。各席首个出牌菜单、首次有结束以外选项、此前跳过出牌与死亡。"
        "可响应或发动其他技能的窗口另计询问次数，不能据此推断没有参与对局。",
        diagnostic,
    ),
)
