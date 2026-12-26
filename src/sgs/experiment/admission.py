"""Admission gate for the S0 workspace.

The pure catalog/ledger comparison diagnoses structural coverage. Workspace
admission additionally binds the reviewed scope, actual implementation,
complete per-obligation selectors and freshly verified source inputs.
CI reruns all cases. No candidate, incomplete or stale snapshot is admissible.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from .rule_evidence import (
    EVIDENCE_FILENAME,
    EvidenceError,
    RuleTestPlan,
    checked_bindings,
    input_hashes,
    rule_hash,
)
from .rule_evidence import digest as evidence_digest
from .source_review import check_applicability

_REPO_ROOT = Path(__file__).resolve().parents[3]
LEDGER_SCHEMA = "sgs.coverage-ledger/1"
VERIFIED_LEDGER_SCHEMA = "sgs.coverage-ledger/2"
REPORT_SCHEMA = "sgs.experiment.admission-report/1"
CARDS_SCHEMA = "sgs.s0.card-manifest.candidate/1"
# Ordered physical ids, faces, packs and EX flags from the selected identity
# structure. The printed-skill review and its separate gate remain independent.
_TARGET_ROWS_SHA256 = "d391065c93fc63f10ea6af334095cbf7375025f49881cb8691c775f7dfa50457"
# The reviewed 161-card/25-general scope is an independent floor. Editing
# candidates and the frozen copy together must not silently drop obligations.
_S0_CATALOG_SHA256 = "6732d5b9901a9a1d561404911e799a58e62608b21665e6f2707bd583ea2b91fc"
# Canonical reviewed source decisions, full catalog, version and executable rule digest.
# A new rules release needs a separate review, even if a ledger was recomputed.
REVIEWED_S0_SNAPSHOT = "238e416e9f4db6e25bb4431298e6c1f2813e3d4b0ede73e46a6cf8afc408f17c"
GENERALS_SCHEMA = "sgs.s0.general-roster.candidate/1"
IDENTITY_SCHEMA = "sgs.s0.identity-mode.candidate/1"
SETTLEMENT_SCHEMA = "sgs.s0.settlement-contract.candidate/1"
SCOPE_GAPS_SCHEMA = "sgs.s0.scope-gaps.candidate/1"
CANDIDATE_STATUS = "candidate-not-locked"
FROZEN_STATUS = "frozen"
FROZEN_CATALOG_SCHEMA = "sgs.s0.frozen-catalog/1"
FROZEN_CATALOG_FILENAME = "requirements.frozen.json"
FROZEN_LEDGER_FILENAME = "coverage.frozen.json"

# Listing all facets does not by itself establish admission.
REQUIRED_FACETS = frozenset({"card", "general", "skill", "mode", "timing", "modifier", "counter"})
SETTLEMENT_KINDS = frozenset({"timing", "modifier", "counter"})
ReportStatus = Literal["admitted", "blocked"]


class AdmissionInputError(ValueError):
    """A manifest or ledger cannot be interpreted under its declared schema."""


class ExperimentNotAdmitted(Exception):
    """A formal experiment attempted to start without a complete frozen ruleset."""

    def __init__(self, report: AdmissionReport) -> None:
        self.report = report
        first = report.issues[0] if report.issues else None
        detail = "no issues recorded" if first is None else f"{first.code}: {first.detail}"
        super().__init__(f"formal experiment blocked by rules coverage gate ({detail})")


@dataclass(frozen=True, slots=True)
class Requirement:
    """One testable obligation derived from a ruleset manifest."""

    id: str
    kind: str
    title: str
    sources: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ScopeGap:
    """A known unresolved scope area that must block formal admission."""

    id: str
    kind: str
    title: str
    sources: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "sources": list(self.sources),
            "status": "unresolved",
        }


@dataclass(frozen=True, slots=True)
class RequirementCatalog:
    name: str
    version: str
    status: str
    requirements: tuple[Requirement, ...]
    facets: frozenset[str] = frozenset()
    scope_gaps: tuple[ScopeGap, ...] = ()
    frozen_snapshot: str | None = None
    review_digest: str | None = None
    rule_digest: str | None = None

    @property
    def digest(self) -> str:
        """Digest binding a ledger to exact requirement identities and content."""

        payload = {
            "name": self.name,
            "version": self.version,
            "requirements": [
                {
                    "id": item.id,
                    "kind": item.kind,
                    "title": item.title,
                    "sources": list(item.sources),
                }
                for item in self.requirements
            ],
            "scope_gaps": [gap.to_dict() for gap in self.scope_gaps],
        }
        if self.frozen_snapshot is not None:
            payload["frozen_snapshot"] = self.frozen_snapshot
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CoverageClaim:
    """Declared implementation and test references for one requirement."""

    requirement_id: str
    implementation: str
    tests: tuple[str, ...]
    additional_implementations: tuple[str, ...] = ()

    @property
    def implementations(self) -> tuple[str, ...]:
        return (self.implementation, *self.additional_implementations)


@dataclass(frozen=True, slots=True)
class CoverageLedger:
    ruleset: str
    catalog_digest: str
    entries: tuple[CoverageClaim, ...]
    verified_tests_digest: str | None = None


@dataclass(frozen=True, slots=True)
class AdmissionIssue:
    code: str
    subject: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "subject": self.subject, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class AdmissionReport:
    status: ReportStatus
    ruleset: str
    ruleset_version: str
    required: int
    covered: int
    missing: tuple[str, ...]
    issues: tuple[AdmissionIssue, ...]
    scope_gaps: tuple[ScopeGap, ...] = ()

    @property
    def admitted(self) -> bool:
        return self.status == "admitted"

    def require(self) -> None:
        """Raise unless the report admits a formal experiment."""

        if not self.admitted:
            raise ExperimentNotAdmitted(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": REPORT_SCHEMA,
            "status": self.status,
            "ruleset": self.ruleset,
            "ruleset_version": self.ruleset_version,
            "required": self.required,
            "covered": self.covered,
            "missing": list(self.missing),
            "issues": [issue.to_dict() for issue in self.issues],
            "scope_gaps": [gap.to_dict() for gap in self.scope_gaps],
        }


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise AdmissionInputError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def _read_object(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        msg = f"cannot read JSON object {path}: {error}"
        raise AdmissionInputError(msg) from error
    if not isinstance(raw, dict):
        msg = f"{path} must contain a JSON object"
        raise AdmissionInputError(msg)
    return raw


def load_candidate_catalog(
    manifest_dir: Path, *, ruleset: str = "standard-military"
) -> RequirementCatalog:
    """Derive behavior requirements from the checked-in candidate S0 manifests.

    Card effects are requirements per card name (one implementation covers all
    of its physical copies); every physical card ID stays attached as a source.
    Each general and each of its listed skills is also a separate obligation.
    Mode obligations come from the candidate eight-player identity contract;
    timing/modifier/counter obligations come from the candidate settlement
    contract. Candidate presence never counts as implementation coverage.
    """

    cards_doc = _read_object(manifest_dir / "cards.candidate.json")
    generals_doc = _read_object(manifest_dir / "generals.candidate.json")
    identity_doc = _read_object(manifest_dir / "identity.candidate.json")
    timing_doc = _read_object(manifest_dir / "timing.candidate.json")
    scope_gaps_doc = _read_object(manifest_dir / "scope-gaps.candidate.json")
    if cards_doc.get("schema") != CARDS_SCHEMA or cards_doc.get("status") != CANDIDATE_STATUS:
        msg = "cards.candidate.json is not the expected candidate card manifest"
        raise AdmissionInputError(msg)
    if (
        generals_doc.get("schema") != GENERALS_SCHEMA
        or generals_doc.get("status") != CANDIDATE_STATUS
    ):
        msg = "generals.candidate.json is not the expected candidate general roster"
        raise AdmissionInputError(msg)
    if (
        identity_doc.get("schema") != IDENTITY_SCHEMA
        or identity_doc.get("status") != CANDIDATE_STATUS
    ):
        msg = "identity.candidate.json is not the expected candidate identity-mode contract"
        raise AdmissionInputError(msg)
    if (
        timing_doc.get("schema") != SETTLEMENT_SCHEMA
        or timing_doc.get("status") != CANDIDATE_STATUS
    ):
        msg = "timing.candidate.json is not the expected candidate settlement contract"
        raise AdmissionInputError(msg)
    if (
        scope_gaps_doc.get("schema") != SCOPE_GAPS_SCHEMA
        or scope_gaps_doc.get("status") != CANDIDATE_STATUS
        or scope_gaps_doc.get("ruleset") != ruleset
    ):
        msg = "scope-gaps.candidate.json is not the expected candidate scope-gap manifest"
        raise AdmissionInputError(msg)
    target = _read_object(manifest_dir / "cards.target.json")
    raw_cards = target.get("cards")
    if (
        target.get("schema") != "sgs.s0.target-card-manifest/1"
        or target.get("status") != "structure-locked-effects-pending"
        or target.get("ruleset") != ruleset
        or target.get("baseline") != "bahamut-2018.3-16"
        or not isinstance(raw_cards, list)
        or len(raw_cards) != 161
        or not isinstance(target.get("counts"), dict)
        or target["counts"].get("total") != len(raw_cards)
    ):
        raise AdmissionInputError("expected the selected 161-card identity structure")
    canonical = json.dumps(raw_cards, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(canonical.encode()).hexdigest() != _TARGET_ROWS_SHA256:
        raise AdmissionInputError("target physical card identities or faces changed")
    # Preserve the original 160-row transcription as a cross-check. It must
    # not silently set the scope of the historical identity ruleset.
    if cards_doc.get("cards") != raw_cards[:160]:
        raise AdmissionInputError("candidate and target card sources disagree")
    raw_generals = generals_doc.get("generals")
    raw_mode_requirements = identity_doc.get("requirements")
    raw_settlement_requirements = timing_doc.get("requirements")
    raw_scope_gaps = scope_gaps_doc.get("gaps")
    if (
        not isinstance(raw_generals, list)
        or not isinstance(raw_mode_requirements, list)
        or not isinstance(raw_settlement_requirements, list)
        or not isinstance(raw_scope_gaps, list)
    ):
        msg = "candidate manifests need card, general, mode, settlement and scope-gap lists"
        raise AdmissionInputError(msg)

    requirements: list[Requirement] = []
    by_card_name: dict[str, list[str]] = {}
    for card in raw_cards:
        if (
            not isinstance(card, dict)
            or not isinstance(card.get("id"), str)
            or not isinstance(card.get("name"), str)
        ):
            msg = "each candidate card needs string id and name"
            raise AdmissionInputError(msg)
        by_card_name.setdefault(card["name"], []).append(card["id"])
    for card_name, physical_ids in by_card_name.items():
        requirements.append(
            Requirement(
                id=f"card-rule:{card_name}",
                kind="card",
                title=f"{card_name}（{len(physical_ids)} 张实体牌）",
                sources=tuple(f"cards.target.json#{card_id}" for card_id in physical_ids),
            )
        )

    for general in raw_generals:
        if (
            not isinstance(general, dict)
            or not isinstance(general.get("id"), str)
            or not isinstance(general.get("name"), str)
            or not isinstance(general.get("skills"), list)
        ):
            msg = "each candidate general needs string id, name, and a skill list"
            raise AdmissionInputError(msg)
        general_id = general["id"]
        general_name = general["name"]
        requirements.append(
            Requirement(
                id=f"general:{general_id}",
                kind="general",
                title=general_name,
                sources=(f"generals.candidate.json#{general_id}",),
            )
        )
        for skill_name in general["skills"]:
            if not isinstance(skill_name, str) or not skill_name:
                msg = f"general {general_id} has an invalid skill name"
                raise AdmissionInputError(msg)
            requirements.append(
                Requirement(
                    id=f"skill:{general_id}:{skill_name}",
                    kind="skill",
                    title=f"{general_name}·{skill_name}",
                    sources=(f"generals.candidate.json#{general_id}/{skill_name}",),
                )
            )

    for mode_requirement in raw_mode_requirements:
        if (
            not isinstance(mode_requirement, dict)
            or not isinstance(mode_requirement.get("id"), str)
            or not isinstance(mode_requirement.get("title"), str)
        ):
            msg = "each candidate mode requirement needs string id and title"
            raise AdmissionInputError(msg)
        requirements.append(
            Requirement(
                id=mode_requirement["id"],
                kind="mode",
                title=mode_requirement["title"],
                sources=(f"identity.candidate.json#{mode_requirement['id']}",),
            )
        )

    for settlement_requirement in raw_settlement_requirements:
        if (
            not isinstance(settlement_requirement, dict)
            or not isinstance(settlement_requirement.get("id"), str)
            or not isinstance(settlement_requirement.get("title"), str)
            or settlement_requirement.get("kind") not in SETTLEMENT_KINDS
        ):
            msg = "each candidate settlement requirement needs string id, title, and known kind"
            raise AdmissionInputError(msg)
        requirement_id = settlement_requirement["id"]
        requirements.append(
            Requirement(
                id=requirement_id,
                kind=settlement_requirement["kind"],
                title=settlement_requirement["title"],
                sources=(f"timing.candidate.json#{requirement_id}",),
            )
        )

    ids = [item.id for item in requirements]
    if len(ids) != len(set(ids)):
        msg = "candidate manifests produce duplicate requirement ids"
        raise AdmissionInputError(msg)
    scope_gaps: list[ScopeGap] = []
    for raw_gap in raw_scope_gaps:
        if (
            not isinstance(raw_gap, dict)
            or not isinstance(raw_gap.get("id"), str)
            or not raw_gap["id"].strip()
            or not isinstance(raw_gap.get("kind"), str)
            or not raw_gap["kind"].strip()
            or not isinstance(raw_gap.get("title"), str)
            or not raw_gap["title"].strip()
            or raw_gap.get("status") != "unresolved"
        ):
            msg = "each declared scope gap needs id, kind, title, and status 'unresolved'"
            raise AdmissionInputError(msg)
        raw_sources = raw_gap.get("sources")
        if not isinstance(raw_sources, list) or any(
            not isinstance(source, str) or not source.strip() for source in raw_sources
        ):
            msg = "each declared scope gap needs a list of non-empty source strings"
            raise AdmissionInputError(msg)
        scope_gaps.append(
            ScopeGap(
                id=raw_gap["id"],
                kind=raw_gap["kind"],
                title=raw_gap["title"],
                sources=tuple(raw_sources),
            )
        )
    gap_ids = [gap.id for gap in scope_gaps]
    if len(gap_ids) != len(set(gap_ids)):
        msg = "scope-gap manifest contains duplicate ids"
        raise AdmissionInputError(msg)
    facets = frozenset({"card", "general", "skill", "mode"}) | {
        item.kind for item in requirements if item.kind in SETTLEMENT_KINDS
    }
    return RequirementCatalog(
        name=ruleset,
        version="s0-candidate-2026-12-27",
        status=CANDIDATE_STATUS,
        requirements=tuple(requirements),
        facets=facets,
        scope_gaps=tuple(scope_gaps),
    )


def load_frozen_catalog(manifest_dir: Path) -> RequirementCatalog:
    """Load a strict frozen catalog derived from the current candidate scope.

    A frozen catalog cannot silently shrink the candidate requirements or
    drop a known scope gap. It must match the current candidate requirement
    identities, kinds, titles and sources exactly and record a non-empty
    resolution with sources for every declared scope gap. The candidate source
    manifests remain the derivation baseline; freezing is an explicit review
    act represented by this separate file, not a status edit on candidates.
    """

    candidate = load_candidate_catalog(manifest_dir)
    if candidate.digest != _S0_CATALOG_SHA256:
        raise AdmissionInputError("candidate differs from the reviewed S0 scope")
    path = manifest_dir / FROZEN_CATALOG_FILENAME
    raw = _read_object(path)
    if raw.get("schema") != FROZEN_CATALOG_SCHEMA or raw.get("status") != FROZEN_STATUS:
        msg = f"{path} is not a compatible frozen catalog"
        raise AdmissionInputError(msg)
    ruleset = raw.get("ruleset")
    version = raw.get("version")
    candidate_digest = raw.get("candidate_digest")
    resolutions = raw.get("resolutions")
    raw_requirements = raw.get("requirements")
    if (
        ruleset != candidate.name
        or not isinstance(version, str)
        or not version.strip()
        or candidate_digest != candidate.digest
        or not isinstance(resolutions, dict)
        or not isinstance(raw_requirements, list)
    ):
        msg = (
            "frozen catalog needs matching ruleset, version, candidate digest, "
            "resolutions and requirements"
        )
        raise AdmissionInputError(msg)
    parsed: list[Requirement] = []
    for raw_requirement in raw_requirements:
        if (
            not isinstance(raw_requirement, dict)
            or not isinstance(raw_requirement.get("id"), str)
            or not raw_requirement["id"].strip()
            or not isinstance(raw_requirement.get("kind"), str)
            or not raw_requirement["kind"].strip()
            or not isinstance(raw_requirement.get("title"), str)
            or not raw_requirement["title"].strip()
            or not isinstance(raw_requirement.get("sources"), list)
            or not raw_requirement["sources"]
            or any(
                not isinstance(source, str) or not source.strip()
                for source in raw_requirement["sources"]
            )
        ):
            msg = "each frozen requirement needs id, kind, title and non-empty source strings"
            raise AdmissionInputError(msg)
        parsed.append(
            Requirement(
                raw_requirement["id"],
                raw_requirement["kind"],
                raw_requirement["title"],
                tuple(raw_requirement["sources"]),
            )
        )
    if tuple(parsed) != candidate.requirements:
        msg = (
            "frozen requirements must exactly match the current candidate requirement "
            "identities, kinds, titles and sources"
        )
        raise AdmissionInputError(msg)
    expected_gaps = {gap.id for gap in candidate.scope_gaps}
    gap_sources = {gap.id: set(gap.sources) for gap in candidate.scope_gaps}
    if set(resolutions) != expected_gaps:
        msg = "frozen catalog must resolve every declared scope gap without adding or omitting ids"
        raise AdmissionInputError(msg)
    for gap_id, raw_resolution in resolutions.items():
        if (
            not isinstance(raw_resolution, dict)
            or not isinstance(raw_resolution.get("resolution"), str)
            or not raw_resolution["resolution"].strip()
            or not isinstance(raw_resolution.get("sources"), list)
            or not raw_resolution["sources"]
            or any(
                not isinstance(source, str) or not source.strip()
                for source in raw_resolution["sources"]
            )
        ):
            msg = f"frozen scope-gap resolution {gap_id} needs text and non-empty sources"
            raise AdmissionInputError(msg)
        if not gap_sources[gap_id].issubset(raw_resolution["sources"]):
            raise AdmissionInputError(f"resolution for {gap_id} omits declared sources")
    return RequirementCatalog(
        name=candidate.name,
        version=version,
        status=FROZEN_STATUS,
        requirements=candidate.requirements,
        facets=candidate.facets,
        scope_gaps=(),
        frozen_snapshot=evidence_digest(raw),
        review_digest=raw.get("review_digest"),
        rule_digest=raw.get("rule_digest"),
    )


def load_ledger(path: Path) -> CoverageLedger:
    raw = _read_object(path)
    verified = raw.get("schema") == VERIFIED_LEDGER_SCHEMA
    if not verified and raw.get("schema") != LEDGER_SCHEMA:
        msg = f"{path} is not a {LEDGER_SCHEMA} coverage ledger"
        raise AdmissionInputError(msg)
    ruleset = raw.get("ruleset")
    digest = raw.get("catalog_digest")
    entries = raw.get("entries")
    if not isinstance(ruleset, str) or not isinstance(digest, str) or not isinstance(entries, list):
        msg = "coverage ledger needs ruleset, catalog_digest, and entries"
        raise AdmissionInputError(msg)
    receipt = raw.get("verified_tests_digest") if verified else None
    if verified and (not isinstance(receipt, str) or not receipt.strip()):
        raise AdmissionInputError("verified ledger needs a test evidence digest")
    claims: list[CoverageClaim] = []
    for entry in entries:
        if not isinstance(entry, dict):
            msg = "coverage ledger entries must be objects"
            raise AdmissionInputError(msg)
        requirement = entry.get("requirement")
        implementations = (
            entry.get("implementations") if verified else [entry.get("implementation")]
        )
        if (
            not isinstance(implementations, list)
            or not implementations
            or any(not isinstance(item, str) for item in implementations)
        ):
            raise AdmissionInputError("coverage entry needs a string implementation reference")
        implementation, *others = implementations
        tests = entry.get("tests")
        if (
            not isinstance(requirement, str)
            or not isinstance(implementation, str)
            or not isinstance(tests, list)
            or not all(isinstance(test, str) for test in tests)
        ):
            msg = "coverage entry needs requirement, implementation, and string test references"
            raise AdmissionInputError(msg)
        claims.append(CoverageClaim(requirement, implementation, tuple(tests), tuple(others)))
    return CoverageLedger(ruleset, digest, tuple(claims), receipt)


def evaluate_admission(catalog: RequirementCatalog, ledger: CoverageLedger) -> AdmissionReport:
    """Compare two in-memory declarations. Launchers must use evaluate_s0_workspace."""

    issues: list[AdmissionIssue] = []
    if catalog.status != FROZEN_STATUS:
        issues.append(
            AdmissionIssue(
                "RULESET_NOT_FROZEN",
                catalog.name,
                f"ruleset status is {catalog.status!r}, expected {FROZEN_STATUS!r}",
            )
        )
    for facet in sorted(REQUIRED_FACETS - catalog.facets):
        issues.append(
            AdmissionIssue(
                "REQUIRED_FACET_MISSING",
                facet,
                f"frozen requirements for {facet!r} are not present in the catalog",
            )
        )
    for gap in catalog.scope_gaps:
        issues.append(
            AdmissionIssue(
                "UNRESOLVED_SCOPE_GAP",
                gap.id,
                f"{gap.kind}: {gap.title}",
            )
        )
    if ledger.ruleset != catalog.name:
        issues.append(
            AdmissionIssue(
                "LEDGER_RULESET_MISMATCH",
                ledger.ruleset,
                f"ledger targets {ledger.ruleset!r}, catalog is {catalog.name!r}",
            )
        )
    if ledger.catalog_digest != catalog.digest:
        issues.append(
            AdmissionIssue(
                "LEDGER_STALE",
                catalog.name,
                "ledger catalog_digest does not match this requirement catalog",
            )
        )

    by_id = {item.id: item for item in catalog.requirements}
    seen: set[str] = set()
    valid_claims: set[str] = set()
    for claim in ledger.entries:
        requirement_id = claim.requirement_id
        if requirement_id in seen:
            issues.append(
                AdmissionIssue(
                    "DUPLICATE_CLAIM",
                    requirement_id,
                    "more than one coverage entry targets this requirement",
                )
            )
            continue
        seen.add(requirement_id)
        if requirement_id not in by_id:
            issues.append(
                AdmissionIssue(
                    "UNKNOWN_REQUIREMENT",
                    requirement_id,
                    "ledger claims coverage for an id absent from the catalog",
                )
            )
            continue
        invalid = False
        if any(not reference.strip() for reference in claim.implementations):
            invalid = True
            issues.append(
                AdmissionIssue(
                    "MISSING_IMPLEMENTATION",
                    requirement_id,
                    "coverage entry has no implementation reference",
                )
            )
        if not claim.tests or any(not test.strip() for test in claim.tests):
            invalid = True
            issues.append(
                AdmissionIssue(
                    "MISSING_TEST_EVIDENCE",
                    requirement_id,
                    "coverage entry needs at least one non-empty test reference",
                )
            )
        if not invalid:
            valid_claims.add(requirement_id)

    missing = tuple(item.id for item in catalog.requirements if item.id not in valid_claims)
    for requirement_id in missing:
        issues.append(
            AdmissionIssue(
                "MISSING_COVERAGE",
                requirement_id,
                f"{by_id[requirement_id].kind}: {by_id[requirement_id].title}",
            )
        )
    status: ReportStatus = "admitted" if not issues else "blocked"
    return AdmissionReport(
        status=status,
        ruleset=catalog.name,
        ruleset_version=catalog.version,
        required=len(catalog.requirements),
        covered=len(valid_claims),
        missing=missing,
        issues=tuple(issues),
        scope_gaps=catalog.scope_gaps,
    )


def reviewed_applicability(s0_dir: Path, catalog: RequirementCatalog) -> dict[str, Any]:
    return check_applicability(
        s0_dir / "manifest", {r.id for r in catalog.requirements}, _read_object
    )


def _check_execution(
    s0_dir: Path, catalog: RequirementCatalog, ledger: CoverageLedger
) -> list[AdmissionIssue]:
    """Verify independent evidence for every claimed binding in a frozen workspace."""

    if not ledger.verified_tests_digest:
        return [
            AdmissionIssue(
                "UNVERIFIED_LEDGER",
                catalog.name,
                "frozen coverage requires the executed test record and all reviewed symbols",
            )
        ]
    issues: list[AdmissionIssue] = []
    try:
        hashes = input_hashes(_REPO_ROOT, s0_dir)
        policy = _read_object(s0_dir / "obligation-audit.json")
        reviews = _read_object(s0_dir / "review-map.candidate.json")
        proof = _read_object(s0_dir / EVIDENCE_FILENAME)
        if catalog.review_digest != hashes["audit"] or catalog.rule_digest != rule_hash(_REPO_ROOT):
            issues.append(
                AdmissionIssue(
                    "FROZEN_INPUTS_STALE",
                    catalog.name,
                    "reviewed sources or executable rule package differ from the frozen version",
                )
            )
        if ledger.verified_tests_digest != evidence_digest(proof):
            issues.append(
                AdmissionIssue(
                    "TEST_RECORD_MISMATCH",
                    catalog.name,
                    "test execution record differs from ledger",
                )
            )
        bindings = checked_bindings(policy, {item.id for item in catalog.requirements})
        for claim in ledger.entries:
            if claim.requirement_id in bindings and bindings[claim.requirement_id] != (
                claim.implementations,
                claim.tests,
            ):
                issues.append(
                    AdmissionIssue(
                        "COVERAGE_BINDING_MISMATCH",
                        claim.requirement_id,
                        "all reviewed symbols and whole test functions must match the obligation",
                    )
                )
        RuleTestPlan.from_inputs(policy, reviews).validate(proof, hashes)
    except (EvidenceError, AdmissionInputError, OSError) as error:
        issues.append(AdmissionIssue("INVALID_RULE_EVIDENCE", catalog.name, str(error)))
    return issues


def evaluate_s0_workspace(s0_dir: Path, ledger_path: Path | None = None) -> AdmissionReport:
    """Evaluate a checked-in S0 workspace in candidate or frozen mode.

    A workspace becomes frozen only when both the strict frozen catalog and
    frozen coverage ledger are present together. Having neither keeps the
    candidate workspace explicitly blocked; having only one is an invalid
    incomplete snapshot rather than an implicit upgrade.
    """

    manifest_dir = s0_dir / "manifest"
    frozen_catalog_path = manifest_dir / FROZEN_CATALOG_FILENAME
    frozen_ledger_path = s0_dir / FROZEN_LEDGER_FILENAME
    if frozen_catalog_path.exists() != frozen_ledger_path.exists():
        msg = "a frozen snapshot needs both requirements.frozen.json and coverage.frozen.json"
        raise AdmissionInputError(msg)
    if not frozen_catalog_path.exists():
        catalog = load_candidate_catalog(manifest_dir)
        return evaluate_admission(
            catalog, load_ledger(ledger_path or s0_dir / "coverage.candidate.json")
        )
    if ledger_path is not None and ledger_path.resolve() != frozen_ledger_path.resolve():
        raise AdmissionInputError("a frozen workspace cannot override its reviewed ledger")
    catalog = load_frozen_catalog(manifest_dir)
    ledger = load_ledger(frozen_ledger_path)
    report = evaluate_admission(catalog, ledger)
    problems = _check_execution(s0_dir, catalog, ledger)
    if ledger.verified_tests_digest and catalog.frozen_snapshot != REVIEWED_S0_SNAPSHOT:
        problems.append(
            AdmissionIssue(
                "UNREVIEWED_SNAPSHOT",
                catalog.name,
                "the frozen release differs from the reviewed S0 snapshot",
            )
        )
    try:
        reviewed_applicability(s0_dir, catalog)
    except (EvidenceError, AdmissionInputError, OSError) as error:
        problems.append(AdmissionIssue("INVALID_SOURCE_REVIEW", catalog.name, str(error)))
    stale = any(
        issue.code in {"LEDGER_STALE", "LEDGER_RULESET_MISMATCH"} for issue in report.issues
    )
    if not problems and not stale:
        return report
    # A non-empty declaration is not verified coverage. A workspace-wide
    # mismatch invalidates the entire run. A swapped binding is local.
    invalid = {p.subject for p in problems if p.code == "COVERAGE_BINDING_MISMATCH"}
    if stale or any(p.code != "COVERAGE_BINDING_MISMATCH" for p in problems):
        invalid.update(item.id for item in catalog.requirements)
    invalid.update(report.missing)
    return replace(
        report,
        status="blocked",
        covered=report.required - len(invalid),
        missing=tuple(item.id for item in catalog.requirements if item.id in invalid),
        issues=(*report.issues, *problems),
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sgs-gate",
        description="Check whether formal experiments may start for the S0 ruleset snapshot.",
    )
    parser.add_argument(
        "--s0-dir",
        type=Path,
        default=Path("rulesets/standard-military/s0"),
        help="directory containing manifest/ and the coverage ledger",
    )
    parser.add_argument("--ledger", type=Path, help="override the candidate ledger for diagnostics")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = evaluate_s0_workspace(args.s0_dir, args.ledger)
    except AdmissionInputError as error:
        print(f"invalid admission input: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.admitted else 1


if __name__ == "__main__":
    raise SystemExit(main())
