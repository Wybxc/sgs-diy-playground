from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from sgs.contracts.action import ActionView
from sgs.contracts.choice import (
    ChoicePropertyView,
    ChoiceView,
    OptionView,
    SamePropertyConstraint,
    Selection,
)
from sgs.contracts.ids import (
    CardEffectId,
    CardId,
    CardUseId,
    DecisionId,
    EventId,
    InvocationId,
    PlayerId,
    ResolutionId,
    RuleEffectId,
    SkillId,
)
from sgs.contracts.trace import (
    SCHEMA_VERSION,
    ChanceRecord,
    DecisionRecord,
    DeleteValue,
    EventRecord,
    InsertValue,
    InvocationRecord,
    ResolutionRecord,
    RuleEffectRecord,
    SetValue,
    StateOperation,
    StatePath,
    StateRecord,
    TraceDocument,
    TraceRecord,
)

from .catalog import validate_catalogs


def option_to_dict(option: OptionView) -> dict[str, Any]:
    return {
        "handle": option.handle,
        "label": option.label,
        "detail": option.detail,
        "action": None if option.action is None else option.action.to_dict(),
        "properties": [{"name": item.name, "value": item.value} for item in option.properties],
    }


def option_from_dict(data: dict[str, Any]) -> OptionView:
    raw_action = data.get("action")
    action = None
    if raw_action is not None:
        if not isinstance(raw_action, dict):
            msg = "option action must be a mapping or null"
            raise ValueError(msg)
        action = ActionView.from_dict(raw_action)
    raw_properties = data.get("properties", [])
    if not isinstance(raw_properties, list):
        msg = "option properties must be a list"
        raise ValueError(msg)
    properties: list[ChoicePropertyView] = []
    for raw in raw_properties:
        if not isinstance(raw, dict) or set(raw) != {"name", "value"}:
            msg = "each option property must contain name and value"
            raise ValueError(msg)
        properties.append(ChoicePropertyView(str(raw["name"]), raw["value"]))
    return OptionView(
        str(data["handle"]),
        str(data["label"]),
        str(data["detail"]),
        action,
        tuple(properties),
    )


def view_to_dict(view: ChoiceView) -> dict[str, Any]:
    return {
        "kind": view.kind,
        "prompt": view.prompt,
        "options": [option_to_dict(option) for option in view.options],
        "children": [view_to_dict(child) for child in view.children],
        "minimum": view.minimum,
        "maximum": view.maximum,
        "constraints": [constraint.to_dict() for constraint in view.constraints],
        "opaque_constraints": view.opaque_constraints,
    }


def view_from_dict(data: dict[str, Any]) -> ChoiceView:
    raw_constraints = data.get("constraints", [])
    if not isinstance(raw_constraints, list):
        msg = "choice constraints must be a list"
        raise ValueError(msg)
    constraints: list[SamePropertyConstraint] = []
    for raw in raw_constraints:
        if not isinstance(raw, dict):
            msg = "each choice constraint must be an object"
            raise ValueError(msg)
        constraints.append(SamePropertyConstraint.from_dict(raw))
    return ChoiceView(
        kind=data["kind"],
        prompt=str(data["prompt"]),
        options=tuple(option_from_dict(item) for item in data["options"]),
        children=tuple(view_from_dict(item) for item in data["children"]),
        minimum=int(data["minimum"]),
        maximum=None if data["maximum"] is None else int(data["maximum"]),
        constraints=tuple(constraints),
        opaque_constraints=bool(data.get("opaque_constraints", False)),
    )


def selection_to_dict(selection: Selection) -> dict[str, Any]:
    return {
        "kind": selection.kind,
        "handle": selection.handle,
        "items": [selection_to_dict(item) for item in selection.items],
    }


def selection_from_dict(data: dict[str, Any]) -> Selection:
    return Selection(
        kind=data["kind"],
        handle=None if data["handle"] is None else str(data["handle"]),
        items=tuple(selection_from_dict(item) for item in data["items"]),
    )


def _operation_to_dict(operation: StateOperation) -> dict[str, Any]:
    if isinstance(operation, SetValue):
        return {"op": "set", "path": list(operation.path), "value": operation.value}
    if isinstance(operation, InsertValue):
        return {"op": "insert", "path": list(operation.path), "value": operation.value}
    return {"op": "delete", "path": list(operation.path)}


def _operation_from_dict(data: dict[str, Any]) -> StateOperation:
    raw_path = data.get("path")
    if not isinstance(raw_path, list) or not raw_path:
        msg = "state operation path must be a non-empty list"
        raise ValueError(msg)
    path_parts: list[str | int] = []
    for segment in raw_path:
        if isinstance(segment, bool) or not isinstance(segment, (str, int)):
            msg = f"state path segment must be a string or integer, got {segment!r}"
            raise ValueError(msg)
        path_parts.append(segment)
    path: StatePath = tuple(path_parts)
    kind = data.get("op")
    if kind == "set":
        return SetValue(path, data["value"])
    if kind == "insert":
        return InsertValue(path, data["value"])
    if kind == "delete":
        return DeleteValue(path)
    msg = f"unknown state operation {kind!r}"
    raise ValueError(msg)


def record_to_dict(record: TraceRecord) -> dict[str, Any]:
    base = {"kind": record.kind, "seq": record.seq}
    if isinstance(record, StateRecord):
        return base | {
            "reason": record.reason,
            "operations": [_operation_to_dict(operation) for operation in record.operations],
            "invocation_id": record.invocation_id,
        }
    if isinstance(record, EventRecord):
        return base | {
            "id": int(record.id),
            "parent": None if record.parent is None else int(record.parent),
            "timing": record.timing,
            "actor": record.actor,
            "targets": list(record.targets),
            "source_card": record.source_card,
            "source_skill": record.source_skill,
            "summary": record.summary,
            "payload": record.payload,
            "invocation_id": record.invocation_id,
            "status": record.status,
        }
    if isinstance(record, DecisionRecord):
        return base | {
            "decision_id": int(record.decision_id),
            "player": record.player,
            "view": view_to_dict(record.view),
            "context": record.context,
            "source_skill": record.source_skill,
            "selected": None if record.selected is None else selection_to_dict(record.selected),
            "accepted": record.accepted,
            "rejection_reason": record.rejection_reason,
            "event_id": None if record.event_id is None else int(record.event_id),
            "invocation_id": record.invocation_id,
        }
    if isinstance(record, InvocationRecord):
        return base | {
            "invocation_id": int(record.invocation_id),
            "skill": record.skill,
            "owner": record.owner,
            "instance": record.instance,
            "status": record.status,
            "parent": None if record.parent is None else int(record.parent),
            "event_id": None if record.event_id is None else int(record.event_id),
        }
    if isinstance(record, ResolutionRecord):
        return base | {
            "resolution_id": int(record.resolution_id),
            "frame_kind": record.frame_kind,
            "parent": None if record.parent is None else int(record.parent),
            "action": record.action,
            "outcome": record.outcome,
        }
    if isinstance(record, RuleEffectRecord):
        return base | {
            "rule_effect_id": int(record.rule_effect_id),
            "source": record.source,
            "subject": record.subject,
            "modifier_kind": record.modifier_kind,
            "category": record.category,
            "correlation_use": record.correlation_use,
            "correlation_effect": record.correlation_effect,
            "action": record.action,
        }
    return base | {
        "stream": record.stream,
        "purpose": record.purpose,
        "lower": record.lower,
        "upper": record.upper,
        "result": record.result,
        "invocation_id": record.invocation_id,
    }


def _invocation_from_dict(data: dict[str, Any]) -> InvocationId | None:
    raw = data.get("invocation_id")
    return None if raw is None else InvocationId(int(raw))


def record_from_dict(data: dict[str, Any]) -> TraceRecord:
    kind = data["kind"]
    seq = int(data["seq"])
    if kind == "state":
        raw_ops = data.get("operations")
        if not isinstance(raw_ops, list):
            msg = "schema v2 state records require a structured operations list"
            raise ValueError(msg)
        return StateRecord(
            seq,
            str(data["reason"]),
            tuple(_operation_from_dict(item) for item in raw_ops),
            invocation_id=_invocation_from_dict(data),
        )
    if kind == "event":
        event_status = str(data.get("status", "completed"))
        if event_status not in {"completed", "failed", "terminated"}:
            msg = f"unknown event status {event_status!r}"
            raise ValueError(msg)
        return EventRecord(
            seq=seq,
            id=EventId(int(data["id"])),
            parent=None if data["parent"] is None else EventId(int(data["parent"])),
            timing=str(data["timing"]),
            actor=None if data["actor"] is None else PlayerId(int(data["actor"])),
            targets=tuple(PlayerId(int(player)) for player in data["targets"]),
            source_card=None if data["source_card"] is None else CardId(int(data["source_card"])),
            source_skill=None
            if data["source_skill"] is None
            else SkillId(str(data["source_skill"])),
            summary=str(data["summary"]),
            payload=dict(data["payload"]),
            invocation_id=_invocation_from_dict(data),
            status=event_status,
        )
    if kind == "decision":
        raw_selection = data["selected"]
        return DecisionRecord(
            seq=seq,
            decision_id=DecisionId(int(data["decision_id"])),
            player=PlayerId(int(data["player"])),
            view=view_from_dict(data["view"]),
            context=str(data["context"]),
            source_skill=None
            if data["source_skill"] is None
            else SkillId(str(data["source_skill"])),
            selected=None if raw_selection is None else selection_from_dict(raw_selection),
            accepted=bool(data["accepted"]),
            rejection_reason=None
            if data["rejection_reason"] is None
            else str(data["rejection_reason"]),
            event_id=None if data.get("event_id") is None else EventId(int(data["event_id"])),
            invocation_id=_invocation_from_dict(data),
        )
    if kind == "chance":
        return ChanceRecord(
            seq=seq,
            stream=str(data["stream"]),
            purpose=str(data["purpose"]),
            lower=int(data["lower"]),
            upper=int(data["upper"]),
            result=int(data["result"]),
            invocation_id=_invocation_from_dict(data),
        )
    if kind == "invocation":
        raw_instance = data["instance"]
        status = str(data["status"])
        if status not in {
            "opportunity",
            "committed",
            "declined",
            "started",
            "completed",
            "failed",
            "terminated",
        }:
            msg = f"unknown invocation status {status!r}"
            raise ValueError(msg)
        return InvocationRecord(
            seq=seq,
            invocation_id=InvocationId(int(data["invocation_id"])),
            skill=SkillId(str(data["skill"])),
            owner=PlayerId(int(data["owner"])),
            instance=None if raw_instance is None else int(raw_instance),
            status=status,
            parent=None if data["parent"] is None else InvocationId(int(data["parent"])),
            event_id=None if data["event_id"] is None else EventId(int(data["event_id"])),
        )
    if kind == "resolution":
        action = str(data["action"])
        if action not in {"opened", "closed"}:
            msg = f"unknown resolution action {action!r}"
            raise ValueError(msg)
        raw_outcome = data.get("outcome")
        if action == "opened":
            if raw_outcome is not None:
                msg = "opened resolution records must not declare an outcome"
                raise ValueError(msg)
            outcome = None
        else:
            if raw_outcome not in {"settled", "terminated", "aborted"}:
                msg = f"unknown resolution outcome {raw_outcome!r}"
                raise ValueError(msg)
            outcome = raw_outcome
        return ResolutionRecord(
            seq=seq,
            resolution_id=ResolutionId(int(data["resolution_id"])),
            frame_kind=str(data["frame_kind"]),
            parent=None if data["parent"] is None else ResolutionId(int(data["parent"])),
            action=action,
            outcome=outcome,
        )
    if kind == "rule_effect":
        action = str(data["action"])
        if action not in {"applied", "revoked"}:
            msg = f"unknown rule effect action {action!r}"
            raise ValueError(msg)
        raw_use = data.get("correlation_use")
        raw_effect = data.get("correlation_effect")
        raw_category = data.get("category")
        return RuleEffectRecord(
            seq=seq,
            rule_effect_id=RuleEffectId(int(data["rule_effect_id"])),
            source=str(data["source"]),
            subject=PlayerId(int(data["subject"])),
            modifier_kind=str(data["modifier_kind"]),
            category=None if raw_category is None else str(raw_category),
            correlation_use=None if raw_use is None else CardUseId(int(raw_use)),
            correlation_effect=None if raw_effect is None else CardEffectId(int(raw_effect)),
            action=action,
        )
    msg = f"unknown trace record kind {kind!r}"
    raise ValueError(msg)


def document_to_dict(document: TraceDocument) -> dict[str, Any]:
    return {
        "schema_version": document.schema_version,
        "game_id": document.game_id,
        "rules_version": document.rules_version,
        "seed": document.seed,
        "policies": dict(document.policies),
        "initial_state": document.initial_state,
        "records": [record_to_dict(record) for record in document.records],
        "final_state": document.final_state,
        "outcome": document.outcome,
        "scenario": document.scenario,
    }


def document_from_dict(data: dict[str, Any]) -> TraceDocument:
    # v13 adds response progress. v14 adds named general placements.
    # v15 adds ownerless storage and distinct equipment entries.
    # v16 binds logical names and original use IDs to judge-zone entries.
    # v17 includes offline catalogs and complete delayed nullification payments.
    # v18 separates the current seat from the active in-turn skill scope.
    # Preserve the recorded schema. Never synthesize missing zones for old games.
    version = data["schema_version"]
    if type(version) is not int or not 12 <= version <= SCHEMA_VERSION:
        msg = f"unsupported trace schema version {version}, expected 12 through {SCHEMA_VERSION}"
        raise ValueError(msg)
    scenario = dict(data.get("scenario", {}))
    provenance = scenario.get("provenance")
    schemas = provenance.get("schemas") if isinstance(provenance, dict) else None
    if isinstance(schemas, dict) and "trace" in schemas and schemas["trace"] != version:
        raise ValueError("trace schema does not match its provenance")
    if version >= 17:
        validate_catalogs(scenario)
    if version >= 18 and isinstance(schemas, dict):
        for key in ("initial_state", "final_state"):
            snapshot = data[key]
            if key == "final_state" and snapshot is None:
                continue
            if (
                not isinstance(snapshot, dict)
                or type(snapshot.get("turn_scope_active")) is not bool
            ):
                raise ValueError(f"{key} requires a boolean turn_scope_active")
    return TraceDocument(
        game_id=str(data["game_id"]),
        rules_version=str(data["rules_version"]),
        seed=int(data["seed"]),
        policies={str(key): str(value) for key, value in data["policies"].items()},
        initial_state=dict(data["initial_state"]),
        records=tuple(record_from_dict(item) for item in data["records"]),
        final_state=data["final_state"],
        outcome=data["outcome"],
        schema_version=version,
        scenario=scenario,
    )


def document_to_json(document: TraceDocument, *, indent: int | None = None) -> str:
    return json.dumps(
        document_to_dict(document), ensure_ascii=False, indent=indent, sort_keys=False
    )


def document_from_json(text: str) -> TraceDocument:
    return document_from_dict(json.loads(text))


def with_replaced_selection(
    document: TraceDocument, record: DecisionRecord, selection: Selection
) -> TraceDocument:
    """Test and analysis helper; never mutates the original document."""

    records = tuple(
        replace(item, selected=selection) if item is record else item for item in document.records
    )
    return replace(document, records=records)


def with_replaced_chance(
    document: TraceDocument, record: ChanceRecord, result: int
) -> TraceDocument:
    records = tuple(
        replace(item, result=result) if item is record else item for item in document.records
    )
    return replace(document, records=records)
