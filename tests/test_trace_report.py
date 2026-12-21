"""Trace-first reports: no re-simulation, stratified metrics, evidence locators."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from generals.sun_quan import ZHIHENG, SunQuan
from sgs.contracts.action import CommitCardActionView, MaterialView
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import DecisionId, EventId, InvocationId, PlayerId, SkillId
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    InvocationStatus,
    ResolutionRecord,
    TraceDocument,
)
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.simulation.development_cli import main
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.trace_report import (
    MetricObservation,
    TraceMetric,
    analyze_traces,
    locate_record,
    render_trace_report_markdown,
)
from sgs.trace.serde import document_to_json

ROSTER = {
    PlayerId(1): Role.LORD,
    PlayerId(2): Role.LOYALIST,
    PlayerId(3): Role.LOYALIST,
    PlayerId(4): Role.REBEL,
    PlayerId(5): Role.REBEL,
    PlayerId(6): Role.REBEL,
    PlayerId(7): Role.REBEL,
    PlayerId(8): Role.RENEGADE,
}


def _content() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.trace-report",
            version="1",
            generals=(SunQuan,),
        ),
        digest="c" * 64,
    )
    return registry.resolve()


def _minimal_document(
    game_id: str,
    seed: int,
    status: str,
    *,
    winners: list[int] | None = None,
    alive: list[int] | None = None,
    records: tuple[Any, ...] = (),
    stop_reason: str | None = None,
    phases_played: int = 0,
    turns_started: int = 0,
    actions_taken: int = 0,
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
            "gender": None,
            "skills": [],
        }
        for seat in range(1, 9)
    }
    scenario_roles = {str(player): role.value for player, role in ROSTER.items()}
    outcome: dict[str, Any] = {
        "status": status,
        "stop_reason": stop_reason or ("identity_victory" if winners is not None else "max_phases"),
        "phases_played": phases_played,
        "turns_started": turns_started,
        "actions_taken": actions_taken,
        "alive": [] if alive is None else alive,
        "victory": None
        if winners is None
        else {"side": "test", "winners": winners, "reason": "test"},
    }
    return TraceDocument(
        game_id=game_id,
        rules_version="test-rules",
        seed=seed,
        policies={"1": "structured-development@1"},
        initial_state={"players": players},
        records=records,
        final_state={"players": players},
        outcome=outcome,
        scenario={
            "mode": "development-not-admitted",
            "ruleset": "standard-military",
            "seats": 8,
            "roles": scenario_roles,
            "max_phases": 96,
            "max_actions": 300,
        },
    )


def test_trace_report_separates_terminal_capped_and_failed_win_rate_denominators() -> None:
    documents = (
        _minimal_document(
            "win-lord",
            1,
            "development-terminal",
            winners=[1, 2, 3],
            alive=[1, 2, 3],
        ),
        _minimal_document(
            "win-rebels",
            2,
            "development-terminal",
            winners=[4, 5, 6, 7],
            alive=[4, 5, 6, 7],
        ),
        _minimal_document("censored", 3, "capped", alive=[1, 2]),
        _minimal_document("failed", 4, "invalid-policy"),
    )

    report = analyze_traces(documents)

    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    assert report["dataset"]["status_counts"] == {
        "capped": 1,
        "development-terminal": 2,
        "invalid-policy": 1,
    }
    assert report["dataset"]["analyzed_runs"] == 3
    assert report["dataset"]["failed_runs"] == 1
    lord = report["win_rates"]["by_role"]["lord"]
    assert lord["wins"] == 1
    assert lord["terminal_samples"] == 2
    assert lord["win_rate"] == 0.5
    assert lord["marginal_win_rate"] == pytest.approx(0.5 - 7 / 16)
    assert lord["censored_samples_excluded"] == 1
    interval = lord["wilson_95"]
    assert interval is not None and 0.0 < interval[0] < 0.5 < interval[1] < 1.0
    assert report["win_rates"]["by_seat"]["1"]["win_rate"] == 0.5
    assert report["win_rates"]["by_seat"]["1"]["marginal_win_rate"] == pytest.approx(1 / 16)
    assert report["win_rates"]["by_seat"]["4"]["win_rate"] == 0.5
    assert report["win_rates"]["by_seat"]["8"]["marginal_win_rate"] == pytest.approx(-7 / 16)
    assert report["win_rates"]["marginal_baseline"] == {
        "pooled_seat_wins": 7,
        "pooled_seat_terminal_samples": 16,
        "win_rate": 0.4375,
        "definition": (
            "pooled seat-level win rate across decisive terminal runs; each seat in a "
            "decisive terminal run contributes one win or loss observation"
        ),
    }
    assert report["survival"]["terminal_alive_by_general"]["G1"]["alive_rate"] == 0.5
    assert report["survival"]["capped_final_alive_by_general"]["G1"]["alive_rate"] == 1.0
    assert report["survival"]["capped_final_alive_by_general"]["G8"]["alive_rate"] == 0.0
    markdown = render_trace_report_markdown(report)
    assert "边际胜率基线" in markdown
    assert "| 分层 | 键 | 胜场 | 决胜终局样本 | 胜率 | 边际胜率 |" in markdown
    assert "+0.062" in markdown


def test_trace_report_never_grants_formal_admission_from_trace_headers() -> None:
    document = _minimal_document(
        "claimed-formal",
        8,
        "development-terminal",
        winners=[1, 2, 3],
        alive=[1, 2, 3],
    )
    claimed = replace(
        document,
        scenario={**document.scenario, "mode": "formal-admitted"},
    )

    report = analyze_traces((claimed,))

    assert report["mode"] == "development-not-admitted"
    assert report["admitted"] is False
    assert report["dataset"]["scenario_modes"] == ["formal-admitted"]
    assert report["dataset"]["scenario_mode_counts"] == {"formal-admitted": 1}
    assert report["dataset"]["unverified_scenario_modes"] == ["formal-admitted"]
    assert "cannot grant formal ruleset admission" in report["evidence_layers"]["admission"]
    markdown = render_trace_report_markdown(report)
    assert "未获准的模式声明" in markdown
    assert "formal-admitted" in markdown


def test_trace_report_attributes_response_windows_per_responder_and_status_scope() -> None:
    response_view = ChoiceView(
        "optional",
        "是否响应",
        children=(
            ChoiceView(
                "options",
                "选择响应牌",
                options=(
                    OptionView(
                        "dodge",
                        "打出闪",
                        action=CommitCardActionView(
                            player=int(PlayerId(2)),
                            name="闪",
                            operation="play",
                            material_count=1,
                            virtual=False,
                            source_skill=None,
                            source_instance=None,
                            materials=(MaterialView(1, "闪", "diamond", 7, "hand"),),
                            purpose="evade",
                            beneficiary=int(PlayerId(2)),
                            source_player=int(PlayerId(1)),
                            response_to="杀",
                        ),
                    ),
                ),
            ),
        ),
    )
    accepted = DecisionRecord(
        seq=1,
        decision_id=DecisionId(1),
        player=PlayerId(2),
        view=response_view,
        context="test/response",
        source_skill=None,
        selected=Selection("some", items=(pick("dodge"),)),
        accepted=True,
    )
    declined = DecisionRecord(
        seq=2,
        decision_id=DecisionId(2),
        player=PlayerId(2),
        view=response_view,
        context="test/response",
        source_skill=None,
        selected=Selection("none"),
        accepted=True,
    )
    terminal = _minimal_document(
        "response-terminal",
        1,
        "development-terminal",
        winners=[1, 2, 3],
        alive=[1, 2, 3],
        records=(accepted, declined),
    )
    capped = _minimal_document("response-capped", 2, "capped", alive=[1, 2])

    report = analyze_traces((terminal, capped))

    responses = report["targeting_and_responses"]["responses"]
    assert responses["total_windows"] == 2
    assert responses["accepted"] == 1
    assert responses["declined_or_not_taken"] == 1
    assert responses["accepted_rate"] == 0.5
    assert responses["responders"] == {
        "2": {
            "total_windows": 2,
            "accepted": 1,
            "declined_or_not_taken": 1,
            "accepted_rate": 0.5,
            "breakdown": {"accepted:evade": 1, "offered:evade": 2},
        }
    }
    assert responses["evidence"][0]["decision_id"] == 1
    expected_statuses = {"capped": 1, "development-terminal": 1}
    assert report["resources"]["included_status_counts"] == expected_statuses
    assert report["targeting_and_responses"]["included_status_counts"] == expected_statuses
    assert report["decision_agency"]["option_space"]["by_choice_kind"]["optional"] == {
        "decisions": 2,
        "total_visible_options": 2,
        "mean_visible_options": 1.0,
        "max_visible_options": 1,
        "min_visible_options": 1,
    }
    assert "failed runs are excluded" in report["resources"]["scope_note"]
    markdown = render_trace_report_markdown(report)
    assert "各回应者响应统计" in markdown
    assert "2 接受 1/2（接受率 0.5）" in markdown
    assert "失败轨迹单列排除" in markdown


def test_trace_report_summarizes_decision_agency_and_rejection_locations() -> None:
    def decision(
        seq: int,
        decision_id: int,
        player: int,
        *,
        accepted: bool,
        context: str = "test/decision",
        rejection_reason: str | None = None,
        option_count: int = 0,
    ) -> DecisionRecord:
        return DecisionRecord(
            seq=seq,
            decision_id=DecisionId(decision_id),
            player=PlayerId(player),
            view=ChoiceView(
                "options",
                "确认",
                options=tuple(
                    OptionView(f"option-{index}", f"选项{index}") for index in range(option_count)
                ),
            ),
            context=context,
            source_skill=None,
            selected=Selection("none"),
            accepted=accepted,
            rejection_reason=rejection_reason,
        )

    terminal = _minimal_document(
        "decision-terminal",
        1,
        "development-terminal",
        winners=[1, 2, 3],
        alive=[1, 2, 3],
        records=(
            decision(1, 1, 1, accepted=True, context="test/play", option_count=3),
            decision(2, 2, 2, accepted=True, context="test/response", option_count=2),
            decision(
                3,
                3,
                2,
                accepted=False,
                context="test/response",
                rejection_reason="invalid handle",
                option_count=1,
            ),
        ),
    )
    failed = _minimal_document(
        "decision-failed",
        2,
        "invalid-policy",
        records=(
            decision(
                1,
                1,
                2,
                accepted=False,
                rejection_reason="failed run",
                option_count=9,
            ),
        ),
    )

    report = analyze_traces((terminal, failed))
    agency = report["decision_agency"]

    assert agency["included_status_counts"] == {"development-terminal": 1}
    assert agency["total_decisions"] == 3
    assert agency["accepted"] == 2
    assert agency["rejected"] == 1
    assert agency["accept_rate"] == 2 / 3
    assert agency["by_player"]["1"] == {
        "total": 1,
        "accepted": 1,
        "rejected": 0,
        "accept_rate": 1.0,
        "by_context": {"test/play": 1},
    }
    assert agency["by_player"]["2"] == {
        "total": 2,
        "accepted": 1,
        "rejected": 1,
        "accept_rate": 0.5,
        "by_context": {"test/response": 2},
    }
    assert agency["by_context"]["test/response"] == {
        "total": 2,
        "accepted": 1,
        "rejected": 1,
        "accept_rate": 0.5,
    }
    assert agency["rejected_reasons"] == {"invalid handle": 1}
    option_space = agency["option_space"]
    assert option_space["total_visible_options"] == 6
    assert option_space["mean_visible_options"] == 2.0
    assert option_space["max_visible_options"] == 3
    assert option_space["by_context"]["test/play"] == {
        "decisions": 1,
        "total_visible_options": 3,
        "mean_visible_options": 3.0,
        "max_visible_options": 3,
        "min_visible_options": 3,
    }
    assert option_space["by_context"]["test/response"] == {
        "decisions": 2,
        "total_visible_options": 3,
        "mean_visible_options": 1.5,
        "max_visible_options": 2,
        "min_visible_options": 1,
    }
    assert option_space["by_choice_kind"]["options"] == {
        "decisions": 3,
        "total_visible_options": 6,
        "mean_visible_options": 2.0,
        "max_visible_options": 3,
        "min_visible_options": 1,
    }
    [example] = agency["rejected_examples"]
    assert example["game_id"] == "decision-terminal"
    assert example["player"] == 2
    assert example["reason"] == "invalid handle"
    assert example["locator"]["decision_id"] == 3
    assert example["locator"]["seq"] == 3
    markdown = render_trace_report_markdown(report)
    assert "决策参与与拒绝定位" in markdown
    assert "拒绝样例" in markdown
    assert "invalid handle" in markdown
    assert "可见选项规模" in markdown


def test_trace_report_diagnoses_capped_budget_utilisation_and_cutoff_tail() -> None:
    def phase(seq: int, turn: int) -> EventRecord:
        return EventRecord(
            seq=seq,
            id=EventId(seq),
            parent=None,
            timing="phase.start",
            actor=PlayerId(1),
            targets=(),
            source_card=None,
            source_skill=None,
            summary="",
            payload={"turn": turn, "phase": "play"},
            status="completed",
        )

    def decision(seq: int, decision_id: int) -> DecisionRecord:
        return DecisionRecord(
            seq=seq,
            decision_id=DecisionId(decision_id),
            player=PlayerId(1),
            view=ChoiceView("options", ""),
            context="test/end_play",
            source_skill=None,
            selected=Selection("none"),
            accepted=True,
        )

    interaction = EventRecord(
        seq=2,
        id=EventId(2),
        parent=None,
        timing="card_committed",
        actor=PlayerId(1),
        targets=(),
        source_card=None,
        source_skill=None,
        summary="",
        payload={},
        status="completed",
    )
    capped = _minimal_document(
        "capped-tail",
        3,
        "capped",
        alive=[1, 2],
        phases_played=4,
        turns_started=4,
        actions_taken=12,
        records=(
            phase(1, 1),
            interaction,
            decision(3, 1),
            phase(4, 2),
            decision(5, 2),
            phase(6, 3),
            phase(7, 4),
        ),
    )
    terminal = _minimal_document(
        "terminal",
        4,
        "development-terminal",
        winners=[1, 2, 3],
        alive=[1, 2, 3],
        stop_reason="identity_victory",
    )

    report = analyze_traces((capped, terminal))
    termination = report["termination"]

    assert termination["stop_reason_counts"] == {
        "capped": {"max_phases": 1},
        "development-terminal": {"identity_victory": 1},
    }
    [row] = termination["capped_runs"]
    assert row["game_id"] == "capped-tail" and row["seed"] == 3
    assert row["stop_reason"] == "max_phases"
    assert row["phase_budget"] == 96 and row["phase_budget_fraction"] == 4 / 96
    assert row["action_budget"] == 300 and row["action_budget_fraction"] == 12 / 300
    assert row["alive_count"] == 2
    assert row["last_interaction"]["timing"] == "card_committed"
    assert row["last_interaction"]["turn"] == 1
    assert row["last_interaction"]["locator"]["seq"] == 2
    assert row["phases_since_last_interaction"] == 3
    assert row["decisions_after_last_interaction"] == 2
    assert row["decision_contexts_after_last_interaction"] == {"test/end_play": 2}
    assert termination["definitions"]["interaction_event_timings"]
    markdown = render_trace_report_markdown(report)
    assert "预算与截断诊断" in markdown
    assert "capped-tail" in markdown


def test_trace_report_reads_real_traces_and_accepts_external_evidence_metric() -> None:
    content = _content()
    runs = tuple(
        run_development_game(
            DevelopmentConfig(
                seed=seed,
                game_id=f"trace-report-{seed}",
                max_phases=36,
                max_actions=160,
                roles=ROSTER,
                policy="structured",
                generals=("孙权",) * 8,
            ),
            content=content,
        )
        for seed in (1, 2)
    )
    documents = tuple(run.trace for run in runs)

    def zhiheng_committed(document: TraceDocument) -> MetricObservation:
        records = tuple(
            record
            for record in document.records
            if isinstance(record, InvocationRecord)
            and record.status == "committed"
            and str(record.skill) == str(ZHIHENG)
        )
        return MetricObservation(
            len(records),
            unit="invocations",
            evidence=tuple(locate_record(document, record) for record in records[:2]),
        )

    report = analyze_traces(
        documents,
        expected_skills={ZHIHENG: "active"},
        extra_metrics=(
            TraceMetric(
                "zhiheng_committed_invocations",
                "Example external metric: count automatic Zhiheng activation commitments.",
                zhiheng_committed,
            ),
        ),
    )

    assert report["dataset"]["document_count"] == 2
    assert report["dataset"]["status_counts"] == {
        run.status: sum(1 for item in runs if item.status == run.status) for run in runs
    }
    assert report["dataset"]["budgets"] == [
        {
            "max_phases": 36,
            "max_actions": 160,
            "max_effects": 50_000,
            "document_count": 2,
            "game_ids": ["trace-report-1", "trace-report-2"],
        }
    ]
    assert report["dataset"]["declared_policies"] == {"structured": 2}
    assert report["dataset"]["general_assignments"] == [
        {
            "generals": ["孙权"] * 8,
            "document_count": 2,
            "game_ids": ["trace-report-1", "trace-report-2"],
        }
    ]
    assert report["dataset"]["role_assignments"] == [
        {
            "roles": {str(int(player)): role.value for player, role in ROSTER.items()},
            "document_count": 2,
            "game_ids": ["trace-report-1", "trace-report-2"],
        }
    ]
    assert any(content.version in version for version in report["dataset"]["rules_versions"])
    skill = report["skills"][str(ZHIHENG)]
    assert skill["mode_observations"] == {"active": 2}
    assert skill["funnel"]["opportunities"]["observed_runs"] == 2
    assert skill["funnel"]["offer_decisions"]["value"] >= skill["funnel"]["committed"]["value"]
    rates = skill["funnel_rates"]
    assert skill["evidence"]["offers"]
    assert skill["evidence"]["committed"]
    assert all(
        0 < locator["seq"] <= len(documents[0].records) for locator in skill["evidence"]["offers"]
    )
    assert rates["active_offer_selection"]["numerator"] == "committed"
    assert rates["active_offer_selection"]["denominator"] == "offer_decisions"
    assert rates["active_offer_selection"]["value"] == pytest.approx(
        skill["funnel"]["committed"]["value"] / skill["funnel"]["offer_decisions"]["value"]
    )
    assert rates["handler_completion"]["value"] == pytest.approx(
        skill["funnel"]["completed"]["value"] / skill["funnel"]["started"]["value"]
    )
    assert rates["trigger_decision_commit"]["value"] is None
    assert rates["trigger_decision_commit"]["unavailable_reason"] == (
        "requires_uniform_trigger_mode"
    )
    expected_moves = sum(
        1
        for document in documents
        for record in document.records
        if isinstance(record, EventRecord) and record.timing == "cards_moved"
        for move in (record.payload.get("moves") or [])
        if isinstance(move, dict)
    )
    expected_draws = sum(
        int(record.payload.get("count", 0))
        for document in documents
        for record in document.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    )
    assert report["resources"]["card_moves"]["total_moves"] == expected_moves
    assert report["resources"]["draws"]["total_cards"] == expected_draws
    resources = report["resources"]
    assert sum(resources["card_moves"]["by_source_actor"].values()) == expected_moves
    assert sum(resources["card_moves"]["by_reason"].values()) == expected_moves
    assert sum(resources["draws"]["by_source_skill"].values()) == expected_draws
    expected_damage = sum(
        int(record.payload.get("amount", 0))
        for document in documents
        for record in document.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    assert (
        sum(resources["health"]["damage_dealt_by_player"].values())
        + resources["health"]["unattributed_damage_total"]
        == expected_damage
    )
    assert sum(resources["health"]["damage_dealt_by_source_skill"].values()) == expected_damage
    expected_healing = sum(
        int(record.payload.get("recovered", 0))
        for document in documents
        for record in document.records
        if isinstance(record, EventRecord) and record.timing == "healed"
    )
    assert sum(resources["health"]["healed_by_target_player"].values()) == expected_healing
    assert sum(resources["health"]["healed_by_source_player"].values()) == expected_healing
    assert sum(resources["health"]["healed_by_source_skill"].values()) == expected_healing
    assert "total_windows" in report["targeting_and_responses"]["responses"]["breakdown"] or (
        report["targeting_and_responses"]["responses"]["total_windows"] >= 0
    )
    complexity = report["complexity"]["per_run"]
    assert [row["records"] for row in complexity] == [
        len(document.records) for document in documents
    ]
    assert [row["resolutions"] for row in complexity] == [
        sum(1 for record in document.records if isinstance(record, ResolutionRecord))
        for document in documents
    ]
    assert report["complexity"]["timing"]["wall_time_available"] is False
    extension = report["extensions"]["zhiheng_committed_invocations"]
    per_run_values: list[int] = []
    for document in documents:
        per_run = extension["per_run"][document.game_id]
        expected_records = [
            record
            for record in document.records
            if isinstance(record, InvocationRecord)
            and record.status == "committed"
            and str(record.skill) == str(ZHIHENG)
        ]
        assert per_run["value"] == len(expected_records)
        per_run_values.append(len(expected_records))
        assert per_run["available"] is True
        if expected_records:
            assert per_run["evidence"][0]["seq"] == expected_records[0].seq
            assert per_run["evidence"][0]["game_id"] == document.game_id
    assert extension["summary"]["runs"] == len(documents)
    assert extension["summary"]["available_runs"] == len(documents)
    assert extension["summary"]["unavailable_runs"] == 0
    assert extension["summary"]["evidence_locators"] == sum(
        len(row["evidence"]) for row in extension["per_run"].values()
    )
    assert extension["summary"]["numeric"] == {
        "sum": float(sum(per_run_values)),
        "mean": float(sum(per_run_values) / len(per_run_values)),
        "min": float(min(per_run_values)),
        "max": float(max(per_run_values)),
    }
    markdown = render_trace_report_markdown(report)
    assert "预算（max_phases/max_actions/max_effects×轨迹数）" in markdown
    assert "声明内置策略" in markdown
    assert "身份与座次胜率" in markdown
    assert "预算与截断诊断" in markdown
    assert "技能漏斗" in markdown
    assert "派生比率" in markdown
    assert "资源流与生存代理" in markdown
    assert "目标选择、响应与嘲讽代理" in markdown
    assert "决策参与与拒绝定位" in markdown
    assert "复杂度与异常定位" in markdown
    assert "zhiheng_committed_invocations" in markdown
    assert "可用 2/2" in markdown
    assert "单位 invocations" in markdown
    assert "证据" in markdown
    assert json.loads(json.dumps(report, ensure_ascii=False)) == report


def test_trace_report_binds_trigger_funnel_rates_to_explicit_denominators() -> None:
    skill = "test.trace-report.trigger"

    def invocation(
        seq: int,
        invocation_id: int,
        status: InvocationStatus,
    ) -> InvocationRecord:
        return InvocationRecord(
            seq=seq,
            invocation_id=InvocationId(invocation_id),
            skill=SkillId(skill),
            owner=PlayerId(2),
            instance=1,
            status=status,
        )

    document = _minimal_document(
        "trigger-funnel-rates",
        12,
        "development-terminal",
        winners=[1, 2, 3],
        alive=[1, 2, 3],
        records=(
            invocation(1, 1, "opportunity"),
            invocation(2, 1, "started"),
            invocation(3, 1, "committed"),
            invocation(4, 1, "completed"),
            invocation(5, 2, "opportunity"),
            invocation(6, 2, "started"),
            invocation(7, 2, "declined"),
            invocation(8, 2, "completed"),
            invocation(9, 3, "opportunity"),
            invocation(10, 3, "started"),
            invocation(11, 3, "failed"),
            EventRecord(
                seq=12,
                id=EventId(12),
                parent=None,
                timing="health.changed",
                actor=PlayerId(2),
                targets=(PlayerId(2),),
                source_card=None,
                source_skill=SkillId(skill),
                summary="grow",
                payload={"health_delta": 0, "max_health_delta": 1},
                status="completed",
            ),
            EventRecord(
                seq=13,
                id=EventId(13),
                parent=None,
                timing="health.changed",
                actor=PlayerId(2),
                targets=(PlayerId(2),),
                source_card=None,
                source_skill=SkillId(skill),
                summary="cost",
                payload={"health_delta": -2, "max_health_delta": -1},
                status="completed",
            ),
        ),
    )

    report = analyze_traces((document,), expected_skills={skill: "trigger"})
    data = report["skills"][skill]
    rates = data["funnel_rates"]

    assert data["funnel"]["opportunities"] == {"value": 3, "observed_runs": 1}
    assert rates["trigger_decision_commit"] == {
        "numerator": "committed",
        "denominator": "opportunities",
        "numerator_value": 1,
        "denominator_value": 3,
        "value": pytest.approx(1 / 3),
        "unavailable_reason": None,
    }
    assert rates["trigger_decision_decline"]["value"] == pytest.approx(1 / 3)
    assert rates["active_offer_selection"]["value"] is None
    assert rates["active_offer_selection"]["unavailable_reason"] == ("requires_uniform_active_mode")
    assert rates["handler_completion"]["numerator_value"] == 2
    assert rates["handler_completion"]["denominator_value"] == 3
    assert rates["handler_completion"]["value"] == pytest.approx(2 / 3)
    assert rates["handler_failure"]["value"] == pytest.approx(1 / 3)
    assert data["evidence"]["opportunities"][0]["seq"] == 1
    assert data["evidence"]["opportunities"][0]["invocation_id"] == 1
    assert data["evidence"]["committed"][0]["seq"] == 3
    assert data["evidence"]["failed"][0]["seq"] == 11
    assert data["failed_invocations"][0]["locator"]["seq"] == 11
    assert data["failed_invocations"][0]["locator"]["invocation_id"] == 3
    assert data["direct_effects"]["max_health_gained"] == 1
    assert data["direct_effects"]["max_health_lost"] == 1
    assert data["direct_effects"]["health_lost"] == 2
    assert data["direct_effects"]["health_gained"] == 0
    markdown = render_trace_report_markdown(report)
    assert "触发提交 1/3=0.333（committed/opportunities）" in markdown
    assert "处理完成 2/3=0.667（completed/started）" in markdown
    assert "机会 seed=12 seq=1 invocation=1" in markdown
    assert "失败 seed=12 seq=11 invocation=3" in markdown
    assert "'max_health_gained': 1" in markdown


def test_cli_analyze_writes_reports_from_saved_traces_without_resimulation(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    run = run_development_game(
        DevelopmentConfig(
            seed=9,
            game_id="cli-trace-report",
            max_phases=8,
            max_actions=40,
            roles=ROSTER,
            policy="structured",
            generals=("孙权",) * 8,
        ),
        content=_content(),
    )
    trace_dir = tmp_path / "saved"
    trace_dir.mkdir()
    (trace_dir / "cli-trace-report.trace.json").write_text(
        document_to_json(run.trace, indent=2), encoding="utf-8"
    )

    def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("trace analysis must not re-simulate games")

    monkeypatch.setattr("sgs.simulation.development_cli.run_development_game", forbidden)
    monkeypatch.setattr("sgs.simulation.development_cli.run_development_batch", forbidden)
    json_out = tmp_path / "report.json"
    markdown_out = tmp_path / "report.md"

    code = main(
        [
            "analyze",
            str(trace_dir),
            "--expected-skill",
            f"{ZHIHENG}=active",
            "--json-out",
            str(json_out),
            "--markdown-out",
            str(markdown_out),
            "--json",
        ]
    )

    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert json.loads(json_out.read_text(encoding="utf-8")) == report
    assert report["dataset"]["document_count"] == 1
    assert report["skills"][str(ZHIHENG)]["mode_observations"] == {"active": 1}
    assert "Trace-first 开发分析报告" in markdown_out.read_text(encoding="utf-8")
    assert main(["analyze", str(tmp_path / "missing")]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_cli_analyze_loads_trusted_external_metric_without_resimulation(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    trace_path = tmp_path / "external-metric.trace.json"
    document = _minimal_document(
        "external-metric",
        1,
        "development-terminal",
        winners=[1, 2, 3],
        alive=[1, 2, 3],
    )
    trace_path.write_text(document_to_json(document, indent=2), encoding="utf-8")
    metric_path = tmp_path / "external_metrics.py"
    metric_path.write_text(
        "\n".join(
            [
                "from sgs.simulation.trace_report import MetricObservation, TraceMetric",
                "",
                "SGS_METRICS = (",
                "    TraceMetric(",
                "        'seed_echo',",
                "        'Echo the trace seed as an external read-only metric.',",
                "        lambda document: MetricObservation(document.seed, unit='seed'),",
                "    ),",
                ")",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("trace analysis must not re-simulate games")

    monkeypatch.setattr("sgs.simulation.development_cli.run_development_game", forbidden)
    monkeypatch.setattr("sgs.simulation.development_cli.run_development_batch", forbidden)
    assert main(["analyze", str(trace_path), "--metric", str(metric_path), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    extension = report["extensions"]["seed_echo"]
    assert extension["unit"] == "seed"
    assert extension["per_run"]["external-metric"] == {
        "value": 1,
        "unit": "seed",
        "available": True,
        "unavailable_reason": None,
        "evidence": [],
    }
    assert extension["summary"] == {
        "runs": 1,
        "available_runs": 1,
        "unavailable_runs": 0,
        "unavailable_reasons": {},
        "evidence_locators": 0,
        "numeric": {"sum": 1.0, "mean": 1.0, "min": 1.0, "max": 1.0},
    }

    bad_path = tmp_path / "bad_metrics.py"
    bad_path.write_text("SGS_METRICS = ('not a metric',)\n", encoding="utf-8")
    assert main(["analyze", str(trace_path), "--metric", str(bad_path)]) == 1
    assert "TraceMetric" in capsys.readouterr().err


def test_external_metric_reports_unavailable_runs_and_rejects_mixed_units() -> None:
    documents = (
        _minimal_document("metric-a", 1, "development-terminal", winners=[1], alive=[1]),
        _minimal_document("metric-b", 2, "development-terminal", winners=[2], alive=[2]),
    )
    unavailable = analyze_traces(
        documents,
        extra_metrics=(
            TraceMetric(
                "unavailable_metric",
                "Metric without evidence in this dataset.",
                lambda _document: MetricObservation(
                    None,
                    unit="events",
                    unavailable_reason="no matching public events",
                ),
            ),
        ),
    )
    extension = unavailable["extensions"]["unavailable_metric"]
    assert extension["unit"] is None
    assert extension["summary"] == {
        "runs": 2,
        "available_runs": 0,
        "unavailable_runs": 2,
        "unavailable_reasons": {"no matching public events": 2},
        "evidence_locators": 0,
        "numeric": None,
    }
    markdown = render_trace_report_markdown(unavailable)
    assert "可用 0/2" in markdown
    assert "no matching public events" in markdown

    mixed = TraceMetric(
        "mixed_units",
        "Invalid metric with differing available units.",
        lambda document: MetricObservation(
            1,
            unit="seed" if document.seed == 1 else "cards",
        ),
    )
    with pytest.raises(ValueError, match="inconsistent units"):
        analyze_traces(documents, extra_metrics=(mixed,))
