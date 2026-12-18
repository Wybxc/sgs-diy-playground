"""Production rule-layer tests for static skill modifier composition."""

from __future__ import annotations

import pytest

from generals.guan_yu import WUSHENG, GuanYu
from generals.zhang_fei import PAOXIAO, UNLIMITED_STRIKES, ZhangFei
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import (
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-modifiers",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _table(*, crossbow: bool = False) -> tuple[GameRuntime, BasicCardRules, tuple[CardId, ...]]:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (SLASH, SLASH, SLASH, SLASH), 2: ()}, seats=(1, 2)
    )
    runtime.triggers = _book(ZhangFei)
    runtime.state.players[P1].skills.append(SkillGrant(1, PAOXIAO))
    if crossbow:
        state = runtime.state
        weapon = next(
            item
            for item in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[item].name == "诸葛连弩"
        )
        state.move_cards((weapon,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    return runtime, BasicCardRules(runtime), tuple(ids[1])


def test_paoxiao_modifier_raises_slash_limit_in_production_slice() -> None:
    runtime, rules, slashes = _table()
    assert rules.context.queries.use_limit(P1, "杀") == UNLIMITED_STRIKES
    assert rules.context.queries.use_limit(P2, "杀") == 1
    enter_play(runtime, 1, 1)

    for card in slashes[:3]:
        outcome = drive(runtime, rules.use_slash(P1, card, P2))
        assert outcome.status is BasicUseStatus.DAMAGED

    assert runtime.state.players[P2].health == 1


def test_paoxiao_and_crossbow_compose_without_slash_special_casing() -> None:
    runtime, rules, slashes = _table(crossbow=True)
    assert rules.context.queries.use_limit(P1, "杀") is None
    enter_play(runtime, 1, 1)

    for card in slashes[:2]:
        outcome = drive(runtime, rules.use_slash(P1, card, P2))
        assert outcome.status is BasicUseStatus.DAMAGED
    assert runtime.state.players[P2].health == 2


def test_non_modifier_skill_grant_is_still_rejected_by_production_slice() -> None:
    runtime, _basic, _recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2))
    runtime.triggers = _book(GuanYu)
    runtime.state.players[P1].skills.append(SkillGrant(1, WUSHENG))
    rules = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)

    with pytest.raises(BasicRuleViolation, match="does not execute granted skills"):
        drive(runtime, rules.use_slash(P1, ids[1][0], P2))
