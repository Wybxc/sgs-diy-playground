"""Author-facing skill mark operations with per-grant source provenance.

``set_mark`` overwrites a cell and records the active skill grant instance as
its sole source; ``add_mark`` keeps that grant's contribution alongside other
sources. Revocation and leave-field cleanup subtract only one concrete grant's
contribution; core status marks set without this helper retain their own
lifecycle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.engine.effects import AddMarkEffect, SetMarkEffect
from sgs.engine.state import MarkSource

from .errors import InvocationClosedError, RuleViolation

if TYPE_CHECKING:
    from .player import BoundPlayer

SKILL_MARK_NAMESPACE = "skill"


def _validate_mark_key(namespace: str, name: str) -> None:
    if not isinstance(namespace, str) or not namespace.strip():
        msg = "mark namespace must be a non-empty string"
        raise RuleViolation(msg)
    if not isinstance(name, str) or not name.strip():
        msg = "mark name must be a non-empty string"
        raise RuleViolation(msg)


def _validate_writable_mark(namespace: str, name: str) -> None:
    from sgs.contracts.observation import TURNED_OVER_MARK

    _validate_mark_key(namespace, name)
    if (namespace, name) == TURNED_OVER_MARK:
        raise RuleViolation("orientation is a public status, use turn_over()")


def _bound_context(target: BoundPlayer) -> object:
    from .player import BoundPlayer
    from .skill import ReadOnlySkillContext, SkillContext

    if not isinstance(target, BoundPlayer):
        msg = "mark helpers require a BoundPlayer from the active skill context"
        raise TypeError(msg)
    context = target._context
    context._ensure_open()
    if not isinstance(context, (SkillContext, ReadOnlySkillContext)):
        msg = "mark helpers require a skill-bound player"
        raise TypeError(msg)
    return context


def mark(
    target: BoundPlayer,
    name: str,
    *,
    namespace: str = SKILL_MARK_NAMESPACE,
) -> int:
    """Read one integer mark cell through an open skill-bound player view."""

    from .skill import ReadOnlySkillContext, SkillContext

    _validate_mark_key(namespace, name)
    context = _bound_context(target)
    if isinstance(context, SkillContext):
        state = context._engine.state
    elif isinstance(context, ReadOnlySkillContext):
        state = context._state
    else:  # pragma: no cover - _bound_context already restricts the union
        msg = "mark helpers require a skill-bound player"
        raise TypeError(msg)
    return int(state.marks.get((target.id, namespace, name), 0))


def set_mark(
    target: BoundPlayer,
    name: str,
    value: int,
    *,
    namespace: str = SKILL_MARK_NAMESPACE,
) -> SetMarkEffect:
    """Request a mark update attributed to the target player's active invocation.

    Attribution names the invocation owner, not necessarily the mark's holder:
    a skill may assign a mark to another character, and leave-field cleanup
    removes that mark when the invocation owner later leaves play.
    """

    from .skill import SkillContext

    _validate_writable_mark(namespace, name)
    if isinstance(value, bool) or not isinstance(value, int):
        msg = "mark value must be an integer"
        raise RuleViolation(msg)
    context = _bound_context(target)
    if not isinstance(context, SkillContext):
        msg = "a read-only skill binding cannot set marks"
        raise InvocationClosedError(msg)
    if target.id not in context._engine.state.players:
        msg = f"unknown mark holder {target.id!r}"
        raise RuleViolation(msg)
    source = MarkSource(
        actor=context.owner,
        skill=context.skill,
        instance=context.instance,
    )
    return context._engine.set_mark_effect(
        target.id,
        namespace,
        name,
        value,
        source=source,
    )


def add_mark(
    target: BoundPlayer,
    name: str,
    delta: int,
    *,
    namespace: str = SKILL_MARK_NAMESPACE,
) -> AddMarkEffect:
    """Request one additive mark contribution owned by the active grant.

    The effective value is the cell's existing value plus ``delta``. Cleanup
    removes only this concrete ``(actor, skill, grant instance)`` contribution,
    leaving independently authored contributions and unattributed base state
    intact.
    """

    from .skill import SkillContext

    _validate_writable_mark(namespace, name)
    if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
        msg = "mark delta must be a non-zero integer"
        raise RuleViolation(msg)
    context = _bound_context(target)
    if not isinstance(context, SkillContext):
        msg = "a read-only skill binding cannot add marks"
        raise InvocationClosedError(msg)
    if target.id not in context._engine.state.players:
        msg = f"unknown mark holder {target.id!r}"
        raise RuleViolation(msg)
    source = MarkSource(
        actor=context.owner,
        skill=context.skill,
        instance=context.instance,
    )
    return context._engine.add_mark_effect(
        target.id,
        namespace,
        name,
        delta,
        source=source,
    )


__all__ = ["SKILL_MARK_NAMESPACE", "add_mark", "mark", "set_mark"]
