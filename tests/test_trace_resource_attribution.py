"""Trace-first resource attribution distinguishes sources, targets and causes."""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import EventId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord, TraceDocument
from sgs.simulation.trace_report import analyze_traces, render_trace_report_markdown


def _document(
    game_id: str,
    seed: int,
    status: str,
    records: tuple[EventRecord, ...],
) -> TraceDocument:
    players = {
        str(seat): {
            "name": f"G{seat}",
            "seat": seat,
            "health": 4,
            "max_health": 4,
            "alive": True,
            "role": None,
            "faction": "test",
        }
        for seat in (1, 2)
    }
    outcome: dict[str, Any] = {
        "status": status,
        "stop_reason": "identity_victory" if status == "development-terminal" else "test",
        "alive": [1] if status == "development-terminal" else [1, 2],
        "victory": (
            {"side": "lord", "winners": [1], "reason": "test"}
            if status == "development-terminal"
            else None
        ),
    }
    return TraceDocument(
        game_id=game_id,
        rules_version="test-rules",
        seed=seed,
        policies={"1": "test@1", "2": "test@1"},
        initial_state={"players": players},
        records=records,
        final_state={"players": players},
        outcome=outcome,
        scenario={
            "mode": "development-not-admitted",
            "ruleset": "standard-military",
            "max_phases": 96,
            "max_actions": 300,
        },
    )


def _event(
    seq: int,
    timing: str,
    *,
    actor: PlayerId | None = None,
    targets: tuple[PlayerId, ...] = (),
    source_skill: SkillId | None = None,
    payload: dict[str, Any] | None = None,
) -> EventRecord:
    return EventRecord(
        seq=seq,
        id=EventId(seq),
        parent=None,
        timing=timing,
        actor=actor,
        targets=targets,
        source_card=None,
        source_skill=source_skill,
        summary=timing,
        payload=payload or {},
    )


def test_resource_metrics_attribute_moves_draws_damage_and_healing_to_their_sources() -> None:
    p1, p2 = PlayerId(1), PlayerId(2)
    move_skill = SkillId("test.resource.move")
    draw_skill = SkillId("test.resource.draw")
    damage_skill = SkillId("test.resource.damage")
    heal_skill = SkillId("test.resource.heal")
    records = (
        _event(
            1,
            "cards_moved",
            actor=p1,
            targets=(p1,),
            source_skill=move_skill,
            payload={
                "reason": "测试：从公开装备区获得",
                "moves": [
                    {
                        "card": 11,
                        "from_kind": "equipment",
                        "from_owner": 2,
                        "to_kind": "hand",
                        "to_owner": 1,
                    }
                ],
            },
        ),
        _event(
            2,
            "cards_moved",
            payload={
                "reason": "测试：离场清理",
                "moves": [
                    {
                        "card": 12,
                        "from_kind": "hand",
                        "from_owner": 2,
                        "to_kind": "discard",
                    }
                ],
            },
        ),
        _event(
            3,
            "cards_drawn",
            actor=p2,
            targets=(p2,),
            source_skill=draw_skill,
            payload={"player": 2, "count": 2},
        ),
        _event(
            4,
            "damage.after",
            actor=p1,
            targets=(p2,),
            source_skill=damage_skill,
            payload={"source": 1, "target": 2, "amount": 2},
        ),
        _event(
            5,
            "damage.after",
            actor=None,
            targets=(p2,),
            payload={"source": None, "target": 2, "amount": 1},
        ),
        _event(
            6,
            "healed",
            actor=p1,
            targets=(p2,),
            source_skill=heal_skill,
            payload={"target": 2, "recovered": 2},
        ),
        _event(
            7,
            "healed",
            actor=p2,
            targets=(p2,),
            payload={"target": 2, "recovered": 1},
        ),
    )
    excluded = (
        _event(
            1,
            "damage.after",
            actor=p1,
            targets=(p2,),
            source_skill=damage_skill,
            payload={"source": 1, "target": 2, "amount": 99},
        ),
        _event(
            2,
            "healed",
            actor=p1,
            targets=(p2,),
            source_skill=heal_skill,
            payload={"target": 2, "recovered": 99},
        ),
    )

    report = analyze_traces(
        (
            _document("included", 1, "development-terminal", records),
            _document("failed", 2, "rule-violation", excluded),
        )
    )

    resources = report["resources"]
    assert resources["included_status_counts"] == {"development-terminal": 1}
    moves = resources["card_moves"]
    assert moves["total_moves"] == 2
    assert moves["by_source_actor"] == {"1": 1, "unattributed": 1}
    assert moves["by_reason"] == {
        "测试：从公开装备区获得": 1,
        "测试：离场清理": 1,
    }
    acquired = next(
        item
        for item in moves["by_transition"]
        if (item["from_zone"], item["to_zone"]) == ("equipment", "hand")
    )
    assert acquired["by_source_skill"] == {"test.resource.move": 1}
    assert acquired["by_source_actor"] == {"1": 1}
    assert acquired["by_reason"] == {"测试：从公开装备区获得": 1}
    assert acquired["evidence"][0]["seq"] == 1
    cleanup = next(
        item
        for item in moves["by_transition"]
        if (item["from_zone"], item["to_zone"]) == ("hand", "discard")
    )
    assert cleanup["by_source_actor"] == {"unattributed": 1}
    assert cleanup["evidence"][0]["seq"] == 2

    draws = resources["draws"]
    assert draws["by_player"] == {"2": 2}
    assert draws["by_source_skill"] == {"test.resource.draw": 2}
    assert draws["evidence"][0]["seq"] == 3

    health = resources["health"]
    assert health["damage_dealt_by_player"] == {"1": 2}
    assert health["damage_taken_by_player"] == {"2": 3}
    assert health["damage_dealt_by_source_skill"] == {
        "test.resource.damage": 2,
        "unattributed": 1,
    }
    assert health["unattributed_damage_total"] == 1
    assert health["healed_by_source_player"] == {"1": 2, "2": 1}
    assert health["heal_events_by_source_player"] == {"1": 1, "2": 1}
    assert health["healed_by_target_player"] == {"2": 3}
    assert health["heal_events_by_target_player"] == {"2": 2}
    assert health["healed_by_source_skill"] == {
        "test.resource.heal": 2,
        "unattributed": 1,
    }
    # Legacy aliases remain target-received totals, as documented in scope_note.
    assert health["healed_by_player"] == health["healed_by_target_player"]
    assert health["heal_events_by_player"] == health["heal_events_by_target_player"]
    assert "target-received aliases" in resources["scope_note"]
    assert [item["seq"] for item in health["evidence"]] == [4, 5]
    assert [item["seq"] for item in health["heal_evidence"]] == [6, 7]

    markdown = render_trace_report_markdown(report)
    assert "牌移动来源（按事件行为者）" in markdown
    assert "伤害制造（按来源角色）" in markdown
    assert "无来源伤害" in markdown
    assert "治疗恢复（按受益目标）" in markdown
    assert "治疗来源（按行为者）" in markdown
