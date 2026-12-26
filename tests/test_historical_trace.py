"""Check an archived natural eight-seat trace without loading any game rules."""

from __future__ import annotations

import gzip
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    RuleEffectRecord,
    StateRecord,
    apply_operations,
)
from sgs.trace.serde import document_from_dict, document_from_json, document_to_dict

CASE = Path(__file__).resolve().parents[1] / "experiments/results/trace_cases/pre_treasure"


def test_historical_trace_reconstructs_rescue_and_distinct_equipment_materials() -> None:
    raw = gzip.decompress((CASE / "match.trace.json.gz").read_bytes())
    summary = gzip.decompress((CASE / "summary.json.gz").read_bytes())
    assert (
        sha256(raw).hexdigest()
        == "729b132951267d655319388890f09a1bade78903dcda8fb5ab7b827fe29540f8"
    )
    assert (
        sha256(summary).hexdigest()
        == "55b829557ea03355c136ee10811d4a39f702b03de76273ec35b4aa0e81c1227e"
    )
    trace = document_from_json(raw.decode())
    batch = json.loads(summary)
    assert batch["provenance"] == trace.scenario["provenance"]
    (run,) = batch["runs"]
    assert run["game_id"] == trace.game_id and run["seed"] == trace.seed == 1227004
    assert run["outcome"] == trace.outcome
    assert run["records"] == len(trace.records) == 2182
    assert run["decisions"] == len(trace.decisions) == 157
    state: dict[str, Any] = deepcopy(trace.initial_state)
    life: list[tuple[int, bool]] = []
    materials = []
    for seq, record in enumerate(trace.records, 1):
        assert record.seq == seq
        if isinstance(record, StateRecord):
            apply_operations(state, record.operations)
        if seq in {1036, 1037, 1049, 1050}:
            player = state["players"]["3"]
            life.append((player["health"], player["alive"]))
        if seq == 1565:
            assert {27, 161}.issubset(state["zones"]["hand:1"])
        if seq in {1572, 1601}:
            assert isinstance(record, EventRecord) and record.timing == "card_use.opened"
            assert record.source_skill == "diy.user_design.cao_cao.mou_ci"
            assert record.payload["name"] == "杀"
            materials.append(record.payload["materials"])
            assert state["zones"]["processing:"] == materials[-1]
    assert life == [(1, True), (0, True), (0, True), (1, True)]
    assert materials == [[161], [27]]
    assert state == trace.final_state


def test_archived_partial_response_reconstructs_visible_offer_and_paid_cost() -> None:
    directory = CASE.parent / "partial_response"
    raw = gzip.decompress((directory / "match.trace.json.gz").read_bytes())
    summary = gzip.decompress((directory / "summary.json.gz").read_bytes())
    assert (
        sha256(raw).hexdigest()
        == "28dcac9414966d3d53740cf80bbf442492ca5ea40ab092520da04d397896fcff"
    )
    assert (
        sha256(summary).hexdigest()
        == "7e2ae18b94a8a9b44fb4815888680bb06b4c8b55ab06f1567fc3a5f8608b386d"
    )
    trace = document_from_json(raw.decode())
    batch = json.loads(summary)
    assert batch["provenance"] == trace.scenario["provenance"]
    (run,) = batch["runs"]
    assert run["game_id"] == trace.game_id and run["seed"] == trace.seed == 1227032
    assert run["outcome"] == trace.outcome and trace.schema_version == 12
    assert run["records"] == len(trace.records) == 2836
    assert run["decisions"] == len(trace.decisions) == 211
    samples = run["policy_telemetry"]["decision_rationale_samples"]
    (sample,) = [s for s in samples if s["decision_id"] == 149]
    assert sample["fallback"] == "no_cognitive_contribution"
    assert sample["score_snapshot"]["compared_options"] == 1
    state: dict[str, Any] = deepcopy(trace.initial_state)
    effects = []
    for seq, record in enumerate(trace.records, 1):
        assert record.seq == seq
        if isinstance(record, StateRecord):
            apply_operations(state, record.operations)
        if seq in {1992, 2013}:
            assert isinstance(record, RuleEffectRecord) and record.correlation_effect == 69
            effects.append((record.action, record.rule_effect_id))
        if seq == 1996:
            assert state["zones"]["hand:1"] == [40, 75] and not state["zones"]["equipment:1"]
            assert isinstance(record, DecisionRecord) and record.decision_id == 149
            assert record.player == 1 and record.accepted and record.selected is not None
            assert record.selected.kind == "some"
            (option,) = record.view.children[0].options
            assert option.action is not None and option.handle == record.selected.items[0].handle
            assert "response_progress" not in dict(option.action.parameters)
        if seq == 1999:
            assert isinstance(record, EventRecord) and record.timing == "card_committed"
            assert record.payload["materials"] == [75] and record.payload["name"] == "闪"
        if seq == 2007:
            assert isinstance(record, EventRecord) and record.timing == "health.changed"
            assert (record.payload["health_before"], record.payload["health_after"]) == (4, 3)
            assert state["zones"]["hand:1"] == [40]
    assert effects == [("applied", effects[0][1]), ("revoked", effects[0][1])]
    assert state == trace.final_state


def test_reading_historical_records_preserves_version_and_rejects_relabeling() -> None:
    raw = json.loads(gzip.decompress((CASE / "match.trace.json.gz").read_bytes()))
    assert document_to_dict(document_from_dict(raw)) == raw
    for bad in (12.5, "12", True):
        with pytest.raises(ValueError, match="unsupported trace schema"):
            document_from_dict(dict(raw, schema_version=bad))
    with pytest.raises(ValueError, match="does not match its provenance"):
        document_from_dict(dict(raw, schema_version=13))
