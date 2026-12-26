from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from sgs.experiment import (
    AdmissionInputError,
    AdmissionReport,
    CoverageClaim,
    CoverageLedger,
    ExperimentNotAdmitted,
    Requirement,
    RequirementCatalog,
    ScopeGap,
    evaluate_admission,
    evaluate_s0_workspace,
    load_candidate_catalog,
    load_frozen_catalog,
    load_ledger,
)
from sgs.experiment.admission import (
    FROZEN_CATALOG_FILENAME,
    FROZEN_CATALOG_SCHEMA,
    FROZEN_LEDGER_FILENAME,
    FROZEN_STATUS,
    LEDGER_SCHEMA,
    REPORT_SCHEMA,
    REQUIRED_FACETS,
    main,
)
from sgs.rules.fixture.package import fixture_bundle

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"


def frozen_catalog(two_only: bool = False) -> RequirementCatalog:
    requirements = (
        Requirement("card-rule:杀", "card", "杀", ("cards#std-001",)),
        Requirement("card-rule:闪", "card", "闪", ("cards#std-002",)),
    )
    if two_only:
        requirements = requirements[:1]
    return RequirementCatalog(
        name="synthetic-frozen",
        version="1.0.0+test",
        status=FROZEN_STATUS,
        requirements=requirements,
        facets=REQUIRED_FACETS,
    )


def complete_ledger(catalog: RequirementCatalog) -> CoverageLedger:
    entries = tuple(
        CoverageClaim(
            item.id,
            f"implementations.{item.kind}.{index}",
            (f"tests/test_{item.id.rsplit(':', 1)[-1]}.py::test_behavior",),
        )
        for index, item in enumerate(catalog.requirements)
    )
    return CoverageLedger(catalog.name, catalog.digest, entries)


def codes(report: AdmissionReport) -> list[str]:
    return [issue.code for issue in report.issues]


def test_real_candidate_catalog_is_derived_from_all_manifest_entries() -> None:
    catalog = load_candidate_catalog(S0 / "manifest")
    assert catalog.name == "standard-military"
    assert catalog.status == "candidate-not-locked"
    assert len(catalog.requirements) == 131
    by_kind = {
        kind: [item for item in catalog.requirements if item.kind == kind]
        for kind in ("card", "general", "skill", "mode", "timing", "modifier", "counter")
    }
    assert {kind: len(items) for kind, items in by_kind.items()} == {
        "card": 44,
        "general": 25,
        "skill": 40,
        "mode": 6,
        "timing": 12,
        "modifier": 2,
        "counter": 2,
    }
    assert catalog.facets == {
        "card",
        "general",
        "skill",
        "mode",
        "timing",
        "modifier",
        "counter",
    }
    assert len({item.id for item in catalog.requirements}) == 131
    assert [gap.id for gap in catalog.scope_gaps] == [
        "scope:card:木牛流马",
    ]

    by_id = {item.id: item for item in catalog.requirements}
    assert by_id["card-rule:杀"].title == "杀（30 张实体牌）"
    assert len(by_id["card-rule:杀"].sources) == 30
    assert by_id["card-rule:雷杀"].title == "雷杀（9 张实体牌）"
    assert "card-rule:酒" in by_id
    assert by_id["card-rule:木牛流马"].sources == ("cards.target.json#hist-i001",)
    sources = [source for item in by_kind["card"] for source in item.sources]
    target = json.loads((S0 / "manifest/cards.target.json").read_bytes())
    assert len(set(sources)) == len(sources) == 161
    assert set(sources) == {f"cards.target.json#{card['id']}" for card in target["cards"]}
    assert by_id["general:std-general-09"].title == "关羽"
    assert by_id["skill:std-general-09:武圣"].title == "关羽·武圣"
    assert "skill:std-general-10:咆哮" in by_id
    assert "skill:std-general-15:制衡" in by_id
    assert len([item for item in catalog.requirements if item.kind == "skill"]) == 40
    assert by_id["mode:eight-player:terminal-victory"].kind == "mode"
    assert by_id["mode:eight-player:death-consequences"].sources == (
        "identity.candidate.json#mode:eight-player:death-consequences",
    )
    assert by_id["timing:trigger-order"].kind == "timing"
    assert by_id["modifier:composition-and-conflict"].kind == "modifier"
    assert by_id["counter:turn-phase-lifecycle"].kind == "counter"
    assert by_id["timing:damage-windows"].sources == (
        "timing.candidate.json#timing:damage-windows",
    )


def test_checked_in_candidate_ledger_is_well_formed_but_blocks_formal_experiments() -> None:
    catalog = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / "coverage.candidate.json")
    assert ledger.ruleset == catalog.name
    assert ledger.catalog_digest == catalog.digest
    assert ledger.entries == ()

    # The real fixture with four real general classes exists, but formal
    # coverage is deliberately still zero: fixture behavior is not evidence.
    names = {general.name for general in fixture_bundle().generals}
    assert {"关羽", "张飞", "孙权", "夏侯惇"} <= names

    report = evaluate_admission(catalog, ledger)
    assert report.status == "blocked"
    assert not report.admitted
    assert report.required == 131 and report.covered == 0
    assert len(report.missing) == 131
    found = codes(report)
    assert found.count("MISSING_COVERAGE") == 131
    assert found.count("RULESET_NOT_FROZEN") == 1
    assert found.count("UNRESOLVED_SCOPE_GAP") == 1
    assert "REQUIRED_FACET_MISSING" not in found
    assert not {"LEDGER_STALE", "LEDGER_RULESET_MISMATCH"} & set(found)
    with pytest.raises(ExperimentNotAdmitted) as raised:
        report.require()
    assert raised.value.report is report
    assert "RULESET_NOT_FROZEN" in str(raised.value)

    serialized = report.to_dict()
    assert serialized["schema"] == REPORT_SCHEMA
    assert serialized["status"] == "blocked"
    assert len(serialized["issues"]) == len(report.issues)


def test_complete_coverage_of_a_frozen_catalog_is_admitted() -> None:
    catalog = frozen_catalog()
    ledger = complete_ledger(catalog)
    report = evaluate_admission(catalog, ledger)
    assert report.admitted and report.status == "admitted"
    assert report.required == report.covered == 2
    assert report.missing == () and report.issues == ()
    report.require()
    assert report.to_dict()["status"] == "admitted"
    assert report.to_dict()["issues"] == []


def test_candidate_or_missing_facet_blocks_even_with_all_claimed_evidence() -> None:
    frozen = frozen_catalog()

    candidate = RequirementCatalog(
        name=frozen.name,
        version=frozen.version,
        status="candidate-not-locked",
        requirements=frozen.requirements,
        facets=frozen.facets,
    )
    report = evaluate_admission(candidate, complete_ledger(candidate))
    assert codes(report) == ["RULESET_NOT_FROZEN"]
    assert report.covered == 2
    assert not report.admitted

    partial = RequirementCatalog(
        name=frozen.name,
        version=frozen.version,
        status=FROZEN_STATUS,
        requirements=frozen.requirements,
        facets=frozenset({"card", "general", "skill", "timing"}),
    )
    partial_report = evaluate_admission(partial, complete_ledger(partial))
    assert codes(partial_report) == ["REQUIRED_FACET_MISSING"] * 3
    assert [issue.subject for issue in partial_report.issues] == [
        "counter",
        "mode",
        "modifier",
    ]
    assert not partial_report.admitted


def test_unresolved_scope_gap_blocks_even_when_all_catalog_obligations_are_covered() -> None:
    base = frozen_catalog()
    gap = ScopeGap(
        "scope:mode:general-selection",
        "mode",
        "printing-dependent selection flow is unresolved",
        ("identity.candidate.json#selection",),
    )
    catalog = RequirementCatalog(
        name=base.name,
        version=base.version,
        status=base.status,
        requirements=base.requirements,
        facets=base.facets,
        scope_gaps=(gap,),
    )
    report = evaluate_admission(catalog, complete_ledger(catalog))

    assert codes(report) == ["UNRESOLVED_SCOPE_GAP"]
    assert report.required == report.covered == 2
    assert report.scope_gaps == (gap,)
    assert report.to_dict()["scope_gaps"] == [gap.to_dict()]
    assert not report.admitted


def test_ledger_must_be_bound_to_the_exact_catalog() -> None:
    catalog = frozen_catalog()
    complete = complete_ledger(catalog)
    stale = CoverageLedger(catalog.name, "0" * 64, complete.entries)
    report = evaluate_admission(catalog, stale)
    assert codes(report) == ["LEDGER_STALE"]
    assert report.covered == 2  # syntactic claims are counted, but status stays blocked

    wrong_name = CoverageLedger("another-ruleset", catalog.digest, complete.entries)
    assert codes(evaluate_admission(catalog, wrong_name)) == ["LEDGER_RULESET_MISMATCH"]

    changed = RequirementCatalog(
        name=catalog.name,
        version=catalog.version,
        status=catalog.status,
        requirements=(*catalog.requirements, Requirement("card-rule:桃", "card", "桃")),
        facets=catalog.facets,
    )
    assert changed.digest != catalog.digest
    assert "LEDGER_STALE" in codes(evaluate_admission(changed, complete))
    assert "MISSING_COVERAGE" in codes(evaluate_admission(changed, complete))

    smaller = frozen_catalog(two_only=True)
    missing_second = CoverageLedger(catalog.name, smaller.digest, complete.entries)
    assert codes(evaluate_admission(smaller, missing_second)) == ["UNKNOWN_REQUIREMENT"]
    assert smaller.digest != catalog.digest


def test_missing_invalid_duplicate_and_extra_claims_are_all_reported() -> None:
    catalog = frozen_catalog()
    ledger = CoverageLedger(
        catalog.name,
        catalog.digest,
        (
            CoverageClaim("card-rule:杀", "impl.kill", ("tests/test_kill.py::test_kill",)),
            CoverageClaim("card-rule:杀", "impl.kill.duplicate", ("tests/test_other.py::test",)),
            CoverageClaim("card-rule:闪", "  ", ("tests/test_evade.py::test_evade",)),
            CoverageClaim("card-rule:不存在", "impl.unknown", ("tests/test_unknown.py::test",)),
        ),
    )
    report = evaluate_admission(catalog, ledger)
    assert report.required == 2
    assert report.covered == 1
    assert report.missing == ("card-rule:闪",)
    found = codes(report)
    assert found.count("DUPLICATE_CLAIM") == 1
    assert found.count("UNKNOWN_REQUIREMENT") == 1
    assert found.count("MISSING_IMPLEMENTATION") == 1
    assert found.count("MISSING_COVERAGE") == 1
    assert "MISSING_TEST_EVIDENCE" not in found
    assert not report.admitted

    no_tests = CoverageLedger(
        catalog.name,
        catalog.digest,
        (CoverageClaim("card-rule:杀", "impl.kill", ()),),
    )
    found = codes(evaluate_admission(catalog, no_tests))
    assert found.count("MISSING_TEST_EVIDENCE") == 1
    assert found.count("MISSING_COVERAGE") == 2  # absent 闪 and invalid 杀 both missing

    blank_test = CoverageLedger(
        catalog.name,
        catalog.digest,
        (CoverageClaim("card-rule:杀", "impl.kill", ("   ",)),),
    )
    assert "MISSING_TEST_EVIDENCE" in codes(evaluate_admission(catalog, blank_test))


def _candidate_workspace(tmp_path: Path) -> Path:
    target = tmp_path / "candidate"
    shutil.copytree(S0, target, ignore=shutil.ignore_patterns("*.frozen.json"))
    return target


def test_ledger_loader_validates_schema_and_cli_reports_blocked(tmp_path: Path, capsys) -> None:
    with pytest.raises(AdmissionInputError, match="cannot read"):
        load_ledger(tmp_path / "missing.json")
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"schema": "something-else"}), encoding="utf-8")
    with pytest.raises(AdmissionInputError, match=LEDGER_SCHEMA):
        load_ledger(wrong)
    broken_entries = tmp_path / "broken-entries.json"
    broken_entries.write_text(
        json.dumps(
            {
                "schema": LEDGER_SCHEMA,
                "ruleset": "x",
                "catalog_digest": "0" * 64,
                "entries": [{"requirement": "x", "implementation": "y", "tests": [3]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(AdmissionInputError, match="string test references"):
        load_ledger(broken_entries)

    assert main(["--s0-dir", str(_candidate_workspace(tmp_path))]) == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["schema"] == REPORT_SCHEMA
    assert payload["status"] == "blocked"
    assert payload["required"] == 131 and payload["covered"] == 0
    assert "RULESET_NOT_FROZEN" in [issue["code"] for issue in payload["issues"]]

    assert main(["--s0-dir", str(tmp_path / "absent")]) == 2
    assert "invalid admission input" in capsys.readouterr().err


def test_workspace_evaluator_uses_candidate_ledger_and_exposes_counts(tmp_path: Path) -> None:
    report = evaluate_s0_workspace(_candidate_workspace(tmp_path))
    assert not report.admitted
    assert report.ruleset == "standard-military"
    assert report.ruleset_version == "s0-candidate-2026-12-27"
    assert report.covered == 0
    assert "card-rule:杀" in report.missing
    assert "skill:std-general-09:武圣" in report.missing


def _write_frozen_snapshot(tmp_path: Path) -> tuple[Path, dict[str, object]]:
    s0 = tmp_path / "s0"
    shutil.copytree(S0 / "manifest", s0 / "manifest")
    candidate = load_candidate_catalog(s0 / "manifest")
    frozen_doc = {
        "schema": FROZEN_CATALOG_SCHEMA,
        "status": FROZEN_STATUS,
        "ruleset": candidate.name,
        "version": "s0-frozen-test",
        "candidate_digest": candidate.digest,
        "resolutions": {
            gap.id: {
                "resolution": f"resolved {gap.id}",
                "sources": list(gap.sources),
            }
            for gap in candidate.scope_gaps
        },
        "requirements": [
            {
                "id": item.id,
                "kind": item.kind,
                "title": item.title,
                "sources": list(item.sources),
            }
            for item in candidate.requirements
        ],
    }
    (s0 / "manifest" / FROZEN_CATALOG_FILENAME).write_text(
        json.dumps(frozen_doc, ensure_ascii=False),
        encoding="utf-8",
    )
    frozen = load_frozen_catalog(s0 / "manifest")
    ledger_doc = {
        "schema": LEDGER_SCHEMA,
        "ruleset": frozen.name,
        "catalog_digest": frozen.digest,
        "entries": [
            {
                "requirement": item.id,
                "implementation": f"implementation:{item.id}",
                "tests": [f"tests/test_frozen_catalog.py::test_{index}"],
            }
            for index, item in enumerate(frozen.requirements)
        ],
    }
    (s0 / FROZEN_LEDGER_FILENAME).write_text(
        json.dumps(ledger_doc, ensure_ascii=False),
        encoding="utf-8",
    )
    return s0, frozen_doc


def test_workspace_rejects_legacy_claims_even_if_all_references_are_nonempty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    s0, frozen_doc = _write_frozen_snapshot(tmp_path)
    candidate = load_candidate_catalog(s0 / "manifest")

    frozen = load_frozen_catalog(s0 / "manifest")
    assert frozen.status == FROZEN_STATUS
    assert frozen.requirements == candidate.requirements
    assert frozen.scope_gaps == ()

    # All references in this legacy fixture are placeholders. They satisfy
    # only the old, pure structural comparison and cannot launch a run.
    assert evaluate_admission(frozen, load_ledger(s0 / FROZEN_LEDGER_FILENAME)).admitted
    report = evaluate_s0_workspace(s0)
    assert not report.admitted and report.status == "blocked"
    assert report.required == 131 and report.covered == 0
    assert codes(report) == ["UNVERIFIED_LEDGER"]
    with pytest.raises(ExperimentNotAdmitted):
        report.require()
    assert main(["--s0-dir", str(s0)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "blocked" and payload["covered"] == 0

    ledger_path = s0 / FROZEN_LEDGER_FILENAME
    ledger_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
    ledger_doc["entries"] = ledger_doc["entries"][:-1]
    ledger_path.write_text(json.dumps(ledger_doc, ensure_ascii=False), encoding="utf-8")
    incomplete = evaluate_s0_workspace(s0)
    assert not incomplete.admitted
    assert codes(incomplete) == ["MISSING_COVERAGE", "UNVERIFIED_LEDGER"]
    assert incomplete.missing == tuple(item.id for item in candidate.requirements)

    # Mutating frozen scope without a matching ledger digest is rejected.
    frozen_doc["version"] = "s0-frozen-changed"
    (s0 / "manifest" / FROZEN_CATALOG_FILENAME).write_text(
        json.dumps(frozen_doc, ensure_ascii=False),
        encoding="utf-8",
    )
    assert "LEDGER_STALE" in codes(evaluate_s0_workspace(s0))


def test_frozen_catalog_cannot_drop_requirements_or_scope_gap_resolutions(
    tmp_path: Path,
) -> None:
    s0, frozen_doc = _write_frozen_snapshot(tmp_path)
    frozen_path = s0 / "manifest" / FROZEN_CATALOG_FILENAME

    missing_resolution = json.loads(json.dumps(frozen_doc))
    resolutions = missing_resolution["resolutions"]
    assert isinstance(resolutions, dict)
    resolutions.pop(next(iter(resolutions)))
    frozen_path.write_text(json.dumps(missing_resolution, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(AdmissionInputError, match="resolve every declared scope gap"):
        load_frozen_catalog(s0 / "manifest")

    dropped_requirement = json.loads(json.dumps(frozen_doc))
    requirements = dropped_requirement["requirements"]
    assert isinstance(requirements, list)
    requirements.pop()
    frozen_path.write_text(json.dumps(dropped_requirement, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(AdmissionInputError, match="exactly match the current candidate"):
        load_frozen_catalog(s0 / "manifest")

    frozen_path.unlink()
    with pytest.raises(AdmissionInputError, match=r"both requirements\.frozen\.json"):
        evaluate_s0_workspace(s0)


def test_admission_module_does_not_import_runtime_or_fixture_implementations() -> None:
    source = (ROOT / "src" / "sgs" / "experiment" / "admission.py").read_text(encoding="utf-8")
    assert "sgs.rules" not in source
    assert "sgs.engine" not in source
    assert "sgs.strategy" not in source


@pytest.mark.parametrize("corruption", ["omit", "relabel", "face", "duplicate", "base", "version"])
def test_physical_identity_deck_cannot_shrink_or_drift_from_reviewed_sources(
    tmp_path: Path, corruption: str
) -> None:
    manifest = tmp_path / "manifest"
    shutil.copytree(S0 / "manifest", manifest)
    path = manifest / ("cards.candidate.json" if corruption == "base" else "cards.target.json")
    doc = json.loads(path.read_bytes())
    cards = doc["cards"]
    if corruption == "omit":
        cards.pop()
        doc["counts"]["total"] -= 1
    elif corruption == "version":
        doc["baseline"] = "another edition"
    elif corruption == "relabel":
        cards[-1]["name"] = cards[-2]["name"]
    elif corruption == "duplicate":
        cards[-1]["id"] = cards[0]["id"]
    else:
        cards[-1]["rank"] = 4
    path.write_text(json.dumps(doc))
    with pytest.raises(AdmissionInputError, match="card"):
        load_candidate_catalog(manifest)


@pytest.mark.parametrize("field", ["resolution", "sources"])
def test_resolution_is_bound_to_the_snapshot_and_ledger(tmp_path: Path, field: str) -> None:
    s0, frozen = _write_frozen_snapshot(tmp_path)
    path = s0 / "manifest" / FROZEN_CATALOG_FILENAME
    before = load_frozen_catalog(path.parent)
    resolutions = frozen["resolutions"]
    assert isinstance(resolutions, dict)
    [decision] = resolutions.values()
    if field == "sources":
        decision[field].append("additional source")
    else:
        decision[field] = "a different resolution"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    assert load_frozen_catalog(path.parent).digest != before.digest
    assert "LEDGER_STALE" in codes(evaluate_s0_workspace(s0))


def test_frozen_workspace_does_not_accept_override_or_drop_source(tmp_path: Path) -> None:
    s0, frozen = _write_frozen_snapshot(tmp_path)
    other = s0 / "other.json"
    shutil.copy(s0 / FROZEN_LEDGER_FILENAME, other)
    with pytest.raises(AdmissionInputError, match="cannot override"):
        evaluate_s0_workspace(s0, other)
    path = s0 / "manifest" / FROZEN_CATALOG_FILENAME
    resolutions = frozen["resolutions"]
    assert isinstance(resolutions, dict)
    [decision] = resolutions.values()
    decision["sources"].pop()
    path.write_text(json.dumps(frozen), encoding="utf-8")
    with pytest.raises(AdmissionInputError, match="omits declared sources"):
        load_frozen_catalog(path.parent)


@pytest.mark.parametrize(
    ("file", "key"),
    [
        ("generals", "generals"),
        ("identity", "requirements"),
        ("timing", "requirements"),
        ("scope-gaps", "gaps"),
    ],
)
def test_shrinking_both_copies_cannot_change_the_reviewed_catalog(
    tmp_path: Path, file: str, key: str
) -> None:
    s0, frozen = _write_frozen_snapshot(tmp_path)
    manifest = s0 / "manifest"
    path = manifest / f"{file}.candidate.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw[key].pop()
    path.write_text(json.dumps(raw), encoding="utf-8")
    new = load_candidate_catalog(manifest)
    frozen["candidate_digest"] = new.digest
    requirements = frozen["requirements"]
    resolutions = frozen["resolutions"]
    assert isinstance(requirements, list) and isinstance(resolutions, dict)
    frozen["requirements"] = [
        r for r in requirements if r["id"] in {item.id for item in new.requirements}
    ]
    frozen["resolutions"] = {gap.id: resolutions[gap.id] for gap in new.scope_gaps}
    (manifest / FROZEN_CATALOG_FILENAME).write_text(json.dumps(frozen), encoding="utf-8")
    with pytest.raises(AdmissionInputError, match="reviewed S0 scope"):
        load_frozen_catalog(manifest)


def test_duplicate_ledger_fields_cannot_shadow_the_original_reference(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.json"
    path.write_text('{"entries":[],"entries":[]}', encoding="utf-8")
    with pytest.raises(AdmissionInputError, match="duplicate JSON field"):
        load_ledger(path)
