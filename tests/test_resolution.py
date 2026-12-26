"""Unit and integration tests for Resolution settlement frames."""

from __future__ import annotations

import json
from typing import Any, cast

import pytest

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, ResolutionId
from sgs.contracts.trace import SCHEMA_VERSION, ResolutionRecord, TraceDocument
from sgs.engine.errors import DecisionRejectedError
from sgs.rules.domain import Resolution, ResolutionLedger
from sgs.rules.standard_military.basic import EVADE, PEACH, SLASH, BasicCardRules, BasicUseStatus
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    DUEL,
    INSIGHT,
    NULLIFY,
    SAVAGE,
    TrickUseStatus,
)
from sgs.trace.serde import document_from_dict, document_to_dict
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_tricks import FORGED, _responder_runtime, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def test_resolution_ledger_opens_nested_frames_with_parent_chain_and_deterministic_ids() -> None:
    ledger = ResolutionLedger()

    root = ledger.open("card_use")
    assert root == Resolution(ResolutionId(1), "card_use", None)
    assert ledger.current == root and ledger.stack == (root,)
    child = ledger.open("card_effect")
    grandchild = ledger.open("card_use")

    assert child == Resolution(ResolutionId(2), "card_effect", root.id)
    assert grandchild == Resolution(ResolutionId(3), "card_use", child.id)
    assert ledger.stack == (root, child, grandchild)
    assert ledger.get(grandchild.id) == grandchild
    assert ledger.is_active(child.id)
    assert not ledger.is_active(ResolutionId(99))
    assert ledger.ancestors(grandchild.id) == (root, child)
    assert ledger.lineage(grandchild.id) == (root, child, grandchild)
    assert ledger.ancestors(root.id) == ()

    ledger.close(grandchild)
    ledger.close(child)
    ledger.close(root)

    assert ledger.current is None and ledger.stack == ()
    assert not ledger.is_active(root.id)
    assert ledger.lineage(grandchild.id) == (root, child, grandchild)
    assert ResolutionLedger().open("card_use") == Resolution(ResolutionId(1), "card_use", None)


def test_resolution_frame_closes_on_exit_and_exception_restoring_parent() -> None:
    ledger = ResolutionLedger()
    inner_id: ResolutionId | None = None

    with ledger.frame("card_use") as outer:
        assert ledger.current == outer
        with pytest.raises(RuntimeError, match="boom"), ledger.frame("card_effect") as inner:
            inner_id = inner.id
            assert ledger.current == inner and inner.parent == outer.id
            raise RuntimeError("boom")
        assert ledger.current == outer

    assert inner_id is not None
    assert ledger.current is None and ledger.stack == ()
    assert ledger.get(inner_id) == Resolution(inner_id, "card_effect", outer.id)


def test_resolution_ledger_rejects_misordered_or_invalid_close_and_unknown_lookups() -> None:
    ledger = ResolutionLedger()
    for bad in ("", " ", " card_use", "card_use "):
        with pytest.raises(ValueError, match="invalid resolution kind"):
            ledger.open(bad)
    with pytest.raises(ValueError, match="close needs a Resolution"):
        ledger.close(cast(Any, "x"))

    root = ledger.open("card_use")
    child = ledger.open("card_effect")
    with pytest.raises(ValueError, match="not the active top frame"):
        ledger.close(root)
    ledger.close(child)
    ledger.close(root)
    with pytest.raises(ValueError, match="not the active top frame"):
        ledger.close(root)

    with pytest.raises(ValueError, match="unknown resolution"):
        ledger.get(ResolutionId(99))
    with pytest.raises(ValueError, match="unknown resolution"):
        ledger.ancestors(ResolutionId(99))


def test_nested_nullification_forms_causal_resolution_chain_from_containing_actions() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    insight = ids[1][0]
    p2_nullify = ids[2][0]
    p3_nullify = ids[3][0]
    responder.script.extend([(P2, p2_nullify), (P3, p3_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.DRAWN
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()

    assert outcome.use.resolution == ResolutionId(1)
    assert outcome.effects[0].resolution == ResolutionId(2)
    insight_use_frame = resolutions.get(ResolutionId(1))
    insight_effect_frame = resolutions.get(ResolutionId(2))
    assert insight_use_frame == Resolution(ResolutionId(1), "card_use", None)
    assert insight_effect_frame == Resolution(ResolutionId(2), "card_effect", insight_use_frame.id)

    ledger = rules.context.card_uses
    outer, inner = outcome.nullifications
    assert (outer.user, outer.card, outer.effective) == (P2, p2_nullify, False)
    assert (inner.user, inner.card, inner.effective) == (P3, p3_nullify, True)

    outer_effect_frame = resolutions.get(
        cast(ResolutionId, ledger.effect(outer.effect.id).resolution)
    )
    outer_use_frame = resolutions.get(cast(ResolutionId, outer_effect_frame.parent))
    outer_effect = ledger.effect(outer.effect.id)
    outer_use = ledger.use(outer_effect.use)
    assert outer_use.logical.name == NULLIFY
    assert outer_use.user == P2 and outer_use.resolution == outer_use_frame.id
    assert outer_use_frame.kind == "card_use"
    assert outer_use_frame.parent == insight_effect_frame.id
    assert outer_effect_frame.kind == "card_effect"
    assert outer_effect_frame.parent == outer_use_frame.id

    inner_effect_frame = resolutions.get(
        cast(ResolutionId, ledger.effect(inner.effect.id).resolution)
    )
    inner_use_frame = resolutions.get(cast(ResolutionId, inner_effect_frame.parent))
    inner_effect = ledger.effect(inner.effect.id)
    inner_use = ledger.use(inner_effect.use)
    assert inner_use.logical.name == NULLIFY and inner_use.user == P3
    assert inner_use.resolution == inner_use_frame.id
    assert inner_use_frame.parent == outer_effect_frame.id
    assert resolutions.lineage(inner_effect_frame.id) == (
        insight_use_frame,
        insight_effect_frame,
        outer_use_frame,
        outer_effect_frame,
        inner_use_frame,
        inner_effect_frame,
    )
    assert all(
        not resolutions.is_active(frame.id) for frame in resolutions.lineage(inner_effect_frame.id)
    )


def test_basic_slash_carries_resolution_frames_and_leaves_stack_empty() -> None:
    runtime, _rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()})
    basic = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, ids[1][0], P2))

    resolutions = basic.context.resolutions
    assert outcome.use.resolution == ResolutionId(1)
    assert outcome.effects[0].resolution == ResolutionId(2)
    use_frame = resolutions.get(ResolutionId(1))
    effect_frame = resolutions.get(ResolutionId(2))
    damage_frame = resolutions.get(ResolutionId(3))
    assert use_frame == Resolution(ResolutionId(1), "card_use", None)
    assert effect_frame == Resolution(ResolutionId(2), "card_effect", use_frame.id)
    assert damage_frame == Resolution(ResolutionId(3), "damage", effect_frame.id)
    assert resolutions.lineage(ResolutionId(3)) == (use_frame, effect_frame, damage_frame)
    assert resolutions.stack == ()
    assert basic.context.resolutions is resolutions


def test_duel_forged_response_unwinds_frames_and_marks_effect_aborted() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (DUEL,), 2: (SLASH,)})
    duel = ids[1][0]
    responder.duel_script.extend([(P2, FORGED)])
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_duel(P1, duel, P2))

    resolutions = rules.context.resolutions
    ledger = rules.context.card_uses
    assert resolutions.stack == ()
    assert resolutions.outcome(ResolutionId(1)) == "aborted"
    assert resolutions.outcome(ResolutionId(2)) == "aborted"
    assert ledger.use(CardUseId(1)).resolution == ResolutionId(1)
    assert ledger.effect(CardEffectId(1)).resolution == ResolutionId(2)
    assert not ledger.is_pending(ledger.effect(CardEffectId(1)))
    assert resolutions.get(ResolutionId(1)).kind == "card_use"
    assert resolutions.get(ResolutionId(2)).parent == ResolutionId(1)


def test_lethal_slash_nests_damage_dying_and_rescue_recovery_resolution_frames() -> None:
    runtime, _rules, _recorder, ids = _runtime({1: (SLASH, PEACH), 2: ()})
    basic = BasicCardRules(runtime)
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    slash, peach = ids[1]

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    assert outcome.damage.dying is not None and outcome.damage.dying.rescued
    assert [(rescue.rescuer, rescue.card) for rescue in outcome.damage.dying.rescues] == [
        (P1, peach)
    ]
    rescue = outcome.damage.dying.rescues[0]
    assert rescue.use is not None and rescue.effect is not None
    assert (rescue.use.user, rescue.use.targets) == (P1, (P2,))
    assert rescue.use.resolution == ResolutionId(5)
    assert (rescue.effect.use, rescue.effect.target) == (rescue.use.id, P2)
    assert rescue.effect.resolution == ResolutionId(6)
    resolutions = basic.context.resolutions
    assert resolutions.stack == ()
    lineage = resolutions.lineage(ResolutionId(7))
    assert [(frame.id, frame.kind, frame.parent) for frame in lineage] == [
        (ResolutionId(1), "card_use", None),
        (ResolutionId(2), "card_effect", ResolutionId(1)),
        (ResolutionId(3), "damage", ResolutionId(2)),
        (ResolutionId(4), "dying", ResolutionId(3)),
        (ResolutionId(5), "card_use", ResolutionId(4)),
        (ResolutionId(6), "card_effect", ResolutionId(5)),
        (ResolutionId(7), "recovery", ResolutionId(6)),
    ]
    assert all(not resolutions.is_active(frame.id) for frame in lineage)


def test_peach_play_nests_recovery_frame_under_card_effect() -> None:
    runtime, _rules, _recorder, ids = _runtime({1: (PEACH,), 2: ()})
    basic = BasicCardRules(runtime)
    state = runtime.state
    state.players[P1].health = 3
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_peach(P1, ids[1][0]))

    assert outcome.status is BasicUseStatus.RECOVERED
    resolutions = basic.context.resolutions
    assert resolutions.stack == ()
    lineage = resolutions.lineage(ResolutionId(3))
    assert [(frame.id, frame.kind, frame.parent) for frame in lineage] == [
        (ResolutionId(1), "card_use", None),
        (ResolutionId(2), "card_effect", ResolutionId(1)),
        (ResolutionId(3), "recovery", ResolutionId(2)),
    ]


def test_evade_play_opens_card_use_frame_nested_under_slash_effect() -> None:
    runtime, _rules, _recorder, ids = _basic_runtime({1: (SLASH,), 2: (EVADE,)})
    basic = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response_use is not None
    use = basic.context.card_uses.use(outcome.response_use.id)
    assert (use.logical.name, use.user, use.targets) == (EVADE, P2, ())
    assert use.resolution == ResolutionId(3)
    resolutions = basic.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "card_use", ResolutionId(2)),
    )


def test_duel_played_slash_opens_card_use_frame_and_carries_identity() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (DUEL,), 2: (SLASH,)})
    (duel,) = ids[1]
    (slash,) = ids[2]
    responder.duel_script.extend([(P2, slash), (P1, None)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    (played,) = outcome.duel_slashes
    use = rules.context.card_uses.use(played.use.id)
    assert (played.player, played.card) == (P2, slash)
    assert (use.logical.name, use.user, use.targets) == (SLASH, P2, ())
    assert use.resolution == ResolutionId(3)
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "card_use", ResolutionId(2)),
    )
    assert resolutions.get(ResolutionId(4)) == Resolution(
        ResolutionId(4), "damage", ResolutionId(2)
    )


def test_savage_response_play_opens_card_use_frame_and_identity() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (SLASH,), 3: ()}
    )
    (savage,) = ids[1]
    (slash,) = ids[2]
    responder.savage_script.extend([(P2, slash), (P3, None)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    played, damaged = outcome.results
    assert played.response_use is not None and damaged.response_use is None
    use = rules.context.card_uses.use(played.response_use.id)
    assert (use.logical.name, use.user, use.targets) == (SLASH, P2, ())
    assert use.resolution == ResolutionId(3)
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "card_use", ResolutionId(2)),
    )


def test_archery_response_evade_opens_card_use_frame_and_identity() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (ARCHERY,), 2: (EVADE,)}, seats=(1, 2)
    )
    (archery,) = ids[1]
    (evade,) = ids[2]
    responder.archery_script.append((P2, evade))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_archery(P1, archery))

    (played,) = outcome.results
    assert played.response_use is not None
    use = rules.context.card_uses.use(played.response_use.id)
    assert (use.logical.name, use.user, use.targets) == (EVADE, P2, ())
    assert use.resolution == ResolutionId(3)
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "card_use", ResolutionId(2)),
    )


def test_resolution_frames_are_recorded_in_trace_with_open_close_order() -> None:
    runtime, _rules, recorder, ids = _runtime({1: (SLASH, PEACH), 2: ()})
    basic = BasicCardRules(runtime)
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    slash, _peach = ids[1]

    drive(runtime, basic.use_slash(P1, slash, P2))

    records = [record for record in recorder.records if isinstance(record, ResolutionRecord)]
    assert [
        (record.action, record.resolution_id, record.frame_kind, record.parent)
        for record in records
    ] == [
        ("opened", ResolutionId(1), "card_use", None),
        ("opened", ResolutionId(2), "card_effect", ResolutionId(1)),
        ("opened", ResolutionId(3), "damage", ResolutionId(2)),
        ("opened", ResolutionId(4), "dying", ResolutionId(3)),
        ("opened", ResolutionId(5), "card_use", ResolutionId(4)),
        ("opened", ResolutionId(6), "card_effect", ResolutionId(5)),
        ("opened", ResolutionId(7), "recovery", ResolutionId(6)),
        ("closed", ResolutionId(7), "recovery", ResolutionId(6)),
        ("closed", ResolutionId(6), "card_effect", ResolutionId(5)),
        ("closed", ResolutionId(5), "card_use", ResolutionId(4)),
        ("closed", ResolutionId(4), "dying", ResolutionId(3)),
        ("closed", ResolutionId(3), "damage", ResolutionId(2)),
        ("closed", ResolutionId(2), "card_effect", ResolutionId(1)),
        ("closed", ResolutionId(1), "card_use", None),
    ]
    document = TraceDocument(
        game_id="resolution-trace",
        rules_version="not-admitted",
        seed=13,
        policies={},
        initial_state=state.snapshot(),
        records=tuple(recorder.ordered()),
        final_state=state.snapshot(),
        outcome=None,
    )
    raw = document_to_dict(document)
    assert raw["schema_version"] == SCHEMA_VERSION == 15
    restored = document_from_dict(json.loads(json.dumps(raw)))
    assert restored == document
    assert restored.resolutions == tuple(records)
    assert [record.outcome for record in records if record.action == "closed"] == ["settled"] * 7


def test_failed_settlement_closes_recorded_resolution_frames() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (DUEL,), 2: (SLASH,)})
    duel = ids[1][0]
    responder.duel_script.extend([(P2, FORGED)])
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_duel(P1, duel, P2))

    records = [record for record in recorder.records if isinstance(record, ResolutionRecord)]
    assert [
        (record.action, record.resolution_id, record.frame_kind, record.outcome)
        for record in records
    ] == [
        ("opened", ResolutionId(1), "card_use", None),
        ("opened", ResolutionId(2), "card_effect", None),
        ("closed", ResolutionId(2), "card_effect", "aborted"),
        ("closed", ResolutionId(1), "card_use", "aborted"),
    ]
