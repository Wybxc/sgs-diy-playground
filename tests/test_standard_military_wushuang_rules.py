"""Production rule-layer tests for 吕布·无双 response-count modifiers."""

from __future__ import annotations

from typing import Any

from generals.lv_bu import WUSHUANG, LvBu
from sgs.contracts.ids import CardId, CardUseId, PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    CARD_TARGET,
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    Skill,
)
from sgs.rules.domain import RuleQuery, RuleViolation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    DUEL,
    TrickCardRules,
    TrickUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-wushuang",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="f" * 64)
    return RuleBook(registry.resolve())


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    owner: PlayerId = P1,
    seats: tuple[int, ...] = (1, 2),
    extra_generals: tuple[type[General], ...] = (),
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    runtime, _basic, recorder, ids = _basic_runtime(
        hands,
        seats=seats,
        triggers=_book(LvBu, *extra_generals),
    )
    runtime.state.players[owner].skills.append(SkillGrant(1, WUSHUANG))
    return runtime, BasicCardRules(runtime), recorder, ids


def test_wushuang_modifier_raises_slash_and_duel_response_requirements() -> None:
    runtime, rules, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2, 3))
    state = runtime.state
    query = rules.context.queries

    assert query.slash_evade_count(P1) == 2
    assert query.slash_evade_count(P2) == 1
    assert query.duel_slash_count(P1) == 2
    assert query.duel_slash_count(P2) == 1

    state.players[P1].skills.append(SkillGrant(2, WUSHUANG))
    assert query.slash_evade_count(P1) == 2
    assert query.duel_slash_count(P1) == 2
    runtime.revoke_skill(P1, 1, reason="测试：撤销一个同名无双授予")
    assert query.slash_evade_count(P1) == 2
    assert query.duel_slash_count(P1) == 2
    runtime.revoke_skill(P1, 2, reason="测试：撤销第二个同名无双授予")
    assert query.slash_evade_count(P1) == 1
    assert query.duel_slash_count(P1) == 1

    base = RuleQuery(state)
    assert base.slash_evade_count(P1) == 1
    assert base.duel_slash_count(P1) == 1
    state.players[P3].alive = False
    try:
        query.slash_evade_count(P3)
    except RuleViolation as error:
        assert "living source" in str(error)
    else:
        raise AssertionError("dead Slash source was accepted")
    try:
        query.duel_slash_count(P3)
    except RuleViolation as error:
        assert "living opponent" in str(error)
    else:
        raise AssertionError("dead Duel opponent was accepted")


def test_duplicate_wushuang_grants_keep_the_same_replacement_requirement() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, DUEL), 2: (EVADE, EVADE, SLASH, SLASH)},
        owner=P1,
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(2, WUSHUANG))
    slash, duel = ids[1]
    enter_play(runtime, 1, 1)

    slash_outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert slash_outcome.status is BasicUseStatus.EVADED
    assert slash_outcome.evade_requirement == 2
    assert state.players[P2].health == 4

    duel_outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))

    assert duel_outcome.status is TrickUseStatus.DAMAGED
    assert [item.player for item in duel_outcome.duel_slashes] == [P2, P2]
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.invariant_violations() == []


def _is_target_after_probe(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    return bool(
        owner.id == P1
        and event.targets == (P2,)
        and isinstance(payload, dict)
        and payload.get("name") in {SLASH, DUEL}
    )


def test_wushuang_slash_and_duel_immediate_requirements_ignore_target_after_revocation() -> None:
    probe_skill = SkillId("test.wushuang.revoke_at_target_after")

    class RevokeAtTargetAfter(General):
        id = "test.wushuang.revoke_at_target_after.general"
        name = "revoke-at-target-after"
        faction = "test"
        max_health = 4

        probe = Skill("目标后撤销探针", id=probe_skill)

        @probe.trigger(CARD_TARGET.where(_is_target_after_probe))
        async def revoke(self: BoundPlayer, event: Any) -> None:
            del event
            await self.commit_skill()
            await self.player(P1).revoke_skill(1, message="测试：成为目标后失去无双")

    slash_runtime, slash_rules, _slash_recorder, slash_ids = _runtime(
        {1: (SLASH,), 2: (EVADE, EVADE)},
        extra_generals=(RevokeAtTargetAfter,),
    )
    slash_state = slash_runtime.state
    slash_state.players[P1].skills.append(SkillGrant(2, probe_skill))
    enter_play(slash_runtime, 1, 1)

    slash_outcome = drive(
        slash_runtime,
        slash_rules.use_slash(P1, slash_ids[1][0], P2),
    )

    assert slash_outcome.status is BasicUseStatus.EVADED
    assert slash_outcome.evade_requirement == 2
    assert slash_state.players[P2].health == 4
    assert slash_state.players[P1].skills == [SkillGrant(2, probe_skill)]

    duel_runtime, _duel_rules, _duel_recorder, duel_ids = _runtime(
        {1: (DUEL,), 2: (SLASH, SLASH, SLASH)},
        extra_generals=(RevokeAtTargetAfter,),
    )
    duel_state = duel_runtime.state
    duel_state.players[P1].skills.append(SkillGrant(2, probe_skill))
    enter_play(duel_runtime, 1, 1)

    duel_outcome = drive(
        duel_runtime,
        TrickCardRules(duel_runtime).use_duel(P1, duel_ids[1][0], P2),
    )

    assert duel_outcome.status is TrickUseStatus.DAMAGED
    assert [item.player for item in duel_outcome.duel_slashes] == [P2, P2]
    assert duel_state.players[P1].health == 3
    assert duel_state.players[P2].health == 4
    assert duel_state.invariant_violations() == []


def test_wushuang_slash_requirement_ignores_target_after_grant() -> None:
    probe_skill = SkillId("test.wushuang.grant_at_target_after")

    class GrantAtTargetAfter(General):
        id = "test.wushuang.grant_at_target_after.general"
        name = "grant-at-target-after"
        faction = "test"
        max_health = 4

        probe = Skill("目标后授予探针", id=probe_skill)

        @probe.trigger(CARD_TARGET.where(_is_target_after_probe))
        async def grant(self: BoundPlayer, event: Any) -> None:
            del event
            await self.commit_skill()
            await self.grant_skill(WUSHUANG)

    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE,)},
        extra_generals=(GrantAtTargetAfter,),
    )
    state = runtime.state
    runtime.revoke_skill(P1, 1, reason="测试：目标后授予前没有无双")
    state.players[P1].skills.append(SkillGrant(2, probe_skill))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.evade_requirement == 1
    assert state.players[P2].health == 4
    assert [grant.skill for grant in state.players[P1].skills] == [probe_skill, WUSHUANG]
    assert state.invariant_violations() == []


def test_wushuang_slash_requires_two_consecutive_evades() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, EVADE)})
    state = runtime.state
    slash = ids[1][0]
    first_evade, second_evade = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.evade_requirement == 2
    assert outcome.evaded is True
    assert outcome.damage is None
    assert len(outcome.responses) == 2
    assert [response.logical.materials for response in outcome.responses] == [
        (first_evade,),
        (second_evade,),
    ]
    assert [use.id for use in outcome.response_uses] == [CardUseId(2), CardUseId(3)]
    assert all(use.targets == () for use in outcome.response_uses)
    assert outcome.response == outcome.responses[0]
    assert outcome.response_use == outcome.response_uses[0]
    assert outcome.bagua is None and outcome.bagua_judgments == ()
    assert state.players[P2].health == 4
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first_evade, second_evade, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P2, "standard_military.basic/evade"),
        (P2, "standard_military.basic/evade"),
    ]
    assert state.invariant_violations() == []


def test_wushuang_slash_deals_damage_when_only_one_evade_is_played() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, PEACH)})
    state = runtime.state
    slash = ids[1][0]
    evade, peach = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.evade_requirement == 2
    assert outcome.evaded is False
    assert outcome.damage is not None
    assert outcome.damage.dealt == 1
    assert [response.logical.materials for response in outcome.responses] == [(evade,)]
    assert len(outcome.response_uses) == 1
    assert outcome.response == outcome.responses[0]
    assert state.players[P2].health == 3
    assert state.hand(P2) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P2, "standard_military.basic/evade")
    ]
    assert state.invariant_violations() == []


def test_wushuang_duel_opponent_must_play_two_slashes_then_user_faces_one() -> None:
    runtime, _basic, _recorder, ids = _runtime({1: (DUEL,), 2: (SLASH, SLASH)})
    rules = TrickCardRules(runtime)
    state = runtime.state
    duel = ids[1][0]
    first_slash, second_slash = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [
        (P2, first_slash),
        (P2, second_slash),
    ]
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        first_slash,
        second_slash,
        duel,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_wushuang_target_duel_user_needs_two_slashes_while_owner_needs_one() -> None:
    runtime, _basic, _recorder, ids = _runtime(
        {1: (DUEL, SLASH, SLASH), 2: (SLASH, SLASH)},
        owner=P2,
    )
    rules = TrickCardRules(runtime)
    state = runtime.state
    duel = ids[1][0]
    p1_first, p1_second = ids[1][1], ids[1][2]
    p2_first, p2_second = ids[2]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [
        (P2, p2_first),
        (P1, p1_first),
        (P1, p1_second),
        (P2, p2_second),
    ]
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p2_first,
        p1_first,
        p1_second,
        p2_second,
        duel,
    )
    assert state.invariant_violations() == []


def test_wushuang_slash_requirement_stays_frozen_after_earlier_target_revokes_grant() -> None:
    probe_skill = SkillId("test.wushuang.revoke_after_slash_target")
    revoked: list[PlayerId] = []

    class RevokeAfterFirstTarget(General):
        id = "test.wushuang.revoke_after_slash_target_probe"
        name = "wushuang-revoke-after-target"
        faction = "test"
        max_health = 4

        marker = Skill("撤销探针", id=probe_skill)

        @marker.trigger(
            DAMAGE_AFTER.where(lambda self, event: event.source == P1 and event.amount > 0)
        )
        async def watch(self: BoundPlayer, event: Damage) -> None:
            if revoked:
                return
            await self.commit_skill()
            revoked.append(event.target)
            await self.player(P1).revoke_skill(1, message="测试：首目标后失去无双")

    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (), 3: (EVADE, EVADE)},
        seats=(1, 2, 3),
        extra_generals=(RevokeAfterFirstTarget,),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(2, probe_skill))
    weapon = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == "方天画戟"
    )
    state.move_cards((weapon,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash_targets(P1, ids[1][0], (P2, P3)))

    assert revoked == [P2]
    assert [result.status for result in outcome.results] == [
        BasicUseStatus.DAMAGED,
        BasicUseStatus.EVADED,
    ]
    assert [result.evade_requirement for result in outcome.results] == [2, 2]
    assert state.players[P2].health == 3 and state.players[P3].health == 4
    assert state.hand(P3) == ()
    assert state.players[P1].skills == [SkillGrant(2, probe_skill)]
    assert state.invariant_violations() == []


def test_wushuang_duel_exchange_stays_frozen_after_grant_loss_mid_exchange() -> None:
    probe_skill = SkillId("test.wushuang.revoke_during_duel")
    revoked: list[str] = []

    class RevokeDuringDuel(General):
        id = "test.wushuang.revoke_during_duel_probe"
        name = "wushuang-revoke-during-duel"
        faction = "test"
        max_health = 4

        marker = Skill("决斗撤销探针", id=probe_skill)

        @marker.trigger("card_committed")
        async def watch(self: BoundPlayer, event: Any) -> None:
            payload = event.payload
            if (
                payload.get("player") == int(P2)
                and payload.get("name") == SLASH
                and payload.get("operation") == "play"
                and not revoked
            ):
                await self.commit_skill()
                revoked.append(str(payload["name"]))
                await self.player(P1).revoke_skill(1, message="测试：决斗中途失去无双")

    runtime, _basic, _recorder, ids = _runtime(
        {1: (DUEL, SLASH), 2: (SLASH, SLASH, SLASH, SLASH, SLASH)},
        extra_generals=(RevokeDuringDuel,),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(2, probe_skill))
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, ids[1][0], P2))

    assert revoked == [SLASH]
    assert outcome.status is TrickUseStatus.DAMAGED
    assert [item.player for item in outcome.duel_slashes] == [P2, P2, P1, P2, P2]
    assert state.players[P1].skills == [SkillGrant(2, probe_skill)]
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert len(state.hand(P2)) == 1
    assert state.invariant_violations() == []


def test_wushuang_revoked_before_target_specification_uses_base_requirements() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, EVADE)})
    state = runtime.state
    runtime.revoke_skill(P1, 1, reason="测试：目标指定前失去无双")
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.evade_requirement == 1
    assert len(state.hand(P2)) == 1
    assert state.invariant_violations() == []

    duel_runtime, _duel_basic, _duel_recorder, duel_ids = _runtime(
        {1: (DUEL, SLASH), 2: (SLASH, SLASH)}
    )
    duel_runtime.revoke_skill(P1, 1, reason="测试：决斗前失去无双")
    enter_play(duel_runtime, 1, 2)

    duel = drive(
        duel_runtime,
        TrickCardRules(duel_runtime).use_duel(P1, duel_ids[1][0], P2),
    )

    assert [item.player for item in duel.duel_slashes] == [P2, P1, P2]
    assert duel.damage is not None and duel.damage.dealt == 1
    assert duel_runtime.state.players[P1].health == 3
    assert duel_runtime.state.players[P2].health == 4
