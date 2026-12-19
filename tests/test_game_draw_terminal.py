"""Production draw terminal, deterministic replay, and trace-report separation."""

from __future__ import annotations

import pytest

from sgs.contracts.action import UseActiveActionView
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.rules.authoring import BoundPlayer, General, Skill
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.simulation.development_diagnostics import analyze_trace
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.trace_report import analyze_traces

DRAW_ALL_SKILL = SkillId("test.game-draw.draw-all")


class _DrawAllGeneral(General):
    id = "test.game-draw.draw-all"
    name = "draw-all-probe"
    faction = "test"
    max_health = 4

    draw_all = Skill("测试超量摸牌", id=DRAW_ALL_SKILL)

    @draw_all.active(when=lambda self: self.is_play_phase(), offer="测试：请求超出供给的摸牌")
    async def request_draw_all(self: BoundPlayer) -> None:
        await self.draw(10_000, message="test oversupply")


class _ChooseDrawAllPolicy:
    policy_id = "test-draw-all-policy"
    version = "1"

    async def decide(
        self,
        observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        del observation, request
        if choice.kind == "options" and choice.options:
            for option in choice.options:
                if option.action is None:
                    continue
                action = option.action.typed()
                if isinstance(action, UseActiveActionView) and action.skill == str(DRAW_ALL_SKILL):
                    return pick(option.handle)
            return pick(choice.options[0].handle)
        if choice.kind == "optional":
            return Selection("none")
        if choice.kind == "subset":
            return Selection(
                "list",
                items=tuple(pick(option.handle) for option in choice.options[: choice.minimum]),
            )
        raise AssertionError(f"unexpected decision shape {choice.kind}")


def _content() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.game-draw",
            version="1",
            generals=(_DrawAllGeneral,),
        ),
        digest="b" * 64,
    )
    return registry.resolve()


def _factory(_game_id: str, _player: PlayerId, _seed: int) -> _ChooseDrawAllPolicy:
    return _ChooseDrawAllPolicy()


def test_production_game_ends_in_shared_draw_and_replays_identically() -> None:
    content = _content()
    config = DevelopmentConfig(
        seed=5,
        game_id="production-draw-terminal",
        max_phases=24,
        max_actions=120,
        generals=("draw-all-probe",) * 8,
    )

    run = run_development_game(config, _factory, content=content)

    assert run.status == "development-terminal" and run.error is None
    outcome = run.trace.outcome
    assert isinstance(outcome, dict)
    assert outcome["status"] == "development-terminal"
    assert outcome["stop_reason"] == "draw"
    assert outcome["victory"] is None
    assert outcome["draw"] == {
        "reason": "draw_piles_insufficient",
        "requested_cards": 10_000,
        "available_cards": 127,
        "purpose": "test oversupply",
    }
    assert all(record.accepted for record in run.trace.decisions)
    draw_events = [
        record
        for record in run.trace.records
        if record.kind == "event" and getattr(record, "timing", None) == "game.draw"
    ]
    assert len(draw_events) == 1 and draw_events[0].status == "completed"

    replayed = run_development_game(config, _factory, content=content, replay=run.trace)
    assert replayed.status == run.status
    assert replayed.trace.records == run.trace.records
    assert replayed.trace.final_state == run.trace.final_state
    assert replayed.trace.outcome == run.trace.outcome

    diagnostic = analyze_trace(run.trace)
    assert diagnostic.stop_reason == "draw"
    assert diagnostic.draw == outcome["draw"]
    assert diagnostic.endpoint_censored is False
    assert diagnostic.metrics_status == "observed"
    report = analyze_traces((run.trace,))
    assert report["dataset"]["status_counts"] == {"development-terminal": 1}
    for row in report["win_rates"]["by_role"].values():
        assert row["terminal_samples"] == 0 and row["wins"] == 0
        assert row["draw_samples_excluded"] > 0
        assert row["win_rate"] is None
    assert sum(row["draw_samples_excluded"] for row in report["win_rates"]["by_role"].values()) == 8
    assert report["win_rates"]["draw_samples"] == 1


def test_game_draw_value_validation() -> None:
    valid = GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=2,
        available_cards=1,
        purpose="probe",
    )
    assert valid == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=2,
        available_cards=1,
        purpose="probe",
    )
    assert valid != "draw"
    for overrides in (
        {"reason": " "},
        {"purpose": ""},
        {"requested_cards": -1},
        {"available_cards": True},
    ):
        values = {
            "reason": "draw_piles_insufficient",
            "requested_cards": 2,
            "available_cards": 1,
            "purpose": "probe",
        }
        values.update(overrides)
        with pytest.raises(ValueError):
            GameDraw(**values)  # type: ignore[arg-type]
