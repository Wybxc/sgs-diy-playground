"""Trace-first experiment layer: admission gate and later simulation/analysis APIs."""

from .admission import (
    AdmissionInputError,
    AdmissionIssue,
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

__all__ = [
    "AdmissionInputError",
    "AdmissionIssue",
    "AdmissionReport",
    "CoverageClaim",
    "CoverageLedger",
    "ExperimentNotAdmitted",
    "Requirement",
    "RequirementCatalog",
    "ScopeGap",
    "evaluate_admission",
    "evaluate_s0_workspace",
    "load_candidate_catalog",
    "load_frozen_catalog",
    "load_ledger",
]
