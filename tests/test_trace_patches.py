from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import (
    SCHEMA_VERSION,
    DeleteValue,
    InsertValue,
    SetValue,
    TracePatchError,
    apply_operations,
    diff_snapshots,
)
from sgs.simulation import FixtureConfig, run_fixture_game
from sgs.strategy.policies import DemoPolicy
from sgs.trace.serde import document_from_dict, document_to_dict


def roundtrip(before: dict[str, Any], after: dict[str, Any]) -> tuple[Any, ...]:
    operations = diff_snapshots(before, after)
    rebuilt = copy.deepcopy(before)
    apply_operations(rebuilt, operations)
    assert rebuilt == after
    return operations


def test_structured_patch_handles_dotted_keys_and_null_without_string_paths() -> None:
    before = {
        "counters": {"standard.foo": 2, "remove.me": 8},
        "notes": {"a.b": None},
        "marks": {"keep": None},
    }
    after = {
        "counters": {"standard.foo": 3, "new.key": None},
        "notes": {"a.b": None, "null.value": None},
        "marks": {"keep": None, "added.null": None},
    }
    operations = roundtrip(before, after)
    assert SetValue(("counters", "standard.foo"), 3) in operations
    assert DeleteValue(("counters", "remove.me")) in operations
    assert SetValue(("counters", "new.key"), None) in operations
    assert SetValue(("marks", "added.null"), None) in operations
    assert all(operation.path for operation in operations)
    # A set-to-null is never emitted as a delete and a delete never uses None.
    assert all(
        isinstance(operation, (SetValue, InsertValue, DeleteValue)) for operation in operations
    )
    assert not any(
        isinstance(op, DeleteValue) and op.path[-1] in {"new.key", "added.null"}
        for op in operations
    )


def test_list_growth_uses_inserts_and_shrinking_uses_descending_deletes() -> None:
    grow = diff_snapshots({"items": [1, 2]}, {"items": [1, 2, 3, None, {"x": 4}]})
    rebuilt: dict[str, Any] = {"items": [1, 2]}
    apply_operations(rebuilt, grow)
    assert rebuilt == {"items": [1, 2, 3, None, {"x": 4}]}
    assert [op for op in grow if isinstance(op, (InsertValue, DeleteValue, SetValue))] == [
        InsertValue(("items", 2), 3),
        InsertValue(("items", 3), None),
        InsertValue(("items", 4), {"x": 4}),
    ]

    shrink = diff_snapshots({"items": [1, 2, 3, 4]}, {"items": [1]})
    assert shrink == (
        DeleteValue(("items", 3)),
        DeleteValue(("items", 2)),
        DeleteValue(("items", 1)),
    )
    rebuilt = {"items": [1, 2, 3, 4]}
    apply_operations(rebuilt, shrink)
    assert rebuilt == {"items": [1]}


def test_nested_replacements_type_changes_and_noops_are_lossless() -> None:
    before = {"a": {"b": [1, {"c": 2}]}, "same": {"x": None}, "scalar": 1}
    after = {"a": {"b": [1, {"c": None, "d": 3}]}, "same": {"x": None}, "scalar": [1, 2]}
    operations = roundtrip(before, after)
    assert SetValue(("a", "b", 1, "c"), None) in operations
    assert SetValue(("a", "b", 1, "d"), 3) in operations
    assert SetValue(("scalar",), [1, 2]) in operations
    assert diff_snapshots(after, copy.deepcopy(after)) == ()
    assert diff_snapshots([], []) == ()


def test_patch_reconstruction_does_not_alias_or_mutate_recorded_container_values() -> None:
    inserted = [1, "wine_pending", 2]
    replacement = {"nested": [1]}
    operations = (
        InsertValue(("marks", 0), inserted),
        SetValue(("marks", 0, 2), 3),
        SetValue(("replacement",), replacement),
    )
    snapshot: dict[str, Any] = {"marks": [], "replacement": {"nested": []}}
    apply_operations(snapshot, operations)
    assert snapshot == {"marks": [[1, "wine_pending", 3]], "replacement": {"nested": [1]}}
    # Later in-place patches during reconstruction changed only the rebuilt
    # snapshot, never the immutable trace's recorded operation payloads.
    assert inserted == [1, "wine_pending", 2]
    assert operations[0] == InsertValue(("marks", 0), [1, "wine_pending", 2])
    snapshot["marks"][0].append("local")
    snapshot["replacement"]["nested"].append(2)
    assert replacement == {"nested": [1]}
    assert operations[2] == SetValue(("replacement",), {"nested": [1]})


def test_invalid_operations_fail_loudly_instead_of_guessing() -> None:
    snapshot: dict[str, Any] = {"items": [1], "scalar": 5}
    with pytest.raises(TracePatchError, match="outside length"):
        apply_operations(snapshot, (SetValue(("items", 2), 9),))
    assert snapshot == {"items": [1], "scalar": 5}
    with pytest.raises(TracePatchError, match="outside length"):
        apply_operations(snapshot, (InsertValue(("items", 3), 9),))
    with pytest.raises(TracePatchError, match="parent must be a list"):
        apply_operations(snapshot, (InsertValue(("scalar", 0), 9),))
    with pytest.raises(TracePatchError, match="absent"):
        apply_operations(snapshot, (DeleteValue(("missing",)),))
    with pytest.raises(TracePatchError, match="outside length"):
        apply_operations(snapshot, (DeleteValue(("items", 1)),))
    with pytest.raises(TracePatchError, match="cannot SetValue a child of a scalar"):
        apply_operations(snapshot, (SetValue(("scalar", "child"), 1),))
    with pytest.raises(TracePatchError, match="cannot be empty"):
        apply_operations(snapshot, (DeleteValue(()),))
    with pytest.raises(TracePatchError, match="list path segment"):
        apply_operations(snapshot, (SetValue(("items", "0"), 2),))
    assert snapshot == {"items": [1], "scalar": 5}


def test_real_trace_is_current_schema_with_structured_record_roundtrip() -> None:
    assert SCHEMA_VERSION == 14
    document = run_fixture_game(
        FixtureConfig(seed=7, game_id="patch-roundtrip", generals=("孙权", "夏侯惇")),
        {PlayerId(1): DemoPolicy(1), PlayerId(2): DemoPolicy(2)},
    ).document
    assert document.schema_version == 14
    assert document.invocations and document.invocations[0].kind == "invocation"
    raw = document_to_dict(document)
    state_records = [record for record in raw["records"] if record["kind"] == "state"]
    assert state_records
    for record in state_records:
        assert "changes" not in record
        assert isinstance(record["operations"], list) and record["operations"]
        for operation in record["operations"]:
            assert operation["op"] in {"set", "insert", "delete"}
            assert isinstance(operation["path"], list) and operation["path"]
            if operation["op"] != "delete":
                assert "value" in operation
    restored = document_from_dict(json.loads(json.dumps(raw)))
    assert restored == document
    assert document_to_dict(restored) == raw


def test_old_or_malformed_state_records_are_rejected_not_reinterpreted() -> None:
    document = run_fixture_game(
        FixtureConfig(seed=7, game_id="patch-reject", generals=("孙权", "夏侯惇")),
        {PlayerId(1): DemoPolicy(1), PlayerId(2): DemoPolicy(2)},
    ).document
    raw = document_to_dict(document)
    old = copy.deepcopy(raw)
    old["schema_version"] = 1
    with pytest.raises(ValueError, match="unsupported trace schema version 1"):
        document_from_dict(old)
    for unsupported in (2, 3, 4):
        structured_only = copy.deepcopy(raw)
        structured_only["schema_version"] = unsupported
        with pytest.raises(ValueError, match=f"unsupported trace schema version {unsupported}"):
            document_from_dict(structured_only)
    broken = copy.deepcopy(raw)
    state = next(record for record in broken["records"] if record["kind"] == "state")
    del state["operations"]
    with pytest.raises(ValueError, match="require a structured operations list"):
        document_from_dict(broken)
    bad_op = copy.deepcopy(raw)
    state = next(record for record in bad_op["records"] if record["kind"] == "state")
    state["operations"] = [{"op": "rename", "path": ["x"]}]
    with pytest.raises(ValueError, match="unknown state operation"):
        document_from_dict(bad_op)
