"""Blocked scenario allocation and block-level paired development inference."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.cao_cao import MOU_CI
from experiments.original_designs.dong_zhuo import JIAN_JI
from sgs.contracts.ids import PlayerId
from sgs.rules.identity import Role
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.experiment_design import analyze_paired_blocks
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    ResearchQuestion,
    ScenarioBlock,
    balanced_identity_blocks,
    render_policy_experiment_markdown,
    run_policy_experiment,
)
from sgs.strategy.content import StrategyLoader
from sgs.strategy.policies import BeliefStructuredPolicy

ROOT = Path(__file__).resolve().parents[1]
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
DONG_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
DONG_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo_strategy.py"


def test_balanced_identity_blocks_preserve_role_constraints_and_rotate_focus_slots() -> None:
    roster = ("曹操",) * 4 + ("董卓",) * 4
    blocks = balanced_identity_blocks(
        tuple(range(1, 65)),
        roster,
        prefix="design",
        rotate_rosters=True,
    )

    assert len(blocks) == 64
    assert len({block.block_id for block in blocks}) == 64
    first_layer = blocks[:8]
    focus_seats: list[int] = []
    first_layer_roles: list[str] = []
    for block in first_layer:
        assert block.focus_seat is not None and block.focus_role is not None
        focus_seats.append(int(block.focus_seat))
        first_layer_roles.append(block.focus_role.value)
    assert focus_seats == list(range(1, 9))
    assert first_layer_roles.count("lord") == 1
    assert first_layer_roles.count("loyalist") == 2
    assert first_layer_roles.count("rebel") == 4
    assert first_layer_roles.count("renegade") == 1
    for block in blocks:
        assert block.roles[PlayerId(1)] is Role.LORD
        assert len(block.roles) == 8
        assert block.generals.count("曹操") == 4
        assert block.generals.count("董卓") == 4
        assert block.focus_seat is not None
        assert block.allocation["focus_seat"] == int(block.focus_seat)
        assert block.allocation["focus_general"] == block.focus_general
    for seat in range(1, 9):
        seen_generals = {
            block.generals[seat - 1] for block in blocks if block.focus_seat == PlayerId(seat)
        }
        assert seen_generals == {"曹操", "董卓"}


def test_scenario_block_and_blocked_spec_reject_invalid_allocations() -> None:
    legal_roles = {
        PlayerId(1): Role.LORD,
        PlayerId(2): Role.LOYALIST,
        PlayerId(3): Role.LOYALIST,
        PlayerId(4): Role.REBEL,
        PlayerId(5): Role.REBEL,
        PlayerId(6): Role.REBEL,
        PlayerId(7): Role.REBEL,
        PlayerId(8): Role.RENEGADE,
    }
    with pytest.raises(ValueError, match="lord"):
        ScenarioBlock(
            "bad-lord",
            1,
            {**legal_roles, PlayerId(1): Role.REBEL, PlayerId(4): Role.LORD},
            ("曹操",) * 8,
        )
    with pytest.raises(ValueError, match="role counts"):
        ScenarioBlock(
            "bad-count",
            1,
            {**legal_roles, PlayerId(7): Role.LOYALIST},
            ("曹操",) * 8,
        )
    blocks = balanced_identity_blocks((1, 2), ("曹操",) * 8)
    with pytest.raises(ValueError, match="research_question"):
        PolicyExperimentSpec(
            experiment_id="missing-question",
            blocks=blocks,
        )
    with pytest.raises(ValueError, match="block seeds must be unique"):
        PolicyExperimentSpec(
            experiment_id="duplicate-block-seed",
            blocks=(
                blocks[0],
                ScenarioBlock(
                    "duplicate-seed",
                    blocks[0].seed,
                    blocks[0].roles,
                    blocks[0].generals,
                    focus_seat=blocks[0].focus_seat,
                ),
            ),
            research_question=ResearchQuestion(
                "duplicate-seed",
                "test duplicate seeds",
                "test factor",
            ),
        )


def test_block_level_analysis_separates_draw_censoring_failure_and_bounds() -> None:
    blocks = balanced_identity_blocks((1, 2, 3, 4, 5), ("曹操",) * 8, prefix="stats")

    def entry(
        block: ScenarioBlock,
        *,
        status: str,
        winners: tuple[int, ...] | None = None,
        draw: bool = False,
    ) -> dict[str, Any]:
        outcome: dict[str, Any]
        if draw:
            outcome = {"status": status, "victory": None, "draw": {"reason": "test draw"}}
        elif winners is not None:
            outcome = {
                "status": status,
                "victory": {"side": "test", "winners": list(winners), "reason": "test"},
                "draw": None,
            }
        else:
            outcome = {"status": status, "error": "test failure"}
        return {
            "block_id": block.block_id,
            "seed": block.seed,
            "status": status,
            "game_id": f"{block.block_id}-{status}",
            "trace_path": None,
            "outcome": outcome,
            "policy_versions": {},
        }

    baseline = [
        entry(blocks[0], status="development-terminal", winners=(2,)),
        entry(blocks[1], status="development-terminal", winners=(2,)),
        entry(blocks[2], status="development-terminal", winners=(1,)),
        entry(blocks[3], status="capped"),
        entry(blocks[4], status="invalid-policy"),
    ]
    treatment = [
        entry(blocks[0], status="development-terminal", winners=(1, 2)),
        entry(blocks[1], status="development-terminal", winners=(3,)),
        entry(blocks[2], status="development-terminal", draw=True),
        entry(blocks[3], status="development-terminal", winners=(4,)),
        entry(blocks[4], status="development-terminal", winners=(1,)),
    ]
    first = analyze_paired_blocks(
        blocks,
        baseline,
        treatment,
        baseline="control",
        treatment="variant",
        bootstrap_seed=7,
        bootstrap_resamples=200,
    )
    second = analyze_paired_blocks(
        blocks,
        baseline,
        treatment,
        baseline="control",
        treatment="variant",
        bootstrap_seed=7,
        bootstrap_resamples=200,
    )

    assert first == second
    assert first["planned_blocks"] == 5
    assert first["complete_primary_pairs"] == 2
    assert first["draw_pairs"] == 1
    assert first["capped_pairs"] == 1
    assert first["failed_pairs"] == 1
    assert first["censored_pairs"] == 2
    assert first["mean_paired_difference"] == 0.0
    assert first["worst_case_mean_difference_all_planned"] == pytest.approx(-0.2)
    assert first["best_case_mean_difference_all_planned"] == pytest.approx(0.2)
    assert first["terminal_probability"]["baseline"] == {
        "terminal_blocks": 3,
        "planned_blocks": 5,
        "probability": 0.6,
        "wilson_95": first["terminal_probability"]["baseline"]["wilson_95"],
    }
    assert first["terminal_probability"]["treatment"]["terminal_blocks"] == 5
    assert first["bootstrap"] == {
        "method": "paired percentile bootstrap over complete blocks",
        "seed": 7,
        "resamples": 200,
    }
    assert set(first["strata"]) == {"focus_role", "focus_general", "focus_seat"}
    assert all(
        row["baseline"]["game_id"].startswith(row["block_id"])
        and row["treatment"]["game_id"].startswith(row["block_id"])
        for row in first["blocks"]
    )


def _mixed_cognition_variants() -> tuple[PolicyVariant, PolicyVariant]:
    full = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE, DONG_STRATEGY_SOURCE])
    ablated = full.without_cognition(
        "diy.user_design.cao_cao.mou_ci.cognition",
        "diy.user_design.dong_zhuo.jian_ji.cognition",
        "diy.user_design.dong_zhuo.cross_skill.cognition",
    )
    full_engine = full.cognition_engine()
    ablated_engine = ablated.cognition_engine()

    def variant(name: str, *, other_seats_full: bool) -> PolicyVariant:
        other_engine = full_engine if other_seats_full else ablated_engine

        def factory_for_block(block: ScenarioBlock) -> Any:
            focus_seat = block.focus_seat

            def factory(_game_id: str, player: PlayerId, _seed: int) -> BeliefStructuredPolicy:
                if player == focus_seat:
                    return BeliefStructuredPolicy(full, cognition=full_engine)
                if other_seats_full:
                    return BeliefStructuredPolicy(full, cognition=other_engine)
                return BeliefStructuredPolicy(ablated, cognition=other_engine)

            return factory

        return PolicyVariant(
            name,
            lambda _game_id, _player, _seed: BeliefStructuredPolicy(full, cognition=full_engine),
            block_policy_factory=factory_for_block,
            strategy_bundle=full,
            strategy_manifest={
                "focus_seat_factor": "full_public_cognition",
                "other_seat_factor": (
                    "full_public_cognition" if other_seats_full else "no_authored_cognition"
                ),
            },
        )

    return variant("control", other_seats_full=False), variant("treatment", other_seats_full=True)


def test_blocked_policy_experiment_pairs_same_block_and_replays(tmp_path: Path) -> None:
    content = ExtensionLoader().load_paths([CAO_SOURCE, DONG_SOURCE])
    roster = ("曹操",) * 4 + ("董卓",) * 4
    blocks = balanced_identity_blocks((1, 2), roster, prefix="paired", rotate_rosters=True)
    spec = PolicyExperimentSpec(
        experiment_id="blocked-paired-test",
        blocks=blocks,
        max_phases=384,
        max_actions=1000,
        expected_skills={MOU_CI: "other", JIAN_JI: "other"},
        research_question=ResearchQuestion(
            question_id="other-seat-cognition",
            description=(
                "Does completing authored cognition for non-focus seats change focus-seat wins?"
            ),
            factor="other_seat_authored_cognition",
        ),
        bootstrap_seed=11,
        bootstrap_resamples=100,
    )
    control, treatment = _mixed_cognition_variants()
    trace_dir = tmp_path / "traces"

    report = run_policy_experiment(
        spec,
        (control, treatment),
        content=content,
        trace_dir=trace_dir,
        comparison_pairs=(("control", "treatment"),),
        replay_seed=1,
    )

    assert report["mode"] == "development-not-admitted"
    assert report["design"]["kind"] == "paired_scenario_blocks"
    assert report["design"]["pairing_key"] == "block_id+seed"
    assert report["design"]["randomness"]["common_random_numbers"] is False
    assert report["config"]["research_question"]["factor"] == "other_seat_authored_cognition"
    assert len(report["config"]["blocks"]) == 2
    control_runs = report["variants"]["control"]["runs"]
    treatment_runs = report["variants"]["treatment"]["runs"]
    assert [run["block_id"] for run in control_runs] == [block.block_id for block in blocks]
    assert [run["block_id"] for run in treatment_runs] == [block.block_id for block in blocks]
    for block, base_run, treat_run in zip(blocks, control_runs, treatment_runs, strict=True):
        assert block.focus_seat is not None
        assert base_run["status"] == "development-terminal"
        assert treat_run["status"] == "development-terminal"
        assert base_run["legality"]["rejected_decisions"] == 0
        assert treat_run["legality"]["rejected_decisions"] == 0
        focus_key = str(int(block.focus_seat))
        assert base_run["policy_versions"][focus_key] == treat_run["policy_versions"][focus_key]
        for seat in map(str, range(1, 9)):
            if seat != focus_key:
                assert base_run["policy_versions"][seat] != treat_run["policy_versions"][seat]
        assert Path(base_run["trace_path"]).is_file()
        assert Path(treat_run["trace_path"]).is_file()
        base_trace = json.loads(Path(base_run["trace_path"]).read_text(encoding="utf-8"))
        treat_trace = json.loads(Path(treat_run["trace_path"]).read_text(encoding="utf-8"))
        assert base_trace["scenario"]["roles"] == treat_trace["scenario"]["roles"]
        assert base_trace["scenario"]["generals"] == treat_trace["scenario"]["generals"]
        assert base_trace["seed"] == treat_trace["seed"] == block.seed

    [comparison] = report["paired_comparisons"]
    primary = comparison["block_primary_analysis"]
    assert primary["pairing_key"] == "block_id+seed"
    assert primary["planned_blocks"] == 2
    assert primary["bootstrap"]["resamples"] == 100
    assert len(primary["blocks"]) == 2
    assert all(row["baseline"]["trace_path"] for row in primary["blocks"])
    replay = report["replay_verification"]
    assert replay is not None and replay["block_id"] == blocks[0].block_id
    assert all(item["consistent"] is True for item in replay["variants"].values())
    markdown = render_policy_experiment_markdown(report)
    assert "研究问题：" in markdown
    assert "场景块主指标配对分析" in markdown
    assert "bootstrap seed 11" in markdown or "bootstrap seed " in markdown
    assert "共同随机数耦合：False" in markdown
