"""Production rule-layer tests for the central equipment-loss capability hook."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.rules.standard_military.capabilities import (
    equipment_loss_capabilities,
    resolve_equipment_loss,
)
from sgs.rules.standard_military.equipment import (
    EquipmentCardRules,
    EquipUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2 = PlayerId(1), PlayerId(2)
BAGUA = "八卦阵"
SILVER_LION = "白银狮子"


def test_silver_lion_loss_recovery_is_registered_as_capability() -> None:
    capabilities = equipment_loss_capabilities(SILVER_LION)

    assert [capability.name for capability in capabilities] == [SILVER_LION]
    assert equipment_loss_capabilities("八卦阵") == ()
    assert callable(resolve_equipment_loss)


def test_equipment_replacement_runs_silver_lion_capability_once() -> None:
    runtime, _basic, _recorder, ids = _basic_runtime({1: (SILVER_LION, BAGUA, "桃")}, seats=(1, 2))
    rules = EquipmentCardRules(runtime)
    lion, bagua, _peach = ids[1]
    state = runtime.state
    state.players[P1].health = 2
    enter_play(runtime, 1, 1)
    assert drive(runtime, rules.use_equip(P1, lion)).status is EquipUseStatus.EQUIPPED

    outcome = drive(runtime, rules.use_equip(P1, bagua))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.replaced == lion
    assert outcome.recovery is not None
    assert (outcome.recovery.requested, outcome.recovery.recovered) == (1, 1)
    assert state.players[P1].health == 3
    assert runtime.state.invariant_violations() == []
