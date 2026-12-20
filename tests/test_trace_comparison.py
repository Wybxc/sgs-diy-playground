"""Read-only paired comparisons over saved trace groups."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from sgs.contracts.ids import EventId, InvocationId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord, InvocationStatus, TraceDocument
from sgs.simulation.development_cli import main
from sgs.simulation.trace_comparison import (
    TRACE_COMPARISON_SCHEMA,
    compare_trace_groups,
    render_trace_comparison_markdown,
)
from sgs.trace.serde import document_to_json
from tests.test_trace_report import _minimal_document

SKILL = "test.compare.skill"


def _invocations(*statuses: InvocationStatus) -> tuple[InvocationRecord, ...]:
    return tuple(
        InvocationRecord(
            seq=index,
            invocation_id=InvocationId(1),
            skill=SkillId(SKILL),
            owner=PlayerId(1),
            instance=None,
            status=status,
        )
        for index, status in enumerate(statuses, start=1)
    )


def _trace(
    game_id: str,
    seed: int,
    status: str,
    *,
    winners: list[int] | None = None,
    phases: int = 0,
    turns: int = 0,
    actions: int = 0,
    records: tuple[Any, ...] = (),
    scenario_updates: dict[str, Any] | None = None,
) -> TraceDocument:
    document = _minimal_document(
        game_id,
        seed,
        status,
        winners=winners,
        phases_played=phases,
        turns_started=turns,
        actions_taken=actions,
        records=records,
    )
    if scenario_updates:
        document = replace(document, scenario={**document.scenario, **scenario_updates})
    return document


def _groups() -> tuple[tuple[TraceDocument, ...], tuple[TraceDocument, ...]]:
    baseline = (
        _trace(
            "base-1",
            1,
            "development-terminal",
            winners=[1],
            phases=3,
            turns=1,
            actions=10,
            records=_invocations("opportunity"),
            scenario_updates={"content": {"version": "a"}, "policy": "structured"},
        ),
        _trace(
            "base-2",
            2,
            "capped",
            phases=4,
            turns=2,
            actions=20,
            records=_invocations("opportunity"),
        ),
        _trace(
            "base-3",
            3,
            "development-terminal",
            winners=[1],
            phases=5,
            turns=2,
            actions=30,
            records=_invocations("opportunity"),
        ),
        _trace("base-4", 4, "rule-violation"),
        _trace("base-5", 5, "development-terminal", winners=[1]),
        _trace("base-6", 6, "capped"),
    )
    treatment = (
        _trace(
            "treat-1",
            1,
            "development-terminal",
            winners=[1],
            phases=4,
            turns=2,
            actions=15,
            records=_invocations("opportunity", "committed", "started", "completed"),
            scenario_updates={"content": {"version": "b"}, "policy": "uniform"},
        ),
        _trace(
            "treat-2",
            2,
            "development-terminal",
            winners=[4],
            phases=5,
            turns=2,
            actions=25,
            records=_invocations("opportunity", "committed", "started", "completed"),
        ),
        _trace(
            "treat-3",
            3,
            "development-terminal",
            winners=[2],
            phases=5,
            turns=2,
            actions=30,
            records=_invocations("opportunity", "committed", "started", "completed"),
        ),
        _trace("treat-4", 4, "development-terminal", winners=[1]),
        _trace(
            "treat-5",
            5,
            "development-terminal",
            winners=[1],
            scenario_updates={"max_actions": 999},
        ),
        _trace("treat-7", 7, "capped"),
    )
    return baseline, treatment


def test_read_only_trace_comparison_pairs_compatible_seeds_and_excludes_failures() -> None:
    baseline, treatment = _groups()

    report = compare_trace_groups(
        baseline,
        treatment,
        expected_skills={SKILL: "trigger"},
    )

    assert report["schema"] == TRACE_COMPARISON_SCHEMA
    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    pairing = report["pairing"]
    assert pairing["paired_seeds"] == [1, 2, 3, 4, 5]
    assert pairing["compatible_seeds"] == [1, 2, 3, 4]
    assert pairing["successful_seeds"] == [1, 2, 3]
    assert pairing["unpaired_baseline_seeds"] == [6]
    assert pairing["unpaired_treatment_seeds"] == [7]
    assert pairing["incompatible_pairs"] == {"5": {"fields": ["max_actions"]}}
    assert pairing["variable_scenario_fields_ignored"] == ["content", "policy"]
    assert [item["compatible"] for item in pairing["per_seed"]] == [True, True, True, True, False]

    paired = report["paired"]
    assert paired["status_changes"] == {
        "2": {"baseline": "capped", "treatment": "development-terminal"},
        "4": {"baseline": "rule-violation", "treatment": "development-terminal"},
    }
    action_diff = paired["progress_metric_differences"]["actions_taken"]
    assert action_diff == {
        "paired_differences": {"1": 5, "2": 5, "3": 0},
        "total_difference": 10,
        "positive_seeds": 2,
        "zero_seeds": 1,
        "negative_seeds": 0,
        "observed_for_all_pairs": True,
        "missing_seeds": [],
    }
    assert paired["terminal_outcome_agreement"] == {
        "paired_terminal_runs": 2,
        "classified_terminal_runs": 2,
        "unclassified_terminal_runs": 0,
        "same_outcome_runs": 1,
        "same_victory_runs": 1,
    }
    skill = paired["skill_metric_differences"][SKILL]
    assert skill["opportunities"]["total_difference"] == 0
    assert skill["committed"]["paired_differences"] == {"1": 1, "2": 1, "3": 1}
    assert skill["committed"]["total_difference"] == 3
    assert skill["completed"]["total_difference"] == 3
    assert report["baseline"]["dataset"]["document_count"] == 6
    assert report["treatment"]["dataset"]["document_count"] == 6

    markdown = render_trace_comparison_markdown(report)
    assert "# Trace-first 只读配对比较报告" in markdown
    assert "不兼容配对：seed 5: max_actions" in markdown
    assert "| 2 | capped | development-terminal |" in markdown
    assert "| `test.compare.skill` | `committed` | True | 3 | 3/0/0 |" in markdown
    assert "仅比较两组已保存语义轨迹，不重新模拟" in markdown


def test_trace_comparison_requires_unique_seeds_and_nonempty_groups() -> None:
    baseline, treatment = _groups()
    with pytest.raises(ValueError, match="duplicate seed 1"):
        compare_trace_groups((*baseline, baseline[0]), treatment)
    with pytest.raises(ValueError, match="at least one baseline"):
        compare_trace_groups((), treatment)
    with pytest.raises(ValueError, match="at least one treatment"):
        compare_trace_groups(baseline, ())


def test_trace_comparison_pairs_resource_and_complexity_scalars_without_resimulation() -> None:
    def event(
        seq: int,
        timing: str,
        *,
        actor: PlayerId,
        payload: dict[str, Any],
        source_skill: SkillId | None = None,
    ) -> EventRecord:
        return EventRecord(
            seq=seq,
            id=EventId(seq),
            parent=None,
            timing=timing,
            actor=actor,
            targets=(actor,),
            source_card=None,
            source_skill=source_skill,
            summary=timing,
            payload=payload,
        )

    p1 = PlayerId(1)
    move_skill = SkillId("test.compare.move")
    baseline = _trace(
        "base-resource-1",
        1,
        "development-terminal",
        winners=[1],
        records=(
            event(
                1,
                "cards_moved",
                actor=p1,
                source_skill=move_skill,
                payload={
                    "reason": "baseline move",
                    "moves": [
                        {
                            "card": 1,
                            "from_kind": "equipment",
                            "from_owner": 2,
                            "to_kind": "hand",
                            "to_owner": 1,
                        }
                    ],
                },
            ),
            event(2, "cards_drawn", actor=p1, payload={"player": 1, "count": 1}),
            event(
                3,
                "damage.after",
                actor=p1,
                payload={"source": 1, "target": 2, "amount": 2},
            ),
        ),
    )
    treatment = _trace(
        "treat-resource-1",
        1,
        "development-terminal",
        winners=[1],
        records=(
            event(
                1,
                "cards_moved",
                actor=p1,
                source_skill=move_skill,
                payload={
                    "reason": "treatment move",
                    "moves": [
                        {
                            "card": 1,
                            "from_kind": "equipment",
                            "from_owner": 2,
                            "to_kind": "hand",
                            "to_owner": 1,
                        },
                        {
                            "card": 2,
                            "from_kind": "deck",
                            "to_kind": "hand",
                            "to_owner": 1,
                        },
                    ],
                },
            ),
            event(2, "cards_drawn", actor=p1, payload={"player": 1, "count": 3}),
            event(
                3,
                "damage.after",
                actor=p1,
                payload={"source": 1, "target": 2, "amount": 3},
            ),
            event(
                4,
                "healed",
                actor=p1,
                payload={"target": 2, "recovered": 2},
            ),
        ),
        scenario_updates={"content": {"version": "b"}, "policy": "uniform"},
    )

    report = compare_trace_groups((baseline,), (treatment,))

    differences = report["paired"]["trace_metric_differences"]
    assert set(differences) == {
        "resources",
        "targeting_and_responses",
        "decision_agency",
        "complexity",
        "cards_moved_by_source_skill",
        "cards_drawn_by_source_skill",
        "damage_by_source_skill",
        "healing_by_source_skill",
    }
    resources = differences["resources"]
    assert resources["card_moves_total"]["paired_differences"] == {"1": 1}
    assert resources["cards_drawn_total"]["total_difference"] == 2
    assert resources["damage_total"]["total_difference"] == 1
    assert resources["damage_unattributed_total"]["total_difference"] == 0
    assert resources["healing_total"]["total_difference"] == 2
    assert differences["targeting_and_responses"]["other_targets_total"] == {
        "paired_differences": {"1": 0},
        "total_difference": 0,
        "positive_seeds": 0,
        "zero_seeds": 1,
        "negative_seeds": 0,
        "observed_for_all_pairs": True,
        "missing_seeds": [],
    }
    assert differences["complexity"]["events"]["total_difference"] == 1
    assert differences["complexity"]["decisions"]["total_difference"] == 0
    assert differences["cards_moved_by_source_skill"]["test.compare.move"][
        "paired_differences"
    ] == {"1": 1}
    assert differences["cards_drawn_by_source_skill"]["unattributed"]["total_difference"] == 2

    markdown = render_trace_comparison_markdown(report)
    assert "资源、响应、决策与复杂度差异" in markdown
    assert "| `resources` | `card_moves_total` | True | 1 | 1/0/0 |" in markdown
    assert "cards_moved_by_source_skill" not in markdown
    assert "按来源技能的牌移动、摸牌、伤害与治疗配对差保留在 JSON 明细" in markdown
    assert "resource and complexity differences" in " ".join(report["limitations"])


def test_trace_comparison_classifies_draw_terminal_and_unclassified_terminal_separately() -> None:
    def draw_trace(game_id: str, seed: int) -> TraceDocument:
        document = _trace(game_id, seed, "development-terminal")
        return replace(
            document,
            outcome={
                "status": "development-terminal",
                "stop_reason": "draw_piles_insufficient",
                "draw": {"reason": "draw_piles_insufficient"},
            },
        )

    same_draw = compare_trace_groups(
        (draw_trace("base-draw", 9),),
        (draw_trace("treat-draw", 9),),
    )
    assert same_draw["paired"]["terminal_outcome_agreement"] == {
        "paired_terminal_runs": 1,
        "classified_terminal_runs": 1,
        "unclassified_terminal_runs": 0,
        "same_outcome_runs": 1,
        "same_victory_runs": 0,
    }

    malformed = replace(
        draw_trace("treat-unclassified", 9),
        outcome={"status": "development-terminal", "stop_reason": "unknown"},
    )
    unclassified = compare_trace_groups((draw_trace("base-draw", 9),), (malformed,))
    assert unclassified["paired"]["terminal_outcome_agreement"] == {
        "paired_terminal_runs": 1,
        "classified_terminal_runs": 0,
        "unclassified_terminal_runs": 1,
        "same_outcome_runs": 0,
        "same_victory_runs": 0,
    }


def test_cli_compare_reads_saved_trace_groups_without_resimulation(
    tmp_path: Path,
    capsys: Any,
) -> None:
    baseline, treatment = _groups()
    baseline_dir = tmp_path / "baseline"
    treatment_dir = tmp_path / "treatment"
    baseline_dir.mkdir()
    treatment_dir.mkdir()
    for directory, docs in ((baseline_dir, baseline), (treatment_dir, treatment)):
        for document in docs:
            (directory / f"{document.game_id}.trace.json").write_text(
                document_to_json(document, indent=2),
                encoding="utf-8",
            )
    json_path = tmp_path / "comparison.json"
    markdown_path = tmp_path / "comparison.md"

    code = main(
        [
            "compare",
            str(baseline_dir),
            str(treatment_dir),
            "--expected-skill",
            f"{SKILL}=trigger",
            "--json-out",
            str(json_path),
            "--markdown-out",
            str(markdown_path),
            "--json",
        ]
    )

    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == TRACE_COMPARISON_SCHEMA
    assert report["pairing"]["successful_seeds"] == [1, 2, 3]
    action_diff = report["paired"]["progress_metric_differences"]["actions_taken"]
    assert action_diff["total_difference"] == 10
    assert json.loads(json_path.read_text(encoding="utf-8")) == report
    markdown = markdown_path.read_text(encoding="utf-8")
    assert markdown == render_trace_comparison_markdown(report)

    duplicate_dir = tmp_path / "duplicates"
    duplicate_dir.mkdir()
    for index in range(2):
        (duplicate_dir / f"copy-{index}.trace.json").write_text(
            document_to_json(replace(baseline[0], game_id=f"base-copy-{index}"), indent=2),
            encoding="utf-8",
        )
    assert main(["compare", str(duplicate_dir), str(treatment_dir)]) == 1
    assert "duplicate seed" in capsys.readouterr().err
