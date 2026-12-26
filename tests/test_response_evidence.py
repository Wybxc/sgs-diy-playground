"""A paired production run and independent mutations of its archived evidence."""

from __future__ import annotations

import gzip
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from experiments.run_consecutive_responses import (
    DEVELOPMENT,
    EVALUATION,
    _compare,
    _first_difference,
    build_report,
)
from sgs.contracts.trace import EventRecord, TraceDocument
from sgs.simulation.development_cli import main
from sgs.simulation.response_evidence import response_payment_report
from sgs.trace.serde import document_from_json


@pytest.fixture(scope="module")
def pilot(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    directory = tmp_path_factory.mktemp("responses")
    return build_report(seeds=(1227032, 1227036), output_dir=directory), directory


def _trace(
    pilot: tuple[dict[str, Any], Path], index: int = 0, arm: str = "baseline"
) -> TraceDocument:
    report, directory = pilot
    entry = report["pairs"][index][arm]
    raw = (directory / entry["trace_path"]).read_bytes()
    assert sha256(raw).hexdigest() == entry["sha256"]
    return document_from_json(raw.decode())


def test_pilot_distinguishes_payment_damage_and_replacement_costs(
    pilot: tuple[dict[str, Any], Path],
) -> None:
    report, _ = pilot
    assert not set(DEVELOPMENT).intersection(EVALUATION)
    assert len(EVALUATION) == len(set(EVALUATION)) == 64
    assert not report["admitted"] and report["stage"] == "development"
    assert all(item["consistent"] for item in report["replay_verification"]["variants"].values())
    assert report["comparison"]["included_pairs"] == 2
    pair, ice = report["pairs"]
    before = _trace(pilot)
    after = _trace(pilot, arm="planned")
    offset = pair["first_difference"] - 1
    assert before.records[:offset] == after.records[:offset]
    base = pair["baseline"]["windows"][0]
    planned = pair["planned"]["windows"][0]
    assert base["locator"]["seq"] == planned["locator"]["seq"] == offset + 1
    assert base["player"] == 1 and base["role"] == "lord"
    assert base["general"] == "diy.user_design.cao_cao"
    assert base["result"] == "partial_then_loss" and base["materials"] == [75]
    assert planned["result"] == "declined_then_loss" and not planned["materials"]
    assert base["lost_health"] == planned["lost_health"] == 1
    assert base["source_effect"] == planned["source_effect"]
    assert ice["baseline"]["metrics"]["partial_then_loss"] == 0
    assert ice["baseline"]["metrics"]["direct_discards"] == 1
    assert ice["planned"]["metrics"]["direct_discards"] == 2
    for arm in ("baseline", "planned"):
        row = ice[arm]["windows"][0]
        assert row["prevented_seq"] and row["health_seq"] is None and row["lost_health"] == 0
        assert sorted([*row["materials"], *(item["card"] for item in row["direct_discards"])]) == [
            115,
            120,
        ]


def test_truncation_rejected_decisions_or_inconsistent_materials_never_become_zero_costs(
    pilot: tuple[dict[str, Any], Path],
) -> None:
    doc = _trace(pilot)
    row = response_payment_report(doc)["windows"][0]
    i = row["commitments"][0] - 1
    receipt = doc.records[i]
    assert isinstance(receipt, EventRecord)
    forged = replace(receipt, payload=receipt.payload | {"materials": [777]})
    for bad in (
        replace(doc, records=doc.records[:-1]),
        replace(doc, final_state={}),
        replace(doc, outcome={"status": "capped"}),
        replace(doc, records=(*doc.records[:i], forged, *doc.records[i + 1 :])),
        replace(doc, records=(*doc.records[:i], *doc.records[i + 1 :])),
        replace(doc, schema_version=12),
        replace(
            doc,
            records=tuple(
                replace(r, accepted=False) if r == doc.decisions[0] else r for r in doc.records
            ),
        ),
    ):
        report = response_payment_report(bad)
        assert report["status"] == "unavailable" and report["metrics"] is None
    with pytest.raises(ValueError, match="configurations"):
        _first_difference(doc, replace(doc, seed=doc.seed + 1))
    with pytest.raises(ValueError, match="uncontrolled"):
        _first_difference(
            doc, replace(doc, records=(*doc.records[:i], forged, *doc.records[i + 1 :]))
        )
    included = pilot[0]["pairs"][0]
    comparison = _compare([included, {"included": False}])
    assert comparison["planned_pairs"] == 2 and comparison["included_pairs"] == 1
    assert comparison["estimates"]["partial_then_loss"]["mean_difference"] == -1
    assert not _compare([{"included": False}])["estimates"]


def test_cli_can_read_progress_or_report_missing_old_schema_without_resimulation(
    pilot: tuple[dict[str, Any], Path], tmp_path: Path
) -> None:
    report, directory = pilot
    path = directory / report["pairs"][0]["baseline"]["trace_path"]
    old = Path("experiments/results/trace_cases/partial_response/match.trace.json.gz")
    target = tmp_path / "evidence.json"
    md = tmp_path / "evidence.md"
    args = [
        "analyze",
        str(path),
        str(old),
        "--response-payments",
        "--json-out",
        str(target),
        "--markdown-out",
        str(md),
    ]
    assert main(args) == 0
    fresh, historical = json.loads(target.read_text())["response_payments"]
    assert fresh["windows"][0]["materials"] == [75]
    assert historical["metrics"] is None and "predates" in historical["reason"]
    assert f"#{fresh['windows'][0]['locator']['seq']}" in md.read_text()
    truncated = tmp_path / "broken.trace.json.gz"
    truncated.write_bytes(gzip.compress(b"{}")[:-5])
    assert main(["analyze", str(truncated)]) == 1
