"""Study opportunities on the original menu. Check direct execution and the analyst sidecar."""

from __future__ import annotations

import gzip
import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from experiments.response_pairs import _variants, paired_report
from experiments.run_voluntary_loss import STUDY, observe, verify_pair
from experiments.verify_response_pairs import verify
from sgs.contracts.action import SelfResourceStep
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, TraceDocument
from sgs.simulation.development_cli import main
from sgs.simulation.resource_evidence import active_resource_report
from sgs.trace.serde import document_from_json


@pytest.fixture(scope="module")
def pair(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("owner")
    report = paired_report(STUDY, seeds=(1228001,), output_dir=root)
    assert report["stage"] == "development" and not report["admitted"]
    assert all(a["consistent"] for a in report["replay_verification"]["variants"].values())
    (result,) = report["pairs"]
    assert result["included"]
    return {"pair": result, "root": root}


@pytest.fixture(scope="module")
def before(pair: dict[str, Any]) -> TraceDocument:
    item = pair["pair"]["baseline"]
    raw = (pair["root"] / item["trace_path"]).read_bytes()
    assert sha256(raw).hexdigest() == item["sha256"]
    return document_from_json(raw.decode())


def test_price_ablation_links_first_decision_and_retains_resource_evidence(
    pair: dict[str, Any],
    before: TraceDocument,
) -> None:
    entry = pair["pair"]
    control, treatment = entry["baseline"], entry["planned"]
    assert entry["first_difference"] == 951
    assert control["role"] == treatment["role"] == "rebel"
    assert observe(before)["windows"] == control["windows"]
    assert control["metrics"] == {
        "offered": 10,
        "selected": 4,
        "offered_above_two": 0,
        "selected_above_two": 0,
        "hp_paid": 4,
        "actual_draws": 6,
        "critical_payments": 3,
        "death_during_critical": 1,
        "self_rescues": 0,
        "ally_rescues": 2,
        "other_rescues": 0,
    }
    assert treatment["metrics"]["offered"] == 7 and not treatment["metrics"]["selected"]
    row = next(w for w in control["windows"] if w["locator"]["decision_id"] == 72)
    assert row["invocation_id"] == 13 and row["dying"] == [966]
    assert row["rescues"] == [{"seq": 977, "actor": 2}]
    assert row["effects"][1]["materials"] == [70, 135]  # actual cards moved, not forecast
    score = next(s for s in treatment["resource_scores"] if s["decision_id"] == 71)
    assert score["health"] == 2 and score["resource_score"] == -20 and not score["selected"]
    assert not control["resource_scores"]
    alt = document_from_json((pair["root"] / treatment["trace_path"]).read_text())
    assert [k for k in before.policies if before.policies[k] != alt.policies[k]] == ["4"]
    assert before.initial_state == alt.initial_state


@pytest.mark.parametrize(
    "defect",
    ["binding", "cost", "only_draw", "movement", "selected", "truncated", "gap", "final", "role"],
)
def test_incomplete_or_rebound_activation_cannot_silently_become_zero(
    before: TraceDocument, defect: str
) -> None:
    records = list(before.records)
    if defect == "binding":
        commit = records[960]
        assert isinstance(commit, InvocationRecord)
        records[960] = replace(commit, instance=77)
    elif defect in ("cost", "only_draw", "movement"):
        n = {"cost": 964, "only_draw": 986, "movement": 985}[defect] - 1
        event = records[n]
        assert isinstance(event, EventRecord)
        payload: dict[str, Any] = deepcopy(event.payload)
        if defect == "cost":
            payload["health_after"] = 1
        elif defect == "only_draw":
            payload["count"] = 5
        else:
            payload["moves"][0]["card"] = payload["moves"][1]["card"]
        records[n] = replace(event, payload=payload)
    elif defect == "selected":
        decision = records[959]
        assert isinstance(decision, DecisionRecord) and decision.selected
        records[959] = replace(decision, selected=replace(decision.selected, handle="elsewhere"))
    elif defect == "truncated":
        before = replace(before, outcome={"status": "capped"})
    elif defect == "final":
        before = replace(before, final_state=None)
    elif defect == "role":
        before = replace(before, scenario={**before.scenario, "roles": {"4": "loyalist"}})
    else:
        del records[962]
    report = observe(replace(before, records=tuple(records)))
    assert report["status"] == "unavailable" and report["reason"]
    assert report["windows"] == [] and report["metrics"] is None


def test_unannotated_old_menus_and_a_seat_without_grant_cannot_supply_estimates(
    before: TraceDocument,
) -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "experiments/results/trace_cases/voluntary_loss/1228001.trace.json.gz"
    )
    old = document_from_json(gzip.decompress(path.read_bytes()).decode())
    assert observe(old)["status"] == "unavailable"
    other = active_resource_report(
        before, player=5, skill="standard.kurou", steps=(SelfResourceStep("draw_cards", 1),)
    )
    assert other["status"] == "unavailable" and "never held" in other["reason"]


@pytest.mark.parametrize("error", ["wrong_choice", "wrong_offer", "score", "switched_role"])
def test_study_rejects_wrong_policy_or_unlinked_explanation(
    pair: dict[str, Any], error: str
) -> None:
    data = deepcopy(pair["pair"])
    if error == "wrong_choice":
        data["first_difference"] = 1
    elif error == "wrong_offer":
        data["planned"]["resource_scores"][0]["handle"] = "foreign"
    elif error == "score":
        data["baseline"]["resource_scores"].append({})
    else:
        data["baseline"]["role"] = "lord"
    with pytest.raises(ValueError):
        verify_pair(data)


def test_experiment_plan_has_no_partial_holdout_or_undeclared_factor() -> None:
    assert STUDY.stage(STUDY.evaluation) == "evaluation"
    assert len(STUDY.evaluation) == 64 and STUDY.resamples == 10000
    for seeds in ((), STUDY.evaluation[:2], STUDY.development[:2] + STUDY.evaluation[:2]):
        with pytest.raises(ValueError):
            STUDY.stage(seeds)
    with pytest.raises(ValueError, match="seat"):
        replace(STUDY, switch_seat=0)
    with pytest.raises(ValueError, match="declared"):
        _variants(replace(STUDY, factor="plan_defensive_assistance"))


def test_analyst_extension_reads_existing_decisions_without_rule_or_strategy_loading(
    pair: dict[str, Any], tmp_path: Path
) -> None:
    root = Path(__file__).resolve().parents[1]
    metric = root / "experiments/metrics/voluntary_loss.py"
    output = tmp_path / "evidence.json"
    case = pair["pair"]["planned"]
    code = main(
        [
            "analyze",
            str(pair["root"] / case["trace_path"]),
            "--metric",
            str(metric),
            "--json-out",
            str(output),
        ]
    )
    assert code == 0
    data = json.loads(output.read_text())["extensions"]["voluntary_loss"]
    (run,) = data["per_run"].values()
    assert run["value"]["windows"] == case["windows"]
    assert run["evidence"] == [w["locator"] for w in case["windows"]]
    assert data["summary"]["evidence_locators"] == 7


def test_real_victory_with_missing_activation_evidence_stops_interpretation(
    pair: dict[str, Any],
) -> None:
    data = deepcopy(pair["pair"])
    data["included"] = False
    data["baseline"]["status"] = "unavailable"
    with pytest.raises(ValueError, match="victory with unverified"):
        verify_pair(data)


def test_archived_pairs_are_checkable_without_rerunning_games() -> None:
    root = Path(__file__).parents[1] / "experiments/results/voluntary_loss/development"
    report = json.loads((root / "summary.json").read_text())
    result = verify(root, report, examples=(1228001, 1228031))
    assert result["rows_checked"] == 64
    assert result["raw_scope"] == "named examples"
    assert result["records_checked"] == sum(
        p[a]["records"]
        for p in report["pairs"]
        if p["seed"] in (1228001, 1228031)
        for a in ("baseline", "planned")
    )
    with pytest.raises(FileNotFoundError):
        verify(root, report)
    with pytest.raises(ValueError, match="unknown"):
        verify(root, report, examples=(1228001, 1228001))


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        ("order", "pair order"),
        ("path", "trace path"),
        ("digest", "sha256"),
        ("measurement", "observations"),
        ("inclusion", "pair inclusion"),
        ("version", "policies"),
        ("confound", "single strategy change"),
        ("replay", "reported replay"),
        ("count", "comparison"),
    ),
)
def test_saved_report_cannot_substitute_another_trace_or_fabricate_totals(
    mutation: str, message: str
) -> None:
    root = Path(__file__).parents[1] / "experiments/results/voluntary_loss/development"
    report = json.loads((root / "summary.json").read_text())
    first = report["pairs"][0]
    row = first["baseline"]
    if mutation == "order":
        report["pairs"].reverse()
    elif mutation == "path":
        row["trace_path"] = "../other.trace.json"
    elif mutation == "digest":
        row["sha256"] = first["planned"]["sha256"]
    elif mutation == "measurement":
        row["metrics"]["actual_draws"] += 1
    elif mutation == "inclusion":
        first["included"] = 1
    elif mutation == "version":
        report["strategies"]["baseline"]["policy_versions_observed"] = ["unknown"]
    elif mutation == "confound":
        report["strategies"]["planned"]["strategy_manifest"]["switch_seat"] = 3
    elif mutation == "replay":
        report["replay_verification"]["variants"]["baseline"]["consistent"] = False
    else:
        report["comparison"]["included_pairs"] += 1
    with pytest.raises(ValueError, match=message):
        verify(root, report, examples=(1228001,))
