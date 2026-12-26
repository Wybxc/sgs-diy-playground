"""The verification runner requires actual, complete pytest phase reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from experiments import verify_rule_evidence as runner
from sgs.experiment import admission
from sgs.experiment.rule_evidence import (
    EVIDENCE_FILENAME,
    EvidenceError,
    RuleTestPlan,
    checked_bindings,
    digest,
    input_hashes,
    rule_hash,
)

BASIC = "tests/test_lamp.py::test_payment"
OTHER = "tests/test_chain.py::test_nested"
CASES = [BASIC + "[stored]", BASIC + "[owned]", OTHER]
PLAN = RuleTestPlan.from_inputs(
    {
        "obligations": {
            "card": {"full_duty_tests": [BASIC]},
            "counter": {"full_duty_tests": [BASIC]},
        }
    },
    {"reviews": [{"id": "supplement", "evidence_tests": [OTHER, BASIC]}]},
)


def _run() -> runner.ExecutedCases:
    session = runner.ExecutedCases(PLAN)
    session.collected = [*CASES, "tests/test_unrelated.py::test_smoke"]
    for case in CASES:
        for phase in ("setup", "call", "teardown"):
            session.pytest_runtest_logreport(
                pytest.TestReport(
                    nodeid=case,
                    location=("test.py", 0, case),
                    keywords={},
                    outcome="passed",
                    longrepr=None,
                    when=phase,
                )
            )
    return session


def test_all_expanded_cases_share_one_execution_across_obligations() -> None:
    session = _run()
    record = PLAN.record(session.verified(), {"rules": "one"})
    assert record["passed"] == sorted(CASES)
    assert record["full_duty"] == {"functions": 1, "cases": 2}
    assert record["additional_review"] == {"functions": 1, "cases": 1}
    PLAN.validate(record, {"rules": "one"})
    with pytest.raises(EvidenceError, match="source inputs"):
        PLAN.validate(record, {"rules": "two"})


@pytest.mark.parametrize("phase", ["setup", "call", "teardown"])
@pytest.mark.parametrize("state", ["failed", "skipped", "xfail/xpass", "missing", "duplicate"])
def test_a_single_incomplete_parameter_blocks_the_whole_run(phase: str, state: str) -> None:
    run = _run()
    reports = run.phases[CASES[1]]
    pos = reports.index((phase, "passed"))
    if state == "duplicate":
        reports.append(reports[pos])
    elif state == "missing":
        reports.pop(pos)
    else:
        reports[pos] = (phase, state)
    with pytest.raises(EvidenceError, match=r"owned.*fully pass"):
        run.verified()


def test_xpass_from_pytest_is_not_a_pass() -> None:
    hook = runner.ExecutedCases(PLAN)
    hook.pytest_runtest_logreport(
        pytest.TestReport(
            nodeid=OTHER,
            location=("test.py", 0, OTHER),
            keywords={},
            outcome="passed",
            longrepr=None,
            when="call",
            wasxfail="tracked failure",
        )
    )
    assert hook.phases[OTHER] == [("call", "xfail/xpass")]


def test_no_collection_filter_or_missing_supplementary_review() -> None:
    session = _run()
    session.collected.remove(OTHER)
    with pytest.raises(EvidenceError, match="uncollected"):
        session.verified()
    session = _run()
    session.collected.remove(CASES[0])
    session.deselected.append(CASES[0])
    with pytest.raises(EvidenceError, match="filtered"):
        session.verified()
    with pytest.raises(EvidenceError, match="duplicate case"):
        PLAN.selected([*CASES, CASES[0]])


@pytest.mark.parametrize(
    "node", [CASES[0], BASIC + ".suffix", "../" + BASIC, "tests/test_x.py", ""]
)
def test_no_partial_parameter_or_non_test_selector(node: str) -> None:
    with pytest.raises(EvidenceError, match="whole pytest functions"):
        RuleTestPlan.from_inputs(
            {"obligations": {"test": {"full_duty_tests": [node]}}},
            {"reviews": [{"id": "check", "evidence_tests": [BASIC]}]},
        )


def test_extra_or_missing_results_and_inconsistent_case_counts_fail_validation() -> None:
    record = PLAN.record(CASES, {})
    for wrong in ([BASIC, OTHER], CASES[:-1], [*CASES, "unexpected"]):
        with pytest.raises(EvidenceError):
            PLAN.validate({**record, "passed": wrong}, {})
    with pytest.raises(EvidenceError):
        PLAN.validate({**record, "full_duty": {"functions": True, "cases": 2}}, {})


def _inputs(root: Path) -> Path:
    for name in (
        "src/sgs/core.py",
        "generals/sample.py",
        "tests/helper.py",
        "experiments/verify_rule_evidence.py",
        "pyproject.toml",
        "uv.lock",
        "s0/obligation-audit.json",
        "s0/review-map.candidate.json",
        "s0/manifest/cards.json",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("initial", encoding="utf-8")
    return root / "s0"


def test_input_hashes_include_unnamed_helpers_and_exclude_generated_outputs(tmp_path: Path) -> None:
    s0 = _inputs(tmp_path)
    before = input_hashes(tmp_path, s0)
    for output in (
        "manifest/requirements.frozen.json",
        "coverage.frozen.json",
        "verified-tests.json",
        "obligation-audit.report.json",
    ):
        (s0 / output).write_text("output", encoding="utf-8")
    assert input_hashes(tmp_path, s0) == before
    for name, section in (
        ("tests/helper.py", "tests"),
        ("src/sgs/added.py", "src/sgs"),
        ("s0/manifest/cards.json", "audit"),
        ("uv.lock", "runner"),
    ):
        (tmp_path / name).write_text("changed", encoding="utf-8")
        assert input_hashes(tmp_path, s0)[section] != before[section]


def test_verification_does_not_replace_evidence_after_input_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s0 = _inputs(tmp_path)
    prior = s0 / runner.EVIDENCE_FILENAME
    prior.write_text(json.dumps({"prior": True}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "S0", s0)
    monkeypatch.setattr(
        runner,
        "build_obligation_audit_report",
        lambda _: {"obligations": [{"readiness": "ready_for_freeze"}]},
    )
    monkeypatch.setattr(RuleTestPlan, "load", lambda _: PLAN)

    def change_source(args: Any, plugins: list[runner.ExecutedCases]) -> int:
        run = _run()
        plugins[0].collected = run.collected
        plugins[0].phases = run.phases
        (tmp_path / "tests/helper.py").write_text("changed", encoding="utf-8")
        return 0

    monkeypatch.setattr(pytest, "main", change_source)
    with pytest.raises(EvidenceError, match="changed during"):
        runner.verify(write=True)
    assert json.loads(prior.read_text(encoding="utf-8")) == {"prior": True}


def _miniature_policy() -> dict[str, Any]:
    return {
        "interpretations": {"target": {"status": "confirmed"}},
        "obligations": {
            "lamp": {
                "baseline": {"status": "confirmed", "conditions": ["owner has a lamp"]},
                "spec_complete": True,
                "interpretation_refs": ["target"],
                "production": {
                    "status": "complete",
                    "remaining": [],
                    "paths": ["sample.light", "sample.pay"],
                },
                "oracle": "one payment, then light",
                "full_duty_tests": [BASIC],
            }
        },
    }


@pytest.mark.parametrize(
    "defect", ["missing", "ambiguous", "partial", "open", "empty", "duplicate", "oracle"]
)
def test_incomplete_obligation_cannot_supply_verified_bindings(defect: str) -> None:
    policy = _miniature_policy()
    lamp = policy["obligations"]["lamp"]
    if defect == "missing":
        policy["obligations"].pop("lamp")
    elif defect == "ambiguous":
        policy["interpretations"]["target"]["status"] = "ambiguous"
    elif defect == "partial":
        lamp["production"]["status"] = "partial"
    elif defect == "open":
        lamp["production"]["remaining"] = ["open question"]
    elif defect == "empty":
        lamp["production"]["paths"] = []
    elif defect == "duplicate":
        lamp["production"]["paths"] *= 2
    else:
        lamp["oracle"] = " "
    with pytest.raises(EvidenceError):
        checked_bindings(policy, {"lamp"})


@pytest.mark.parametrize(
    ("defect", "expected"),
    [
        ("none", set()),
        ("missing_parameter", {"TEST_RECORD_MISMATCH"}),
        ("missing_member", {"TEST_RECORD_MISMATCH", "INVALID_RULE_EVIDENCE"}),
        ("altered_inputs", {"TEST_RECORD_MISMATCH", "INVALID_RULE_EVIDENCE"}),
        ("code", {"FROZEN_INPUTS_STALE"}),
        ("review", {"FROZEN_INPUTS_STALE"}),
        ("substitute_test", {"COVERAGE_BINDING_MISMATCH"}),
        ("drop_helper", {"COVERAGE_BINDING_MISMATCH"}),
        ("missing_record", {"INVALID_RULE_EVIDENCE"}),
    ],
)
def test_isolated_one_lamp_binding_does_not_accept_drift(
    tmp_path: Path,
    defect: str,
    expected: set[str],
) -> None:
    # Test the checker in isolation. No S0 manifest, real rule identities or
    # workspace admission are involved in this toy one-lamp example.
    s0 = tmp_path / "toy"
    s0.mkdir()
    (s0 / "obligation-audit.json").write_text(json.dumps(_miniature_policy()), encoding="utf-8")
    (s0 / "review-map.candidate.json").write_text(
        json.dumps({"reviews": [{"id": "extra", "evidence_tests": [OTHER]}]}), encoding="utf-8"
    )
    hashes = input_hashes(runner.ROOT, s0)
    catalog = admission.RequirementCatalog(
        "lamp",
        "test",
        "frozen",
        (admission.Requirement("lamp", "card", "light", ("example",)),),
        review_digest="different" if defect == "review" else hashes["audit"],
        rule_digest="different" if defect == "code" else rule_hash(runner.ROOT),
    )
    data = PLAN.record(_run().verified(), hashes)
    coverage = {
        "ruleset": "lamp",
        "schema": admission.VERIFIED_LEDGER_SCHEMA,
        "catalog_digest": catalog.digest,
        "verified_tests_digest": digest(data),
        "entries": [
            {
                "requirement": "lamp",
                "implementations": ["sample.light"]
                if defect == "drop_helper"
                else ["sample.light", "sample.pay"],
                "tests": [OTHER if defect == "substitute_test" else BASIC],
            }
        ],
    }
    if defect == "missing_parameter":
        data = PLAN.record(CASES[1:], hashes)
    elif defect == "missing_member":
        data["passed"].remove(OTHER)
    elif defect == "altered_inputs":
        data["inputs"] = {"different": "source"}
    if defect != "missing_record":
        (s0 / EVIDENCE_FILENAME).write_text(json.dumps(data), encoding="utf-8")
    path = s0 / "lamp-ledger.json"
    path.write_text(json.dumps(coverage), encoding="utf-8")
    ledger = admission.load_ledger(path)
    problems = admission._check_execution(s0, catalog, ledger)
    assert {p.code for p in problems} == expected
