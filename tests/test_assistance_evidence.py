"""Defense-provider response evidence from a retained trace and a production pair."""

from __future__ import annotations

import gzip
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from experiments.response_pairs import ARMS, _variants, paired_comparison, paired_report
from experiments.run_defensive_assistance import STUDY
from sgs.contracts.choice import Selection
from sgs.contracts.trace import DecisionRecord, EventRecord, TraceDocument
from sgs.simulation.assistance_evidence import defensive_assistance_report
from sgs.simulation.development_cli import main
from sgs.simulation.trace_integrity import first_choice_difference
from sgs.trace.serde import document_from_json

ARCHIVE = Path(__file__).parents[1] / (
    "experiments/results/trace_cases/assisted_response/1227634.trace.json.gz"
)


@pytest.fixture(scope="module")
def recorded() -> TraceDocument:
    raw = gzip.decompress(ARCHIVE.read_bytes())
    assert (
        sha256(raw).hexdigest()
        == "2e65387e4bdedda5d3758eb6d716a19ffc7c8bd460bf0fe3066506527049538d"
    )
    return document_from_json(raw.decode())


def test_real_rebel_pays_for_their_own_attack_with_a_linked_move_and_commit(
    recorded: TraceDocument,
    tmp_path: Path,
) -> None:
    report = defensive_assistance_report(recorded)
    assert report["metrics"] == {
        "opportunities": 4,
        "selected": 4,
        "committed": 4,
        "declined_then_covered": 0,
        "materials": 4,
        "answer_own_attack": 1,
        "rebel_to_lord": 2,
        "rebel_to_lord_own_attack": 1,
    }
    row = report["windows"][2]
    assert row["player"] == row["source_player"] == 4
    assert row["role"] == "rebel" and row["beneficiary_role"] == "lord"
    assert row["general"] == "standard.si_ma_yi" and row["seat"] == 4
    assert row["skill"] == "standard.hujia" and row["instance"] == 2
    assert row["locator"]["decision_id"] == 133 and row["resolution_id"] == 180
    assert row["locator"]["invocation_id"] == row["commit"]["invocation_id"] == 21
    assert [row["locator"]["seq"], row["move_seq"], row["commit"]["seq"]] == [1836, 1838, 1839]
    assert row["selected_materials"] == row["materials"] == [117]
    text = tmp_path / "analysis.md"
    data = tmp_path / "analysis.json"
    assert (
        main(
            [
                "analyze",
                str(ARCHIVE),
                "--defensive-assistance",
                "--response-payments",
                "--markdown-out",
                str(text),
                "--json-out",
                str(data),
            ]
        )
        == 0
    )
    assert json.loads(data.read_text())["defensive_assistance"] == [report]
    assert all(ref in text.read_text() for ref in ("#1836", "#1838", "#1839"))


def test_disconnected_choice_or_payment_and_partial_games_never_mean_free_defense(
    recorded: TraceDocument,
) -> None:
    decision, moved, commit = [recorded.records[index - 1] for index in (1836, 1838, 1839)]
    assert isinstance(decision, DecisionRecord)
    assert isinstance(moved, EventRecord) and isinstance(commit, EventRecord)

    def changed(record: EventRecord | DecisionRecord) -> TraceDocument:
        return replace(
            recorded,
            records=tuple(record if item.seq == record.seq else item for item in recorded.records),
        )

    for bad in (
        replace(recorded, records=recorded.records[:-1]),
        replace(recorded, final_state={}),
        replace(recorded, outcome={"status": "capped"}),
        replace(recorded, outcome={"status": "development-terminal", "victory": {"winners": [2]}}),
        changed(replace(decision, selected=Selection("none"))),
        changed(replace(decision, source_skill=None)),
        changed(replace(moved, actor=None)),
        changed(replace(commit, invocation_id=None)),
        changed(replace(commit, payload={**commit.payload, "materials": [99]})),
        changed(replace(commit, payload={**commit.payload, "provided_by": 2})),
        changed(replace(commit, payload={**commit.payload, "assisting_instance": 1})),
    ):
        report = defensive_assistance_report(bad)
        assert report["status"] == "unavailable" and report["reason"]
        assert report["metrics"] is None and not report["windows"]
    assert defensive_assistance_report(recorded)["metrics"]["rebel_to_lord"] == 2


def test_study_protects_seed_split_and_single_changed_policy_parameter() -> None:
    assert STUDY.stage(STUDY.development) == "development"
    assert STUDY.stage(STUDY.evaluation) == "evaluation"
    assert len(STUDY.evaluation) == 64
    for seeds in ((), STUDY.evaluation[:1], (1227634, 1227634), (1227634, 1227801)):
        with pytest.raises(ValueError):
            STUDY.stage(seeds)
    with pytest.raises(ValueError, match="overlapping"):
        replace(STUDY, development=STUDY.evaluation).stage(STUDY.evaluation)
    with pytest.raises(ValueError, match="declared"):
        _variants(replace(STUDY, factor="plan_consecutive_responses"))


def test_controlled_pair_follows_alternative_helpers_without_relabeling_the_first(
    tmp_path: Path,
) -> None:
    report = paired_report(STUDY, seeds=(1227634,), output_dir=tmp_path)
    assert not report["admitted"] and report["stage"] == "development"
    assert all(x["consistent"] for x in report["replay_verification"]["variants"].values())
    [pair] = report["pairs"]
    # v18 records the opening and closing of turn scopes before this choice.
    # The v17 archive below keeps its own exact seq and is never rewritten.
    assert pair["included"] and pair["first_difference"] == 1668
    for arm in ("baseline", "planned"):
        row = pair[arm]
        raw = (tmp_path / row["trace_path"]).read_bytes()
        assert sha256(raw).hexdigest() == row["sha256"]
        saved = document_from_json(raw.decode())
        assert saved.schema_version == 18
        assert defensive_assistance_report(saved)["windows"] == row["windows"]
        changed = next(d for d in saved.decisions if d.seq == pair["first_difference"])
        assert (changed.decision_id, changed.invocation_id, changed.player) == (121, 19, 4)
    before, after = pair["baseline"], pair["planned"]
    assert before["metrics"]["rebel_to_lord"] == 2
    assert after["metrics"]["rebel_to_lord"] == 0
    _, first, next_helper, *_rest = after["windows"]
    assert first["locator"]["invocation_id"] == next_helper["locator"]["invocation_id"] == 19
    assert first["player"] == 4 and first["commit"] is None and not first["selected"]
    assert first["later_payment_seq"] == next_helper["commit"]["seq"]
    assert next_helper["player"] == 5 and next_helper["commit"] is not None
    assert report["comparison"]["estimates"]["rebel_to_lord"]["mean_difference"] == -2


@pytest.mark.parametrize(
    ("stage", "digest", "excluded", "samples"),
    (
        (
            "development",
            "f37550942c33948ba28d087cf24ddd2d487031a924298a99e57e0a15f1d53007",
            {1227649},
            {1227634, 1227651},
        ),
        (
            "evaluation",
            "8c5e9445d4b9f49e22311920ad0ddc5d333aef15a5032c1aae63ff30b160a660",
            {1227808, 1227810, 1227817, 1227830, 1227835, 1227839, 1227841, 1227846, 1227849},
            {1227808, 1227818, 1227836, 1227863},
        ),
    ),
)
def test_preregistered_assistance_archive(
    stage: str, digest: str, excluded: set[int], samples: set[int]
) -> None:
    directory = ARCHIVE.parents[2] / "defensive_assistance" / stage
    raw = (directory / "summary.json").read_bytes()
    assert sha256(raw).hexdigest() == digest
    report = json.loads(raw)
    assert report["stage"] == stage and not report["admitted"]
    assert report["plan_sha256"] == sha256(STUDY.plan.read_bytes()).hexdigest()
    assert set(STUDY.development).isdisjoint(STUDY.evaluation)
    seeds = STUDY.evaluation if stage == "evaluation" else STUDY.development
    pairs = report["pairs"]
    assert tuple(p["seed"] for p in pairs) == seeds
    assert {p["seed"] for p in pairs if not p["included"]} == excluded
    assert report["comparison"] == paired_comparison(STUDY, pairs)
    for pair in pairs:
        assert pair["included"] == all(pair[a]["status"] == "observed" for a in ARMS)
        if pair["seed"] not in samples:
            continue
        documents = []
        for arm in ARMS:
            game = pair[arm]
            data = gzip.decompress((directory / (game["trace_path"] + ".gz")).read_bytes())
            assert sha256(data).hexdigest() == game["sha256"]
            doc = document_from_json(data.decode())
            assert doc.seed == pair["seed"] and doc.game_id == game["game_id"]
            assert doc.schema_version == 17 and doc.scenario["provenance"] == report["provenance"]
            assert len(doc.records) == game["records"] and len(doc.decisions) == game["decisions"]
            observed = defensive_assistance_report(doc)
            assert observed == {k: game[k] for k in observed}
            documents.append(doc)
        assert first_choice_difference(documents[0], documents[1]) == pair["first_difference"]
        if pair["seed"] == 1227634:
            assert pair["first_difference"] == 1653
            for doc in documents:
                change = next(d for d in doc.decisions if d.seq == 1653)
                assert (change.decision_id, change.invocation_id, change.player) == (121, 19, 4)
