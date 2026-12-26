"""Machine-checkable audit mapping over the existing 130 S0 obligations.

This tool does not create coverage claims and does not alter the formal gate.
It joins the candidate catalog, historical-baseline audit policy, production
paths, full-duty evidence, candidate review map and real admission result so
readiness and blockers are reviewable per obligation and in dependency groups.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .admission import (
    FROZEN_CATALOG_FILENAME,
    REVIEWED_S0_SNAPSHOT,
    AdmissionInputError,
    RequirementCatalog,
    evaluate_s0_workspace,
    load_candidate_catalog,
    load_frozen_catalog,
    reviewed_applicability,
)
from .rule_evidence import SELECTOR, EvidenceError

AUDIT_POLICY_SCHEMA = "sgs.s0.obligation-audit-policy/3"
AUDIT_REPORT_SCHEMA = "sgs.s0.obligation-audit-report/3"
BASELINE = "bahamut-2018.3-16"
_REPO_ROOT = Path(__file__).resolve().parents[3]
_READINESS_ORDER = (
    "ready_for_freeze",
    "blocked_source",
    "blocked_spec",
    "blocked_implementation",
    "blocked_evidence",
)
_SOURCE_STATUSES = frozenset({"confirmed", "partial", "ambiguous", "not_reviewed"})
_PRODUCTION_STATUSES = frozenset({"complete", "partial", "missing", "not_audited"})
_INTERPRETATION_STATUSES = frozenset({"confirmed", "provisional", "ambiguous", "not_reviewed"})
_INTERPRETATION_CROSS_CHECK_KINDS = frozenset(
    {
        "section_cross_reference",
        "worked_example",
        "independent_source",
        "version_comparison",
        "logical_consequence",
    }
)
_INTERPRETATION_SOURCE_FIDELITY_ANCHORS = frozenset(
    {
        "section_cross_reference",
        "worked_example",
        "independent_source",
        "version_comparison",
    }
)
_INTERPRETATION_CROSS_CHECK_RESULTS = frozenset(
    {
        "corroborates",
        "clarifies",
        "version_difference_excluded",
        "resolves_conflict",
        "contradicts",
    }
)
_REVIEW_STATUSES = frozenset(
    {
        "pass_narrow",
        "fixed_deviation",
        "deviation_open",
        "implementation_missing",
        "evidence_insufficient",
        "version_ambiguous",
    }
)


class ObligationAuditError(ValueError):
    """The obligation audit policy, report or evidence binding is inconsistent."""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ObligationAuditError(f"cannot read audit input {path}: {error}") from error
    if not isinstance(raw, dict):
        raise ObligationAuditError(f"audit input {path} must be a JSON object")
    return raw


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _module_source_path(module: str) -> Path | None:
    parts = module.split(".")
    if not parts or any(not part.isidentifier() for part in parts):
        return None
    relative = Path(*parts)
    for root in (_REPO_ROOT / "src", _REPO_ROOT):
        source = root / relative
        if source.with_suffix(".py").is_file():
            return source.with_suffix(".py")
        package = source / "__init__.py"
        if package.is_file():
            return package
    return None


def _import_production_module(module_name: str) -> Any:
    repo_root = str(_REPO_ROOT)
    added = repo_root not in sys.path
    if added:
        sys.path.insert(0, repo_root)
    try:
        return importlib.import_module(module_name)
    finally:
        if added and repo_root in sys.path:
            sys.path.remove(repo_root)


def _resolve_production_symbol(spec: str) -> Path:
    module_name, separator, attribute = spec.partition(":")
    if not module_name or (separator and (not attribute or ":" in attribute)):
        raise ObligationAuditError(f"malformed production reference {spec!r}")
    source_path = _module_source_path(module_name)
    if source_path is None:
        raise ObligationAuditError(f"unknown production module in {spec!r}")
    try:
        target: Any = _import_production_module(module_name)
    except (ImportError, AttributeError) as error:
        raise ObligationAuditError(
            f"cannot import production reference {spec!r}: {error}"
        ) from error
    attribute_parts = attribute.split(".") if separator else ()
    for part in attribute_parts:
        if not part or not hasattr(target, part):
            raise ObligationAuditError(f"unknown production symbol {spec!r}")
        target = getattr(target, part)
    return source_path


_TEST_FUNCTION_CACHE: dict[Path, set[str]] = {}


def _test_node_exists(node: str) -> bool:
    # Verify whole test functions. A parameter suffix must not turn one
    # passing input into evidence for an entire declared scenario family.
    if not SELECTOR.fullmatch(node):
        return False
    path_part, function_name = node.split("::")
    test_path = _REPO_ROOT / path_part
    if not test_path.is_file():
        return False
    functions = _TEST_FUNCTION_CACHE.get(test_path)
    if functions is None:
        try:
            tree = ast.parse(test_path.read_text(encoding="utf-8"), filename=str(test_path))
        except (OSError, UnicodeError, SyntaxError) as error:
            raise ObligationAuditError(
                f"cannot parse test evidence {test_path}: {error}"
            ) from error
        functions = {
            item.name
            for item in tree.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        _TEST_FUNCTION_CACHE[test_path] = functions
    return function_name.startswith("test_") and function_name in functions


def _test_source_path(node: str) -> Path:
    return _REPO_ROOT / node.partition("::")[0]


def _evidence_binding(
    production_paths: Sequence[str],
    full_duty_tests: Sequence[str],
) -> dict[str, dict[str, str]]:
    production_sources: dict[str, str] = {}
    for spec in production_paths:
        if not isinstance(spec, str):
            continue
        source_path = _resolve_production_symbol(spec)
        relative = source_path.relative_to(_REPO_ROOT).as_posix()
        production_sources[relative] = _file_digest(source_path)
    test_sources: dict[str, str] = {}
    for node in full_duty_tests:
        if not isinstance(node, str):
            continue
        source_path = _test_source_path(node)
        relative = source_path.relative_to(_REPO_ROOT).as_posix()
        test_sources[relative] = _file_digest(source_path)
    return {
        "production_sources": dict(sorted(production_sources.items())),
        "test_sources": dict(sorted(test_sources.items())),
    }


def _assign_groups(
    catalog: RequirementCatalog,
    groups: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Mapping[str, Any]], dict[str, str]]:
    group_by_id: dict[str, Mapping[str, Any]] = {}
    for group in groups:
        group_id = group.get("id")
        if not isinstance(group_id, str) or not group_id.strip():
            raise ObligationAuditError("every audit group needs a non-empty id")
        if group_id in group_by_id:
            raise ObligationAuditError(f"duplicate audit group {group_id!r}")
        group_by_id[group_id] = group
    for group_id, group in group_by_id.items():
        dependencies = group.get("dependencies", [])
        if not isinstance(dependencies, list) or any(
            not isinstance(dep, str) or dep not in group_by_id or dep == group_id
            for dep in dependencies
        ):
            raise ObligationAuditError(f"audit group {group_id!r} has unknown or self dependencies")
        if len(set(dependencies)) != len(dependencies):
            raise ObligationAuditError(f"audit group {group_id!r} repeats a dependency")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(group_id: str) -> None:
        if group_id in visited:
            return
        if group_id in visiting:
            raise ObligationAuditError(
                f"audit group dependencies contain a cycle through {group_id!r}"
            )
        visiting.add(group_id)
        dependencies = group_by_id[group_id].get("dependencies", [])
        assert isinstance(dependencies, list)
        for dependency in dependencies:
            visit(str(dependency))
        visiting.remove(group_id)
        visited.add(group_id)

    for group_id in group_by_id:
        visit(group_id)

    known_ids = {item.id for item in catalog.requirements}
    by_card_name = {
        item.id.removeprefix("card-rule:"): item.id
        for item in catalog.requirements
        if item.kind == "card"
    }
    explicit: dict[str, str] = {}
    card_assignments: dict[str, str] = {}
    kind_assignments: dict[str, str] = {}
    for group_id, group in group_by_id.items():
        for obligation_id in group.get("obligations", []):
            if not isinstance(obligation_id, str) or obligation_id not in known_ids:
                raise ObligationAuditError(
                    f"group {group_id!r} names unknown obligation {obligation_id!r}"
                )
            if obligation_id in explicit:
                raise ObligationAuditError(
                    f"obligation {obligation_id!r} appears in multiple audit groups"
                )
            explicit[obligation_id] = group_id
        for card_name in group.get("card_names", []):
            if not isinstance(card_name, str) or card_name not in by_card_name:
                raise ObligationAuditError(
                    f"group {group_id!r} names unknown card obligation {card_name!r}"
                )
            card_id = by_card_name[card_name]
            if card_name in card_assignments:
                raise ObligationAuditError(
                    f"card obligation {card_id!r} appears in multiple audit groups"
                )
            card_assignments[card_name] = group_id
        for kind in group.get("kinds", []):
            if not isinstance(kind, str) or kind in kind_assignments:
                raise ObligationAuditError(
                    f"audit group {group_id!r} repeats or malformed kind {kind!r}"
                )
            kind_assignments[kind] = group_id

    assignment: dict[str, str] = {}
    for requirement in catalog.requirements:
        candidates: list[str] = []
        if requirement.id in explicit:
            candidates.append(explicit[requirement.id])
        if requirement.kind == "card":
            card_name = requirement.id.removeprefix("card-rule:")
            if card_name in card_assignments:
                candidates.append(card_assignments[card_name])
        if requirement.kind in kind_assignments:
            candidates.append(kind_assignments[requirement.kind])
        if len(candidates) != 1:
            raise ObligationAuditError(
                f"obligation {requirement.id!r} must belong to exactly one audit group, "
                f"found {candidates!r}"
            )
        assignment[requirement.id] = candidates[0]
    for group_id in group_by_id:
        if not any(assigned == group_id for assigned in assignment.values()):
            raise ObligationAuditError(f"audit group {group_id!r} has no obligations")
    return group_by_id, assignment


def _load_review_map(s0_dir: Path) -> tuple[Path, dict[str, Any]]:
    path = s0_dir / "review-map.candidate.json"
    review_map = _read_json(path)
    if review_map.get("baseline") != BASELINE:
        raise ObligationAuditError("review map baseline does not match the audit baseline")
    reviews = review_map.get("reviews")
    if not isinstance(reviews, list):
        raise ObligationAuditError("review map needs a reviews list")
    return path, review_map


def _validate_review_binding(
    catalog: RequirementCatalog,
    policy: Mapping[str, Any],
    review_map: Mapping[str, Any],
) -> tuple[
    list[dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    dict[str, Any],
    list[str],
]:
    known_ids = {item.id for item in catalog.requirements}
    reviews = review_map.get("reviews", [])
    if not isinstance(reviews, list):
        raise ObligationAuditError("review map needs a reviews list")
    review_by_id: dict[str, Mapping[str, Any]] = {}
    reviews_by_obligation: dict[str, list[dict[str, Any]]] = {}
    invalid_references: list[str] = []
    for review in reviews:
        if not isinstance(review, Mapping) or not isinstance(review.get("id"), str):
            raise ObligationAuditError("each review-map entry needs a string id")
        review_id = str(review["id"])
        if review_id in review_by_id:
            raise ObligationAuditError(f"duplicate review-map id {review_id!r}")
        review_by_id[review_id] = review
        status = review.get("status")
        if status not in _REVIEW_STATUSES:
            raise ObligationAuditError(f"review {review_id!r} has unknown status {status!r}")
        for field in ("constraint", "note", "source_locator"):
            value = review.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ObligationAuditError(f"review {review_id!r} needs a non-empty {field}")
        obligation = review.get("obligation")
        if obligation is not None and obligation not in known_ids:
            raise ObligationAuditError(
                f"review {review_id!r} names unknown obligation {obligation!r}"
            )
        evidence_tests = review.get("evidence_tests")
        if (
            not isinstance(evidence_tests, list)
            or not evidence_tests
            or not all(isinstance(node, str) for node in evidence_tests)
        ):
            raise ObligationAuditError(
                f"review {review_id!r} needs a non-empty string evidence_tests list"
            )
        if len(set(evidence_tests)) != len(evidence_tests):
            raise ObligationAuditError(f"review {review_id!r} repeats an evidence test")
        for node in evidence_tests:
            if not isinstance(node, str) or not _test_node_exists(node):
                invalid_references.append(f"{review_id}: {node!r}")
        if obligation is not None:
            reviews_by_obligation.setdefault(str(obligation), []).append(
                {
                    "id": review_id,
                    "status": review.get("status"),
                    "evidence_tests": list(evidence_tests),
                }
            )

    cross_cutting = policy.get("cross_cutting_reviews", {})
    if not isinstance(cross_cutting, Mapping):
        raise ObligationAuditError("cross_cutting_reviews must be an object")
    mapped_cross: dict[str, dict[str, Any]] = {}
    for review_id, details in cross_cutting.items():
        if review_id not in review_by_id:
            raise ObligationAuditError(
                f"cross-cutting review {review_id!r} is absent from review map"
            )
        if review_by_id[review_id].get("obligation") is not None:
            raise ObligationAuditError(
                f"cross-cutting review {review_id!r} must not claim one obligation"
            )
        if not isinstance(details, Mapping):
            raise ObligationAuditError(
                f"cross-cutting review {review_id!r} needs an object description"
            )
        linked = details.get("linked_obligations", [])
        if not isinstance(linked, list) or any(item not in known_ids for item in linked):
            raise ObligationAuditError(
                f"cross-cutting review {review_id!r} links an unknown obligation"
            )
        mapped_cross[str(review_id)] = {
            "linked_obligations": list(linked),
            "reason": str(details.get("reason", "")),
        }

    for review_id, review in review_by_id.items():
        if review.get("obligation") is None and review_id not in mapped_cross:
            invalid_references.append(f"unmapped cross-cutting review {review_id}")
    return (
        [{"id": rid, "status": r.get("status")} for rid, r in sorted(review_by_id.items())],
        reviews_by_obligation,
        mapped_cross,
        invalid_references,
    )


def _validate_sources(policy: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    raw = policy.get("sources")
    if not isinstance(raw, Mapping) or not raw:
        raise ObligationAuditError("audit policy needs a non-empty sources object")
    validated: dict[str, dict[str, str]] = {}
    for source_id, details in raw.items():
        if not isinstance(source_id, str) or not source_id.strip():
            raise ObligationAuditError("source id must be a non-empty string")
        if not isinstance(details, Mapping):
            raise ObligationAuditError(f"source {source_id!r} needs an object")
        fields: dict[str, str] = {}
        for field in ("version", "role"):
            value = details.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ObligationAuditError(f"source {source_id!r} needs non-empty {field}")
            fields[field] = value
        note = details.get("note", "")
        if not isinstance(note, str):
            raise ObligationAuditError(f"source {source_id!r} note must be a string")
        fields["note"] = note
        validated[source_id] = fields
    baseline = policy.get("baseline")
    selected = [
        source_id
        for source_id, details in validated.items()
        if details["role"] == "selected-historical-baseline"
    ]
    if not isinstance(baseline, str) or selected != [baseline]:
        raise ObligationAuditError(
            "audit policy baseline must name the only source with role selected-historical-baseline"
        )
    return validated


def _validate_interpretations(
    policy: Mapping[str, Any],
    sources: Mapping[str, Mapping[str, str]],
) -> dict[str, dict[str, Any]]:
    raw = policy.get("interpretations")
    if not isinstance(raw, Mapping):
        raise ObligationAuditError("audit policy needs an interpretations object")
    validated: dict[str, dict[str, Any]] = {}
    for interpretation_id, details in raw.items():
        if not isinstance(interpretation_id, str) or not interpretation_id.strip():
            raise ObligationAuditError("interpretation id must be a non-empty string")
        if not isinstance(details, Mapping):
            raise ObligationAuditError(f"interpretation {interpretation_id!r} needs an object")
        status = details.get("status")
        if status not in _INTERPRETATION_STATUSES:
            raise ObligationAuditError(
                f"interpretation {interpretation_id!r} has unknown status {status!r}"
            )
        raw_basis = details.get("basis")
        if not isinstance(raw_basis, list) or not raw_basis:
            raise ObligationAuditError(f"interpretation {interpretation_id!r} needs basis entries")
        basis: list[dict[str, str]] = []
        for item in raw_basis:
            if not isinstance(item, Mapping):
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} basis entries must be objects"
                )
            fields: dict[str, str] = {}
            for field in ("source", "locator", "claim"):
                value = item.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise ObligationAuditError(
                        f"interpretation {interpretation_id!r} basis needs non-empty {field}"
                    )
                fields[field] = value
            if fields["source"] not in sources:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} cites unknown source "
                    f"{fields['source']!r}"
                )
            basis.append(fields)
        raw_cross_checks = details.get("cross_checks", [])
        if not isinstance(raw_cross_checks, list):
            raise ObligationAuditError(
                f"interpretation {interpretation_id!r} cross_checks must be a list"
            )
        cross_checks: list[dict[str, str]] = []
        for item in raw_cross_checks:
            if not isinstance(item, Mapping):
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} cross_checks entries must be objects"
                )
            fields = {}
            for field in ("kind", "source", "locator", "result", "detail"):
                value = item.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise ObligationAuditError(
                        f"interpretation {interpretation_id!r} cross_check needs non-empty {field}"
                    )
                fields[field] = value
            if fields["kind"] not in _INTERPRETATION_CROSS_CHECK_KINDS:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} has unknown cross_check kind "
                    f"{fields['kind']!r}"
                )
            if fields["result"] not in _INTERPRETATION_CROSS_CHECK_RESULTS:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} has unknown cross_check result "
                    f"{fields['result']!r}"
                )
            if fields["source"] not in sources:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} cross_check cites unknown source "
                    f"{fields['source']!r}"
                )
            if fields["kind"] == "independent_source" and fields["source"] == policy.get(
                "baseline"
            ):
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} independent_source cross_check "
                    "must name a non-baseline source"
                )
            cross_checks.append(fields)
        list_fields: dict[str, list[str]] = {}
        for field in (
            "exceptions",
            "conformance_checks",
            "open_questions",
            "competing_interpretations",
            "distinguishing_cases",
        ):
            values = details.get(field, [])
            if not isinstance(values, list) or not all(
                isinstance(value, str) and value.strip() for value in values
            ):
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} {field} must be string list"
                )
            list_fields[field] = list(values)
        source_fidelity_anchors = [
            item
            for item in cross_checks
            if item["kind"] in _INTERPRETATION_SOURCE_FIDELITY_ANCHORS
            and item["result"] != "contradicts"
        ]
        has_contradiction = any(item["result"] == "contradicts" for item in cross_checks)
        if status == "confirmed":
            if has_contradiction:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} confirmed status still has a "
                    "contradicting cross_check"
                )
            if not source_fidelity_anchors:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} confirmed status needs at least one "
                    "source-fidelity cross_check (section, example, independent source or "
                    "version comparison); production conformance does not count"
                )
            if not list_fields["distinguishing_cases"]:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} confirmed status needs "
                    "distinguishing_cases"
                )
            if list_fields["open_questions"] or list_fields["competing_interpretations"]:
                raise ObligationAuditError(
                    f"interpretation {interpretation_id!r} still has open/competing readings"
                )
        elif (
            not (list_fields["open_questions"] or list_fields["competing_interpretations"])
            or not list_fields["distinguishing_cases"]
        ):
            raise ObligationAuditError(
                f"interpretation {interpretation_id!r} unconfirmed status needs open/competing "
                "readings and distinguishing_cases"
            )
        validated[interpretation_id] = {
            "status": str(status),
            "basis": basis,
            "cross_checks": cross_checks,
            "source_fidelity_anchor_count": len(source_fidelity_anchors),
            **list_fields,
        }
    return validated


def _readiness(
    baseline: Mapping[str, Any],
    spec_complete: bool,
    interpretation_refs: Sequence[str],
    interpretations: Mapping[str, Mapping[str, Any]],
    production: Mapping[str, Any],
    full_duty_tests: Sequence[str],
    oracle: Any,
) -> tuple[str, list[str]]:
    blockers: list[str] = []
    source_status = str(baseline.get("status"))
    if source_status != "confirmed":
        blockers.append(f"source:{source_status}")
    if not interpretation_refs:
        blockers.append("interpretation:not_reviewed")
    else:
        for interpretation_id in interpretation_refs:
            status = str(interpretations[interpretation_id]["status"])
            if status != "confirmed":
                blockers.append(f"interpretation:{interpretation_id}:{status}")
    interpretation_confirmed = bool(interpretation_refs) and all(
        interpretations[interpretation_id]["status"] == "confirmed"
        for interpretation_id in interpretation_refs
    )
    if not spec_complete:
        blockers.append("spec_incomplete")
    production_status = str(production.get("status"))
    if production_status != "complete":
        blockers.append(f"production:{production_status}")
    if not full_duty_tests:
        blockers.append("evidence:no_full_duty_tests")
    if not isinstance(oracle, str) or not oracle.strip():
        blockers.append("evidence:no_independent_oracle")
    if source_status != "confirmed":
        readiness = "blocked_source"
    elif not spec_complete or not interpretation_confirmed:
        readiness = "blocked_spec"
    elif production_status != "complete":
        blockers.append("implementation_incomplete")
        readiness = "blocked_implementation"
    elif not full_duty_tests or not isinstance(oracle, str) or not oracle.strip():
        readiness = "blocked_evidence"
    else:
        readiness = "ready_for_freeze"
        blockers = []
    return readiness, blockers


def build_obligation_audit_report(s0_dir: Path) -> dict[str, Any]:
    """Compile the audited obligation map without changing formal coverage."""

    s0_dir = s0_dir.resolve()
    policy_path = s0_dir / "obligation-audit.json"
    policy = _read_json(policy_path)
    if policy.get("schema") != AUDIT_POLICY_SCHEMA:
        raise ObligationAuditError("unexpected obligation audit policy schema")
    if policy.get("baseline") != BASELINE:
        raise ObligationAuditError("obligation audit baseline mismatch")
    sources = _validate_sources(policy)
    interpretations = _validate_interpretations(policy, sources)
    catalog = load_candidate_catalog(s0_dir / "manifest")
    try:
        applicability = reviewed_applicability(s0_dir, catalog)
    except (EvidenceError, AdmissionInputError, OSError) as error:
        raise ObligationAuditError(str(error)) from error
    if catalog.status != "candidate-not-locked":
        raise ObligationAuditError("obligation audit input catalog changed status unexpectedly")
    groups = policy.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ObligationAuditError("audit policy needs non-empty groups")
    group_by_id, assignment = _assign_groups(catalog, groups)
    defaults = policy.get("defaults")
    overrides = policy.get("obligations")
    if not isinstance(defaults, Mapping) or not isinstance(overrides, Mapping):
        raise ObligationAuditError("audit policy needs defaults and obligations objects")
    known_ids = {item.id for item in catalog.requirements}
    unknown_overrides = sorted(set(overrides) - known_ids)
    if unknown_overrides:
        raise ObligationAuditError(f"unknown obligation overrides: {unknown_overrides!r}")
    review_path, review_map = _load_review_map(s0_dir)
    (
        review_index,
        reviews_by_obligation,
        cross_reviews,
        invalid_reference_strings,
    ) = _validate_review_binding(catalog, policy, review_map)
    scope_gaps = policy.get("scope_gaps", [])
    if not isinstance(scope_gaps, list) or not all(
        isinstance(item, str) and item.strip() for item in scope_gaps
    ):
        raise ObligationAuditError("scope_gaps must be a list of non-empty strings")
    errors: list[str] = list(invalid_reference_strings)
    entries: list[dict[str, Any]] = []
    for requirement in catalog.requirements:
        group_id = assignment[requirement.id]
        group = group_by_id[group_id]
        override = overrides.get(requirement.id)
        raw_entry: Mapping[str, Any]
        if isinstance(override, Mapping):
            raw_entry = override
        else:
            default = defaults.get(requirement.kind)
            if not isinstance(default, Mapping):
                errors.append(
                    f"{requirement.id}: no default or explicit override for kind "
                    f"{requirement.kind!r}"
                )
                continue
            raw_entry = default
        baseline_raw = raw_entry.get("baseline")
        production_raw = raw_entry.get("production")
        if not isinstance(baseline_raw, Mapping) or not isinstance(production_raw, Mapping):
            errors.append(f"{requirement.id}: baseline and production must be objects")
            continue
        baseline = {
            "version": BASELINE,
            "status": str(baseline_raw.get("status")),
            "locator": baseline_raw.get("locator"),
            "conditions": baseline_raw.get("conditions", []),
            "exceptions": baseline_raw.get("exceptions", []),
            "notes": baseline_raw.get("notes", []),
            "blockers": baseline_raw.get("blockers", []),
        }
        for field in ("conditions", "exceptions", "notes", "blockers"):
            values = baseline[field]
            if not isinstance(values, list) or not all(
                isinstance(item, str) and item.strip() for item in values
            ):
                errors.append(f"{requirement.id}: baseline.{field} must be string list")
                baseline[field] = []
        if baseline["status"] not in _SOURCE_STATUSES:
            errors.append(f"{requirement.id}: invalid baseline status")
        if baseline["status"] == "confirmed" and (
            not isinstance(baseline["locator"], str) or not baseline["locator"].strip()
        ):
            errors.append(f"{requirement.id}: confirmed source needs a locator")
        if baseline["status"] == "confirmed" and not baseline["conditions"]:
            errors.append(f"{requirement.id}: confirmed source needs independent conditions")
        if baseline["status"] == "confirmed" and baseline["blockers"]:
            errors.append(f"{requirement.id}: confirmed source has source blockers")
        raw_paths = production_raw.get("paths", [])
        if not isinstance(raw_paths, list) or not all(
            isinstance(path, str) and path.strip() for path in raw_paths
        ):
            errors.append(f"{requirement.id}: production paths must be strings")
            raw_paths = []
        paths = list(raw_paths) if raw_paths else list(group.get("default_production_paths", []))
        if len(set(paths)) != len(paths):
            errors.append(f"{requirement.id}: duplicate production path")
        remaining = production_raw.get("remaining", [])
        if not isinstance(remaining, list) or not all(
            isinstance(item, str) and item.strip() for item in remaining
        ):
            errors.append(f"{requirement.id}: production remaining must be string list")
            remaining = []
        production = {
            "status": str(production_raw.get("status")),
            "paths": paths,
            "remaining": list(remaining),
        }
        if production["status"] not in _PRODUCTION_STATUSES:
            errors.append(f"{requirement.id}: invalid production status")
        if production["status"] == "complete" and not paths:
            errors.append(f"{requirement.id}: complete production entry needs paths")
        if production["status"] == "complete" and remaining:
            errors.append(f"{requirement.id}: complete production still lists remaining work")
        raw_full_tests = raw_entry.get("full_duty_tests", [])
        if not isinstance(raw_full_tests, list) or not all(
            isinstance(node, str) for node in raw_full_tests
        ):
            errors.append(f"{requirement.id}: full_duty_tests must be a string list")
            raw_full_tests = []
        full_tests = list(raw_full_tests)
        if len(set(full_tests)) != len(full_tests):
            errors.append(f"{requirement.id}: duplicate full-duty test node")
        for node in full_tests:
            if not isinstance(node, str) or not _test_node_exists(node):
                errors.append(f"{requirement.id}: unknown full-duty test {node!r}")
        for path in paths:
            try:
                _resolve_production_symbol(path)
            except ObligationAuditError as error:
                errors.append(f"{requirement.id}: {error}")
        spec_complete = raw_entry.get("spec_complete") is True
        if spec_complete and not baseline["conditions"]:
            errors.append(f"{requirement.id}: complete spec needs independent conditions")
        raw_interpretation_refs = raw_entry.get("interpretation_refs", [])
        if not isinstance(raw_interpretation_refs, list) or not all(
            isinstance(item, str) for item in raw_interpretation_refs
        ):
            errors.append(f"{requirement.id}: interpretation_refs must be a string list")
            raw_interpretation_refs = []
        interpretation_refs = list(raw_interpretation_refs)
        if len(set(interpretation_refs)) != len(interpretation_refs):
            errors.append(f"{requirement.id}: duplicate interpretation reference")
        unknown_interpretations = [
            item for item in interpretation_refs if item not in interpretations
        ]
        if unknown_interpretations:
            errors.append(f"{requirement.id}: unknown interpretations {unknown_interpretations!r}")
        interpretation_statuses = [
            str(interpretations[item]["status"])
            for item in interpretation_refs
            if item in interpretations
        ]
        if not interpretation_statuses:
            interpretation_status = "not_reviewed"
        elif all(status == "confirmed" for status in interpretation_statuses):
            interpretation_status = "confirmed"
        else:
            interpretation_status = next(
                status
                for status in ("not_reviewed", "ambiguous", "provisional")
                if status in interpretation_statuses
            )
        oracle = raw_entry.get("oracle")
        if oracle is not None and (not isinstance(oracle, str) or not oracle.strip()):
            errors.append(f"{requirement.id}: oracle must be null or non-empty string")
        if full_tests and (
            baseline["status"] != "confirmed"
            or not spec_complete
            or production["status"] != "complete"
            or not isinstance(oracle, str)
            or not oracle.strip()
        ):
            errors.append(
                f"{requirement.id}: full-duty tests require confirmed complete source, "
                "production and oracle"
            )
        readiness, blockers = _readiness(
            baseline,
            spec_complete,
            interpretation_refs,
            interpretations,
            production,
            [node for node in full_tests if isinstance(node, str)],
            oracle,
        )
        blockers = [*baseline["blockers"], *blockers]
        binding = _evidence_binding(
            [path for path in paths if isinstance(path, str)],
            [node for node in full_tests if isinstance(node, str)],
        )
        entries.append(
            {
                "obligation_id": requirement.id,
                "kind": requirement.kind,
                "title": requirement.title,
                "candidate_sources": list(requirement.sources),
                "group": group_id,
                "dependencies": list(group.get("dependencies", [])),
                "baseline": baseline,
                "spec_complete": spec_complete,
                "interpretation_refs": interpretation_refs,
                "interpretation_status": interpretation_status,
                "production": production,
                "candidate_reviews": sorted(
                    reviews_by_obligation.get(requirement.id, []),
                    key=lambda item: str(item["id"]),
                ),
                "evidence": {
                    "full_duty_tests": full_tests,
                    "oracle": oracle,
                    "binding": binding,
                },
                "readiness": readiness,
                "blockers": blockers,
            }
        )
    if errors:
        raise ObligationAuditError("; ".join(errors))
    if len(entries) != len(catalog.requirements):
        raise ObligationAuditError("audit report did not expand every catalog obligation")
    readiness_counts = Counter(entry["readiness"] for entry in entries)
    kind_counts: dict[str, dict[str, Any]] = {}
    for kind in sorted({entry["kind"] for entry in entries}):
        subset = [entry for entry in entries if entry["kind"] == kind]
        kind_counts[kind] = {
            "total": len(subset),
            "readiness": dict(sorted(Counter(item["readiness"] for item in subset).items())),
        }
    group_counts: dict[str, dict[str, Any]] = {}
    for group_id, group in group_by_id.items():
        subset = [entry for entry in entries if entry["group"] == group_id]
        group_counts[group_id] = {
            "title": str(group.get("title", group_id)),
            "dependencies": list(group.get("dependencies", [])),
            "total": len(subset),
            "readiness": dict(sorted(Counter(item["readiness"] for item in subset).items())),
            "ready_obligations": sorted(
                item["obligation_id"] for item in subset if item["readiness"] == "ready_for_freeze"
            ),
            "candidate_review_count": sum(len(item["candidate_reviews"]) for item in subset),
        }
    try:
        gate = evaluate_s0_workspace(s0_dir)
        manifest = s0_dir / "manifest"
        frozen = (manifest / FROZEN_CATALOG_FILENAME).is_file() and load_frozen_catalog(
            manifest
        ).frozen_snapshot == REVIEWED_S0_SNAPSHOT
    except AdmissionInputError as error:
        raise ObligationAuditError(
            f"formal gate cannot evaluate audit workspace: {error}"
        ) from error
    ready_ids = sorted(
        entry["obligation_id"] for entry in entries if entry["readiness"] == "ready_for_freeze"
    )
    return {
        "schema": AUDIT_REPORT_SCHEMA,
        "baseline": BASELINE,
        "catalog_digest": catalog.digest,
        "policy_digest": _file_digest(policy_path),
        "applicability": applicability,
        "review_map_digest": _file_digest(review_path),
        "scope_gaps": list(scope_gaps),
        "sources": sources,
        "interpretations": interpretations,
        "summary": {
            "total": len(entries),
            "readiness": dict(sorted(readiness_counts.items())),
            "source_status": dict(
                sorted(Counter(entry["baseline"]["status"] for entry in entries).items())
            ),
            "production_status": dict(
                sorted(Counter(entry["production"]["status"] for entry in entries).items())
            ),
            "spec_complete": sum(entry["spec_complete"] for entry in entries),
            "interpretation_status": dict(
                sorted(Counter(entry["interpretation_status"] for entry in entries).items())
            ),
            "interpretation_records": dict(
                sorted(Counter(item["status"] for item in interpretations.values()).items())
            ),
            "interpretation_cross_check_kinds": dict(
                sorted(
                    Counter(
                        item["kind"]
                        for record in interpretations.values()
                        for item in record["cross_checks"]
                    ).items()
                )
            ),
            "interpretation_cross_check_results": dict(
                sorted(
                    Counter(
                        item["result"]
                        for record in interpretations.values()
                        for item in record["cross_checks"]
                    ).items()
                )
            ),
            "interpretations_with_source_fidelity_anchor": sum(
                bool(record["source_fidelity_anchor_count"]) for record in interpretations.values()
            ),
            "interpretations_with_independent_source_cross_check": sum(
                any(
                    item["kind"] in {"independent_source", "version_comparison"}
                    and item["result"] != "contradicts"
                    for item in record["cross_checks"]
                )
                for record in interpretations.values()
            ),
            "production_complete": sum(
                entry["production"]["status"] == "complete" for entry in entries
            ),
            "full_duty_evidence_entries": sum(
                bool(entry["evidence"]["full_duty_tests"]) for entry in entries
            ),
            "ready_for_freeze_ids": ready_ids,
            "candidate_reviews_total": len(review_index),
            "candidate_review_statuses": dict(
                sorted(Counter(str(item["status"]) for item in review_index).items())
            ),
            "blocker_counts": dict(
                sorted(
                    Counter(blocker for entry in entries for blocker in entry["blockers"]).items()
                )
            ),
        },
        "by_kind": kind_counts,
        "by_group": group_counts,
        "cross_cutting_reviews": cross_reviews,
        "formal_admission": {
            "status": gate.status,
            "ruleset_version": gate.ruleset_version,
            "required": gate.required,
            "covered": gate.covered,
            "issue_codes": sorted({issue.code for issue in gate.issues}),
            "scope_gap_ids": [gap.id for gap in gate.scope_gaps],
            "frozen_obligations": gate.required if frozen else 0,
            "note": (
                "Readiness describes individual reviews. Frozen counts refer to the reviewed "
                "version. Only the workspace gate checks coverage against current source files "
                "and the executed test record."
            ),
        },
        "obligations": entries,
    }


def render_obligation_audit_markdown(report: Mapping[str, Any]) -> str:
    summary = report["summary"]
    applicability = report["applicability"]
    admission = report["formal_admission"]
    lines = [
        "# S0 rules-obligation audit map",
        "",
        f"> Baseline: `{report['baseline']}`. This is a review-readiness map, not a coverage "
        "ledger and not formal admission.",
        "",
        f"[Version decisions](manifest/applicability.reviewed.json) cover "
        f"{applicability['addresses']} historical notes in {applicability['decisions']} "
        f"decisions across {applicability['inputs']} pinned source files.",
        "",
        "## Formal gate",
        "",
        f"- Status `{admission['status']}`; required `{admission['required']}`; "
        f"formally covered `{admission['covered']}`; frozen obligations "
        f"`{admission['frozen_obligations']}`.",
        f"- Version `{admission['ruleset_version']}`.",
        f"- Gate issue codes: {', '.join(admission['issue_codes']) or 'none'}.",
        f"- {admission['note']}",
        "",
        "## Readiness by obligation",
        "",
        f"- Total `{summary['total']}`; source status `{summary['source_status']}`; "
        f"production status `{summary['production_status']}`.",
        f"- Spec complete `{summary['spec_complete']}`; production complete "
        f"`{summary['production_complete']}`; full-duty evidence entries "
        f"`{summary['full_duty_evidence_entries']}`.",
        "- Normative interpretation status: "
        + ", ".join(f"`{key}={value}`" for key, value in summary["interpretation_status"].items())
        + "; implementation conformance tests do not by themselves establish fidelity to the "
        "source. Ready-for-freeze requires confirmed shared interpretation records with "
        "cross-checks and no open ambiguity.",
        "- Shared interpretation records: "
        + ", ".join(f"`{key}={value}`" for key, value in summary["interpretation_records"].items())
        + ".",
        "- Source-fidelity cross-check kinds: "
        + ", ".join(
            f"`{key}={value}`" for key, value in summary["interpretation_cross_check_kinds"].items()
        )
        + "; results: "
        + ", ".join(
            f"`{key}={value}`"
            for key, value in summary["interpretation_cross_check_results"].items()
        )
        + f". {summary['interpretations_with_source_fidelity_anchor']} interpretation record(s) "
        "carry a non-conformance fidelity anchor; "
        f"{summary['interpretations_with_independent_source_cross_check']} include an independent "
        "source or explicit version comparison. Production conformance observations are kept "
        "separate and never satisfy the source-fidelity check.",
        "- Readiness counts: "
        + ", ".join(f"`{key}={value}`" for key, value in summary["readiness"].items())
        + ".",
        f"- Ready-for-freeze IDs: `{', '.join(summary['ready_for_freeze_ids']) or 'none'}`.",
        f"- Candidate review map: `{summary['candidate_reviews_total']}` reviews "
        + ", ".join(
            f"`{key}={value}`" for key, value in summary["candidate_review_statuses"].items()
        )
        + "; candidate reviews never promote a partially audited obligation by themselves.",
        "- Cross-obligation blockers: "
        + ", ".join(f"`{key}={value}`" for key, value in summary["blocker_counts"].items())
        + ".",
        "",
        "## Groups",
        "",
        "| Group | Total | Readiness | Ready IDs | Candidate reviews |",
        "| --- | ---: | --- | --- | ---: |",
    ]
    for group_id, group in report["by_group"].items():
        readiness = ", ".join(f"{key}={value}" for key, value in group["readiness"].items())
        lines.append(
            f"| `{group_id}` | {group['total']} | {readiness} | "
            f"{', '.join(group['ready_obligations']) or '—'} | "
            f"{group['candidate_review_count']} |"
        )
    lines.extend(
        [
            "",
            "## Ready-for-freeze obligations",
            "",
            "| Obligation | Source locator | Normative interpretation | Production paths | "
            "Full-duty tests |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for entry in report["obligations"]:
        if entry["readiness"] != "ready_for_freeze":
            continue
        paths = "<br>".join(f"`{path}`" for path in entry["production"]["paths"])
        tests = "<br>".join(f"`{node}`" for node in entry["evidence"]["full_duty_tests"])
        interpretation = "<br>".join(f"`{item}`" for item in entry["interpretation_refs"])
        lines.append(
            f"| `{entry['obligation_id']}` | {entry['baseline']['locator']} | {interpretation} | "
            f"{paths} | {tests} |"
        )
    lines.extend(
        [
            "",
            "## Blockers and next audit batches",
            "",
            "| Group | Blocked counts | Blockers or scope notes |",
            "| --- | --- | --- |",
        ]
    )
    for group_id, group in report["by_group"].items():
        blocked = (
            ", ".join(
                f"{key}={count}"
                for key, count in group["readiness"].items()
                if key != "ready_for_freeze"
            )
            or "none"
        )
        group_entries = [entry for entry in report["obligations"] if entry["group"] == group_id]
        blockers = Counter(blocker for entry in group_entries for blocker in entry["blockers"])
        note = ", ".join(f"{key}={count}" for key, count in sorted(blockers.items()))
        if group_id in {"reference-generals", "reference-skills"}:
            note = note or "baseline roster and full reference content remain unfrozen"
        lines.append(f"| `{group_id}` | {blocked} | {note or '—'} |")
    lines.extend(["", "## Declared source versions", ""])
    for source_id, details in report["sources"].items():
        note = f" — {details['note']}" if details["note"] else ""
        lines.append(f"- `{source_id}` — {details['role']}; version {details['version']}{note}")
    lines.extend(["", "## Shared normative interpretations", ""])
    for interpretation_id, details in report["interpretations"].items():
        lines.append(f"### `{interpretation_id}` — `{details['status']}`")
        lines.append("")
        for basis in details["basis"]:
            lines.append(f"- Basis: `{basis['source']}` {basis['locator']} — {basis['claim']}")
        for item in details["cross_checks"]:
            lines.append(
                f"- Source cross-check [{item['kind']}; `{item['source']}`; {item['result']}]: "
                f"{item['locator']} — {item['detail']}"
            )
        for label, key in (
            ("Exception", "exceptions"),
            ("Open question", "open_questions"),
            ("Competing interpretation", "competing_interpretations"),
            ("Distinguishing case", "distinguishing_cases"),
            ("Conformance observation", "conformance_checks"),
        ):
            for value in details[key]:
                lines.append(f"- {label}: {value}")
        lines.append("")
    lines.extend(["## Declared catalog scope gaps", ""])
    lines.extend(f"- {gap}" for gap in report["scope_gaps"])
    lines.extend(["", "## Cross-cutting candidate reviews", ""])
    for review_id, details in report["cross_cutting_reviews"].items():
        lines.append(
            f"- `{review_id}` → {', '.join(details['linked_obligations'])}: {details['reason']}"
        )
    lines.extend(
        [
            "",
            "## Machine-checked bindings",
            "",
            f"- Catalog digest `{report['catalog_digest']}`.",
            f"- Audit policy digest `{report['policy_digest']}`.",
            f"- Review-map digest `{report['review_map_digest']}`.",
            "- `sgs-rules-audit --check` verifies every catalog obligation expands once, group "
            "dependencies are acyclic, overrides are known, production symbols and test nodes "
            "exist, full-duty evidence includes an independent oracle and confirmed normative "
            "interpretation, and all referenced review-map links resolve. Shared interpretation "
            "records separate versioned source-fidelity cross-checks from production conformance "
            "observations; a confirmed interpretation needs a source-level anchor and an explicit "
            "distinguishing case, and unresolved contradictions block confirmation.",
            "- Each entry records SHA-256 digests of its referenced production and full-duty "
            "test source files. A semantic code or test change therefore makes the checked-in "
            "report stale until it is explicitly regenerated and reviewed.",
            "",
        ]
    )
    return "\n".join(lines)


def _write_outputs(
    report: Mapping[str, Any],
    *,
    json_path: Path,
    markdown_path: Path,
) -> None:
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(
        render_obligation_audit_markdown(report),
        encoding="utf-8",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sgs-rules-audit",
        description="Validate and summarize the complete rules-audit map.",
    )
    parser.add_argument(
        "--s0-dir",
        type=Path,
        default=Path("rulesets/standard-military/s0"),
        help="S0 directory containing manifests, audit policy and review map",
    )
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--markdown-out", type=Path)
    parser.add_argument(
        "--write",
        action="store_true",
        help="write or refresh the checked-in JSON and Markdown audit reports",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if checked-in JSON or Markdown audit report is stale",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = build_obligation_audit_report(args.s0_dir)
    except (ObligationAuditError, AdmissionInputError) as error:
        print(f"invalid obligation audit: {error}", file=sys.stderr)
        return 2
    default_json = args.s0_dir / "obligation-audit.report.json"
    default_markdown = args.s0_dir / "obligation-audit.md"
    json_path = args.json_out or default_json
    markdown_path = args.markdown_out or default_markdown
    if args.write:
        _write_outputs(report, json_path=json_path, markdown_path=markdown_path)
    if args.check:
        try:
            checked_json = json.loads(json_path.read_text(encoding="utf-8"))
            checked_markdown = markdown_path.read_text(encoding="utf-8")
        except (OSError, json.JSONDecodeError) as error:
            print(f"cannot read checked-in obligation audit report: {error}", file=sys.stderr)
            return 1
        if checked_json != report or checked_markdown != render_obligation_audit_markdown(report):
            print(
                "obligation audit report is stale; run `sgs-rules-audit --write`",
                file=sys.stderr,
            )
            return 1
    summary = report["summary"]
    admission = report["formal_admission"]
    print(
        f"rules audit: total={summary['total']} readiness={summary['readiness']} "
        f"formal={admission['status']}/{admission['covered']}/{admission['required']}"
    )
    if args.write or args.check:
        return 0
    print(render_obligation_audit_markdown(report))
    return 0


__all__ = [
    "AUDIT_POLICY_SCHEMA",
    "AUDIT_REPORT_SCHEMA",
    "ObligationAuditError",
    "build_obligation_audit_report",
    "main",
    "render_obligation_audit_markdown",
]


if __name__ == "__main__":
    raise SystemExit(main())
