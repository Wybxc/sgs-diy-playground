"""Shared fail-closed guards for the production play-phase card slices.

``sgs.rules.standard_military.basic`` and ``sgs.rules.standard_military.tricks``
execute closed slices of the target deck on production runtimes. ``TableValidator``
separates structural table completeness from per-action legality: unsupported
equipment shapes, unsupported judgment-area or removed-zone cards, pending
processing and granted skills without a rule-content definition are rejected
before any card is committed, while defined skills and the supported delayed
tricks 【乐不思蜀】／【兵粮寸断】 in judge zones may coexist and execute through
the installed rule source and runtime triggers. This module also centralizes the production
dying profile binding, the shared Evade request with optional 八卦阵 judgment,
the chained status/pure-production damage follow-up helper, and the common
discard helper. It defines no card face, no effect and changes neither S0 nor
admission.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, ClassVar

from sgs.contracts.action import ResponseProgress
from sgs.contracts.choice import Options, Subset
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, SkillId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import CardMove, GameState, Placement, ZoneKind, ZoneRef
from sgs.rules.domain import (
    PER_NAME_USE_LIMIT_KEY,
    TRICK_DISTANCE_LIMIT_KEY,
    UNLIMITED_ATTACK_RANGE,
    CardFace,
    CardOperation,
    CardRequest,
    CardResponseOffer,
    CardUse,
    CardUseExecution,
    CardUseInvocation,
    CommitCard,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    DamageQuery,
    GeneratedCardUseExecution,
    RecoveryOutcome,
    ResponseContribution,
    ResponsePurpose,
    ResponseQuery,
    ResponseStatus,
    RuleContext,
    RuleEffect,
    RuleEffectEvent,
    RuleViolation,
    TargetContribution,
    TargetQuery,
    UseCardRequest,
    UseWaiver,
    describe,
    public_actor,
    request_response,
    request_response_assistance,
    rule_effect_ledger,
)
from sgs.rules.domain.cardoptions import select_card_option, select_hidden_card_option
from sgs.rules.domain.cardrequest import with_response_routes
from sgs.rules.domain.context_profiles import (
    ContextProfiles,
    settlement_is_closed,
    wrap_runtime_context,
)
from sgs.rules.domain.damage import DamageProposal, DamageTiming, deal_damage
from sgs.rules.domain.recoveryquery import RecoveryContribution, RecoveryQuery
from sgs.rules.domain.session import RuleSession, ensure_session

from .armor import BaguaJudgment
from .capabilities import (
    BAGUA_REASON,
    BaguaResponseOffer,
    apply_qinggang_armor_disable,
    equipment_response_contributions,
    equipment_response_offers,
    equipment_target_contributions,
    equipment_view_as_offers,
    resolve_area_trick_invalidation,
    resolve_equipment_loss,
    resolve_incoming_damage_bonus,
    resolve_incoming_damage_cap,
    resolve_slash_invalidation,
)
from .dying import resolve_basic_dying, resolve_standard_military_direct_death
from .geometry import (
    EquipmentGeometryError,
    EquippedWeapon,
    candidate_attack_range,
    candidate_distance,
    candidate_mount_names,
    equipped_production_weapon,
    equipped_production_weapon_card,
    printed_mount_kind,
)
from .identity import identity_interrupted, identity_victory
from .session_state import delayed_trick_logical_name

CHAIN_NAMESPACE = "standard_military.chain"
CHAIN_KEY = "chained"
DISTANCE_KEY = "distance"
ATTACK_RANGE_KEY = "attack_range"
STRIKE_LIMIT_KEY = "strike_limit"
DRAW_COUNT_KEY = "draw_count"
HAND_LIMIT_KEY = "hand_limit"
SLASH_EVADE_COUNT_KEY = "slash_evade_count"
DUEL_SLASH_COUNT_KEY = "duel_slash_count"
DUEL_TARGET_SLASH_COUNT_KEY = "duel_target_slash_count"
_EQUIPMENT_LOSS_HOOK_KEY = "standard_military.equipment-loss"
_EQUIPMENT_VIEW_AS_KEY = "standard_military.equipment-view-as"
_DISTANCE_LIMITED_TRICKS = frozenset({"顺手牵羊", "兵粮寸断"})


@dataclass(slots=True)
class _DamageWeaponCollector:
    """Per-primary-damage observations owned by one concrete call."""

    guding_bonus: int = 0
    qilin_evaluated: bool = False
    discarded_mount: CardId | None = None
    hanbing_evaluated: bool = False
    hanbing_prevention: tuple[tuple[CardId, ...], RecoveryOutcome | None] | None = None


@dataclass(frozen=True, slots=True)
class _ProductionDamageResult:
    """Outcome plus primary-Slash weapon observations from one damage call."""

    outcome: DamageOutcome
    guding_bonus: int
    discarded_mount: CardId | None
    hanbing_prevention: tuple[tuple[CardId, ...], RecoveryOutcome | None] | None


async def _resolve_post_move_equipment_loss(
    runtime: GameRuntime, moves: tuple[CardMove, ...], to: ZoneRef
) -> None:
    """Run equipment-loss capabilities for every move leaving an equipment zone."""

    del to
    leaving = tuple(
        (move.from_zone.owner, move.card)
        for move in moves
        if move.from_zone.kind is ZoneKind.EQUIPMENT
        and move.from_zone.owner is not None
        and move.from_zone != move.to_zone
    )
    if not leaving:
        return
    context = wrap_runtime_context(runtime)
    for owner, card in leaving:
        await resolve_equipment_loss(context, owner, card)


def _equipment_loss_hook(runtime: GameRuntime):
    async def hook(moves: tuple[CardMove, ...], to: ZoneRef) -> None:
        await _resolve_post_move_equipment_loss(runtime, moves, to)

    return hook


def is_chained(state: GameState, player: PlayerId) -> bool:
    """Whether a living player currently holds the production chained status."""

    if player not in state.players or not state.players[player].alive:
        return False
    return state.marks.get((player, CHAIN_NAMESPACE, CHAIN_KEY), 0) == 1


PRODUCTION_DELAYED_TRICKS: frozenset[str] = frozenset({"乐不思蜀", "兵粮寸断", "闪电"})

PRODUCTION_EQUIPMENT_KINDS: dict[str, str] = {
    "八卦阵": "armor",
    "仁王盾": "armor",
    "藤甲": "armor",
    "白银狮子": "armor",
    "古锭刀": "weapon",
    "诸葛连弩": "weapon",
    "寒冰剑": "weapon",
    "青龙偃月刀": "weapon",
    "雌雄双股剑": "weapon",
    "方天画戟": "weapon",
    "丈八蛇矛": "weapon",
    "贯石斧": "weapon",
    "青釭剑": "weapon",
    "麒麟弓": "weapon",
    "朱雀羽扇": "weapon",
    **{name: (printed_mount_kind(name) or "mount") for name in candidate_mount_names()},
}


def armor_invalidates_slash_card(
    context: RuleContext,
    target: PlayerId,
    card: CardId,
    *,
    nature: DamageNature | None = None,
) -> str | None:
    """Return the enabled equipped capability invalidating this physical Slash."""

    return resolve_slash_invalidation(
        context, target, context._engine.state.cards[card], nature=nature
    )


def armor_invalidates_area_trick_card(
    context: RuleContext, target: PlayerId, name: str
) -> str | None:
    """Return the enabled equipped capability invalidating this area trick."""

    return resolve_area_trick_invalidation(context, target, name)


def armor_fire_bonus(context: RuleContext, target: PlayerId, nature: DamageNature) -> int:
    """Return this target's enabled armor incoming fire damage bonus."""

    if nature is not DamageNature.FIRE:
        return 0
    return resolve_incoming_damage_bonus(context, target, nature=nature)


def armor_damage_cap(context: RuleContext, target: PlayerId) -> int | None:
    """Return this target's enabled armor per-instance incoming damage cap."""

    return resolve_incoming_damage_cap(context, target)


@dataclass(frozen=True, slots=True)
class _NumericTerm:
    order_key: tuple[int, int, int, int, str]
    op: str
    value: int
    source: str
    reason: str


@dataclass(frozen=True, slots=True)
class _NumericResolution:
    value: int
    forbidden: tuple[str, ...] = ()
    overridden: bool = False
    unlimited: bool = False


_NUMERIC_KEY_OPS = {
    DISTANCE_KEY: frozenset({"add", "set"}),
    ATTACK_RANGE_KEY: frozenset({"add", "unlimited"}),
    STRIKE_LIMIT_KEY: frozenset({"add", "set", "unlimited"}),
    HAND_LIMIT_KEY: frozenset({"add", "set", "set_base"}),
    DRAW_COUNT_KEY: frozenset({"add", "set"}),
    TRICK_DISTANCE_LIMIT_KEY: frozenset({"add", "set", "unlimited"}),
    PER_NAME_USE_LIMIT_KEY: frozenset({"add", "set"}),
    SLASH_EVADE_COUNT_KEY: frozenset({"add", "set"}),
    DUEL_SLASH_COUNT_KEY: frozenset({"add", "set"}),
    DUEL_TARGET_SLASH_COUNT_KEY: frozenset({"add", "set"}),
}


def _op_string(op: object) -> str:
    return str(getattr(op, "value", op))


class ModifierConflict(Exception):
    """Incompatible rules must escape action filtering, which catches RuleViolation."""


def _override(key: str, terms: tuple[_NumericTerm, ...], op: str) -> int | None:
    """Respect declared ranks, never use a seat or an allocation ID to invent a ruling."""

    candidates = [term for term in terms if term.op == op]
    if not candidates:
        return None
    rank = max(term.order_key[:2] for term in candidates)
    winners = [term for term in candidates if term.order_key[:2] == rank]
    if len({term.value for term in winners}) > 1:
        detail = ", ".join(f"{term.source}={term.value}" for term in winners)
        msg = f"ambiguous {key} {op} at layer/priority {rank}: {detail}"
        raise ModifierConflict(msg)
    return winners[0].value


def _resolve_numeric_rule(
    key: str, base: int, terms: tuple[_NumericTerm, ...]
) -> _NumericResolution:
    """Apply one source-defined numeric rule-key formula over ordered terms.

    The selected historical baseline defines key-specific categories rather
    than one generic sequential add/set stream:

    * distance: ``视为 X`` override ignores additive deltas; otherwise the
      additive sum floors at one for distinct players;
    * attack range: ``无限`` overrides; otherwise additive deltas floor at one;
    * hand limit: ``为 X`` changes the base, ``视为 X`` overrides the final
      value, additive deltas apply only when no final override is present;
    * rated draw count: a ``改为 0`` override beats all additive deltas.

    Static skill/equipment and temporary rule-effect contributions are already
    merged and canonically ordered by the caller. An active prohibition is
    reported separately so callers cannot encode it as a numeric zero.
    """

    forbidden = tuple(term.reason for term in terms if term.op == "prohibit")
    if forbidden:
        return _NumericResolution(0, forbidden)
    ops = {term.op for term in terms}
    allowed = _NUMERIC_KEY_OPS.get(key)
    if allowed is None:
        msg = f"unknown numeric rule key {key!r}"
        raise RuleViolation(msg)
    unsupported = sorted(ops - allowed)
    if unsupported:
        msg = f"{key} does not support modifier operation(s) {', '.join(unsupported)}"
        raise RuleViolation(msg)
    adds = sum(term.value for term in terms if term.op == "add")

    if key == DISTANCE_KEY:
        override = _override(key, terms, "set")
        if override is not None:
            return _NumericResolution(max(0, override), overridden=True)
        return _NumericResolution(max(1, base + adds))

    if key == ATTACK_RANGE_KEY:
        if "unlimited" in ops:
            return _NumericResolution(UNLIMITED_ATTACK_RANGE, unlimited=True)
        return _NumericResolution(max(1, base + adds))

    if key == HAND_LIMIT_KEY:
        final_override = _override(key, terms, "set")
        if final_override is not None:
            return _NumericResolution(max(0, final_override), overridden=True)
        base_override = _override(key, terms, "set_base")
        initial = base if base_override is None else base_override
        return _NumericResolution(max(0, initial + adds))

    if key == DRAW_COUNT_KEY:
        if "set" in ops:
            for term in terms:
                if term.op == "set" and term.value != 0:
                    msg = (
                        "draw_count supports only the historical SET 0 override and additive deltas"
                    )
                    raise RuleViolation(msg)
            return _NumericResolution(0, overridden=True)
        return _NumericResolution(max(0, base + adds))

    if key == STRIKE_LIMIT_KEY:
        if "unlimited" in ops:
            return _NumericResolution(0, unlimited=True)
        override = _override(key, terms, "set")
        if override is not None:
            return _NumericResolution(max(0, override), overridden=True)
        return _NumericResolution(max(0, base + adds))

    if key == TRICK_DISTANCE_LIMIT_KEY:
        # Earlier authored packages used an explicit SET 0 waiver. A value
        # reduced to zero by finite arithmetic has no such meaning.
        if "unlimited" in ops or any(t.op == "set" and t.value == 0 for t in terms):
            return _NumericResolution(0, unlimited=True)
        override = _override(key, terms, "set")
        if override is not None:
            return _NumericResolution(max(0, override), overridden=True)
        return _NumericResolution(max(0, base + adds))

    if key == PER_NAME_USE_LIMIT_KEY:
        override = _override(key, terms, "set")
        if override is not None:
            return _NumericResolution(max(0, override), overridden=True)
        return _NumericResolution(max(0, base + adds))

    if key in {
        SLASH_EVADE_COUNT_KEY,
        DUEL_SLASH_COUNT_KEY,
        DUEL_TARGET_SLASH_COUNT_KEY,
    }:
        override = _override(key, terms, "set")
        if override is not None:
            return _NumericResolution(max(1, override), overridden=True)
        return _NumericResolution(max(1, base + adds))

    msg = f"numeric rule key {key!r} has no production formula"
    raise RuleViolation(msg)


@dataclass(frozen=True, slots=True)
class StandardMilitaryQueryProvider:
    """Final production distance/range/limit/count query profile.

    The provider composes static skill grants, equipment-derived bases and
    active temporary rule effects through the same canonical numeric-key
    formulas. ``subject`` scopes numeric rules to one player; typed response,
    target and recovery queries aggregate living contributors with public
    context instead.
    """

    runtime: GameRuntime | None = None

    def _rule_source(self) -> object | None:
        return None if self.runtime is None else self.runtime.triggers

    def _numeric_terms(
        self,
        key: str,
        base: int,
        state: GameState,
        player: PlayerId,
        *,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> tuple[_NumericTerm, ...]:
        terms: list[_NumericTerm] = []
        rule_source = self._rule_source()
        collector = getattr(rule_source, "modifier_contributions", None)
        if (
            card_use is None
            and card_effect is None
            and key
            in {
                SLASH_EVADE_COUNT_KEY,
                DUEL_SLASH_COUNT_KEY,
            }
        ):
            collector = getattr(rule_source, "projected_modifier_contributions", collector)
        if callable(collector):
            for item in collector(key, state, subject=player):
                member = state.players.get(item.player)
                seat = item.seat if item.seat else (0 if member is None else member.seat)
                terms.append(
                    _NumericTerm(
                        (item.layer, item.priority, seat, item.instance, str(item.skill)),
                        _op_string(item.op),
                        int(item.value),
                        f"skill:{item.skill}#instance:{item.instance}",
                        item.reason,
                    )
                )
        else:
            query_modifier = getattr(rule_source, "query_modifier", None)
            if callable(query_modifier):
                result = query_modifier(key, base, state, subject=player)
                for item in result.contributions:
                    member = state.players.get(item.player)
                    seat = getattr(item, "seat", 0) or (0 if member is None else member.seat)
                    terms.append(
                        _NumericTerm(
                            (item.layer, item.priority, seat, item.instance, str(item.skill)),
                            _op_string(item.op),
                            int(item.value),
                            f"skill:{item.skill}#instance:{item.instance}",
                            getattr(item, "reason", ""),
                        )
                    )
        if self.runtime is not None:
            ledger = rule_effect_ledger(self.runtime)
            for contribution in ledger.numeric_modifier_contributions(
                key, state=state, subject=player, card_use=card_use, card_effect=card_effect
            ):
                terms.append(
                    _NumericTerm(
                        contribution.order_key,
                        _op_string(contribution.op),
                        int(contribution.value),
                        contribution.source,
                        contribution.reason,
                    )
                )
        terms.sort(key=lambda term: term.order_key)
        return tuple(terms)

    def _resolve(
        self,
        key: str,
        base: int,
        state: GameState,
        player: PlayerId,
        *,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> _NumericResolution:
        return _resolve_numeric_rule(
            key,
            base,
            self._numeric_terms(
                key, base, state, player, card_use=card_use, card_effect=card_effect
            ),
        )

    def response_contributions(
        self, state: GameState, query: ResponseQuery
    ) -> tuple[ResponseContribution, ...]:
        """Compose static skills, equipment and temporary rule effects."""

        contributions: list[ResponseContribution] = []
        rule_source = self._rule_source()
        static_collector = getattr(rule_source, "response_contributions", None)
        if callable(static_collector):
            contributions.extend(static_collector(state, query))
        if self.runtime is not None:
            contributions.extend(
                rule_effect_ledger(self.runtime).response_contributions(state, query)
            )
            contributions.extend(equipment_response_contributions(RuleContext(self.runtime), query))
        return tuple(contributions)

    def target_contributions(
        self, state: GameState, query: TargetQuery
    ) -> tuple[TargetContribution, ...]:
        """Compose static skills, equipment and temporary target restrictions."""

        contributions: list[TargetContribution] = []
        rule_source = self._rule_source()
        static_collector = getattr(rule_source, "target_contributions", None)
        if callable(static_collector):
            contributions.extend(static_collector(state, query))
        if self.runtime is not None:
            contributions.extend(
                rule_effect_ledger(self.runtime).target_contributions(state, query)
            )
            contributions.extend(equipment_target_contributions(RuleContext(self.runtime), query))
        return tuple(contributions)

    def recovery_contributions(
        self, state: GameState, query: RecoveryQuery
    ) -> tuple[RecoveryContribution, ...]:
        collector = getattr(self._rule_source(), "recovery_contributions", None)
        if not callable(collector):
            return ()
        result = collector(state, query)
        return tuple(result)

    def distance(self, state: GameState, source: PlayerId, target: PlayerId) -> int:
        try:
            breakdown = candidate_distance(state, source, target)
        except EquipmentGeometryError as error:
            raise RuleViolation(str(error)) from error
        if source == target:
            return 0
        base = breakdown.raw_distance
        resolution = self._resolve(DISTANCE_KEY, base, state, source)
        if resolution.forbidden:
            msg = f"distance from {source!r} to {target!r} is prohibited by an active modifier"
            raise RuleViolation(msg)
        return int(resolution.value)

    def _range(self, state: GameState, player: PlayerId) -> _NumericResolution:
        try:
            base = candidate_attack_range(state, player).attack_range
        except EquipmentGeometryError as error:
            raise RuleViolation(str(error)) from error
        return self._resolve(ATTACK_RANGE_KEY, base, state, player)

    def attack_range(self, state: GameState, player: PlayerId) -> int:
        return self._range(state, player).value

    def covers_distance(self, state: GameState, player: PlayerId, distance: int) -> bool:
        # The integer projection alone cannot distinguish infinity from a large
        # finite range, and a DIY distance override can exceed that projection.
        result = self._range(state, player)
        return not result.forbidden and (result.unlimited or distance <= result.value)

    def use_limit(self, state: GameState, player: PlayerId, name: str) -> int | None:
        if name == "酒":
            return 1
        if name != "杀":
            return None
        try:
            weapon = equipped_production_weapon(state, player)
        except EquipmentGeometryError as error:
            raise RuleViolation(str(error)) from error
        resolution = self._resolve(STRIKE_LIMIT_KEY, 1, state, player)
        if resolution.forbidden:
            return 0
        if resolution.unlimited or (weapon is not None and weapon.ignores_slash_limit):
            return None
        return max(0, int(resolution.value))

    def per_name_use_limit(self, state: GameState, player: PlayerId) -> int | None:
        """Compose an owner-scoped cap for each logical card name, or ``None``."""

        terms = self._numeric_terms(PER_NAME_USE_LIMIT_KEY, 0, state, player)
        if not terms:
            return None
        resolution = _resolve_numeric_rule(PER_NAME_USE_LIMIT_KEY, 0, terms)
        if resolution.forbidden:
            return 0
        return max(0, int(resolution.value))

    def trick_distance_limit(self, state: GameState, player: PlayerId, name: str) -> int | None:
        """Compose owner-scoped trick-distance corrections over base distance one."""

        if name not in _DISTANCE_LIMITED_TRICKS:
            return None
        resolution = self._resolve(TRICK_DISTANCE_LIMIT_KEY, 1, state, player)
        if resolution.forbidden:
            msg = f"trick-distance restriction for {name!r} is prohibited by an active modifier"
            raise RuleViolation(msg)
        return None if resolution.unlimited else int(resolution.value)

    def draw_count(self, state: GameState, player: PlayerId) -> int:
        resolution = self._resolve(DRAW_COUNT_KEY, 2, state, player)
        if resolution.forbidden:
            return 0
        return int(resolution.value)

    def hand_limit(self, state: GameState, player: PlayerId) -> int:
        base = max(0, state.players[player].health)
        resolution = self._resolve(HAND_LIMIT_KEY, base, state, player)
        if resolution.forbidden:
            return 0
        return int(resolution.value)

    def slash_evade_count(
        self,
        state: GameState,
        source: PlayerId,
        *,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> int:
        if card_effect is not None:
            if self.runtime is None or card_use is None:
                raise RuleViolation("a bound Evade query requires a concrete use and runtime")
            ledger = RuleContext(self.runtime).card_uses
            try:
                effect, use = ledger.effect(card_effect), ledger.use(card_use)
            except ValueError as error:
                raise RuleViolation(str(error)) from error
            if (
                effect.use != card_use
                or not ledger.is_pending(effect)
                or use.user != source
                or use.logical.name not in {"杀", "火杀", "雷杀"}
            ):
                raise RuleViolation("Evade count requires the source's pending Slash effect")
        resolution = self._resolve(
            SLASH_EVADE_COUNT_KEY, 1, state, source, card_use=card_use, card_effect=card_effect
        )
        return 1 if resolution.forbidden else int(resolution.value)

    def duel_slash_count(
        self, state: GameState, opponent: PlayerId, *, card_use: CardUseId | None = None
    ) -> int:
        resolution = self._resolve(DUEL_SLASH_COUNT_KEY, 1, state, opponent, card_use=card_use)
        return 1 if resolution.forbidden else int(resolution.value)

    def duel_target_slash_count(
        self, state: GameState, target: PlayerId, *, card_use: CardUseId | None = None
    ) -> int:
        resolution = self._resolve(DUEL_TARGET_SLASH_COUNT_KEY, 1, state, target, card_use=card_use)
        return 1 if resolution.forbidden else int(resolution.value)


STANDARD_MILITARY_QUERY_PROVIDER = StandardMilitaryQueryProvider()


async def resolve_standard_military_card_use(
    context: RuleContext,
    request: UseCardRequest,
    *,
    invocation: CardUseInvocation | None = None,
) -> CardUseExecution[Any] | GeneratedCardUseExecution[Any]:
    """Run one authored card-use request through the selected production rules."""

    from .usage import use_card, use_generated_card

    if not isinstance(request, UseCardRequest):
        msg = "the standard-military card-use resolver needs a UseCardRequest"
        raise RuleViolation(msg)
    if request.generated_by is not None:
        return await use_generated_card(
            ClosedPlayRules(context._engine),
            request,
            invocation=invocation,
        )
    return await use_card(ClosedPlayRules(context._engine), request, invocation=invocation)


def install_standard_military_session(runtime: GameRuntime) -> RuleSession:
    """Explicitly install the closed production profile for one game session."""

    session = ensure_session(
        runtime,
        ContextProfiles(
            dying=resolve_basic_dying,
            direct_death=resolve_standard_military_direct_death,
            damage_resolver=resolve_standard_military_damage,
            query_provider=StandardMilitaryQueryProvider(runtime),
            settlement_closed=identity_interrupted,
            card_use_resolver=resolve_standard_military_card_use,
        ),
    )
    from .session_state import standard_military_state

    standard_military_state(runtime)
    session.ensure_post_move_hook(_EQUIPMENT_LOSS_HOOK_KEY, _equipment_loss_hook(runtime))
    register_view_as = getattr(runtime.triggers, "register_view_as_provider", None)
    if callable(register_view_as):
        register_view_as(_EQUIPMENT_VIEW_AS_KEY, equipment_view_as_offers)
    return session


async def resolve_standard_military_damage(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature = DamageNature.NORMAL,
    card: CardId | None = None,
    source_skill: SkillId | None = None,
    source_effect: CardEffectId | None = None,
) -> DamageOutcome:
    """Resolve damage through the ten-stage damage windows and chain follow-ups.

    The shared domain pipeline publishes ``damage.settlement.before`` (1-2),
    ``damage.settlement.start`` (1-3), legacy editable ``damage.before``,
    ``damage.caused`` (1-2, with 古锭刀 at ❶ and 麒麟弓/寒冰剑 at ❷),
    ``damage.received`` (1-3, with 藤甲 at ❷ and 白银狮子 at ❸),
    ``damage.caused.after``, ``damage.after`` and ``damage.settled``.
    ``伤害结算开始前❶`` applies the profile's DamageQuery contributions
    (for example 裸衣) before the remaining stages.

    Enabled armor capabilities contribute their incoming fire bonus and damage
    cap at their numbered received stage. The chained status is evaluated when
    the primary damage reaches HP deduction, after the received stages, so a
    state change in an earlier window determines eligibility. After the primary
    damage settlement ends, other players chained at that point receive damage
    equal to the health actually reduced on the triggering victim, with the
    same nature, ordered from the current turn player around living seats.
    """
    return await _resolve_standard_military_damage(
        ctx,
        source,
        target,
        amount,
        nature=nature,
        card=card,
        source_skill=source_skill,
        source_effect=source_effect,
        weapon_collector=None,
    )


async def _resolve_standard_military_damage(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature = DamageNature.NORMAL,
    card: CardId | None = None,
    source_skill: SkillId | None = None,
    source_effect: CardEffectId | None = None,
    weapon_collector: _DamageWeaponCollector | None,
) -> DamageOutcome:
    """Shared production damage body with call-local primary-weapon capture."""

    state = ctx._engine.state
    chain_triggered = False

    async def adjust_amount(damage_ctx: RuleContext, proposal: DamageProposal) -> DamageProposal:
        adjusted = _adjust_damage_amount(
            damage_ctx,
            proposal.source,
            target,
            proposal.amount,
            nature=proposal.nature,
            source_skill=source_skill,
            source_effect=source_effect,
        )
        return replace(proposal, amount=adjusted)

    async def apply_armor_stage(
        damage_ctx: RuleContext,
        damaged: PlayerId,
        timing: DamageTiming,
        slot: int,
        proposal: DamageProposal,
    ) -> DamageProposal:
        if timing is not DamageTiming.RECEIVED:
            return proposal
        player_state = state.players.get(damaged)
        if player_state is None or not player_state.alive or player_state.health <= 0:
            # A character that died in an earlier damage window no longer
            # supplies armor effects, while later damage timings still exist.
            return proposal
        if slot == 2:
            bonus = resolve_incoming_damage_bonus(damage_ctx, damaged, nature=proposal.nature)
            if bonus:
                proposal = replace(proposal, amount=proposal.amount + bonus)
        elif slot == 3:
            cap = resolve_incoming_damage_cap(damage_ctx, damaged)
            if cap is not None:
                proposal = replace(proposal, amount=min(proposal.amount, cap))
        return proposal

    async def apply_primary_stage(
        damage_ctx: RuleContext,
        timing: DamageTiming,
        slot: int,
        proposal: DamageProposal,
    ) -> DamageProposal:
        if timing is DamageTiming.RECEIVED:
            return await apply_armor_stage(damage_ctx, target, timing, slot, proposal)
        if timing is not DamageTiming.CAUSED:
            return proposal
        source = proposal.source
        slash_effect = _is_slash_effect_damage(
            damage_ctx,
            source=source,
            target=target,
            source_effect=source_effect,
        )
        source_state = None if source is None else state.players.get(source)
        target_state = state.players.get(target)
        attacker_ready = source_state is not None and source_state.alive and source_state.health > 0
        target_ready = target_state is not None and target_state.alive and target_state.health > 0
        weapon: EquippedWeapon | None = None
        if attacker_ready and source is not None:
            try:
                weapon = equipped_production_weapon(state, source)
            except EquipmentGeometryError:
                weapon = None
        if slot == 1:
            if (
                slash_effect
                and attacker_ready
                and target_ready
                and weapon is not None
                and weapon.empty_hand_slash_bonus
                and not state.hand(target)
            ):
                bonus = weapon.empty_hand_slash_bonus
                if weapon_collector is not None:
                    weapon_collector.guding_bonus += bonus
                proposal = replace(proposal, amount=proposal.amount + bonus)
            return proposal
        if slot != 2:
            return proposal
        if weapon_collector is not None and not weapon_collector.qilin_evaluated:
            weapon_collector.qilin_evaluated = True
            if (
                slash_effect
                and attacker_ready
                and target_ready
                and weapon is not None
                and weapon.discards_mount_on_slash_damage
            ):
                weapon_collector.discarded_mount = await _offer_qilin_bow_mount_discard(
                    damage_ctx, source, target
                )
        if weapon_collector is not None and not weapon_collector.hanbing_evaluated:
            weapon_collector.hanbing_evaluated = True
            if (
                slash_effect
                and attacker_ready
                and target_ready
                and weapon is not None
                and weapon.prevent_slash_damage_discard_count > 0
                and source is not None
            ):
                prevention = await _resolve_hanbing_sword_prevention(
                    damage_ctx, source, target, weapon
                )
                weapon_collector.hanbing_prevention = prevention
                if prevention is not None:
                    proposal = replace(proposal, prevented=True)
        return proposal

    async def leave_chain_before_primary_deduction(
        damage_ctx: RuleContext,
        damaged: PlayerId,
        damage_nature: DamageNature,
        actual: int,
    ) -> None:
        nonlocal chain_triggered
        if damage_nature in (DamageNature.FIRE, DamageNature.THUNDER) and is_chained(
            state, damaged
        ):
            chain_triggered = True
        await _leave_chain_before_elemental_deduction(damage_ctx, damaged, damage_nature, actual)

    primary = await deal_damage(
        ctx,
        source,
        target,
        amount,
        nature=nature,
        card=card,
        source_skill=source_skill,
        source_effect=source_effect,
        adjust_amount=adjust_amount,
        on_stage=apply_primary_stage,
        before_health_deduction=leave_chain_before_primary_deduction,
    )
    if (
        not chain_triggered
        or primary.prevented
        or primary.hp_reduced <= 0
        or primary.nature not in (DamageNature.FIRE, DamageNature.THUNDER)
    ):
        return primary
    chain_amount = primary.hp_reduced
    others = _chained_follow_up_order(state, target)
    follow_ups: list[DamageOutcome] = []
    for other in others:
        if not state.players[other].alive:
            continue

        async def apply_follow_up_stage(
            damage_ctx: RuleContext,
            timing: DamageTiming,
            slot: int,
            proposal: DamageProposal,
            damaged: PlayerId = other,
        ) -> DamageProposal:
            return await apply_armor_stage(damage_ctx, damaged, timing, slot, proposal)

        follow_ups.append(
            await deal_damage(
                ctx,
                source,
                other,
                chain_amount,
                nature=primary.nature,
                card=card,
                source_skill=source_skill,
                source_effect=source_effect,
                on_stage=apply_follow_up_stage,
                before_health_deduction=_leave_chain_before_elemental_deduction,
            )
        )
    return replace(primary, follow_up=tuple(follow_ups))


def _adjust_damage_amount(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature,
    source_skill: SkillId | None,
    source_effect: CardEffectId | None,
) -> int:
    """Apply active source-attributed final-damage corrections before settlement."""

    state = ctx._engine.state
    target_actor = public_actor(state, target)
    if target_actor is None:
        return amount
    source_actor = None if source is None else public_actor(state, source)
    card_name: str | None = None
    source_use: CardUseId | None = None
    if source_effect is not None:
        try:
            effect = ctx.card_uses.effect(source_effect)
            use = ctx.card_uses.use(effect.use)
        except (RuleViolation, ValueError):
            pass
        else:
            card_name = use.logical.name
            source_use = use.id
    query = DamageQuery(
        source=source_actor,
        target=target_actor,
        amount=amount,
        nature=nature.value,
        card_name=card_name,
        source_skill=source_skill,
        source_effect=source_effect,
        source_use=source_use,
    )
    contributions = ctx.rule_effects.damage_contributions(state, query)
    if not contributions:
        return amount
    adjusted = amount + sum(contribution.delta for contribution in contributions)
    return max(0, adjusted)


async def _leave_chain_before_elemental_deduction(
    ctx: RuleContext,
    target: PlayerId,
    nature: DamageNature,
    amount: int,
) -> None:
    """Historical rule: an elemental-damage victim leaves chained before HP loss."""

    del amount
    if nature in (DamageNature.FIRE, DamageNature.THUNDER) and is_chained(
        ctx._engine.state, target
    ):
        await ctx._engine.set_mark_effect(target, CHAIN_NAMESPACE, CHAIN_KEY, 0)


def _is_slash_effect_damage(
    ctx: RuleContext,
    *,
    source: PlayerId | None,
    target: PlayerId,
    source_effect: CardEffectId | None,
) -> bool:
    """Whether this primary damage came from the target effect of a Slash use."""

    if source is None or source_effect is None:
        return False
    ledger = ctx.card_uses
    try:
        effect = ledger.effect(source_effect)
        use = ledger.use(effect.use)
    except (RuleViolation, ValueError):
        return False
    return (
        effect.target == target
        and use.user == source
        and use.logical.name in {"杀", "火杀", "雷杀"}
    )


async def _offer_qilin_bow_mount_discard(
    ctx: RuleContext, attacker: PlayerId | None, target: PlayerId
) -> CardId | None:
    """Offer one equipped 麒麟弓's optional target-mount discard.

    The historical damage event places this at 造成伤害时❷: after the source
    has started causing this damage but before HP deduction and dying. The
    closed production damage profile calls this from its pre-HP hook, so a
    lethal Slash still offers the choice while the target and their equipment
    are present. It is only called for the primary effect of a Slash use, not
    for chain follow-up damage or a Duel damage instance.
    """

    if attacker is None:
        return None
    state = ctx._engine.state
    attacker_state = state.players.get(attacker)
    target_state = state.players.get(target)
    if (
        attacker_state is None
        or not attacker_state.alive
        or attacker_state.health <= 0
        or target_state is None
        or not target_state.alive
        or target_state.health <= 0
    ):
        return None
    try:
        weapon = equipped_production_weapon(state, attacker)
    except EquipmentGeometryError:
        return None
    if weapon is None or not weapon.discards_mount_on_slash_damage:
        return None
    mounts = tuple(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
        if printed_mount_kind(state.cards[card].name) is not None
    )
    if not mounts:
        return None
    accepted = await ctx.confirm(
        attacker,
        "是否发动【麒麟弓】弃置目标装备区里的一张坐骑牌？",
        reason="standard_military.weapon/qilin_bow",
        accept_label="发动麒麟弓",
        decline_label="不发动",
    )
    if not accepted:
        return None
    if len(mounts) == 1:
        chosen = mounts[0]
    else:
        options = tuple(
            select_card_option(
                f"坐骑：{describe(state.cards[card])}",
                card,
                state=state,
                card=card,
                observer=attacker,
                visibility="public",
                intent="choose",
            )
            for card in mounts
        )
        chosen: CardId = await ctx.choose(
            attacker,
            Options("请选择要弃置的一张坐骑牌", options),
            reason="standard_military.weapon/qilin_bow_choice",
        )
        if chosen not in mounts or chosen not in state.cards_in(
            ZoneRef(ZoneKind.EQUIPMENT, target)
        ):
            msg = "Qilin Bow choice no longer selects an equipped mount"
            raise RuleViolation(msg)
    await _move_cards_with_loss_outcomes(
        ctx,
        (chosen,),
        ZoneRef(ZoneKind.DISCARD),
        reason="standard_military.weapon/Qilin Bow discards mount",
        actor=attacker,
    )
    return chosen


async def _resolve_hanbing_sword_prevention(
    ctx: RuleContext,
    attacker: PlayerId,
    target: PlayerId,
    weapon: EquippedWeapon,
) -> tuple[tuple[CardId, ...], RecoveryOutcome | None] | None:
    """Offer 寒冰剑's optional prevention and sequential discards at caused ❷."""

    state = ctx._engine.state
    if weapon.prevent_slash_damage_discard_count <= 0:
        return None
    if not state.hand(target) and not state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)):
        return None
    accepted = await ctx.confirm(
        attacker,
        "是否发动【寒冰剑】防止此伤害，依次弃置目标两张牌？",
        reason="standard_military.weapon/hanbing_sword",
        accept_label="发动寒冰剑",
        decline_label="不发动",
    )
    if not accepted:
        return None
    discarded: list[CardId] = []
    recovery: RecoveryOutcome | None = None
    count = weapon.prevent_slash_damage_discard_count
    for index in range(count):
        if not state.players[attacker].alive or not state.players[target].alive:
            break
        held = tuple(state.hand(target))
        equipped = tuple(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)))
        if not held and not equipped:
            break
        options = tuple(
            select_hidden_card_option(
                "目标的一张暗置手牌",
                card,
                state=state,
                card=card,
                observer=attacker,
                intent="choose",
            )
            for card in held
        ) + tuple(
            select_card_option(
                f"装备区：{describe(state.cards[card])}",
                card,
                state=state,
                card=card,
                observer=attacker,
                visibility="public",
                intent="choose",
            )
            for card in equipped
        )
        chosen: CardId = await ctx.choose(
            attacker,
            Options(f"请选择要弃置的目标第{index + 1}张牌", options),
            reason="standard_military.weapon/hanbing_sword_choice",
        )
        if not (
            (chosen in held and chosen in state.hand(target))
            or (
                chosen in equipped and chosen in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
            )
        ):
            msg = "Ice Sword choice no longer selects a card held by the target"
            raise RuleViolation(msg)
        recoveries = await _move_cards_with_loss_outcomes(
            ctx,
            (chosen,),
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.weapon/Ice Sword discards target card",
            actor=attacker,
        )
        discarded.append(chosen)
        if recoveries:
            recovery = recoveries[-1]
    return tuple(discarded), recovery


async def _move_cards_with_loss_outcomes(
    ctx: RuleContext,
    cards: tuple[CardId, ...],
    to: ZoneRef,
    *,
    reason: str,
    actor: PlayerId | None = None,
    source_skill: SkillId | None = None,
    placement: Placement = "append",
) -> tuple[RecoveryOutcome, ...]:
    """Move cards with shared equipment-loss hook semantics and typed outcomes."""

    state = ctx._engine.state
    leaving: list[tuple[PlayerId, CardId]] = []
    for card in cards:
        location = state.locations.get(card)
        if (
            location is not None
            and location.kind is ZoneKind.EQUIPMENT
            and location.owner is not None
            and location != to
        ):
            leaving.append((location.owner, card))
    await ctx._engine.move_cards(
        cards,
        to,
        reason=reason,
        actor=actor,
        source_skill=source_skill,
        placement=placement,
        run_hooks=False,
    )
    recoveries: list[RecoveryOutcome] = []
    for owner, card in leaving:
        recoveries.extend(await resolve_equipment_loss(ctx, owner, card))
    return tuple(recoveries)


def _chained_follow_up_order(state: GameState, target: PlayerId) -> tuple[PlayerId, ...]:
    """Capture chain participants at trigger time in historical turn order."""

    ordered = tuple(
        player.id for player in sorted(state.players.values(), key=lambda item: item.seat)
    )
    if not ordered:
        return ()
    current = state.current_player
    anchor = current if current is not None and current in ordered else target
    start = ordered.index(anchor)
    return tuple(
        candidate
        for offset in range(len(ordered))
        if (candidate := ordered[(start + offset) % len(ordered)]) != target
        and is_chained(state, candidate)
    )


@dataclass(frozen=True, slots=True)
class EvadeResponse:
    """Outcome of one production Evade request with optional 八卦阵 attempt.

    ``committed`` is the physical Evade committed as ``PLAY`` when one was
    actually played; ``virtual_use`` is the material-less ``CardUse`` opened
    for a red 八卦阵 judgment's virtual Evade; ``bagua`` records an accepted
    optional 八卦阵 judgment (``produced_evade`` true only for a red result);
    ``evaded`` is true when either the red judgment or a physical Evade
    answered the request.
    """

    committed: CommittedCard | None = None
    bagua: BaguaJudgment | None = None
    evaded: bool = False
    virtual_use: CardUse | None = None


class TableValidator:
    """Check structural completeness and closed-slice table compatibility.

    This component validates the *table*: a rule-content definition must exist
    for every granted skill, processing must be empty except for paid
    parent uses when validating a generated use. Each equipment slot and
    delayed-trick name may occur at most once per player. Removed zones
    must be empty. It deliberately does not decide
    whether a particular action is legal (phase, actor, hand, range, limits);
    those checks remain with each card/skill rule. Defined skills may coexist
    on the table and execute through the installed rule content and runtime
    triggers instead of making every card use fail.
    """

    def __init__(
        self,
        runtime: GameRuntime,
        violation: type[RuleViolation] = RuleViolation,
    ) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "table validation needs a GameRuntime"
            raise TypeError(msg)
        self.runtime = runtime
        self.violation = violation

    def validate(self, *, generated: bool = False) -> None:
        """Reject table states outside the production slice without mutating."""

        state = self.runtime.state
        for player in state.players.values():
            for grant in player.skills:
                lookup = getattr(self.runtime.triggers, "definition", None)
                definition = None
                if callable(lookup):
                    try:
                        definition = lookup(grant.skill)
                    except Exception:
                        definition = None
                if definition is None:
                    msg = (
                        "this production slice does not execute granted skills "
                        "without a rule-content definition"
                    )
                    raise self.violation(msg)
        pending = set(state.cards_in(ZoneRef(ZoneKind.PROCESSING)))
        session = self.runtime.domain_session
        if pending and generated and isinstance(session, RuleSession):
            # Only a forced generated use can nest here. Neither a stale paid
            # use nor an unrelated card in processing is a parent commitment.
            frames = frozenset(
                frame.id for frame in session.resolutions.stack if frame.kind == "card_use"
            )
            pending.difference_update(session.card_uses.active_materials(frames))
        if pending:
            msg = "processing is not empty; an earlier paid commitment has not settled"
            raise self.violation(msg)
        for player in state.players:
            equipment = state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
            slots: list[str] = []
            for card in equipment:
                slot = PRODUCTION_EQUIPMENT_KINDS.get(state.cards[card].name)
                if slot is None:
                    slots = []
                    break
                slots.append(slot)
            if (not slots and equipment) or len(slots) != len(set(slots)):
                msg = (
                    "this production slice does not implement equipment other than one "
                    "supported armor (八卦阵/仁王盾/藤甲/白银狮子), one supported weapon "
                    "(古锭刀/诸葛连弩/寒冰剑/贯石斧/青釭剑/麒麟弓/朱雀羽扇/青龙偃月刀/丈八蛇矛/"
                    "雌雄双股剑/方天画戟), one "
                    "offensive and one "
                    "defensive mount; judgment-area cards are limited to documented "
                    "delayed tricks and removed zones must be empty"
                )
                raise self.violation(msg)
            judge_cards = state.cards_in(ZoneRef(ZoneKind.JUDGE, player))
            judge_names: list[str] = []
            for card in judge_cards:
                face = state.cards.get(card)
                logical_name = (
                    None if face is None else delayed_trick_logical_name(self.runtime, card)
                )
                if logical_name is None or logical_name not in PRODUCTION_DELAYED_TRICKS:
                    msg = (
                        "this production slice does not implement unsupported judgment-area "
                        "cards or removed-zone card behavior"
                    )
                    raise self.violation(msg)
                judge_names.append(logical_name)
            if len(judge_names) != len(set(judge_names)):
                msg = "a judgment area cannot contain two copies of the same delayed trick"
                raise self.violation(msg)
            if state.cards_in(ZoneRef(ZoneKind.REMOVED, player)):
                msg = (
                    "this production slice does not implement unsupported judgment-area "
                    "cards or removed-zone card behavior"
                )
                raise self.violation(msg)


class ClosedPlayRules:
    """Base guard set shared by the production play-phase card slices."""

    violation: ClassVar[type[RuleViolation]] = RuleViolation
    namespace: ClassVar[str] = "standard_military.play"

    def __init__(self, runtime: GameRuntime) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "card rules need a GameRuntime"
            raise TypeError(msg)
        self.runtime = runtime
        session = install_standard_military_session(runtime)
        self.context = wrap_runtime_context(runtime)
        del session
        self.table = TableValidator(runtime, self.violation)

    @property
    def _state(self) -> GameState:
        return self.runtime.state

    def _require_active_identity_game(self) -> None:
        """Reject new actions once an identity victory or failed settlement closed play."""

        if identity_interrupted(self.runtime):
            msg = "identity table is closed after a failed death settlement"
            raise self.violation(msg)
        if identity_victory(self.runtime) is not None:
            msg = "identity game has ended; no further action is accepted"
            raise self.violation(msg)
        if settlement_is_closed(self.runtime):
            msg = "identity game has ended; no further action is accepted"
            raise self.violation(msg)

    def _require_supported_table(self, *, generated: bool = False) -> None:
        self._require_active_identity_game()
        if self._state.current_player is None:
            msg = "card use requires an entered play phase"
            raise self.violation(msg)
        self.table.validate(generated=generated)

    def _require_play_actor(self, user: PlayerId) -> None:
        self._require_active_identity_game()
        state = self._state
        actor = state.players.get(user)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "only a living player with positive health may use a card"
            raise self.violation(msg)
        if state.current_player != user or state.current_phase != "play":
            msg = "card use requires the user's own entered play phase"
            raise self.violation(msg)

    def _require_play_card(self, user: PlayerId, card: CardId, allowed: frozenset[str]) -> str:
        state = self._state
        self._require_play_actor(user)
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise self.violation(msg)
        if card not in state.hand(user):
            msg = "the physical card is not in the user's hand"
            raise self.violation(msg)
        name = state.cards[card].name
        if name not in allowed:
            msg = f"this use does not accept the physical card face {name!r}"
            raise self.violation(msg)
        return name

    def _require_converted_play_card(
        self, request: UseCardRequest, allowed: frozenset[str]
    ) -> CardFace:
        """Validate a skill/equipment view-as card at commitment and return its logical face."""

        if request.source_equipment is None and (
            request.source_skill is None or request.source_instance is None
        ):
            msg = "converted card use needs both source_skill and source_instance"
            raise self.violation(msg)
        user = request.user
        if not request.permission.waives(UseWaiver.PLAY_PHASE):
            self._require_play_actor(user)
        else:
            actor = self._state.players.get(user)
            if actor is None or not actor.alive or actor.health <= 0:
                msg = "only a living player with positive health may use a card"
                raise self.violation(msg)
        try:
            commit = CommitCard(
                player=user,
                name=request.name,
                materials=request.materials,
                operation=request.operation,
                source_skill=request.source_skill,
                source_instance=request.source_instance,
                source_equipment=request.source_equipment,
                reason=request.reason,
                _view_as_context=request.view_as_context,
            )
            if not commit.available(self.context):
                msg = "converted card is not a currently offered view-as use"
                raise self.violation(msg)
            face = commit.preview(self.context).face
        except (RuleViolation, ValueError) as error:
            raise self.violation(str(error)) from None
        if face.name not in allowed:
            msg = f"converted use does not accept the logical card face {face.name!r}"
            raise self.violation(msg)
        return face

    def _require_card_use_source(
        self, request: UseCardRequest, allowed: frozenset[str]
    ) -> CardId | None:
        """Validate a physical or converted use source and return a sole card id.

        Multi-material conversions return ``None``: their physical channel is
        the complete committed material tuple on the ``CardUse`` identity,
        not an arbitrary first material.
        """

        converted = (
            request.source_skill is not None
            or request.source_instance is not None
            or request.source_equipment is not None
        )
        if converted:
            self._require_converted_play_card(request, allowed)
            return request.materials[0] if len(request.materials) == 1 else None
        if len(request.materials) != 1:
            msg = f"{request.name} use needs exactly one physical material"
            raise self.violation(msg)
        card = request.materials[0]
        self._require_play_card(request.user, card, allowed)
        return card

    def _require_committed_materials_in_processing(
        self, committed: CommittedCard, *, label: str
    ) -> None:
        """Revalidate a committed logical card's live physical materials."""

        processing = set(self._state.cards_in(ZoneRef(ZoneKind.PROCESSING)))
        if not committed.logical.materials or any(
            card not in processing for card in committed.logical.materials
        ):
            msg = f"{label} materials are no longer in processing"
            raise self.violation(msg)

    async def _request_evade(
        self,
        player: PlayerId,
        *,
        prompt: str,
        options_prompt: str,
        reason: str,
        commit_reason: str,
        source_card: CardId | None = None,
        source_use: CardUseId | None = None,
        source_effect: CardEffectId | None = None,
        response_progress: ResponseProgress | None = None,
    ) -> EvadeResponse:
        """Ask one player for an Evade in the official within-actor categories.

        The historical priority at one timing is martial skill/effect >
        equipment skill/effect > card use/effect > flow operation. This path
        therefore offers response-assistance skills (for example 护驾) before
        enabled armor capabilities (八卦阵), and only after those fail or are
        declined offers the player's own physical/converted Evades. Once a
        lower category has been reached, the higher assistance category is not
        reopened; a red armor judgment resolves immediately, while a black
        judgment continues only to the lower card category.
        """

        request = CardRequest(
            player=player,
            names=frozenset(("闪",)),
            operation=CardOperation.PLAY,
            prompt=prompt,
            options_prompt=options_prompt,
            label_prefix="打出",
            reason=reason,
            commit_reason=commit_reason,
            purpose=ResponsePurpose.EVADE,
            source_card=source_card,
            source_use=source_use,
            source_effect=source_effect,
            beneficiary=player,
            response_progress=response_progress,
        )
        request = with_response_routes(self.context, request)
        assisted = await request_response_assistance(self.context, request)
        if assisted is not None:
            return EvadeResponse(assisted, None, True)
        equipment_offers = equipment_response_offers(self.context, request)
        result = await request_response(self.context, request, equipment_offers)
        bagua: BaguaJudgment | None = None
        for offer in equipment_offers:
            judgment = getattr(offer, "judgment", None)
            if isinstance(judgment, BaguaJudgment):
                bagua = judgment
        if result.status is ResponseStatus.GENERATED:
            return EvadeResponse(bagua=bagua, evaded=True, virtual_use=result.virtual_use)
        if result.status is ResponseStatus.COMMITTED:
            return EvadeResponse(result.committed, bagua, True)
        if settlement_is_closed(self.runtime):
            return EvadeResponse(bagua=bagua, evaded=False)
        card_request = with_response_routes(
            self.context, replace(request, allow_assistance=False), equipment=bool(equipment_offers)
        )
        result = await request_response(self.context, card_request, (CardResponseOffer(),))
        if result.status is ResponseStatus.COMMITTED:
            return EvadeResponse(result.committed, bagua, True)
        if result.status is ResponseStatus.GENERATED:
            return EvadeResponse(bagua=bagua, evaded=True, virtual_use=result.virtual_use)
        return EvadeResponse(bagua=bagua, evaded=False)

    async def _set_chained(self, player: PlayerId, chained: bool) -> None:
        current = self.runtime.mark(player, CHAIN_NAMESPACE, CHAIN_KEY)
        target = 1 if chained else 0
        if current != target:
            await self.runtime.set_mark_effect(player, CHAIN_NAMESPACE, CHAIN_KEY, target)

    async def _deal_production_damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_effect: CardEffectId | None = None,
    ) -> _ProductionDamageResult:
        """Resolve one primary card damage with call-local weapon capture."""

        collector = _DamageWeaponCollector()
        outcome = await _resolve_standard_military_damage(
            self.context,
            source,
            target,
            amount,
            nature=DamageNature.NORMAL if nature is None else nature,
            card=card,
            source_effect=source_effect,
            weapon_collector=collector,
        )
        return _ProductionDamageResult(
            outcome=outcome,
            guding_bonus=collector.guding_bonus,
            discarded_mount=collector.discarded_mount,
            hanbing_prevention=collector.hanbing_prevention,
        )

    async def _signal_rule_event(
        self,
        timing: str,
        *,
        subject: PlayerId | None = None,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> None:
        """Signal one semantic rule milestone to active persistent effects."""

        await self.context.signal_rule_event(
            RuleEffectEvent(
                timing,
                subject=subject,
                card_use=card_use,
                card_effect=card_effect,
            )
        )

    async def _apply_slash_armor_disable(
        self,
        attacker: PlayerId,
        target: PlayerId,
        weapon: EquippedWeapon | None,
        *,
        source_effect: CardEffectId,
    ) -> RuleEffect | None:
        """Apply the equipped weapon's target-armor disable for one Slash target."""

        if weapon is None or not weapon.ignores_target_armor:
            return None
        weapon_card = equipped_production_weapon_card(self._state, attacker)
        if weapon_card is None:  # pragma: no cover - validated by equipment query
            msg = "a target-armor-disabling weapon must be physically equipped"
            raise self.violation(msg)
        return await apply_qinggang_armor_disable(
            self.context,
            attacker=attacker,
            target=target,
            weapon_card=weapon_card,
            source_effect=source_effect,
        )

    async def _resolve_guan_shi_axe(
        self,
        attacker: PlayerId,
        target: PlayerId,
        weapon: EquippedWeapon | None,
    ) -> tuple[tuple[CardId, ...], RecoveryOutcome | None, bool] | None:
        """Offer 贯石斧's optional forced damage after this Slash was evaded.

        Returns ``None`` unless the weapon has this effect, the target is still
        alive, the attacker has at least two discardable cards across hand and
        equipment (excluding the Axe whose skill is being used), and the
        attacker accepts. Accepting selects both cards at once and moves the
        pair in one atomic batch: ``sn=113`` defines the absence of “依次” as
        one simultaneous operation, so losing 连营 on the first card cannot
        open an intermediate window before the Axe cost completes. Discarding
        an equipped 白银狮子 still triggers loss recovery for a wounded
        attacker after the batch.
        """

        if weapon is None or not weapon.forces_damage_after_evade:
            return None
        state = self._state
        if not state.players[target].alive:
            return None
        weapon_card = equipped_production_weapon_card(state, attacker)
        discardable_equipment = tuple(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, attacker))
            if card != weapon_card
        )
        own_cards = len(state.hand(attacker)) + len(discardable_equipment)
        if own_cards < 2:
            return None
        accepted = await self.context.confirm(
            attacker,
            "是否发动【贯石斧】弃置两张牌，使此【杀】仍然造成伤害？",
            reason="standard_military.weapon/guan_shi_axe",
            accept_label="发动贯石斧",
            decline_label="不发动",
        )
        if not accepted:
            return None
        if not state.players[attacker].alive or not state.players[target].alive:
            return None
        held = tuple(state.hand(attacker))
        equipped = tuple(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, attacker))
            if card != weapon_card
        )
        discardable = held + equipped
        if len(discardable) < 2:
            return None
        options = tuple(
            select_card_option(
                f"手牌：{describe(state.cards[card])}",
                card,
                state=state,
                card=card,
                observer=attacker,
                visibility="own",
                intent="discard",
            )
            for card in held
        ) + tuple(
            select_card_option(
                f"装备区：{describe(state.cards[card])}",
                card,
                state=state,
                card=card,
                observer=attacker,
                visibility="own",
                intent="discard",
            )
            for card in equipped
        )
        chosen: tuple[CardId, ...] = await self.context.choose(
            attacker,
            Subset(
                "请选择要弃置的两张牌",
                Options("请选择要弃置的两张牌", options),
                minimum=2,
                maximum=2,
            ),
            reason="standard_military.weapon/guan_shi_axe_choice",
        )
        if (
            len(chosen) != 2
            or len(set(chosen)) != 2
            or any(card not in discardable for card in chosen)
        ):
            msg = "Guan Shi Axe choice no longer selects two cards held by the attacker"
            raise self.violation(msg)
        recoveries = await self._move_cards(
            chosen,
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.weapon/Guan Shi Axe discards cost card",
            actor=attacker,
        )
        can_force_damage = bool(
            state.players[attacker].alive
            and state.players[attacker].health > 0
            and state.players[target].alive
            and state.players[target].health > 0
        )
        return chosen, (recoveries[-1] if recoveries else None), can_force_damage

    async def _move_cards(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        placement: Placement = "append",
    ) -> tuple[RecoveryOutcome, ...]:
        """Move cards and run registered equipment-loss capabilities centrally.

        Cards that were in a player's equipment zone before the move trigger
        every capability registered for their printed name after the move and
        its public events complete. Returns any recovery outcomes produced so
        callers can report them in their own typed result.
        """

        return await _move_cards_with_loss_outcomes(
            self.context,
            cards,
            to,
            reason=reason,
            actor=actor,
            source_skill=source_skill,
            placement=placement,
        )

    async def _discard_cards(
        self, cards: tuple[CardId, ...], actor: PlayerId, *, summary: str
    ) -> tuple[RecoveryOutcome, ...]:
        return await self._move_cards(
            cards,
            ZoneRef(ZoneKind.DISCARD),
            reason=f"{self.namespace}/{summary}",
            actor=actor,
        )

    async def _discard(
        self, card: CardId, actor: PlayerId, *, summary: str
    ) -> tuple[RecoveryOutcome, ...]:
        return await self._discard_cards((card,), actor, summary=summary)

    async def _discard_committed(
        self, committed: CommittedCard, actor: PlayerId, *, summary: str
    ) -> tuple[RecoveryOutcome, ...]:
        """Discard a committed logical card only while its materials stay in processing."""

        self._require_committed_materials_in_processing(committed, label="Committed card")
        return await self._discard_cards(committed.logical.materials, actor, summary=summary)

    async def _settle_committed_materials(
        self, committed: CommittedCard, actor: PlayerId, *, summary: str
    ) -> tuple[RecoveryOutcome, ...]:
        """Discard only committed materials still in processing at use settlement end.

        A nested effect may lawfully obtain some or all physical materials of
        the enclosing committed card before that use finishes (for example
        奸雄 after damage from the channel card). Re-read live locations and
        move only the remainder to discard without pulling an acquired card
        back from its new zone. Missing physical-card records still fail.
        """

        state = self._state
        materials = committed.logical.materials
        unknown = tuple(card for card in materials if card not in state.cards)
        if unknown:
            msg = f"committed materials are unknown physical cards: {unknown!r}"
            raise self.violation(msg)
        processing = ZoneRef(ZoneKind.PROCESSING)
        remaining = tuple(card for card in materials if state.location_of(card) == processing)
        if not remaining:
            return ()
        return await self._discard_cards(remaining, actor, summary=summary)


__all__ = [
    "ATTACK_RANGE_KEY",
    "BAGUA_REASON",
    "CHAIN_KEY",
    "CHAIN_NAMESPACE",
    "DISTANCE_KEY",
    "DRAW_COUNT_KEY",
    "DUEL_SLASH_COUNT_KEY",
    "HAND_LIMIT_KEY",
    "PRODUCTION_EQUIPMENT_KINDS",
    "SLASH_EVADE_COUNT_KEY",
    "STANDARD_MILITARY_QUERY_PROVIDER",
    "STRIKE_LIMIT_KEY",
    "BaguaResponseOffer",
    "ClosedPlayRules",
    "EvadeResponse",
    "StandardMilitaryQueryProvider",
    "TableValidator",
    "armor_damage_cap",
    "armor_fire_bonus",
    "armor_invalidates_area_trick_card",
    "armor_invalidates_slash_card",
    "is_chained",
    "resolve_standard_military_damage",
]
