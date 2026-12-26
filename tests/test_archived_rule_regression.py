"""Verify raw evidence of a natural crash and an unchanged-outcome rules error."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from experiments.archive_rule_regression import ARMS, _checked, _difference, _headers, archive

CASE = Path(__file__).resolve().parents[1] / "experiments/results/trace_cases/dead_source"


def _load() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    index = (CASE / "index.json").read_bytes()
    assert (
        sha256(index).hexdigest()
        == "96d096fe2bda457d1c41fce8e791c6ee36852e456034800fe34ef89bdad0fa80"
    )
    report = json.loads(index)
    batches = []
    for arm in ARMS:
        raw = gzip.decompress((CASE / arm / "summary.json.gz").read_bytes())
        assert sha256(raw).hexdigest() == report["summary_sha256"][arm]
        batches.append(json.loads(raw))
    return report, batches[0], batches[1]


def test_pinned_rule_regression_reconstructs_both_failures_and_complete_runs() -> None:
    report, old, new = _load()
    _headers(old, new)
    assert not report["admitted"]
    assert len(report["pairs"]) == 48
    assert old["counts"] == {"capped": 3, "development-terminal": 44, "rule-violation": 1}
    assert new["counts"] == {"capped": 3, "development-terminal": 45}
    changed = {}
    for pair, x, y in zip(report["pairs"], old["runs"], new["runs"], strict=True):
        assert pair["seed"] == x["seed"] == y["seed"]
        assert pair["game_id"] == x["game_id"] == y["game_id"]
        assert pair["before"]["status"] == x["status"]
        assert pair["after"]["status"] == y["status"]
        if pair["first_different_seq"] is None:
            assert pair["same_final_state"] and pair["same_outcome"]
            assert x["outcome"] == y["outcome"] and x["decisions"] == y["decisions"]
            assert all(pair[arm]["archived"] is None for arm in ARMS)
            continue
        docs = []
        for arm, batch, run in zip(ARMS, (old, new), (x, y), strict=True):
            raw = gzip.decompress((CASE / pair[arm]["archived"]).read_bytes())
            assert sha256(raw).hexdigest() == pair[arm]["sha256"]
            docs.append(_checked(raw, batch, run))
        diff = _difference(docs[0], docs[1])
        assert {key: pair[key] for key in diff} == diff
        changed[pair["seed"]] = docs
    assert list(changed) == [1227093, 1227094]
    before, after = changed[1227093]
    assert before["outcome"] == {
        "status": "rule-violation",
        "error": "dead player 3 cannot draw cards",
    }
    x, y = before["records"], after["records"]
    assert len(x) == 968 and len(y) == 1155 and x[:911] == y[:911]
    assert x[911]["actor"] == 3 and y[911]["actor"] is None
    assert x[911]["payload"]["source_effect"] == y[911]["payload"]["source_effect"] == 31
    assert y[856]["payload"]["materials"] == [26, 119]
    assert y[856]["source_skill"] == "diy.user_design.guo_jia.sheng_lun"
    assert y[902]["timing"] == "death" and y[902]["targets"] == [3]
    assert y[964]["timing"] == "identity.death_settled" and y[964]["targets"] == [8]
    assert y[964]["actor"] is None and y[964]["payload"]["draw_reward"] is None
    assert y[964]["payload"]["drawn"] == []
    sample = next(
        item
        for item in new["runs"][32]["policy_telemetry"]["decision_rationale_samples"]
        if item["decision_id"] == 51
    )
    assert sample["selected_handle"] == y[851]["selected"]["handle"]
    assert sample["score_snapshot"] == {
        "selected_score": 133,
        "runner_up_score": 133,
        "score_margin": 0,
        "compared_options": 194,
    }
    before, after = changed[1227094]
    assert before["outcome"] == after["outcome"] and before["final_state"] == after["final_state"]
    assert [
        r["seq"] for r, z in zip(before["records"], after["records"], strict=True) if r != z
    ] == [2202, 2205, 2210, 2212, 2213, 2215, 2216, 2218]
    last = after["records"][2204]
    assert last["source_card"] == 159 and last["actor"] is None and last["targets"] == [5]


def test_archiver_rejects_changed_strategy_input_misbound_trace_or_incomplete_history(
    tmp_path: Path,
) -> None:
    report, before, after = _load()
    for key in ("strategy", "config", "content"):
        with pytest.raises(ValueError, match=key):
            _headers(before, after | {key: after[key] | {"extra": "unexpected"}})
    with pytest.raises(ValueError, match="provenance"):
        _headers(
            before,
            after | {"provenance": after["provenance"] | {"strategy_runtime_digest": "other"}},
        )
    with pytest.raises(ValueError, match="seeds"):
        _headers(before, after | {"runs": after["runs"][1:]})
    for arm, summary in zip(ARMS, (before, after), strict=True):
        # A small test fixture reuses exactly one of the real pairs.
        directory = tmp_path / arm
        (directory / "traces").mkdir(parents=True)
        run = summary["runs"][32]
        raw = gzip.decompress((CASE / report["pairs"][32][arm]["archived"]).read_bytes())
        (directory / run["trace_path"]).write_bytes(raw)
        summary.update(runs=[run], counts=dict(Counter([run["status"]])))
        summary["config"]["seeds"] = [run["seed"]]
        (directory / "summary.json").write_text(json.dumps(summary))
        with pytest.raises(ValueError, match="unmatched"):
            _checked(raw, summary, run | {"game_id": "wrong"})
        doc = json.loads(raw)
        with pytest.raises(ValueError, match="incomplete state"):
            _checked(json.dumps(doc | {"final_state": {}}).encode(), summary, run)
        with pytest.raises(ValueError, match="initial_state"):
            _difference(doc, doc | {"initial_state": {}})
    old, new = (tmp_path / arm / "summary.json" for arm in ARMS)
    out = tmp_path / "output"
    assert archive(old, new, out)["pairs"] == [report["pairs"][32]]
    with pytest.raises(FileExistsError):
        archive(old, new, out)
    after["runs"][0]["trace_path"] = "../before/summary.json"
    new.write_text(json.dumps(after))
    with pytest.raises(ValueError, match="relative trace directory"):
        archive(old, new, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
