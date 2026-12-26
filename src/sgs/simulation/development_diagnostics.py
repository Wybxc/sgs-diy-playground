"""Read-only diagnostics derived from development traces.

The analyzer consumes only public trace/contract values. It never imports the
engine, mutates state, or guesses skill behavior from prompts or Chinese
labels. All metrics are observed facts from decisions, invocations, events and
final snapshots; direct invocation effects are explicitly not counterfactual
marginal returns.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sgs.contracts.action import (
    ActionView,
    CommitCardActionView,
    UseActiveActionView,
    UseCardActionView,
)
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    RuleEffectRecord,
    TraceDocument,
)

DIAGNOSTIC_SCHEMA = "sgs.development-diagnostics/3"
_SUCCESS_STATUSES = frozenset({"capped", "development-terminal", "reference-terminal"})
type SkillMode = Literal["active", "trigger", "other", "unknown"]


@dataclass(frozen=True, slots=True)
class InvocationDiagnostic:
    invocation_id: int
    owner: PlayerId
    instance: int | None
    statuses: tuple[str, ...]
    decision_contexts: tuple[str, ...]
    cards_moved_to_discard: int
    cards_drawn: int
    health_recovered: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "invocation_id": self.invocation_id,
            "owner": int(self.owner),
            "instance": self.instance,
            "statuses": list(self.statuses),
            "decision_contexts": list(self.decision_contexts),
            "cards_moved_to_discard": self.cards_moved_to_discard,
            "cards_drawn": self.cards_drawn,
            "health_recovered": self.health_recovered,
        }


@dataclass(frozen=True, slots=True)
class SkillDiagnostic:
    skill: str
    mode: SkillMode
    owners: tuple[int, ...]
    opportunity_definition: str | None
    opportunities: int | None
    eligible_play_phases: int
    offer_decisions: int
    conversion_offer_decisions: int
    conversion_actions_offered: int
    virtual_card_commits: int
    trigger_opportunity_records: int
    committed: int
    declined: int
    started: int
    completed: int
    failed: int
    rule_effects_applied: int
    rule_effects_revoked: int
    rule_effects_active_at_end: int
    decisions: tuple[tuple[str, int, int], ...]
    decision_rejections: int
    cards_moved_to_discard: int
    cards_drawn_events: int
    cards_drawn: int
    heal_events: int
    health_recovered: int
    health_gained: int
    health_lost: int
    max_health_gained: int
    max_health_lost: int
    invocations: tuple[InvocationDiagnostic, ...]
    missing_observations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill": self.skill,
            "mode": self.mode,
            "owners": list(self.owners),
            "opportunity_definition": self.opportunity_definition,
            "opportunities": self.opportunities,
            "eligible_play_phases": self.eligible_play_phases,
            "offer_decisions": self.offer_decisions,
            "conversion_offer_decisions": self.conversion_offer_decisions,
            "conversion_actions_offered": self.conversion_actions_offered,
            "virtual_card_commits": self.virtual_card_commits,
            "trigger_opportunity_records": self.trigger_opportunity_records,
            "committed": self.committed,
            "declined": self.declined,
            "started": self.started,
            "completed": self.completed,
            "failed": self.failed,
            "rule_effects_applied": self.rule_effects_applied,
            "rule_effects_revoked": self.rule_effects_revoked,
            "rule_effects_active_at_end": self.rule_effects_active_at_end,
            "decisions": [
                {"context": context, "accepted": accepted, "rejected": rejected}
                for context, accepted, rejected in self.decisions
            ],
            "decision_rejections": self.decision_rejections,
            "direct_effects": {
                "cards_moved_to_discard": self.cards_moved_to_discard,
                "cards_drawn_events": self.cards_drawn_events,
                "cards_drawn": self.cards_drawn,
                "heal_events": self.heal_events,
                "health_recovered": self.health_recovered,
                "health_gained": self.health_gained,
                "health_lost": self.health_lost,
                "max_health_gained": self.max_health_gained,
                "max_health_lost": self.max_health_lost,
            },
            "invocations": [item.to_dict() for item in self.invocations],
            "missing_observations": list(self.missing_observations),
        }


@dataclass(frozen=True, slots=True)
class TraceAnomaly:
    scope: str
    kind: str
    seq: int | None
    detail: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "kind": self.kind,
            "seq": self.seq,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class OwnerFinalView:
    player: int
    name: str | None
    alive: bool | None
    health: int | None
    max_health: int | None
    hand_count: int | None
    equipment_count: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "player": self.player,
            "name": self.name,
            "alive": self.alive,
            "health": self.health,
            "max_health": self.max_health,
            "hand_count": self.hand_count,
            "equipment_count": self.equipment_count,
        }


@dataclass(frozen=True, slots=True)
class TraceDiagnostic:
    schema: str
    game_id: str
    seed: int
    rules_version: str
    status: str | None
    stop_reason: str | None
    victory: dict[str, Any] | None
    draw: dict[str, Any] | None
    alive: tuple[int, ...]
    endpoint_censored: bool
    metrics_status: Literal["observed", "unavailable"]
    skills: tuple[SkillDiagnostic, ...]
    owners_final: tuple[OwnerFinalView, ...]
    anomalies: tuple[TraceAnomaly, ...]
    limitations: tuple[str, ...]

    def skill(self, skill: SkillId | str) -> SkillDiagnostic:
        key = str(skill)
        for item in self.skills:
            if item.skill == key:
                return item
        msg = f"skill {key!r} is not present in this diagnostic"
        raise KeyError(msg)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "game_id": self.game_id,
            "seed": self.seed,
            "rules_version": self.rules_version,
            "status": self.status,
            "stop_reason": self.stop_reason,
            "victory": self.victory,
            "draw": self.draw,
            "alive": list(self.alive),
            "endpoint_censored": self.endpoint_censored,
            "metrics_status": self.metrics_status,
            "skills": [item.to_dict() for item in self.skills],
            "owners_final": [item.to_dict() for item in self.owners_final],
            "anomalies": [item.to_dict() for item in self.anomalies],
            "limitations": list(self.limitations),
        }


def _event_move_count(event: EventRecord, *, to_kind: str) -> int:
    moves = event.payload.get("moves")
    if not isinstance(moves, list):
        return 0
    return sum(1 for move in moves if isinstance(move, dict) and move.get("to_kind") == to_kind)


def _rule_effect_belongs_to_skill(source: str, skill: str) -> bool:
    prefix = f"skill:{skill}"
    if source == prefix:
        return True
    if not source.startswith(prefix):
        return False
    return source[len(prefix) : len(prefix) + 1] in {"#", "@", ":", "/"}


def _conversion_offer_skill(action: ActionView) -> str | None:
    if isinstance(action, UseCardActionView):
        return action.source_skill
    if isinstance(action, CommitCardActionView) and action.virtual:
        return action.source_skill
    return None


def _skill_owners(document: TraceDocument, skill: str) -> tuple[int, ...]:
    owners: set[int] = set()
    initial = document.initial_state.get("players")
    if isinstance(initial, dict):
        for raw_player, raw_state in initial.items():
            if not isinstance(raw_state, dict) or not isinstance(raw_player, str):
                continue
            try:
                player = int(raw_player)
            except ValueError:
                continue
            skills = raw_state.get("skills")
            if isinstance(skills, list) and any(
                isinstance(entry, list) and len(entry) >= 2 and str(entry[1]) == skill
                for entry in skills
            ):
                owners.add(player)
    for record in document.records:
        if isinstance(record, InvocationRecord) and str(record.skill) == skill:
            owners.add(int(record.owner))
        elif isinstance(record, DecisionRecord) and (
            record.source_skill is None or str(record.source_skill) != skill
        ):
            continue
        elif isinstance(record, DecisionRecord):
            owners.add(int(record.player))
        elif isinstance(record, EventRecord) and (
            record.source_skill is not None
            and str(record.source_skill) == skill
            and record.actor is not None
        ):
            owners.add(int(record.actor))
    return tuple(sorted(owners))


def _final_zone_count(final_state: Mapping[str, Any], prefix: str, player: int) -> int | None:
    zones = final_state.get("zones")
    if not isinstance(zones, dict):
        return None
    contents = zones.get(f"{prefix}:{player}")
    return len(contents) if isinstance(contents, list) else None


def _owner_final_views(
    document: TraceDocument, owners_by_skill: Mapping[str, tuple[int, ...]]
) -> tuple[OwnerFinalView, ...]:
    final_state = document.final_state or {}
    players = final_state.get("players")
    all_owners = sorted({player for values in owners_by_skill.values() for player in values})
    views: list[OwnerFinalView] = []
    for player in all_owners:
        raw = players.get(str(player)) if isinstance(players, dict) else None
        if isinstance(raw, dict):
            views.append(
                OwnerFinalView(
                    player=player,
                    name=str(raw.get("name")) if raw.get("name") is not None else None,
                    alive=raw.get("alive") if isinstance(raw.get("alive"), bool) else None,
                    health=raw.get("health") if isinstance(raw.get("health"), int) else None,
                    max_health=(
                        raw.get("max_health") if isinstance(raw.get("max_health"), int) else None
                    ),
                    hand_count=_final_zone_count(final_state, "hand", player),
                    equipment_count=_final_zone_count(final_state, "equipment", player),
                )
            )
        else:
            views.append(
                OwnerFinalView(
                    player=player,
                    name=None,
                    alive=None,
                    health=None,
                    max_health=None,
                    hand_count=None,
                    equipment_count=None,
                )
            )
    return tuple(views)


def _anomalies(records: Sequence[Any]) -> tuple[TraceAnomaly, ...]:
    anomalies: list[TraceAnomaly] = []
    for record in records:
        if isinstance(record, InvocationRecord) and record.status == "failed":
            anomalies.append(
                TraceAnomaly(
                    "skill",
                    "failed_invocation",
                    record.seq,
                    {
                        "skill": str(record.skill),
                        "owner": int(record.owner),
                        "instance": record.instance,
                        "invocation_id": int(record.invocation_id),
                    },
                )
            )
        elif isinstance(record, DecisionRecord) and not record.accepted:
            anomalies.append(
                TraceAnomaly(
                    "trace",
                    "rejected_decision",
                    record.seq,
                    {
                        "decision_id": int(record.decision_id),
                        "player": int(record.player),
                        "context": record.context,
                        "reason": record.rejection_reason,
                        "source_skill": (
                            None if record.source_skill is None else str(record.source_skill)
                        ),
                    },
                )
            )
        elif isinstance(record, EventRecord) and record.status == "failed":
            anomalies.append(
                TraceAnomaly(
                    "trace",
                    "failed_event",
                    record.seq,
                    {
                        "event_id": int(record.id),
                        "timing": record.timing,
                        "source_skill": (
                            None if record.source_skill is None else str(record.source_skill)
                        ),
                    },
                )
            )
    return tuple(anomalies)


def analyze_trace(
    document: TraceDocument,
    *,
    expected_skills: Mapping[SkillId | str, SkillMode] | None = None,
) -> TraceDiagnostic:
    """Summarize one development trace without consulting engine internals."""

    outcome = document.outcome if isinstance(document.outcome, dict) else {}
    status = outcome.get("status") if isinstance(outcome.get("status"), str) else None
    stop_reason = (
        outcome.get("stop_reason") if isinstance(outcome.get("stop_reason"), str) else None
    )
    victory = outcome.get("victory") if isinstance(outcome.get("victory"), dict) else None
    draw = outcome.get("draw") if isinstance(outcome.get("draw"), dict) else None
    raw_alive = outcome.get("alive")
    alive = (
        tuple(
            int(player)
            for player in raw_alive
            if isinstance(player, int) and not isinstance(player, bool)
        )
        if isinstance(raw_alive, list)
        else ()
    )
    anomalies = _anomalies(document.records)
    if status not in _SUCCESS_STATUSES:
        limitations = [
            "run lacks a terminal or capped outcome; "
            "skill and endpoint metrics are unavailable rather than zero"
        ]
        return TraceDiagnostic(
            schema=DIAGNOSTIC_SCHEMA,
            game_id=document.game_id,
            seed=document.seed,
            rules_version=document.rules_version,
            status=status,
            stop_reason=stop_reason,
            victory=victory,
            draw=draw,
            alive=alive,
            endpoint_censored=False,
            metrics_status="unavailable",
            skills=(),
            owners_final=(),
            anomalies=anomalies,
            limitations=tuple(limitations),
        )

    expected = {str(skill): mode for skill, mode in (expected_skills or {}).items()}
    discovered: set[str] = set()
    initial = document.initial_state.get("players")
    if isinstance(initial, dict):
        for raw in initial.values():
            if not isinstance(raw, dict) or not isinstance(raw.get("skills"), list):
                continue
            for entry in raw["skills"]:
                if isinstance(entry, list) and len(entry) >= 2:
                    discovered.add(str(entry[1]))
    for record in document.records:
        if isinstance(record, InvocationRecord):
            discovered.add(str(record.skill))
        elif isinstance(record, (DecisionRecord, EventRecord)) and record.source_skill is not None:
            discovered.add(str(record.source_skill))
    skills = sorted(set(expected) | discovered if expected else discovered)

    eligible_phases: Counter[str] = Counter()
    counted_windows: set[tuple[str, int, int]] = set()
    offer_decisions: Counter[str] = Counter()
    conversion_offer_decisions: Counter[str] = Counter()
    conversion_actions_offered: Counter[str] = Counter()
    active_play_window: tuple[int, int] | None = None
    active_phase_seen = False
    observed_offer_skills: set[str] = set()
    observed_conversion_skills: set[str] = set()
    for record in document.records:
        if isinstance(record, EventRecord):
            if record.timing == "phase.start" and record.payload.get("phase") == "play":
                active_phase_seen = True
                phase_id = record.payload.get("phase_id")
                if isinstance(phase_id, int) and record.actor is not None:
                    active_play_window = (int(record.actor), phase_id)
            elif record.timing == "phase.end" and record.payload.get("phase") == "play":
                active_play_window = None
            continue
        if not isinstance(record, DecisionRecord):
            continue
        active_offers_here: set[str] = set()
        conversion_offers_here: set[str] = set()
        for option in record.view.options:
            if option.action is None:
                continue
            try:
                action = option.action.typed()
            except ValueError:
                continue
            if isinstance(action, UseActiveActionView):
                active_offers_here.add(action.skill)
                observed_offer_skills.add(action.skill)
            else:
                conversion_skill = _conversion_offer_skill(action)
                if conversion_skill is not None:
                    conversion_offers_here.add(conversion_skill)
                    conversion_actions_offered[conversion_skill] += 1
                    observed_conversion_skills.add(conversion_skill)
        for skill in active_offers_here | conversion_offers_here:
            offer_decisions[skill] += 1
        for skill in conversion_offers_here:
            conversion_offer_decisions[skill] += 1
        if record.context == "standard_military.play_action" and active_play_window is not None:
            for skill in active_offers_here:
                window_key = (skill, active_play_window[0], active_play_window[1])
                if window_key not in counted_windows:
                    counted_windows.add(window_key)
                    eligible_phases[skill] += 1

    skill_diagnostics: list[SkillDiagnostic] = []
    owners_by_skill: dict[str, tuple[int, ...]] = {}
    for skill in skills:
        mode: SkillMode = expected.get(skill, "unknown")
        if mode == "unknown":
            if skill in observed_offer_skills:
                mode = "active"
            elif any(
                isinstance(record, InvocationRecord)
                and str(record.skill) == skill
                and record.status == "opportunity"
                for record in document.records
            ):
                mode = "trigger"
        owners = _skill_owners(document, skill)
        owners_by_skill[skill] = owners
        invocations = [
            record
            for record in document.records
            if isinstance(record, InvocationRecord) and str(record.skill) == skill
        ]
        invocation_statuses = Counter(record.status for record in invocations)
        attributed_decisions = [
            record
            for record in document.records
            if isinstance(record, DecisionRecord)
            and record.source_skill is not None
            and str(record.source_skill) == skill
        ]
        decision_counts: Counter[tuple[str, bool]] = Counter(
            (record.context, record.accepted) for record in attributed_decisions
        )
        contexts = sorted({record.context for record in attributed_decisions})
        decisions = tuple(
            (
                context,
                decision_counts[(context, True)],
                decision_counts[(context, False)],
            )
            for context in contexts
        )
        attributed_events = [
            record
            for record in document.records
            if isinstance(record, EventRecord)
            and record.source_skill is not None
            and str(record.source_skill) == skill
        ]
        moved_to_discard = sum(
            _event_move_count(record, to_kind="discard")
            for record in attributed_events
            if record.timing == "cards_moved"
        )
        draw_events = [record for record in attributed_events if record.timing == "cards_drawn"]
        cards_drawn = sum(
            int(record.payload.get("count", 0))
            for record in draw_events
            if isinstance(record.payload.get("count"), int)
            and not isinstance(record.payload.get("count"), bool)
        )
        heal_events = [record for record in attributed_events if record.timing == "healed"]
        health_recovered = sum(
            int(record.payload.get("recovered", 0))
            for record in heal_events
            if isinstance(record.payload.get("recovered"), int)
            and not isinstance(record.payload.get("recovered"), bool)
        )
        health_gained = 0
        health_lost = 0
        max_health_gained = 0
        max_health_lost = 0
        for record in attributed_events:
            if record.timing != "health.changed":
                continue
            health_delta = record.payload.get("health_delta")
            max_health_delta = record.payload.get("max_health_delta")
            if isinstance(health_delta, int) and not isinstance(health_delta, bool):
                health_gained += max(health_delta, 0)
                health_lost += max(-health_delta, 0)
            if isinstance(max_health_delta, int) and not isinstance(max_health_delta, bool):
                max_health_gained += max(max_health_delta, 0)
                max_health_lost += max(-max_health_delta, 0)
        virtual_card_commits = sum(
            1
            for record in attributed_events
            if record.timing == "card_committed" and record.payload.get("virtual") is True
        )
        effect_states: dict[int, bool] = {}
        rule_effects_applied = 0
        rule_effects_revoked = 0
        for record in document.records:
            if not isinstance(record, RuleEffectRecord) or not _rule_effect_belongs_to_skill(
                record.source, skill
            ):
                continue
            if record.action == "applied":
                rule_effects_applied += 1
                effect_states[int(record.rule_effect_id)] = True
            elif record.action == "revoked":
                rule_effects_revoked += 1
                effect_states[int(record.rule_effect_id)] = False
        rule_effects_active_at_end = sum(1 for active in effect_states.values() if active)

        invocation_views: list[InvocationDiagnostic] = []
        by_invocation: dict[int, list[InvocationRecord]] = defaultdict(list)
        for record in invocations:
            by_invocation[int(record.invocation_id)].append(record)
        for invocation_id in sorted(by_invocation):
            stages = sorted(by_invocation[invocation_id], key=lambda item: item.seq)
            first = stages[0]
            inv_decisions = [
                record
                for record in attributed_decisions
                if int(record.invocation_id or 0) == invocation_id
            ]
            inv_events = [
                record
                for record in attributed_events
                if int(record.invocation_id or 0) == invocation_id
            ]
            invocation_views.append(
                InvocationDiagnostic(
                    invocation_id=invocation_id,
                    owner=first.owner,
                    instance=first.instance,
                    statuses=tuple(record.status for record in stages),
                    decision_contexts=tuple(record.context for record in inv_decisions),
                    cards_moved_to_discard=sum(
                        _event_move_count(record, to_kind="discard")
                        for record in inv_events
                        if record.timing == "cards_moved"
                    ),
                    cards_drawn=sum(
                        int(record.payload.get("count", 0))
                        for record in inv_events
                        if record.timing == "cards_drawn"
                        and isinstance(record.payload.get("count"), int)
                        and not isinstance(record.payload.get("count"), bool)
                    ),
                    health_recovered=sum(
                        int(record.payload.get("recovered", 0))
                        for record in inv_events
                        if record.timing == "healed"
                        and isinstance(record.payload.get("recovered"), int)
                        and not isinstance(record.payload.get("recovered"), bool)
                    ),
                )
            )

        missing: list[str] = []
        if mode == "active":
            opportunity_definition: str | None = "eligible_play_phases"
            opportunities: int | None = eligible_phases[skill]
            if not active_phase_seen and offer_decisions[skill]:
                missing.append("play-phase boundary events were not observed for active offers")
            if not owners:
                missing.append("skill grant/owner was not observed in the trace")
        elif mode == "trigger":
            opportunity_definition = "trigger_opportunity_records"
            opportunities = invocation_statuses["opportunity"]
            if not owners:
                missing.append("skill grant/owner was not observed in the trace")
        elif mode == "other":
            opportunity_definition = None
            opportunities = None
            missing.append(
                "skill mode 'other' combines capability kinds; use capability-level "
                "observations instead of one total opportunity count"
            )
        else:
            opportunity_definition = None
            opportunities = None
            missing.append("skill mode was not supplied and could not be inferred")
            if skill in observed_conversion_skills:
                missing.append(
                    "conversion offers were observed, but no skill mode was supplied to "
                    "define a single opportunity total"
                )

        skill_diagnostics.append(
            SkillDiagnostic(
                skill=skill,
                mode=mode,
                owners=owners,
                opportunity_definition=opportunity_definition,
                opportunities=opportunities,
                eligible_play_phases=eligible_phases[skill],
                offer_decisions=offer_decisions[skill],
                conversion_offer_decisions=conversion_offer_decisions[skill],
                conversion_actions_offered=conversion_actions_offered[skill],
                virtual_card_commits=virtual_card_commits,
                trigger_opportunity_records=invocation_statuses["opportunity"],
                committed=invocation_statuses["committed"],
                declined=invocation_statuses["declined"],
                started=invocation_statuses["started"],
                completed=invocation_statuses["completed"],
                failed=invocation_statuses["failed"],
                rule_effects_applied=rule_effects_applied,
                rule_effects_revoked=rule_effects_revoked,
                rule_effects_active_at_end=rule_effects_active_at_end,
                decisions=decisions,
                decision_rejections=sum(
                    1 for record in attributed_decisions if not record.accepted
                ),
                cards_moved_to_discard=moved_to_discard,
                cards_drawn_events=len(draw_events),
                cards_drawn=cards_drawn,
                heal_events=len(heal_events),
                health_recovered=health_recovered,
                health_gained=health_gained,
                health_lost=health_lost,
                max_health_gained=max_health_gained,
                max_health_lost=max_health_lost,
                invocations=tuple(invocation_views),
                missing_observations=tuple(missing),
            )
        )

    limitations = [
        "direct skill effects are observed invocation facts, not counterfactual marginal returns",
    ]
    active_at_end = sum(item.rule_effects_active_at_end for item in skill_diagnostics)
    if active_at_end:
        limitations.append(
            f"{active_at_end} skill-attributed persistent rule effect(s) remained active in "
            "the final snapshot (including uses interrupted by normal terminal closure); "
            "closed settlement cannot match them again"
        )
    if status == "capped":
        limitations.append(
            "the run stopped at a configured phase/action budget; final health, "
            "alive count and victory are censored endpoints"
        )
    return TraceDiagnostic(
        schema=DIAGNOSTIC_SCHEMA,
        game_id=document.game_id,
        seed=document.seed,
        rules_version=document.rules_version,
        status=status,
        stop_reason=stop_reason,
        victory=victory,
        draw=draw,
        alive=alive,
        endpoint_censored=status == "capped",
        metrics_status="observed",
        skills=tuple(skill_diagnostics),
        owners_final=_owner_final_views(document, owners_by_skill),
        anomalies=anomalies,
        limitations=tuple(limitations),
    )


__all__ = [
    "DIAGNOSTIC_SCHEMA",
    "InvocationDiagnostic",
    "OwnerFinalView",
    "SkillDiagnostic",
    "SkillMode",
    "TraceAnomaly",
    "TraceDiagnostic",
    "analyze_trace",
]
