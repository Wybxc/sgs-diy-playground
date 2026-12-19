"""Runtime-scoped rule profiles shared by freshly wrapped domain contexts.

The base :class:`RuleContext` can carry explicit dying/damage/query profiles,
but code that creates a fresh wrapper for the same runtime previously lost
the dying profile while retaining the runtime-attached damage and query
profiles. This registry keeps the complete installed profile available to
every trusted rule wrapper, including skill contexts created by the SDK.
"""

from __future__ import annotations

from typing import Any

from .context import RuleContext

PROFILE_ATTRIBUTE = "_domain_context_profiles"


def register_context_profiles(runtime: Any, context: RuleContext) -> None:
    """Remember every non-null profile installed by a rule context on runtime."""

    if runtime is not context._engine:
        msg = "context profiles must be registered on the context's own runtime"
        raise ValueError(msg)
    existing = getattr(runtime, PROFILE_ATTRIBUTE, None)
    profiles: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    for attribute, name in (
        ("_dying", "dying"),
        ("_damage", "damage_resolver"),
        ("_query", "query_provider"),
    ):
        value = getattr(context, attribute)
        if value is not None:
            profiles[name] = value
    setattr(runtime, PROFILE_ATTRIBUTE, profiles)


def wrap_runtime_context(runtime: Any) -> RuleContext:
    """Return a context preserving every profile installed for this runtime."""

    if isinstance(runtime, RuleContext):
        return runtime
    existing = getattr(runtime, PROFILE_ATTRIBUTE, None)
    if not isinstance(existing, dict) or not existing:
        return RuleContext.wrap(runtime)
    return RuleContext(
        runtime,
        dying=existing.get("dying"),
        damage_resolver=existing.get("damage_resolver"),
        query_provider=existing.get("query_provider"),
    )


__all__ = ["PROFILE_ATTRIBUTE", "register_context_profiles", "wrap_runtime_context"]
