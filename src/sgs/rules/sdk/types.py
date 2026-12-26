from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from sgs.contracts.action import SelfResourceStep
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import TriggerHandler
from sgs.engine.state import GameState
from sgs.rules.domain.cardplay import CardOperation, ViewAsContext
from sgs.rules.domain.cardrequest import CardRequest
from sgs.rules.domain.cardrules import CardRecastRule, CardUseRule
from sgs.rules.domain.cards import CardFace
from sgs.rules.domain.carduserequest import UsePermission, UseRuleEffect
from sgs.rules.domain.patterns import EventPattern
from sgs.rules.domain.recoveryquery import RecoveryQuery
from sgs.rules.domain.responsequery import ResponseQuery, ResponseRuleOp
from sgs.rules.domain.ruleeffects import NumericRuleModifier
from sgs.rules.domain.targetquery import TargetQuery, TargetRuleOp

ONCE_PER_TURN_COUNTER = "used_this_turn"
ONCE_PER_PHASE_COUNTER = "used_this_phase"
ONCE_PER_GAME_COUNTER = "used_this_game"


class SkillTag(StrEnum):
    """Rule-facing skill classifications, separate from invocation policy.

    Tags classify content and never choose an activation policy or priority.
    In particular ``LOCKED`` does not make every clause mandatory, while a
    skill with locked clauses may still contain optional clauses. Mandatory
    activation is declared on each trigger capability instead.
    """

    LOCKED = "locked"
    LORD = "lord"
    AWAKENING = "awakening"
    LIMITED = "limited"


class CardZone(StrEnum):
    """Own card zones selectable by an active-skill parameter declaration."""

    HAND = "hand"
    EQUIPMENT = "equipment"


@dataclass(frozen=True, slots=True)
class SelectOwnCards:
    """Pre-commit parameter schema for selecting cards owned by the activator.

    The runtime asks this question before allocating a committed invocation.
    ``optional`` wraps the selection in an explicit none/some decision; choosing
    none is a decline, not an empty successful activation. This is an execution
    contract, not a frozen official rule text.
    """

    prompt: str
    zones: frozenset[CardZone]
    minimum: int = 1
    maximum: int | None = None
    optional: bool = False
    key: str = "select_cards"
    options_prompt: str = "请选择牌"

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("SelectOwnCards needs a non-empty player prompt")
        if (
            not isinstance(self.zones, frozenset)
            or not self.zones
            or any(not isinstance(zone, CardZone) for zone in self.zones)
        ):
            raise ValueError("SelectOwnCards zones must be a non-empty frozenset of CardZone")
        if isinstance(self.minimum, bool) or not isinstance(self.minimum, int) or self.minimum < 1:
            raise ValueError("SelectOwnCards minimum must be a positive integer")
        if self.maximum is not None and (
            isinstance(self.maximum, bool)
            or not isinstance(self.maximum, int)
            or self.maximum < self.minimum
        ):
            raise ValueError("SelectOwnCards maximum must be None or an integer >= minimum")
        if not isinstance(self.optional, bool):
            raise ValueError("SelectOwnCards optional must be a bool")
        for value, label in ((self.key, "key"), (self.options_prompt, "options_prompt")):
            if not isinstance(value, str) or not value.strip() or "/" in value:
                raise ValueError(f"SelectOwnCards {label} must be a non-empty local key or label")


@dataclass(frozen=True, slots=True)
class SelectedCards:
    """Cards accepted before commit, with the zone each occupied at selection."""

    cards: tuple[CardId, ...]
    zones: tuple[CardZone, ...]

    def __post_init__(self) -> None:
        if len(self.cards) != len(self.zones) or len(set(self.cards)) != len(self.cards):
            raise ValueError("SelectedCards needs distinct cards paired with one origin zone each")


@dataclass(frozen=True, slots=True)
class OncePerTurn:
    """Declare at most one committed use per turn for a capability on a grant.

    Active skills check it before offering and charge it before ``committed``;
    triggers check it before allocating an opportunity and charge it only on an
    explicit commit. The runtime attaches a turn marker to each charge and
    clears every player's expired turn usages when ``set_phase_context`` starts
    a new turn id. A decline, rejected parameters, or ordinary confirm does not
    consume it; a committed handler keeps it even if its later effect fails.
    """


@dataclass(frozen=True, slots=True)
class OncePerGame:
    """Declare at most one committed use per game for a capability on a grant.

    The charge never expires with turns. Like :class:`OncePerTurn`, optional
    declines and plain confirmations do not consume it; an automatic mandatory
    commit consumes it before the handler runs, and later failures do not refund
    it.
    """


@dataclass(frozen=True, slots=True)
class OncePerPhase:
    """Declare at most one committed use per concrete phase instance.

    Entering any new turn or phase expires these charges. A repeated play phase
    in the same turn, such as a framework-inserted extra play phase, therefore
    grants a fresh use while an earlier phase's charge cannot leak into it.
    """


class TriggerActivation(StrEnum):
    """How a trigger capability obtains activation before its handler runs."""

    OPTIONAL = "optional"
    MANDATORY = "mandatory"


@dataclass(frozen=True)
class TriggerSpec:
    timing: str
    priority: int
    handler: TriggerHandler
    # Optional typed owner-relative qualification checked before opportunity.
    pattern: EventPattern[Any] | None = None
    # Optional per-grant turn counter checked before opportunity/charged on commit.
    counter: str | None = None
    # Optional counter expiry scope; game-scoped counters survive every turn.
    counter_scope: Literal["turn", "phase", "game"] = "turn"
    # Mandatory triggers are committed by the framework before their body runs.
    activation: TriggerActivation = TriggerActivation.OPTIONAL
    # Optional projection for a hypothetical response. Never a static effect.
    preview_modifier: ModifierSpec | None = None


class ModifierOp(StrEnum):
    """How one numeric rule correction combines with the rule-key value.

    ``SET_BASE`` changes the key's initial value category (for example
    ``手牌上限为 X`` changes the base hand-limit value), while ``SET`` changes
    the final value category (``手牌上限视为 X`` / ``距离视为 X``).
    ``UNLIMITED`` supplies an explicit infinite range/limit category rather
    than a magic finite number, and ``PROHIBIT`` states a denial rule.
    Each rule key accepts only the operation categories defined for it; the
    shared production query resolver rejects unsupported combinations.
    """

    ADD = "add"
    SET = "set"
    SET_BASE = "set_base"
    UNLIMITED = "unlimited"
    PROHIBIT = "prohibit"


@dataclass(frozen=True)
class ModifierSpec(NumericRuleModifier):
    """One rule correction contributed by a skill instance.

    The selected rule packet defines the formula per key. Layer and priority
    rank competing overrides within a category. Seat and instance stabilize
    diagnostic order only. The same typed value may be applied dynamically as an
    independent persistent effect with a declared termination milestone.
    """

    op: ModifierOp


@dataclass(frozen=True)
class VirtualCard:
    """A proposed logical card; trusted rule orchestration attaches attribution.

    A conversion may supply ``effective_face`` when its rules define or rewrite
    the logical colour, suit or rank. Without it, one material retains that
    physical face; multiple materials have a known colour only when all
    materials share it and otherwise have no colour, suit or rank.

    Skill-grant providers receive ``source_skill``/``source_instance`` from
    the runtime. Equipment-provided conversions instead carry the physical
    equipped card in ``source_equipment`` and never forge a skill grant.

    ``permission`` and ``rule_effects`` are optional typed declarations for the
    resulting proactive use. They are copied to the generated UseCardRequest
    and bound to that concrete CardUseId by the selected rule packet.
    """

    name: str
    materials: tuple[CardId, ...]
    use: str = "play"
    source_skill: SkillId | None = None
    source_instance: int | None = None
    effective_face: CardFace | None = None
    permission: UsePermission = field(default_factory=UsePermission)
    rule_effects: tuple[UseRuleEffect, ...] = ()
    source_equipment: CardId | None = None
    # Declared by the provider, never inferred from one chosen tuple. A
    # variable "all hand" conversion can also happen to have two materials.
    material_count: int | None = None

    def __post_init__(self) -> None:
        if self.material_count is not None and (
            type(self.material_count) is not int
            or self.material_count <= 0
            or self.material_count != len(self.materials)
        ):
            raise ValueError("virtual card material_count must be positive and match its materials")
        if not isinstance(self.permission, UsePermission):
            raise ValueError("virtual card permission must be a UsePermission")
        if not isinstance(self.rule_effects, tuple) or any(
            not isinstance(item, UseRuleEffect) for item in self.rule_effects
        ):
            raise ValueError("virtual card rule_effects must be a tuple of UseRuleEffect values")
        if self.source_equipment is not None:
            if (
                isinstance(self.source_equipment, bool)
                or not isinstance(self.source_equipment, int)
                or self.source_equipment <= 0
            ):
                raise ValueError("virtual card source_equipment must be a positive card id")
            if self.source_skill is not None or self.source_instance is not None:
                raise ValueError("a virtual card cannot combine skill and equipment sources")


ViewAsProvider = Callable[
    [GameState, PlayerId, int, str, ViewAsContext | None],
    Iterable[VirtualCard],
]
type ResponseRuleProvider = Callable[[GameState, PlayerId, int, ResponseQuery], bool]
type ResponseAssistProvider = Callable[[GameState, PlayerId, int, PlayerId, CardRequest], bool]
type RecoveryRuleProvider = Callable[[GameState, PlayerId, int, RecoveryQuery], bool]
type TargetRuleProvider = Callable[[GameState, PlayerId, int, TargetQuery], bool]


@dataclass(frozen=True, slots=True)
class ResponseRuleSpec:
    """One read-only conditional response permission contributed by a skill."""

    layer: int
    priority: int
    op: ResponseRuleOp
    reason: str
    when: ResponseRuleProvider = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class ResponseAssistSpec:
    """One optional grant-bound way for another player to supply a response.

    The owning skill asks another living player matching the pure public
    predicate to provide a physical or converted card for the named subset of
    requested names. Any supplied card is attributed as the owner's use/play
    while its physical materials remain attributed to the provider. A helper
    is asked only while responding to the owner's card request, never while
    answering an assistance request itself.
    """

    names: frozenset[str]
    operations: frozenset[CardOperation]
    provider_operation: CardOperation | None
    reason: str
    when: ResponseAssistProvider = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class TargetRuleSpec:
    """One read-only conditional target-legality contribution by a skill."""

    layer: int
    priority: int
    op: TargetRuleOp
    reason: str
    when: TargetRuleProvider = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RecoveryRuleSpec:
    """One read-only conditional correction to a recovery amount."""

    layer: int
    priority: int
    bonus: int
    reason: str
    when: RecoveryRuleProvider = field(repr=False, compare=False)


@dataclass(frozen=True)
class ActiveRequest:
    key: str
    label: str
    data: tuple[Any, ...] = ()
    steps: tuple[SelfResourceStep, ...] = ()


@dataclass(frozen=True)
class ActiveSpec:
    enumerate: Callable[[Any, PlayerId, int], Iterable[ActiveRequest]]
    execute: Callable[[Any, PlayerId, int, ActiveRequest], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class ViewAsCapability:
    """One conversion provider compiled into a skill's capability tuple."""

    provider: ViewAsProvider = field(repr=False)
    material_count: int | None = None

    def __post_init__(self) -> None:
        if self.material_count is not None and (
            type(self.material_count) is not int or self.material_count <= 0
        ):
            raise ValueError("view-as material_count must be a positive integer")


# Canonical compiled content is an ordered tuple of orthogonal capabilities.
# Convenience accessors on SkillDef are views over that single representation.
type SkillCapability = (
    TriggerSpec
    | ModifierSpec
    | ViewAsCapability
    | ActiveSpec
    | ResponseAssistSpec
    | ResponseRuleSpec
    | TargetRuleSpec
    | RecoveryRuleSpec
)


@dataclass(frozen=True)
class SkillDef:
    """Immutable compiled skill: identity/metadata plus ordered capabilities.

    ``name`` is the canonical metadata spelling. ``display_name`` and the
    four capability views remain compatibility conveniences for existing rule
    consumers; compilation and new code share ``capabilities`` as the source of
    truth. ``tags`` classify content and never execute policy on their own.
    """

    id: SkillId
    display_name: str
    description: str = ""
    tags: frozenset[SkillTag] = frozenset()
    capabilities: tuple[SkillCapability, ...] = ()

    @property
    def name(self) -> str:
        return self.display_name

    @property
    def triggers(self) -> tuple[TriggerSpec, ...]:
        return tuple(item for item in self.capabilities if isinstance(item, TriggerSpec))

    @property
    def modifiers(self) -> tuple[ModifierSpec, ...]:
        return tuple(item for item in self.capabilities if isinstance(item, ModifierSpec))

    @property
    def view_as_capability(self) -> ViewAsCapability | None:
        return next((c for c in self.capabilities if isinstance(c, ViewAsCapability)), None)

    @property
    def view_as(self) -> ViewAsProvider | None:
        capability = self.view_as_capability
        return None if capability is None else capability.provider

    @property
    def active(self) -> ActiveSpec | None:
        for item in self.capabilities:
            if isinstance(item, ActiveSpec):
                return item
        return None

    @property
    def response_rules(self) -> tuple[ResponseRuleSpec, ...]:
        return tuple(item for item in self.capabilities if isinstance(item, ResponseRuleSpec))

    @property
    def response_assists(self) -> tuple[ResponseAssistSpec, ...]:
        return tuple(item for item in self.capabilities if isinstance(item, ResponseAssistSpec))

    @property
    def target_rules(self) -> tuple[TargetRuleSpec, ...]:
        return tuple(item for item in self.capabilities if isinstance(item, TargetRuleSpec))

    @property
    def recovery_rules(self) -> tuple[RecoveryRuleSpec, ...]:
        return tuple(item for item in self.capabilities if isinstance(item, RecoveryRuleSpec))


@dataclass(frozen=True)
class GeneralDef:
    """Versioned, data-only general definition.

    Behaviour lives in skills referenced by stable ``SkillId``. ``skills`` is
    the complete set of compiled/registered skills that may be granted or
    referenced for this general; ``initial_skills`` is the ordered subset the
    general owns when a game starts. Derived, awakening-only or transferable
    skills therefore need not be active before their actual grant.
    """

    id: str
    name: str
    faction: str
    max_health: int
    skills: tuple[SkillId, ...]
    initial_skills: tuple[SkillId, ...]
    gender: str | None = None


@dataclass(frozen=True)
class PackageRequirement:
    """Exact dependency pin: package name plus content digest."""

    name: str
    digest: str


@dataclass(frozen=True)
class ExtensionPackage:
    """Everything one trusted Python extension contributes to the rule layer.

    Packages are loaded by ``sgs.extensions.ExtensionLoader``; the runtime never
    imports extension modules itself. ``cards`` lists implemented card-name
    keys for coverage checks; physical card faces belong to a deck definition.
    """

    name: str
    version: str
    skills: tuple[SkillDef, ...] = ()
    generals: tuple[GeneralDef, ...] = ()
    cards: tuple[str, ...] = ()
    requires: tuple[PackageRequirement, ...] = ()
    card_use_rules: tuple[CardUseRule, ...] = ()
    card_recast_rules: tuple[CardRecastRule, ...] = ()

    @classmethod
    def from_generals(
        cls,
        *,
        name: str,
        version: str,
        generals: Iterable[object],
        cards: Iterable[str] = (),
        requires: Iterable[PackageRequirement] = (),
        card_use_rules: Iterable[CardUseRule] = (),
        card_recast_rules: Iterable[CardRecastRule] = (),
    ) -> ExtensionPackage:
        """Build a package from general classes, the only authoring unit.

        Each class contributes its data definition and every compiled skill.
        Plain ``SkillDef``/``GeneralDef`` arguments remain accepted by the
        dataclass for low-level tests and generated content, but extension
        authors normally provide classes only.
        """

        from .general import General

        definitions: list[GeneralDef] = []
        skills: list[SkillDef] = []
        for general_class in generals:
            if not isinstance(general_class, type) or not issubclass(general_class, General):
                msg = f"{general_class!r} is not a General subclass"
                raise TypeError(msg)
            compiled = general_class.compile()
            definitions.append(compiled.definition)
            skills.extend(compiled.skills)
        return cls(
            name=name,
            version=version,
            skills=tuple(skills),
            generals=tuple(definitions),
            cards=tuple(cards),
            requires=tuple(requires),
            card_use_rules=tuple(card_use_rules),
            card_recast_rules=tuple(card_recast_rules),
        )
