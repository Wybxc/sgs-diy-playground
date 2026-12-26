"""Paired natural trace source metadata, including a transferred ability after death."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from experiments.archive_rule_regression import ARMS, _checked, _headers, check_source_only

CASE = Path(__file__).resolve().parents[1] / "experiments/results/trace_cases/recovery_source"
XIAND = "diy.user_design.cao_cao.xian_dao"
SHENG = "diy.user_design.guo_jia.sheng_lun"


def test_source_only_regression_and_real_recovery_paths() -> None:
    raw = (CASE / "index.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "d9ef4af95e6b6fe9ff8d06a50d48a500bbb2a76f5ba54e95aae9ba98bba6a703"
    )
    report = json.loads(raw)
    assert report["schema"] == "sgs.development-source-regression/1" and not report["admitted"]
    batches = []
    for arm in ARMS:
        raw = gzip.decompress((CASE / arm / "summary.json.gz").read_bytes())
        assert sha256(raw).hexdigest() == report["summary_sha256"][arm]
        batch = json.loads(raw)
        assert batch["counts"] == {"development-terminal": 24}
        assert sum(row["records"] for row in batch["runs"]) == 48351
        assert sum(row["decisions"] for row in batch["runs"]) == 3283
        batches.append(batch)
    _headers(batches[0], batches[1])
    evidence: dict[int, list[dict[str, Any]]] = {}
    changes: Counter[str] = Counter()
    fallbacks = 0
    for pair, left, right in zip(
        report["pairs"], batches[0]["runs"], batches[1]["runs"], strict=True
    ):
        assert pair["seed"] == left["seed"] == right["seed"]
        assert pair["same_outcome"] and pair["same_final_state"]
        changes.update(pair["source_only"]["changed_events"])
        for group in right["policy_telemetry"]["rationale_groups"]:
            if group["context"] == f"{XIAND}/xian_dao_target":
                assert group["fallback"] == "no_cognitive_contribution"
                assert group["scored_decisions"] == 0 and not group["covered"]
                assert group["selected_labels"] == [{"label": "曹操", "count": group["count"]}]
                fallbacks += group["count"]
        if pair["seed"] not in report["retained_seeds"]:
            assert all(pair[arm]["archived"] is None for arm in ARMS)
            continue
        docs = []
        for arm, batch, run in zip(ARMS, batches, (left, right), strict=True):
            raw = gzip.decompress((CASE / pair[arm]["archived"]).read_bytes())
            assert sha256(raw).hexdigest() == pair[arm]["sha256"]
            docs.append(_checked(raw, batch, run))
        assert check_source_only(docs[0], docs[1]) == pair["source_only"]
        evidence[pair["seed"]] = docs[1]["records"]
    assert fallbacks == 68
    assert changes == {"health.changed": 699, "healed": 164}
    assert list(evidence) == report["retained_seeds"] == [1227301, 1227307, 1227309, 1227310]
    rescue = evidence[1227301][789]
    assert rescue["actor"] == 4 and rescue["targets"] == [3] and rescue["source_skill"] is None
    assert rescue["payload"]["source_use"] == 17
    assert evidence[1227307][770]["payload"]["source_equipment"] == 122
    rows = evidence[1227309]
    assert rows[469]["source_skill"] == "standard.jijiu"
    assert rows[397]["owner"] == 3 and rows[397]["skill"].endswith(".yi_ji")
    assert rows[399]["operations"][0]["value"] == [16, SHENG]
    assert rows[667]["timing"] == "death" and rows[667]["targets"] == [3]
    assert rows[1763]["payload"]["source_instance"] == 16
    assert rows[1763]["payload"]["materials"] == [57, 160]
    for seq, target, effect in ((1782, 2, 63), (1789, 4, 64)):
        heal = rows[seq - 1]
        assert heal["source_skill"] == SHENG and heal["actor"] == 1 and heal["targets"] == [target]
        assert heal["payload"]["source_use"] == 56 and heal["payload"]["source_effect"] == effect
    rows = evidence[1227310]
    assert rows[335]["rule_effect_id"] == rows[360]["rule_effect_id"] == 4
    assert rows[358]["source_skill"].endswith(".bao_xi")
    for row in rows[363:365]:
        assert row["source_skill"] == XIAND and row["payload"]["source_rule_effect"] == 4


def test_omitted_pairs_cannot_hide_unrelated_changes() -> None:
    before = json.loads(
        gzip.decompress((CASE / "before/traces/1227301.trace.json.gz").read_bytes())
    )
    after = deepcopy(before)
    heal = after["records"][789]
    heal["source_skill"] = None
    heal["payload"]["source_effect"] = 23
    assert check_source_only(before, after)["changed_events"] == {"healed": 1}
    heal["payload"]["recovered"] = True
    with pytest.raises(ValueError, match="non-source"):
        check_source_only(before, after)
    heal["payload"]["recovered"] = 1
    heal["payload"]["source_effect"] = False
    with pytest.raises(ValueError, match="source link"):
        check_source_only(before, after)
    heal["payload"]["source_effect"] = 23
    next(row for row in after["records"] if row["kind"] == "decision")["accepted"] = False
    with pytest.raises(ValueError, match="non-event"):
        check_source_only(before, after)
