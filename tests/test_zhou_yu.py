from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord
from sgs.rules.fixture.constants import BASE_DRAW_COUNT, DRAW_COUNT_KEY
from sgs.rules.fixture.rules import play_fixture_game
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)


def test_yingzi_is_not_an_unconditional_static_draw_modifier() -> None:
    runtime, rules, recorder = build_runtime(generals=("周瑜", "张飞"), seed=7)
    state = runtime.state
    assert rules.query_modifier(DRAW_COUNT_KEY, BASE_DRAW_COUNT, state, subject=P1).value == 2
    assert rules.query_modifier(DRAW_COUNT_KEY, BASE_DRAW_COUNT, state, subject=P2).value == 2

    result = drive(runtime, play_fixture_game(runtime, rules))
    assert result["reason"] == "last_alive"
    draws = [
        event
        for event in recorder.ordered()
        if isinstance(event, EventRecord) and event.timing == "cards_drawn"
    ]
    zhou_yu_draws = [event.payload["count"] for event in draws if event.actor == P1]
    other_draws = [event.payload["count"] for event in draws if event.actor == P2]
    # The legacy fixture loop predates the optional phase-start invocation and
    # must no longer silently apply an unconditional +1 to Zhou Yu.
    assert zhou_yu_draws and set(zhou_yu_draws) == {2}
    assert other_draws and set(other_draws) == {2}
