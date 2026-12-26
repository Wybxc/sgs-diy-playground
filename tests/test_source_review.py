"""Reject stale or incomplete scope reviews, including nested per-card questions."""

from __future__ import annotations

import json
import shutil
from hashlib import sha256
from pathlib import Path

import pytest

from sgs.experiment.admission import load_candidate_catalog, reviewed_applicability
from sgs.experiment.obligation_audit import ObligationAuditError, build_obligation_audit_report
from sgs.experiment.rule_evidence import EvidenceError
from sgs.experiment.source_review import REVIEW_FILE

S0 = Path(__file__).parents[1] / "rulesets/standard-military/s0"


def test_every_early_question_and_printing_has_a_version_decision() -> None:
    catalog = load_candidate_catalog(S0 / "manifest")
    report = reviewed_applicability(S0, catalog)
    assert report["inputs"] == 13
    assert report["addresses"] == 36 and report["decisions"] == 21
    assert report["physical_by_label"] == {"界限突破": 105, "军争": 52, "EX": 4}
    assert report["digest"] == sha256((S0 / "manifest" / REVIEW_FILE).read_bytes()).hexdigest()
    assert catalog.scope_gaps[0].id == "scope:card:木牛流马"


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("drop", "unreviewed source"),
        ("duplicate", "multiply reviewed"),
        ("unknown", "unrecognized obligation"),
        ("different-card", "named card obligation"),
        ("empty", "missing source"),
        ("label", "physical identity deck"),
        ("stale", "stale"),
        ("added", "unreviewed source"),
        ("unavailable", "unavailable label"),
    ],
)
def test_version_review_rejects_drift_and_misbound_obligations(
    tmp_path: Path, mutation: str, message: str
) -> None:
    workspace = tmp_path / "s0"
    directory = workspace / "manifest"
    shutil.copytree(S0 / "manifest", directory)
    shutil.copy2(S0 / "obligation-audit.json", workspace)
    path = directory / REVIEW_FILE
    data = json.loads(path.read_bytes())
    rows = {x["id"]: x for x in data["decisions"]}
    if mutation == "drop":
        data["decisions"].remove(rows["blade"])
    elif mutation == "duplicate":
        rows["weapons"]["addresses"].extend(rows["blade"]["addresses"])
    elif mutation == "unknown":
        rows["armor"]["obligations"].append("card-rule:missing")
    elif mutation == "different-card":
        rows["blade"]["obligations"] = ["card-rule:贯石斧"]
    elif mutation == "empty":
        rows["treasure"]["locators"] = " "
    elif mutation == "label":
        data["printing"]["EX"].remove("寒冰剑")
    else:
        source = directory / "armor-effects.target.json"
        original = json.loads(source.read_bytes())
        if mutation == "unavailable":
            original["entries"][0]["labels"].remove("界限突破")
        elif mutation == "added":
            original["entries"][0]["detail"] = {"pending": ["another review"]}
        else:
            original["unresolved"].reverse()
        source.write_text(json.dumps(original))
        if mutation != "stale":
            data["inputs"][source.stem] = sha256(source.read_bytes()).hexdigest()
    path.write_text(json.dumps(data))
    with pytest.raises(EvidenceError, match=message):
        reviewed_applicability(workspace, load_candidate_catalog(directory))
    with pytest.raises(ObligationAuditError, match=message):
        build_obligation_audit_report(workspace)
