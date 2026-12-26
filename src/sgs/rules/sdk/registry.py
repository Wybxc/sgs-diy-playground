from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.events import GameEvent, TriggerInvocation
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain.cardplay import ViewAsContext
from sgs.rules.domain.cardrules import CardRecastRule, CardUseRule
from sgs.rules.domain.recoveryquery import RecoveryContribution, RecoveryQuery
from sgs.rules.domain.responsequery import ResponseContribution, ResponseQuery
from sgs.rules.domain.targetquery import TargetContribution, TargetQuery

from .content import ContentBundle
from .types import (
    ActiveRequest,
    ModifierOp,
    SkillDef,
    VirtualCard,
)


class RuleDefinitionError(Exception):
    """A rule pack or installed skill is internally inconsistent."""


@dataclass(frozen=True)
class ModifierContribution:
    skill: SkillId
    player: PlayerId
    instance: int
    layer: int
    priority: int
    op: ModifierOp
    value: int
    seat: int = 0
    reason: str = ""

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, str(self.skill))


@dataclass(frozen=True)
class ModifierResult:
    value: int
    forbidden: tuple[str, ...]
    contributions: tuple[ModifierContribution, ...]


type ExternalViewAsProvider = Callable[
    [GameState, PlayerId, str, ViewAsContext | None],
    Iterable[VirtualCard],
]


class RuleBook:
    """Registry and resolver for one versioned rule pack.

    It implements the engine's trigger-source protocol and owns modifier
    composition. It contains no policy or statistics code.
    """

    def __init__(self, bundle: ContentBundle) -> None:
        """Build an immutable execution view from a resolved content snapshot."""

        self.bundle = bundle
        self.version = bundle.version
        self.card_use_rules: tuple[CardUseRule, ...] = bundle.card_use_rules
        self.card_recast_rules: tuple[CardRecastRule, ...] = bundle.card_recast_rules
        self.skills: dict[SkillId, SkillDef] = {}
        for definition in bundle.skills:
            self.skills[definition.id] = definition
        self._external_view_as: dict[str, ExternalViewAsProvider] = {}

    def register_view_as_provider(self, key: str, provider: ExternalViewAsProvider) -> None:
        """Register rule-pack-owned view-as offers not tied to a skill grant.

        This is an internal composition hook for trusted rule packs, for
        example equipment such as 丈八蛇矛. It does not grant author skills
        any new ability: author providers still go through compiled grants.
        Registration is idempotent for the same key and provider and rejects
        conflicting replacement, so installed rule profiles cannot silently
        drift between sessions sharing a snapshot.
        """

        if not isinstance(key, str) or not key.strip():
            msg = "view-as provider key must be a non-empty string"
            raise RuleDefinitionError(msg)
        if not callable(provider):
            msg = f"view-as provider {key!r} must be callable"
            raise RuleDefinitionError(msg)
        existing = self._external_view_as.get(key)
        if existing is not None:
            if existing is provider:
                return
            msg = f"view-as provider key {key!r} is already registered by another provider"
            raise RuleDefinitionError(msg)
        self._external_view_as[key] = provider

    def definition(self, skill: SkillId) -> SkillDef:
        try:
            return self.skills[skill]
        except KeyError:
            msg = f"skill {skill} is not implemented by the selected rule content"
            raise RuleDefinitionError(msg) from None

    def grants(self, state: GameState, player: PlayerId) -> tuple[tuple[int, SkillDef], ...]:
        target = state.players[player]
        return tuple((grant.instance, self.definition(grant.skill)) for grant in target.skills)

    # -- triggers --------------------------------------------------------

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        return self.collect_with_runtime(timing, event, state, runtime=None)

    def has_granted_trigger(self, timing: str, state: GameState) -> bool:
        """Whether any living player currently holds a grant declaring ``timing``."""

        for player in state.players.values():
            if not player.alive:
                continue
            for grant in player.skills:
                try:
                    definition = self.definition(grant.skill)
                except (KeyError, RuleDefinitionError):
                    continue
                if any(spec.timing == timing for spec in definition.triggers):
                    return True
        return False

    def collect_with_runtime(
        self,
        timing: str,
        event: GameEvent,
        state: GameState,
        *,
        runtime: object | None,
    ) -> tuple[TriggerInvocation, ...]:
        """Collect triggers with a read-only runtime scope for pure predicates."""

        del timing
        players = tuple(sorted(state.players.values(), key=lambda player: player.seat))
        if not players:
            return ()
        # Historical same-timing order runs from the current turn player in
        # seat order; a departed current player's next living seat anchors the
        # cycle. Priority orders eligible choices within one character, never
        # another character ahead of the current turn actor.
        anchor_index = 0
        if state.current_player is not None and state.current_player in state.players:
            anchor_index = next(
                index for index, player in enumerate(players) if player.id == state.current_player
            )
            if not state.players[state.current_player].alive:
                for offset in range(1, len(players) + 1):
                    candidate_index = (anchor_index + offset) % len(players)
                    if players[candidate_index].alive:
                        anchor_index = candidate_index
                        break
        ordered_players = players[anchor_index:] + players[:anchor_index]
        positions = {player.id: index for index, player in enumerate(ordered_players)}
        found: list[tuple[tuple[int, int, int, str], TriggerInvocation]] = []
        for player in state.players.values():
            if not player.alive and event._dead_owner_opportunity != player.id:
                continue
            for grant in player.skills:
                definition = self.definition(grant.skill)
                for trigger_index, spec in enumerate(definition.triggers):
                    if spec.timing != event.timing:
                        continue
                    if (
                        spec.counter is not None
                        and state.counters.get((player.id, grant.instance, spec.counter), 0) != 0
                    ):
                        continue
                    max_activations = 1
                    if spec.pattern is not None:
                        max_activations = spec.pattern.activation_count(
                            state,
                            owner=player.id,
                            skill=grant.skill,
                            instance=grant.instance,
                            event=event,
                            runtime=runtime,
                        )
                        if max_activations <= 0:
                            continue
                    position = positions[player.id]
                    key = (position, -spec.priority, grant.instance, str(grant.skill))
                    found.append(
                        (
                            key,
                            TriggerInvocation(
                                skill=grant.skill,
                                player=player.id,
                                instance=grant.instance,
                                order=(position, -spec.priority, grant.instance),
                                handler=spec.handler,
                                declaration_id=f"{grant.skill}#trigger:{trigger_index}",
                                trusted_infrastructure=not bool(
                                    getattr(spec.handler, "__sgs_bound_author_handler__", False)
                                ),
                                max_activations=max_activations,
                                priority=spec.priority,
                                label=definition.display_name,
                            ),
                        )
                    )
        found.sort(key=lambda pair: pair[0])
        return tuple(invocation for _, invocation in found)

    # -- modifiers -------------------------------------------------------

    def query_modifier(
        self, key: str, base: int, state: GameState, *, subject: PlayerId
    ) -> ModifierResult:
        """Evaluate modifiers that apply to ``subject``'s own rule.

        All modifiers in the slice are owner-scoped (for example a general's
        own limit on using 杀). Other players' skills are never folded into the
        subject's result.
        """

        value = base
        forbidden: list[str] = []
        contributions: list[ModifierContribution] = []
        for contribution in self.modifier_contributions(key, state, subject=subject):
            if contribution.op is ModifierOp.ADD:
                if not isinstance(value, int):
                    msg = f"add modifier {contribution.skill} needs an integer value"
                    raise RuleDefinitionError(msg)
                value += contribution.value
            elif contribution.op in {
                ModifierOp.SET,
                ModifierOp.SET_BASE,
                ModifierOp.UNLIMITED,
            }:
                value = contribution.value
            else:
                forbidden.append(contribution.reason or str(contribution.skill))
            contributions.append(contribution)
        return ModifierResult(value, tuple(forbidden), tuple(contributions))

    def modifier_contributions(
        self, key: str, state: GameState, *, subject: PlayerId
    ) -> tuple[ModifierContribution, ...]:
        """Return every matching static modifier with canonical provenance."""

        return self._collect_modifiers(key, state, subject, preview=False)

    def projected_modifier_contributions(
        self, key: str, state: GameState, *, subject: PlayerId
    ) -> tuple[ModifierContribution, ...]:
        """Include prospective mandatory triggers only for unbound forecasts."""

        return self._collect_modifiers(key, state, subject, preview=True)

    def _collect_modifiers(
        self, key: str, state: GameState, subject: PlayerId, *, preview: bool
    ) -> tuple[ModifierContribution, ...]:
        player = state.players[subject]
        if not player.alive:
            return ()
        found: list[ModifierContribution] = []
        for grant in player.skills:
            definition = self.definition(grant.skill)
            specs = definition.modifiers
            if preview:
                specs += tuple(
                    trigger.preview_modifier
                    for trigger in definition.triggers
                    if trigger.preview_modifier is not None
                )
            for spec in specs:
                if spec.key != key:
                    continue
                found.append(
                    ModifierContribution(
                        grant.skill,
                        player.id,
                        grant.instance,
                        spec.layer,
                        spec.priority,
                        spec.op,
                        spec.value,
                        player.seat,
                        spec.reason,
                    )
                )
        found.sort(key=lambda item: item.order_key)
        return tuple(found)

    # -- virtual cards and active offers ---------------------------------

    def virtual_cards(
        self, state: GameState, player: PlayerId, use: str
    ) -> tuple[VirtualCard, ...]:
        """Return legacy/uncontextual view-as offers for inspection and tests."""

        return self._virtual_cards(state, player, use, None)

    def virtual_cards_with_context(
        self,
        state: GameState,
        player: PlayerId,
        use: str,
        view_as: ViewAsContext,
    ) -> tuple[VirtualCard, ...]:
        """Return offers under one typed consuming view-as context."""

        return self._virtual_cards(state, player, use, view_as)

    def _virtual_cards(
        self,
        state: GameState,
        player: PlayerId,
        use: str,
        view_as: ViewAsContext | None,
    ) -> tuple[VirtualCard, ...]:
        cards: list[VirtualCard] = []
        hand = set(state.hand(player))
        equipment = set(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)))
        owned_materials = hand | equipment
        storage = () if view_as is None else view_as.storage_for(player)
        expanded = owned_materials.union(storage)
        ordinary = replace(view_as, _storage=None) if storage and view_as is not None else view_as
        for instance, definition in self.grants(state, player):
            conversion = definition.view_as_capability
            if conversion is None:
                continue
            size = conversion.material_count
            query = ordinary if size is None else view_as
            for card in conversion.provider(state, player, instance, use, query):
                if not isinstance(card, VirtualCard):
                    raise RuleDefinitionError(f"view-as {definition.id} returned a non-VirtualCard")
                if card.material_count is not None and size != card.material_count:
                    raise RuleDefinitionError(f"view-as {definition.id}: undeclared material_count")
                if size is not None:
                    if len(card.materials) != size:
                        raise RuleDefinitionError(
                            f"view-as {definition.id}: expected {size} materials, "
                            f"got {len(card.materials)}"
                        )
                    if card.material_count is None:
                        card = replace(card, material_count=size)
                if card.use != use or card.source_skill != definition.id:
                    msg = f"view-as provider for {definition.id} returned an invalid card"
                    raise RuleDefinitionError(msg)
                if card.source_instance != instance:
                    msg = f"view-as provider for {definition.id} returned the wrong instance"
                    raise RuleDefinitionError(msg)
                if not card.materials or len(set(card.materials)) != len(card.materials):
                    msg = f"view-as {definition.id} must use non-empty unique materials"
                    raise RuleDefinitionError(msg)
                allowed = owned_materials if card.material_count is None else expanded
                if not all(material in allowed for material in card.materials):
                    msg = (
                        f"view-as {definition.id} proposed materials outside the owner's "
                        "hand or equipment zone"
                    )
                    raise RuleDefinitionError(msg)
                cards.append(card)
        for key in sorted(self._external_view_as):
            provider = self._external_view_as[key]
            for card in provider(state, player, use, view_as):
                if not isinstance(card, VirtualCard):
                    msg = f"view-as provider {key!r} returned a non-VirtualCard value"
                    raise RuleDefinitionError(msg)
                if card.use != use:
                    msg = f"view-as provider {key!r} returned an offer for another operation"
                    raise RuleDefinitionError(msg)
                if card.source_skill is not None or card.source_instance is not None:
                    msg = f"external view-as provider {key!r} cannot forge a skill grant"
                    raise RuleDefinitionError(msg)
                if card.source_equipment is None or card.source_equipment not in equipment:
                    msg = (
                        f"external view-as provider {key!r} must cite a currently equipped "
                        "physical card"
                    )
                    raise RuleDefinitionError(msg)
                if not card.materials or len(set(card.materials)) != len(card.materials):
                    msg = f"view-as provider {key!r} must use non-empty unique materials"
                    raise RuleDefinitionError(msg)
                allowed = owned_materials if card.material_count is None else expanded
                if not all(material in allowed for material in card.materials):
                    msg = (
                        f"view-as provider {key!r} proposed materials outside the owner's "
                        "hand or equipment zone"
                    )
                    raise RuleDefinitionError(msg)
                cards.append(card)
        return tuple(cards)

    def active_requests(
        self, runtime: object, state: GameState, player: PlayerId
    ) -> tuple[tuple[int, SkillDef, ActiveRequest], ...]:
        offers: list[tuple[int, SkillDef, ActiveRequest]] = []
        for instance, definition in self.grants(state, player):
            if definition.active is None:
                continue
            for offer in definition.active.enumerate(runtime, player, instance):
                offers.append((instance, definition, offer))
        return tuple(offers)

    def response_contributions(
        self, state: GameState, query: ResponseQuery
    ) -> tuple[ResponseContribution, ...]:
        """Evaluate pure per-grant response rules against a public query."""

        contributions: list[ResponseContribution] = []
        players = tuple(sorted(state.players.values(), key=lambda item: item.seat))
        for player in players:
            if not player.alive:
                continue
            for grant in player.skills:
                definition = self.definition(grant.skill)
                for rule_index, spec in enumerate(definition.response_rules):
                    if not spec.when(state, player.id, grant.instance, query):
                        continue
                    contributions.append(
                        ResponseContribution(
                            source=(
                                f"skill:{grant.skill}#instance:{grant.instance}"
                                f"#response_rule:{rule_index}"
                            ),
                            op=spec.op,
                            layer=spec.layer,
                            priority=spec.priority,
                            seat=player.seat,
                            instance=grant.instance,
                            reason=spec.reason or str(grant.skill),
                        )
                    )
        return tuple(contributions)

    def target_contributions(
        self, state: GameState, query: TargetQuery
    ) -> tuple[TargetContribution, ...]:
        """Evaluate pure per-grant target-legality rules against a public query."""

        contributions: list[TargetContribution] = []
        players = tuple(sorted(state.players.values(), key=lambda item: item.seat))
        for player in players:
            if not player.alive:
                continue
            for grant in player.skills:
                definition = self.definition(grant.skill)
                for rule_index, spec in enumerate(definition.target_rules):
                    if not spec.when(state, player.id, grant.instance, query):
                        continue
                    contributions.append(
                        TargetContribution(
                            source=(
                                f"skill:{grant.skill}#instance:{grant.instance}"
                                f"#target_rule:{rule_index}"
                            ),
                            op=spec.op,
                            layer=spec.layer,
                            priority=spec.priority,
                            seat=player.seat,
                            instance=grant.instance,
                            reason=spec.reason or str(grant.skill),
                        )
                    )
        return tuple(contributions)

    def recovery_contributions(
        self, state: GameState, query: RecoveryQuery
    ) -> tuple[RecoveryContribution, ...]:
        """Evaluate pure per-grant recovery corrections over public facts."""

        contributions: list[RecoveryContribution] = []
        players = tuple(sorted(state.players.values(), key=lambda item: item.seat))
        for player in players:
            if not player.alive:
                continue
            for grant in player.skills:
                definition = self.definition(grant.skill)
                for rule_index, spec in enumerate(definition.recovery_rules):
                    if not spec.when(state, player.id, grant.instance, query):
                        continue
                    contributions.append(
                        RecoveryContribution(
                            source=(
                                f"skill:{grant.skill}#instance:{grant.instance}"
                                f"#recovery_rule:{rule_index}"
                            ),
                            bonus=spec.bonus,
                            layer=spec.layer,
                            priority=spec.priority,
                            seat=player.seat,
                            instance=grant.instance,
                            reason=spec.reason or str(grant.skill),
                        )
                    )
        return tuple(contributions)
