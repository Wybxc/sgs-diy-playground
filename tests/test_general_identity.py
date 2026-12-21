"""Stable general ids distinguish same-display-name definitions end to end."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.authoring import General
from sgs.rules.identity import Role
from sgs.rules.sdk import (
    ContentBundle,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
)
from sgs.simulation.development_cli import main
from sgs.simulation.production import (
    DevelopmentConfig,
    PolicyFactory,
    run_development_game,
)
from sgs.simulation.trace_report import analyze_traces
from sgs.strategy.content import (
    RecommendedPolicy,
    StrategyBundle,
    seat_policy_factory,
)
from sgs.strategy.policies import UniformPolicy
from sgs.trace.serde import document_from_json

NAME = "同名测试武将"
ID_A = "test.general_identity.standard"
ID_B = "test.general_identity.diy"
ROSTER = {
    PlayerId(1): Role.LORD,
    PlayerId(2): Role.LOYALIST,
    PlayerId(3): Role.LOYALIST,
    PlayerId(4): Role.REBEL,
    PlayerId(5): Role.REBEL,
    PlayerId(6): Role.REBEL,
    PlayerId(7): Role.REBEL,
    PlayerId(8): Role.RENEGADE,
}


def _same_name_bundle() -> ContentBundle:
    class Standard(General):
        id = ID_A
        name = NAME
        faction = "魏"
        max_health = 4

    class Original(General):
        id = ID_B
        name = NAME
        faction = "群"
        max_health = 3

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.general_identity.standard_package",
            version="1",
            generals=(Standard,),
        ),
        digest="1" * 64,
    )
    registry.install(
        ExtensionPackage.from_generals(
            name="test.general_identity.original_package",
            version="1",
            generals=(Original,),
        ),
        digest="2" * 64,
    )
    return registry.resolve()


def _identity_policy_factory() -> PolicyFactory:
    class StandardPolicy(UniformPolicy):
        policy_id = "identity-standard"
        version = "1"

    class OriginalPolicy(UniformPolicy):
        policy_id = "identity-original"
        version = "1"

    recommendations = (
        RecommendedPolicy(
            general_id=ID_A,
            policy_id=StandardPolicy.policy_id,
            version=StandardPolicy.version,
            factory=lambda: StandardPolicy(seed=1),
        ),
        RecommendedPolicy(
            general_id=ID_B,
            policy_id=OriginalPolicy.policy_id,
            version=OriginalPolicy.version,
            factory=lambda: OriginalPolicy(seed=2),
        ),
    )
    strategy = StrategyBundle(recommendations=recommendations)
    general_ids = {
        seat: (ID_A if seat <= 4 else ID_B) for seat in (PlayerId(index) for index in range(1, 9))
    }
    return seat_policy_factory(
        strategy,
        general_ids_by_seat=general_ids,
        fallback=lambda _game, _player, _seed: UniformPolicy(),
    )


def test_bundle_allows_same_display_name_but_only_unambiguous_legacy_lookup() -> None:
    content = _same_name_bundle()

    assert content.general_by_id(ID_A).name == content.general_by_id(ID_B).name == NAME
    assert content.general(ID_A).id == ID_A
    assert content.general(ID_B).id == ID_B
    with pytest.raises(ContentError, match="ambiguous") as caught:
        content.general(NAME)
    assert ID_A in str(caught.value) and ID_B in str(caught.value)
    assert content.general("test.general_identity.standard").id == ID_A
    with pytest.raises(ContentError, match="not provided"):
        content.general("missing-general")

    class OnlyOne(General):
        id = "test.general_identity.only"
        name = NAME
        faction = "群"
        max_health = 4

    unique_registry = ContentRegistry()
    unique_registry.install(
        ExtensionPackage.from_generals(
            name="test.general_identity.unique",
            version="1",
            generals=(OnlyOne,),
        ),
        digest="3" * 64,
    )
    assert unique_registry.resolve().general(NAME).id == "test.general_identity.only"


def test_same_name_generals_run_together_with_stable_strategy_binding_and_replay() -> None:
    content = _same_name_bundle()
    policy_factory = _identity_policy_factory()
    general_ids = (ID_A,) * 4 + (ID_B,) * 4
    config = DevelopmentConfig(
        seed=503,
        game_id="general-identity-production",
        max_phases=3,
        max_actions=20,
        max_effects=1_000,
        roles=ROSTER,
        policy="uniform",
        generals=general_ids,
    )

    run = run_development_game(config, policy_factory, content=content)

    assert run.trace.scenario["generals"] == [NAME] * 8
    assert run.trace.scenario["general_ids"] == list(general_ids)
    players = run.trace.initial_state["players"]
    for seat in range(1, 9):
        state = players[str(seat)]
        expected_id = ID_A if seat <= 4 else ID_B
        assert state["name"] == NAME
        assert state["max_health"] == (4 if seat <= 4 else 3)
        assert run.trace.scenario["general_ids"][seat - 1] == expected_id
        policy_version = run.trace.policies[str(seat)]
        assert policy_version.startswith(
            "identity-standard@1" if seat <= 4 else "identity-original@1"
        )
    assert DevelopmentConfig.from_document(run.trace) == config
    report = analyze_traces((run.trace,))
    assert set(report["win_rates"]["by_general"]) == {ID_A, ID_B}
    assert report["dataset"]["general_id_assignments"] == [
        {
            "general_ids": list(general_ids),
            "document_count": 1,
            "game_ids": [run.trace.game_id],
        }
    ]

    replayed = run_development_game(
        DevelopmentConfig.from_document(run.trace),
        policy_factory,
        content=content,
        replay=run.trace,
    )
    assert replayed.trace == run.trace


def test_cli_accepts_stable_ids_replays_and_rejects_ambiguous_display_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    extension = tmp_path / "same_name_extension.py"
    extension.write_text(
        "\n".join(
            [
                "from sgs.rules.sdk import ExtensionPackage, General",
                "",
                "class Standard(General):",
                f"    id = '{ID_A}'",
                f"    name = '{NAME}'",
                "    faction = '魏'",
                "    max_health = 4",
                "",
                "class Original(General):",
                f"    id = '{ID_B}'",
                f"    name = '{NAME}'",
                "    faction = '群'",
                "    max_health = 3",
                "",
                "SGS_EXTENSION = ExtensionPackage.from_generals(",
                "    name='cli-general-identity', version='1', generals=(Standard, Original)",
                ")",
            ]
        ),
        encoding="utf-8",
    )
    trace_dir = tmp_path / "traces"
    argv = [
        "run",
        "--seed",
        "509",
        "--max-phases",
        "1",
        "--max-actions",
        "10",
        "--max-effects",
        "1000",
        "--extension",
        str(extension),
        "--trace-dir",
        str(trace_dir),
        "--json",
    ]
    assigned = (ID_A,) * 4 + (ID_B,) * 4
    for general_id in assigned:
        argv.extend(("--general", general_id))

    assert main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    run = summary["runs"][0]
    assert run["general_ids"] == list(assigned)
    trace_path = Path(run["trace_path"])
    document = document_from_json(trace_path.read_text(encoding="utf-8"))
    assert document.scenario["general_ids"] == list(assigned)
    assert {
        seat: tuple(
            document.initial_state["players"][str(seat)][field] for field in ("name", "max_health")
        )
        for seat in range(1, 9)
    } == {seat: (NAME, 4 if seat <= 4 else 3) for seat in range(1, 9)}

    assert main(["replay", str(trace_path), "--extension", str(extension), "--json"]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["replay"] == "consistent"

    ambiguous = [
        "run",
        "--seed",
        "509",
        "--max-phases",
        "1",
        "--extension",
        str(extension),
    ]
    for _ in range(8):
        ambiguous.extend(("--general", NAME))
    assert main(ambiguous) == 1
    assert "ambiguous" in capsys.readouterr().err
