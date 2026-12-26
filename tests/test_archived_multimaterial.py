"""A real borrowed conversion in a delayed response, before and after v17."""

from __future__ import annotations

import gzip
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from sgs.contracts.trace import StateRecord, apply_operations
from sgs.trace.serde import document_from_dict, document_to_dict

ARCHIVE = Path(__file__).parents[1] / "experiments/results/trace_cases/multimaterial_nullification"


def _read(which: str, digest: str) -> dict[str, Any]:
    raw = gzip.decompress((ARCHIVE / f"{which}.trace.json.gz").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == digest
    data = json.loads(raw)
    doc = document_from_dict(data)
    assert document_to_dict(doc) == data
    snapshot = deepcopy(doc.initial_state)
    for seq, record in enumerate(doc.records, 1):
        assert record.seq == seq
        if isinstance(record, StateRecord):
            apply_operations(snapshot, record.operations)
    assert snapshot == doc.final_state
    return data


def test_recorded_grant_pays_two_faces_for_one_delayed_counter() -> None:
    before = _read("before", "817a1bcfc9f25bb1230291f80e494067cd476765b6d0f7a68ad1850f72a865c4")
    after = _read("after", "30d7fdf7680f0281b82eb5986bc137ac881eeff2dff3346e65d0d8012605879a")
    assert before["schema_version"] == 16 and after["schema_version"] == 17
    assert "card_catalog" not in before["scenario"]
    assert after["seed"] == 1227618 and after["outcome"]["status"] == "development-terminal"
    for key in (
        "seed",
        "game_id",
        "rules_version",
        "policies",
        "initial_state",
        "final_state",
        "outcome",
    ):
        assert before[key] == after[key]
    rows = {r["seq"]: r for r in after["records"]}
    assert len(rows) == 5120
    assert rows[530]["invocation_id"] == rows[531]["invocation_id"] == 5
    assert rows[530]["owner"] == 3
    grant = rows[531]["operations"][0]
    assert grant["path"] == ["players", "1", "skills", 2]
    assert grant["value"] == [18, "diy.user_design.guo_jia.sheng_lun"]
    assert after["scenario"]["skill_catalog"][grant["value"][1]] == "胜论"
    assert rows[4830]["decision_id"] == 334 and rows[4830]["accepted"]
    [reply] = rows[4843]["payload"]["nullifications"]
    assert reply["materials"] == rows[4833]["payload"]["materials"] == [89, 83]
    assert [reply["source_instance"], reply["source_skill"]] == grant["value"]
    opened = rows[4835]["payload"]
    assert {key: reply[key] for key in opened} == opened
    assert reply["card_use"] == 140 and reply["card_effect"] == 142
    assert reply["target_effect"] == rows[4829]["payload"]["card_effect"] == 141
    assert reply["effect_resolution"] == rows[4836]["resolution_id"] == 363
    assert rows[4836]["parent"] == rows[4834]["resolution_id"]
    legacy = before["records"][4842]["payload"]["nullifications"]
    assert legacy == [{"card": 89, "player": 1, "effective": True}]
    comparable = deepcopy(after["records"])
    comparable[4842]["payload"]["nullifications"] = legacy
    assert comparable == before["records"]
