"""Trace-derived skill diagnostics, censoring, failures, and missing observations."""

from __future__ import annotations

import json
from pathlib import Path

from experiments.original_designs.cao_cao import MOU_CI
from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.development_diagnostics import analyze_trace
from sgs.simulation.production import DevelopmentConfig, run_development_game

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "diy.original.lantern_warden.lantern_covenant"


class _InvalidPolicy:
    policy_id = "diagnostic-invalid"
    version = "1"

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation, request, choice
        return Selection("none")


def _full_content():
    return ExtensionLoader().load_paths(
        [ROOT / "tests" / "fixtures" / "diy" / "lantern_warden_full.py"]
    )


def _cao_cao_content():
    return ExtensionLoader().load_paths([ROOT / "experiments" / "original_designs" / "cao_cao.py"])


def test_active_skill_diagnostics_count_offers_once_per_window_and_attribute_effects() -> None:
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="diagnostic-active",
            max_phases=192,
            max_actions=600,
            policy="structured",
            generals=("灯契师",) * 8,
        ),
        content=_full_content(),
    )

    diagnostic = analyze_trace(run.trace, expected_skills={SKILL_ID: "active"})

    assert diagnostic.status == "capped"
    assert diagnostic.metrics_status == "observed"
    assert diagnostic.endpoint_censored is True
    skill = diagnostic.skill(SKILL_ID)
    assert skill.mode == "active"
    assert skill.opportunity_definition == "eligible_play_phases"
    assert skill.opportunities == skill.eligible_play_phases > 0
    assert skill.offer_decisions >= skill.opportunities
    assert skill.committed == skill.completed > 0
    assert skill.declined == skill.failed == skill.decision_rejections == 0
    assert skill.skill_used_events == skill.committed
    assert skill.cards_moved_to_discard == skill.committed
    assert skill.cards_drawn == skill.committed
    assert skill.health_recovered > 0
    assert skill.heal_events == skill.health_recovered
    assert skill.owners == (1, 2, 3, 4, 5, 6, 7, 8)
    assert any(
        context.endswith("/cost") and accepted > 0 and rejected == 0
        for context, accepted, rejected in skill.decisions
    )
    assert any(
        context.endswith("/pair") and accepted > 0 and rejected == 0
        for context, accepted, rejected in skill.decisions
    )
    assert len(skill.invocations) == skill.committed
    assert all(
        item.statuses == ("committed", "started", "completed")
        and item.cards_moved_to_discard == 1
        and item.cards_drawn == 1
        for item in skill.invocations
    )
    assert len(diagnostic.owners_final) == 8
    assert diagnostic.owners_final[0].health == 5
    assert diagnostic.owners_final[0].hand_count is not None
    assert diagnostic.anomalies == ()
    assert any("censored" in item for item in diagnostic.limitations)
    data = diagnostic.to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data


def test_failed_run_marks_metrics_unavailable_and_preserves_rejected_anomaly() -> None:
    run = run_development_game(
        DevelopmentConfig(seed=37, game_id="diagnostic-failure", max_phases=4),
        lambda _game, _player, _seed: _InvalidPolicy(),
    )

    diagnostic = analyze_trace(run.trace, expected_skills={SKILL_ID: "active"})

    assert run.status == "invalid-policy"
    assert diagnostic.status == "invalid-policy"
    assert diagnostic.metrics_status == "unavailable"
    assert diagnostic.skills == ()
    assert diagnostic.owners_final == ()
    assert any("unavailable rather than zero" in item for item in diagnostic.limitations)
    assert any(item.kind == "rejected_decision" for item in diagnostic.anomalies)


def test_unknown_or_missing_skill_reports_gaps_instead_of_fabricated_zero_opportunity() -> None:
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="diagnostic-gaps",
            max_phases=12,
            max_actions=80,
            policy="structured",
            generals=("灯契师",) * 8,
        ),
        content=_full_content(),
    )

    missing = analyze_trace(
        run.trace,
        expected_skills={"test.missing.active": "active", "test.unknown": "unknown"},
    )
    missing_active = missing.skill("test.missing.active")
    unknown = missing.skill("test.unknown")
    assert missing_active.opportunities == 0
    assert "skill grant/owner was not observed" in " ".join(missing_active.missing_observations)
    assert unknown.opportunities is None
    assert any("mode was not supplied" in item for item in unknown.missing_observations)


def test_conversion_offers_and_use_bound_rule_effects_are_observed_without_fake_total() -> None:
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="diagnostic-cao-cao-conversion",
            max_phases=12,
            max_actions=80,
            policy="structured",
            generals=("曹操",) * 8,
        ),
        content=_cao_cao_content(),
    )

    diagnostic = analyze_trace(run.trace, expected_skills={MOU_CI: "other"})

    assert diagnostic.metrics_status == "observed"
    skill = diagnostic.skill(MOU_CI)
    assert skill.mode == "other"
    assert skill.opportunities is None
    assert any("capability-level observations" in item for item in skill.missing_observations)
    assert not any("not supplied" in item for item in skill.missing_observations)
    assert skill.conversion_offer_decisions > 0
    assert skill.conversion_actions_offered >= skill.conversion_offer_decisions
    assert skill.offer_decisions >= skill.conversion_offer_decisions
    assert skill.virtual_card_commits > 0
    assert skill.rule_effects_applied > 0
    assert skill.rule_effects_revoked == skill.rule_effects_applied
    assert skill.rule_effects_active_at_end == 0
    data = diagnostic.to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data
