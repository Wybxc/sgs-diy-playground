"""A version-scoped regression, including resource substitutions hidden by the result."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from experiments.archive_rule_regression import ARMS, _checked, _difference, _headers

CASE = Path(__file__).resolve().parents[1] / "experiments/results/trace_cases/delayed_placement"
DELAYED = {"乐不思蜀", "兵粮寸断", "闪电"}


def _load() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    raw = (CASE / "index.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "0568ca8058d7aacddbd227488c3e60b187afa85b2f8d943e8c2c5ccf5f35586a"
    )
    index = json.loads(raw)
    assert index["schema"] == "sgs.development-judge-transition/1" and not index["admitted"]
    batches = []
    for arm in ARMS:
        raw = gzip.decompress((CASE / arm / "summary.json.gz").read_bytes())
        assert sha256(raw).hexdigest() == index["summary_sha256"][arm]
        batches.append(json.loads(raw))
    return index, *batches


def test_same_winner_can_conceal_payments_with_a_granted_conversion() -> None:
    index, old, new = _load()
    _headers(old, new, judge_transition=True)
    assert old["counts"] == new["counts"] == {"development-terminal": 24}
    assert old["config"]["seeds"] == list(range(1227301, 1227325))
    assert [p["seed"] for p in index["pairs"] if not p["same_victory"]] == [1227309]
    retained = {}
    counts = Counter()
    for pair, x, y in zip(index["pairs"], old["runs"], new["runs"], strict=True):
        assert x["seed"] == y["seed"] == pair["seed"]
        assert pair["same_victory"] == (x["outcome"]["victory"] == y["outcome"]["victory"])
        docs = []
        for arm, batch, run in zip(ARMS, (old, new), (x, y), strict=True):
            rows = pair["nullify_decisions"][arm]
            for row in rows:
                if row["response_to"] in DELAYED:
                    counts[arm, row["phase"], row["selected_materials"] is not None] += 1
                    if arm == "after":
                        assert row["source_player"] is None and row["beneficiary"] is not None
            if pair["seed"] not in index["retained_seeds"]:
                assert pair[arm]["archived"] is None
                continue
            raw = gzip.decompress((CASE / pair[arm]["archived"]).read_bytes())
            assert sha256(raw).hexdigest() == pair[arm]["sha256"]
            extracted: list[dict[str, Any]] = []
            docs.append(_checked(raw, batch, run, responses=extracted))
            assert rows == extracted
        if docs:
            assert (
                _difference(*docs, judge_transition=True)["first_different_seq"]
                == pair["first_different_seq"]
            )
            retained[pair["seed"]] = docs
    assert sorted(retained) == [1227309, 1227315, 1227322, 1227324]
    assert counts == {
        ("before", "play", False): 26,
        ("before", "play", True): 9,
        ("before", "judge", False): 9,
        ("before", "judge", True): 1,
        ("after", "judge", False): 16,
        ("after", "judge", True): 3,
    }

    # Check the actual commitments independently of choice extraction.
    before, after = retained[1227322]
    assert before["outcome"]["victory"] == after["outcome"]["victory"]
    assert before["records"][333] == after["records"][333]
    assert before["records"][333]["reason"] == "grant skill diy.user_design.guo_jia.sheng_lun"
    committed = before["records"][1354]
    assert committed["timing"] == "card_committed" and committed["actor"] == 1
    assert committed["source_skill"] == "diy.user_design.guo_jia.sheng_lun"
    assert committed["payload"]["source_instance"] == 16
    assert committed["payload"]["name"] == "无懈可击"
    assert committed["payload"]["materials"] == [151, 67]
    assert after["records"][1337]["timing"] == "delayed_trick.before_effect"
    assert after["records"][1353]["payload"]["nullifications"] == [
        {"player": 1, "card": 50, "effective": True}
    ]
    reuse = after["records"][1456]
    assert reuse["timing"] == "card_committed" and reuse["actor"] == 1
    assert reuse["payload"]["source_instance"] == 16
    assert reuse["payload"]["name"] == "无中生有" and reuse["payload"]["materials"] == [67, 61]

    # Storage stayed available for a later, different counter.
    before, after = retained[1227324]
    for doc, seq, target in ((before, 691, "闪电"), (after, 933, "南蛮入侵")):
        choice = doc["records"][seq - 1]
        assert (
            choice["view"]["children"][0]["options"][0]["action"]["parameters"]["response_to"]
            == target
        )
        [move] = doc["records"][seq + 1]["payload"]["moves"]
        assert move["card"] == 121 and move["from_kind"] == "warehouse"
        assert move["from_container_holder"] == 2 and move["to_kind"] == "processing"


def test_judge_transition_is_explicit_and_rejects_other_protocol_or_deal_changes() -> None:
    index, old, new = _load()
    with pytest.raises(ValueError, match="only in engine or rules"):
        _headers(old, new)
    bad = deepcopy(new)
    bad["provenance"]["schemas"]["observation"] = "different"
    with pytest.raises(ValueError, match="observation 4"):
        _headers(old, bad, judge_transition=True)
    docs = [
        json.loads(gzip.decompress((CASE / index["pairs"][-1][arm]["archived"]).read_bytes()))
        for arm in ARMS
    ]
    with pytest.raises(ValueError, match="schema_version"):
        _difference(*docs)
    left, right = docs
    for key, change in (("judge_placements", {"1": {}}), ("current_player", 8)):
        bad = deepcopy(right)
        bad["initial_state"][key] = change
        with pytest.raises(ValueError, match="empty judge_placements"):
            _difference(left, bad, judge_transition=True)
    right["records"][932]["selected"]["items"][0]["handle"] = "stale"
    with pytest.raises(ValueError, match="response handle"):
        _checked(json.dumps(right).encode(), new, new["runs"][-1], responses=[])
