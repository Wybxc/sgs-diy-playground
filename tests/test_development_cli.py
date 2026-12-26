"""Development simulation CLI: batch output, content loading, and replay."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from generals.sun_quan import SunQuan
from sgs.contracts.ids import PlayerId
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.simulation.development_cli import main
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.trace.serde import document_from_json, document_to_json
from tests.test_trace_report import ROSTER

ROOT = Path(__file__).resolve().parents[1]
CAO_EXTENSION = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"
GUO_EXTENSION = ROOT / "experiments" / "original_designs" / "guo_jia.py"
GUO_STRATEGY = ROOT / "experiments" / "original_designs" / "guo_jia_strategy.py"


def _content() -> ContentBundle:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.development-cli",
        version="1",
        generals=(SunQuan,),
    )
    registry.install(package, digest="b" * 64)
    return registry.resolve()


def test_config_rebuilds_from_trace_document_including_roles_generals_and_policy() -> None:
    roles: dict[PlayerId, Role] = {
        PlayerId(1): Role.LORD,
        PlayerId(2): Role.LOYALIST,
        PlayerId(3): Role.LOYALIST,
        PlayerId(4): Role.REBEL,
        PlayerId(5): Role.REBEL,
        PlayerId(6): Role.REBEL,
        PlayerId(7): Role.REBEL,
        PlayerId(8): Role.RENEGADE,
    }
    content = _content()
    general_id = content.general("孙权").id
    config = DevelopmentConfig(
        seed=19,
        game_id="config-roundtrip",
        max_phases=1,
        max_actions=10,
        roles=roles,
        policy="structured",
        generals=(general_id,) * 8,
    )

    result = run_development_game(config, content=content)

    assert DevelopmentConfig.from_document(result.trace) == config
    assert result.trace.scenario["generals"] == ["孙权"] * 8
    assert result.trace.scenario["general_ids"] == [general_id] * 8
    assert result.trace.scenario["skill_catalog"] == {
        str(definition.id): definition.display_name for definition in content.skills
    }
    assert "制衡" in result.trace.scenario["skill_catalog"].values()
    assert result.trace.scenario["content"] == {
        "version": content.version,
        "packages": [{"name": "test.development-cli", "version": "1", "digest": "b" * 64}],
    }
    assert run_development_game(config, content=content, replay=result.trace) == result
    legacy = replace(
        result.trace,
        scenario={**result.trace.scenario, "content": "empty-general-package"},
    )
    assert run_development_game(config, content=content, replay=legacy) == result
    legacy_names = replace(
        result.trace,
        scenario={
            key: value for key, value in result.trace.scenario.items() if key != "general_ids"
        },
    )
    legacy_config = DevelopmentConfig.from_document(legacy_names)
    assert legacy_config.generals == ("孙权",) * 8
    assert run_development_game(legacy_config, content=content, replay=legacy_names) == result


def test_cli_batch_writes_trace_and_summary_and_replays_consistently(
    tmp_path: Path, capsys
) -> None:
    trace_dir = tmp_path / "traces"
    summary_path = tmp_path / "summary.json"

    code = main(
        [
            "run",
            "--seed",
            "51",
            "--seed",
            "52",
            "--max-phases",
            "3",
            "--max-actions",
            "20",
            "--policy",
            "structured",
            "--trace-dir",
            str(trace_dir),
            "--summary",
            str(summary_path),
            "--json",
        ]
    )

    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["schema"] == "sgs.development-batch/1"
    assert summary["mode"] == "development-not-admitted"
    assert summary["counts"] == {"capped": 2}
    assert [run["seed"] for run in summary["runs"]] == [51, 52]
    assert all(run["policy_telemetry"] is None for run in summary["runs"])
    assert json.loads(summary_path.read_text(encoding="utf-8")) == summary
    for run in summary["runs"]:
        path = Path(run["trace_path"])
        assert path.is_file()
        document = document_from_json(path.read_text(encoding="utf-8"))
        assert document.game_id == run["game_id"]
        assert document.outcome == run["outcome"]
        assert DevelopmentConfig.from_document(document).policy == "structured"

    trace_path = Path(summary["runs"][0]["trace_path"])
    assert main(["replay", str(trace_path), "--json"]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay == {
        "mode": "development-not-admitted",
        "status": "capped",
        "records": len(document_from_json(trace_path.read_text(encoding="utf-8")).records),
        "decisions": len(document_from_json(trace_path.read_text(encoding="utf-8")).decisions),
        "replay": "consistent",
        "implementation_provenance": "verified",
    }


def test_cli_replay_rejects_tampered_outcome(tmp_path: Path, capsys) -> None:
    trace_path = tmp_path / "trace.json"
    assert (
        main(
            [
                "run",
                "--seed",
                "61",
                "--max-phases",
                "2",
                "--trace-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    capsys.readouterr()
    original = Path(next(tmp_path.glob("*.trace.json")))
    raw = json.loads(original.read_text(encoding="utf-8"))
    raw["outcome"]["status"] = "development-terminal"
    trace_path.write_text(json.dumps(raw), encoding="utf-8")

    assert main(["replay", str(trace_path)]) == 1
    assert "重放失败" in capsys.readouterr().err


def test_cli_records_effect_budget_cut_and_replays_without_counting_as_failure(
    tmp_path: Path, capsys
) -> None:
    trace_dir = tmp_path / "effect-budget-traces"

    code = main(
        [
            "run",
            "--seed",
            "67",
            "--max-phases",
            "3",
            "--max-actions",
            "20",
            "--max-effects",
            "10",
            "--trace-dir",
            str(trace_dir),
            "--json",
        ]
    )

    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["config"]["max_effects"] == 10
    assert summary["counts"] == {"capped": 1}
    run = summary["runs"][0]
    assert run["status"] == "capped"
    assert run["general_ids"] is None
    assert run["outcome"]["stop_reason"] == "max_effects"
    assert run["outcome"]["effect_budget"] == 10
    assert run["outcome"]["effects_interpreted"] == 10
    trace_path = Path(run["trace_path"])
    document = document_from_json(trace_path.read_text(encoding="utf-8"))
    assert document.scenario["max_effects"] == 10

    assert main(["replay", str(trace_path), "--json"]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["status"] == "capped"
    assert replay["replay"] == "consistent"


def test_cli_loads_extension_and_assigns_diy_general_with_content_bound_replay(
    tmp_path: Path, capsys
) -> None:
    extension = tmp_path / "diy_extension.py"
    extension.write_text(
        "\n".join(
            [
                "from sgs.rules.sdk import ExtensionPackage, General",
                "",
                "class DiyHero(General):",
                "    id = 'diy.hero'",
                "    name = 'DIY甲'",
                "    faction = '群'",
                "    max_health = 3",
                "",
                "SGS_EXTENSION = ExtensionPackage.from_generals(",
                "    name='cli-diy', version='1', generals=(DiyHero,)",
                ")",
            ]
        ),
        encoding="utf-8",
    )
    trace_dir = tmp_path / "traces"
    argv = [
        "run",
        "--seed",
        "71",
        "--max-phases",
        "1",
        "--policy",
        "structured",
        "--extension",
        str(extension),
        "--trace-dir",
        str(trace_dir),
        "--json",
    ]
    for _ in range(8):
        argv.extend(("--general", "DIY甲"))

    assert main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["counts"] == {"capped": 1}
    assert summary["content"]["packages"][0]["name"] == "cli-diy"
    trace_path = Path(summary["runs"][0]["trace_path"])
    trace = document_from_json(trace_path.read_text(encoding="utf-8"))
    assert all(
        player["name"] == "DIY甲" and player["max_health"] == 3
        for player in trace.initial_state["players"].values()
    )
    assert trace.scenario["content"]["packages"][0]["name"] == "cli-diy"

    assert main(["replay", str(trace_path), "--extension", str(extension)]) == 0
    assert "重放一致" in capsys.readouterr().out
    assert main(["replay", str(trace_path)]) == 1
    assert "重放失败" in capsys.readouterr().err


def test_cli_uses_recommended_strategy_and_replays_with_same_strategy_bundle(
    tmp_path: Path, capsys
) -> None:
    trace_dir = tmp_path / "strategy-traces"
    argv = [
        "run",
        "--seed",
        "81",
        "--max-phases",
        "4",
        "--max-actions",
        "40",
        "--policy",
        "structured",
        "--extension",
        str(CAO_EXTENSION),
        "--strategy",
        str(CAO_STRATEGY),
        "--trace-dir",
        str(trace_dir),
        "--json",
    ]
    for _ in range(8):
        argv.extend(("--general", "曹操"))

    assert main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["mode"] == "development-not-admitted"
    assert summary["strategy"]["packages"][0]["name"] == "diy.user-design.cao-cao.strategy"
    assert summary["strategy"]["recommended_policies"][0]["general_id"] == "diy.user_design.cao_cao"
    assert summary["runs"][0]["status"] == "capped"
    telemetry = summary["runs"][0]["policy_telemetry"]
    assert telemetry["policy_instances"] == 8
    assert telemetry["instances_with_telemetry"] == 8
    assert telemetry["total_decisions"] > 0
    assert telemetry["covered_decisions"] > 0
    assert telemetry["fallback_counts"]
    links = telemetry["trace_decision_links"]
    assert links["linked_decisions"] == telemetry["total_decisions"]
    assert links["missing_trace_records"] == 0
    assert links["selection_mismatches"] == 0
    samples = telemetry["decision_rationale_samples"]
    assert samples
    assert all(
        sample["trace"]["matches_policy_selection"] is True
        and sample["trace"]["accepted"] is True
        and sample["trace"]["locator"]["game_id"] == summary["runs"][0]["game_id"]
        and sample["trace"]["locator"]["decision_id"] == sample["decision_id"]
        for sample in samples
    )
    trace_path = Path(summary["runs"][0]["trace_path"])
    trace_text = trace_path.read_text(encoding="utf-8")
    assert "cognition_evidence" not in trace_text
    trace = document_from_json(trace_text)
    versions = set(trace.policies.values())
    assert versions
    assert all(version.startswith("diy.user-design.cao-cao.recommended@") for version in versions)
    assert all("+bundle:" in version for version in versions)

    assert (
        main(
            [
                "replay",
                str(trace_path),
                "--extension",
                str(CAO_EXTENSION),
                "--strategy",
                str(CAO_STRATEGY),
            ]
        )
        == 0
    )
    assert "重放一致" in capsys.readouterr().out
    assert main(["replay", str(trace_path), "--extension", str(CAO_EXTENSION)]) == 1
    assert "重放失败" in capsys.readouterr().err


def test_cli_applies_cognition_only_strategy_through_generic_cognitive_policy(
    tmp_path: Path, capsys
) -> None:
    trace_dir = tmp_path / "cognitive-strategy-traces"
    argv = [
        "run",
        "--seed",
        "82",
        "--max-phases",
        "1",
        "--max-actions",
        "10",
        "--policy",
        "structured",
        "--extension",
        str(GUO_EXTENSION),
        "--strategy",
        str(GUO_STRATEGY),
        "--strategy-policy",
        "cognitive",
        "--trace-dir",
        str(trace_dir),
        "--json",
    ]
    for _ in range(8):
        argv.extend(("--general", "郭嘉"))

    assert main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["strategy"]["application"] == "cognitive"
    assert summary["runs"][0]["status"] == "capped"
    assert summary["runs"][0]["policy_telemetry"]["instances_with_telemetry"] == 8
    trace_path = Path(summary["runs"][0]["trace_path"])
    trace = document_from_json(trace_path.read_text(encoding="utf-8"))
    versions = set(trace.policies.values())
    assert versions
    assert all(version.startswith("cognitive-structured@") for version in versions)

    assert (
        main(
            [
                "replay",
                str(trace_path),
                "--extension",
                str(GUO_EXTENSION),
                "--strategy",
                str(GUO_STRATEGY),
                "--strategy-policy",
                "cognitive",
            ]
        )
        == 0
    )
    assert "重放一致" in capsys.readouterr().out
    assert (
        main(
            [
                "replay",
                str(trace_path),
                "--extension",
                str(GUO_EXTENSION),
                "--strategy",
                str(GUO_STRATEGY),
            ]
        )
        == 1
    )
    assert "重放失败" in capsys.readouterr().err
    assert main(["run", "--strategy-policy", "cognitive", "--max-phases", "1"]) == 1
    assert "--strategy-policy requires" in capsys.readouterr().err


def test_cli_inspects_one_saved_decision_and_locator_without_resimulating(
    tmp_path: Path, capsys
) -> None:
    run = run_development_game(
        DevelopmentConfig(
            seed=9,
            game_id="cli-decision-inspection",
            max_phases=4,
            max_actions=30,
            roles=ROSTER,
            policy="structured",
            generals=("孙权",) * 8,
        ),
        content=_content(),
    )
    assert run.trace.decisions
    record = run.trace.decisions[0]
    trace_path = tmp_path / "inspect.trace.json"
    trace_path.write_text(document_to_json(run.trace, indent=2), encoding="utf-8")

    assert main(["decision", str(trace_path), str(record.decision_id), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "sgs.decision-inspection/1"
    assert payload["mode"] == "development-not-admitted"
    assert payload["admitted"] is False
    assert payload["game_id"] == run.trace.game_id
    assert payload["seed"] == run.trace.seed
    assert payload["policy_version"] == run.trace.policies[str(int(record.player))]
    decision = payload["decision"]
    assert decision["decision_id"] == int(record.decision_id)
    assert decision["seq"] == int(record.seq)
    assert decision["player"] == int(record.player)
    assert decision["context"] == record.context
    assert decision["accepted"] is record.accepted
    assert decision["locator"]["decision_id"] == int(record.decision_id)
    assert decision["locator"]["seq"] == int(record.seq)
    assert len(decision["options"]) == decision["view"]["option_count"]
    assert all({"handle", "label", "detail", "action"} <= set(item) for item in decision["options"])

    assert main(["decision", str(trace_path), str(record.decision_id)]) == 0
    text = capsys.readouterr().out
    assert "决策检查" in text
    assert record.context in text
    assert main(["decision", str(trace_path), "999999"]) == 1
    assert "was not found" in capsys.readouterr().err


def test_cli_run_rejects_duplicate_seeds_before_creating_batch(tmp_path: Path, capsys) -> None:
    assert (
        main(
            [
                "run",
                "--seed",
                "7",
                "--seed",
                "7",
                "--max-phases",
                "1",
                "--trace-dir",
                str(tmp_path / "traces"),
            ]
        )
        == 1
    )
    assert "seeds must be unique" in capsys.readouterr().err
    assert not (tmp_path / "traces").exists()
