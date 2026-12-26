"""The verification runner requires actual, complete pytest phase reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from experiments import verify_rule_evidence as runner
from sgs.experiment.rule_evidence import EvidenceError, RuleTestPlan, input_hashes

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
