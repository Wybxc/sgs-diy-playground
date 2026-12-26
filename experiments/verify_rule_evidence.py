"""Exercise the actual S0 audit references during the full repository test run."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import pytest

from sgs.experiment.obligation_audit import build_obligation_audit_report
from sgs.experiment.rule_evidence import (
    EVIDENCE_FILENAME,
    EvidenceError,
    RuleTestPlan,
    input_hashes,
)

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets/standard-military/s0"


class ExecutedCases:
    """Require one clean setup/call/teardown per collected parameter instance."""

    def __init__(self, plan: RuleTestPlan) -> None:
        self.plan = plan
        self.collected: list[str] = []
        self.deselected: list[str] = []
        self.phases: dict[str, list[tuple[str, str]]] = defaultdict(list)

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.collected = [item.nodeid for item in session.items]

    def pytest_deselected(self, items: Sequence[pytest.Item]) -> None:
        self.deselected.extend(item.nodeid for item in items)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        outcome = "xfail/xpass" if getattr(report, "wasxfail", None) is not None else report.outcome
        self.phases[report.nodeid].append((report.when or "unknown", outcome))

    def verified(self) -> list[str]:
        if self.deselected:
            raise EvidenceError(f"filtered test run, first deselection: {self.deselected[0]}")
        selected = self.plan.selected(self.collected)
        required = [("setup", "passed"), ("call", "passed"), ("teardown", "passed")]
        for case in selected:
            if self.phases.get(case) != required:
                raise EvidenceError(f"{case} did not fully pass: {self.phases.get(case)}")
        return selected


def _save(path: Path, record: dict[str, Any]) -> None:
    with NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", delete=False, prefix=".rule-tests-"
    ) as output:
        output.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    os.replace(output.name, path)


def verify(*, write: bool) -> None:
    if Path.cwd().resolve() != ROOT:
        raise EvidenceError("run this command from the repository root")
    before = input_hashes(ROOT, S0)
    audit = build_obligation_audit_report(S0)
    if any(row["readiness"] != "ready_for_freeze" for row in audit["obligations"]):
        raise EvidenceError("one or more rule obligations still have audit blockers")
    plan = RuleTestPlan.load(S0)
    session = ExecutedCases(plan)
    status = pytest.main(["tests"], plugins=[session])
    if status != pytest.ExitCode.OK:
        raise EvidenceError(f"pytest exit {int(status)}, no test evidence written")
    passed = session.verified()
    if input_hashes(ROOT, S0) != before:
        raise EvidenceError("source inputs changed during the conformance run")
    record = plan.record(passed, before)
    path = S0 / EVIDENCE_FILENAME
    if write:
        _save(path, record)
    else:
        raw = json.loads(path.read_text(encoding="utf-8"))
        plan.validate(raw, before)
        if raw != record:
            raise EvidenceError("the executed parameter set differs from the recorded cases")
    print(
        f"S0 tests: {len(plan.full)} full-duty + {len(plan.supplementary)} additional review "
        f"functions, {len(passed)} passing cases. No admission decision made."
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="record a successful conformance run")
    mode.add_argument("--check", action="store_true", help="compare a fresh run to the record")
    args = parser.parse_args(argv)
    try:
        verify(write=args.write)
    except (OSError, ValueError) as error:
        print(f"rule verification failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
