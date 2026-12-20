"""Author-facing skill mark operations with leave-field source provenance.

``set_mark`` records the active skill grant instance as the scalar cell's
update source. Leave-field cleanup uses that source only to remove marks held
by other players because the source actor's skill was activated; core status
marks set without this helper retain their own lifecycle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.engine.effects import SetMarkEffect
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

    _validate_mark_key(namespace, name)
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


__all__ = ["SKILL_MARK_NAMESPACE", "mark", "set_mark"]
