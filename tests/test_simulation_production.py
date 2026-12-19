from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_batch,
    run_development_game,
)
from sgs.trace.replay import ReplayMismatch


class InvalidPolicy:
    policy_id = "synthetic-invalid"
    version = "1"

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        del observation, request, choice
        return Selection("none")


def test_eight_seat_production_run_is_seed_reproducible_and_replayable() -> None:
    config = DevelopmentConfig(seed=29, game_id="synthetic-eight-seat", max_phases=6)

    first, second = run_development_batch((config, config))

    assert first.status == second.status == "capped"
    assert first.trace.records == second.trace.records
    assert first.trace.final_state == second.trace.final_state
    assert first.trace.outcome == second.trace.outcome
    assert first.trace.scenario["mode"] == "development-not-admitted"
    assert first.trace.scenario["seats"] == 8
    assert run_development_game(config, replay=first.trace) == first


def test_replay_rejects_a_different_development_scenario() -> None:
    original = DevelopmentConfig(seed=31, game_id="replay-scope", max_phases=1)
    trace = run_development_game(original).trace
    different = DevelopmentConfig(seed=31, game_id="replay-scope", max_phases=2)

    try:
        run_development_game(different, replay=trace)
    except ReplayMismatch as error:
        assert "config" in str(error)
    else:
        raise AssertionError("a mismatched scenario must not be replayed")


def test_invalid_policy_is_recorded_as_failure_not_a_game_outcome() -> None:
    config = DevelopmentConfig(seed=37, game_id="invalid-policy", max_phases=6)
    result = run_development_game(config, lambda _game, _player, _seed: InvalidPolicy())

    assert result.status == "invalid-policy"
    assert result.error is not None and "decision" in result.error
    assert result.trace.outcome == {"status": "invalid-policy", "error": result.error}
    assert result.trace.final_state is not None
    try:
        run_development_game(config, replay=result.trace)
    except ReplayMismatch as error:
        assert "failed development runs" in str(error)
    else:
        raise AssertionError("failed-run replay must fail closed")
