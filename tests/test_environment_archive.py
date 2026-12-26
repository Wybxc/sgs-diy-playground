"""A checked custom pool stays separate from the admitted reference study."""

from __future__ import annotations

import gzip
import json
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from sgs.contracts.choice import Selection
from sgs.experiment.environment import Environment, PolicyPlan
from sgs.experiment.environment_archive import (
    INDEX,
    EnvironmentArchive,
    run_batch,
    trace_bytes,
    write_json,
)
from sgs.experiment.environment_cli import main
from sgs.experiment.packs import PackCatalog, read_table
from sgs.experiment.rule_evidence import digest
from sgs.replay.report import export_evidence
from sgs.simulation.trace_report import analyze_traces

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "experiments/environments"
CATALOG = EXAMPLES / "catalog.toml"
ARCHIVE = ROOT / "experiments/results/trace_cases/shared_name"


def test_cli_plays_one_environment_and_refuses_unlocked_replay(tmp_path: Path) -> None:
    lock = tmp_path / "lock.json"
    batch = tmp_path / "batch"
    plan = read_table(EXAMPLES / "mixed.toml")
    plan["seeds"] = [1228501]
    source = tmp_path / "in.json"
    write_json(source, plan)
    create = ["lock", str(CATALOG), str(source), "-o", str(lock)]
    assert main(create) == 0
    assert main(create) == 2
    start = ["run", str(CATALOG), str(lock), "--output-dir", str(batch), "--verify-replay"]
    assert main(start) == 0
    assert main(start) == 2
    archive = EnvironmentArchive.open(batch)
    row = archive.index["runs"][0]
    doc = archive.document(0)
    assert row["general_ids"][4] == plan["selection"]["focus"]
    assert row["roles"] and len(row["roles"]) == 8
    assert row["replay"] == "verified" and row["status"] == "development-terminal"
    assert row["policies"] == doc.policies
    assert row["policy_telemetry"]["trace_decision_links"]["selection_mismatches"] == 0
    trace = batch / row["trace_path"]
    assert row["sha256"] == sha256(trace_bytes(trace)).hexdigest()
    assert main(["replay", str(CATALOG), str(lock), str(trace)]) == 0
    raw = tmp_path / "trace.json"
    raw.write_bytes(trace_bytes(trace))
    assert main(["replay", str(CATALOG), str(lock), str(raw)]) == 0
    bad = read_table(lock)
    bad["manifest"]["composition_digest"] = "0" * 64
    bad["digest"] = digest(bad["manifest"])
    drift = tmp_path / "drift.json"
    write_json(drift, bad)
    assert main(["replay", str(CATALOG), str(drift), str(trace)]) == 2
    assert main(["run", str(CATALOG), str(drift), "--output-dir", str(tmp_path / "stale")]) == 2
    assert not (tmp_path / "stale").exists()


def test_offline_report_links_game_and_literal_record_without_importing_packs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> None:
        pytest.fail("offline analysis must not load rules or policies from the archive")

    monkeypatch.setattr(PackCatalog, "read", forbidden)
    monkeypatch.setattr(Environment, "play", forbidden)
    dest = tmp_path / "report"
    command = ["analyze", str(ARCHIVE), "--output-dir", str(dest)]
    assert main([*command, "--replay", "0"]) == 2
    assert not dest.exists()
    assert (
        main(
            [
                *command,
                "--replay",
                "1228501",
                "--metric",
                str(ROOT / "experiments/metrics/first_play.py"),
            ]
        )
        == 0
    )
    info = read_table(dest / "analysis.json")
    assert not info["admitted"]
    assert len(info["extensions"]) == 1
    assert {"standard.guo_jia", "diy.user_design.guo_jia"} <= info["win_rates"]["by_general"].keys()
    archive = EnvironmentArchive.open(ARCHIVE)
    assert info["environment"]["index_sha256"] == archive.index_sha256
    assert info["environment"]["lock_digest"] == archive.index["lock"]["digest"]
    row = archive.index["runs"][0]
    assert info["dataset"]["declared_environments"][0]["lock"] == archive.index["lock"]
    assert (dest / "game-1228501.html").exists() and not (dest / "game-1228502.html").exists()
    html = (dest / "evidence.html").read_text()
    assert f"game-1228501.html#trace={row['sha256']}&amp;seq=366" in html
    assert "胜论" in html and "game-1228502.html" not in html
    assert "evidence.html" in (dest / "analysis.md").read_text()
    assert main(command) == 2


@pytest.mark.parametrize("draft", [True, False])
def test_effect_budget_during_setup_is_a_partial_observation(tmp_path: Path, draft: bool) -> None:
    plan = read_table(EXAMPLES / ("private.toml" if draft else "mixed.toml"))
    plan["budget"] = {"effects": 1}
    plan["seeds"] = [20]
    path = tmp_path / "plan.json"
    write_json(path, plan)
    lock = tmp_path / "env.json"
    assert main(["lock", str(CATALOG), str(path), "-o", str(lock)]) == 0
    dest = tmp_path / "out"
    assert main(["run", str(CATALOG), str(lock), "--verify-replay", "--output-dir", str(dest)]) == 1
    archive = EnvironmentArchive.open(dest)
    doc = archive.document(0)
    assert doc.outcome and doc.outcome["stop_reason"] == "max_effects"
    row = archive.index["runs"][0]
    assert row["roles"] is None and row["replay"] == "verified"
    if draft:
        assert row["draft"]["status"] == "unavailable" and row["general_ids"] is None
    assert main(["analyze", str(dest), "--output-dir", str(tmp_path / "report")]) == 0
    report = read_table(tmp_path / "report/analysis.json")
    assert report["win_rates"]["marginal_baseline"]["pooled_seat_terminal_samples"] == 0


def test_natural_selection_retains_real_offers_and_accepted_ids(tmp_path: Path) -> None:
    catalog = PackCatalog.read(CATALOG)
    settings = read_table(EXAMPLES / "private.toml")
    settings["seeds"] = [1228501]
    settings["budget"] = {"phases": 2}
    env = Environment.resolve(catalog, settings)
    path = tmp_path / "draft"
    run_batch(catalog, env.lock(), path)
    result = EnvironmentArchive.open(path)
    doc = result.document(0)
    row = result.index["runs"][0]
    assert result.plan.design == "natural-private-draft"
    assert row["replay"] == "not-requested"
    assert row["allocation"]["generals"] is None
    assert len(row["draft"]["choices"]) == 8
    assert row["general_ids"] == [e["general_id"] for e in row["draft"]["choices"]]
    assert row["status"] == "capped" and env.replay(doc) == doc


def test_invalid_policy_preserved_as_failure_without_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Invalid:
        policy_id = "synthetic-illegal"
        version = "1"

        async def decide(self, *args: Any, **kwargs: Any) -> Selection:
            return Selection("none")

    monkeypatch.setattr(PolicyPlan, "create", lambda *a, **k: Invalid())
    catalog = PackCatalog.read(CATALOG)
    settings = read_table(EXAMPLES / "private.toml")
    settings["seeds"] = [100]
    env = Environment.resolve(catalog, settings)
    path = tmp_path / "broken"
    run_batch(catalog, env.lock(), path, verify_replay=True)
    archive = EnvironmentArchive.open(path)
    doc = archive.document(0)
    assert doc.outcome and doc.outcome["status"] == "invalid-policy"
    row = archive.index["runs"][0]
    assert row["replay"] == "failed-run" and row["error"] and "victory" not in row["outcome"]
    assert main(["analyze", str(path), "--output-dir", str(tmp_path / "result")]) == 0
    report = read_table(tmp_path / "result/analysis.json")
    assert report["dataset"]["failed_runs"] == 1
    assert report["win_rates"]["by_general"] == {}


@pytest.mark.parametrize(
    "change",
    [
        "order",
        "duplicate",
        "omit",
        "path",
        "outcome",
        "roles",
        "general",
        "policy",
        "raw",
        "allocation",
        "rehashed",
        "promote",
        "sample",
        "catalog",
        "record",
        "status",
        "replay",
    ],
)
def test_archive_rejects_inconsistent_evidence(tmp_path: Path, change: str) -> None:
    index = read_table(ARCHIVE / INDEX)
    row = index["runs"][0]
    name = row["trace_path"]
    data = trace_bytes(ARCHIVE / name)
    if change == "order":
        index["runs"].reverse()
    elif change == "duplicate":
        index["runs"][1] = row
    elif change == "omit":
        index["runs"].pop()
    elif change == "path":
        row["trace_path"] = str(ARCHIVE / name)
    elif change == "roles":
        row["roles"][0] = "renegade"
    elif change == "outcome":
        row["outcome"]["victory"]["winners"] = []
    elif change == "general":
        row["general_ids"][3] = row["general_ids"][5]
    elif change == "policy":
        row["policies"]["1"] = "unknown"
    elif change == "raw":
        data += b" "
    elif change == "allocation":
        row["allocation"]["draws"][0]["ticket"] += 1
    elif change == "promote":
        index["mode"] = "reference-identity"
    elif change == "replay":
        row["replay"] = "not-requested"
    elif change == "status":
        index["status_counts"] = {}
    elif change == "catalog":
        manifest = index["lock"]["manifest"]
        manifest["catalog"]["packs"][0]["version"] = "new"
        index["lock"]["digest"] = digest(manifest)
    elif change == "sample":
        row["policy_telemetry"]["decision_rationale_samples"][0]["trace"]["locator"]["seq"] += 1
    else:
        parsed = json.loads(data)
        if change == "rehashed":
            row["allocation"]["draws"][0]["ticket"] += 1
            parsed["scenario"]["environment"]["allocation"] = row["allocation"]
        else:
            parsed["records"][0]["seq"] += 1
        data = json.dumps(parsed).encode()
        row["sha256"] = sha256(data).hexdigest()
    (tmp_path / name).write_bytes(gzip.compress(data, mtime=0))
    write_json(tmp_path / INDEX, index)
    with pytest.raises(ValueError):
        EnvironmentArchive.open(tmp_path).document(0)


def test_offline_navigation_rejects_fabricated_locator_and_escapes_labels(tmp_path: Path) -> None:
    archive = EnvironmentArchive.open(ARCHIVE)
    docs = tuple(archive.documents())
    report = {
        **analyze_traces(docs),
        "environment": {
            "index_sha256": archive.index_sha256,
            "lock_digest": archive.index["lock"]["digest"],
        },
        "extensions": {
            "<script>": {
                "seq": 366,
                "decision_id": 999,
                "game_id": docs[0].game_id,
                "seed": docs[0].seed,
            }
        },
    }
    wrong = tmp_path / "wrong.json"
    write_json(wrong, report)
    with pytest.raises(ValueError, match="locator"):
        export_evidence(docs, {1228501}, ARCHIVE / INDEX, wrong, tmp_path)
    report["extensions"]["<script>"]["decision_id"] = 12
    right = tmp_path / "right.json"
    write_json(right, report)
    export_evidence(docs, {1228501}, ARCHIVE / INDEX, right, tmp_path)
    page = (tmp_path / "evidence.html").read_text()
    assert "&lt;script&gt;" in page and "<script>" not in page
