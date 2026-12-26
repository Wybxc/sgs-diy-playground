"""Check an archived natural eight-seat trace without loading any game rules."""

from __future__ import annotations

import gzip
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.contracts.trace import EventRecord, StateRecord, apply_operations
from sgs.trace.serde import document_from_json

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
