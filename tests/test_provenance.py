"""Implementation/schema/deck provenance and its replay compatibility boundary."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from sgs.rules.standard_military import build_target_deck
from sgs.simulation.development_cli import main
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.provenance import (
    PROVENANCE_SCHEMA,
    implementation_provenance,
    target_deck_digest,
)
from sgs.simulation.trace_report import analyze_traces
from sgs.trace.replay import ReplayMismatch


def test_implementation_provenance_binds_sources_deck_and_schemas() -> None:
    first = implementation_provenance()
    second = implementation_provenance()

    assert first == second
    assert first["schema"] == PROVENANCE_SCHEMA
    for field in (
        "engine_digest",
        "standard_rules_digest",
        "strategy_runtime_digest",
        "target_deck_digest",
        "target_manifest_digest",
    ):
        value = first[field]
        assert isinstance(value, str) and len(value) == 64
        int(value, 16)
    assert first["target_manifest_status"] == "structure-locked-effects-pending"
    assert first["schemas"] == {"trace": 16, "observation": "sgs.observation/4"}

    cards = build_target_deck()
    changed = (replace(cards[0], rank=2 if cards[0].rank != 2 else 3), *cards[1:])
    assert target_deck_digest(cards) == first["target_deck_digest"]
    assert target_deck_digest(changed) != first["target_deck_digest"]


def test_new_trace_records_and_verifies_provenance_while_legacy_trace_is_marked() -> None:
    config = DevelopmentConfig(seed=521, max_phases=1, max_actions=5)
    run = run_development_game(config)
    provenance = implementation_provenance()

    assert run.trace.scenario["provenance"] == provenance
    report = analyze_traces((run.trace,))
    assert report["dataset"]["implementation_provenance"]["engine_digests"] == {
        provenance["engine_digest"]: 1
    }
    assert report["dataset"]["implementation_provenance"]["target_deck_digests"] == {
        provenance["target_deck_digest"]: 1
    }
    assert run_development_game(config, replay=run.trace).trace == run.trace

    tampered = replace(
        run.trace,
        scenario={
            **run.trace.scenario,
            "provenance": {**provenance, "engine_digest": "0" * 64},
        },
    )
    with pytest.raises(ReplayMismatch, match="recorded scenario"):
        run_development_game(config, replay=tampered)

    legacy = replace(
        run.trace,
        scenario={key: value for key, value in run.trace.scenario.items() if key != "provenance"},
    )
    replayed = run_development_game(config, replay=legacy)
    assert replayed.trace.records == legacy.records
    assert replayed.trace.final_state == legacy.final_state
    assert replayed.trace.outcome == legacy.outcome
    assert replayed.trace.scenario["provenance"] == provenance
    legacy_report = analyze_traces((legacy,))
    assert legacy_report["dataset"]["implementation_provenance"]["engine_digests"] == {
        "unrecorded": 1
    }


def test_cli_replay_distinguishes_verified_and_legacy_unrecorded_provenance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    legacy_path = tmp_path / "legacy.trace.json"
    assert (
        main(
            [
                "run",
                "--seed",
                "523",
                "--max-phases",
                "1",
                "--max-actions",
                "5",
                "--trace-dir",
                str(tmp_path),
                "--json",
            ]
        )
        == 0
    )
    summary = json.loads(capsys.readouterr().out)
    assert summary["provenance"] == implementation_provenance()
    trace_path = Path(summary["runs"][0]["trace_path"])

    assert main(["replay", str(trace_path), "--json"]) == 0
    verified = json.loads(capsys.readouterr().out)
    assert verified["implementation_provenance"] == "verified"

    raw = json.loads(trace_path.read_text(encoding="utf-8"))
    del raw["scenario"]["provenance"]
    legacy_path.write_text(json.dumps(raw), encoding="utf-8")
    assert main(["replay", str(legacy_path), "--json"]) == 0
    legacy = json.loads(capsys.readouterr().out)
    assert legacy["implementation_provenance"] == "legacy-unrecorded"
