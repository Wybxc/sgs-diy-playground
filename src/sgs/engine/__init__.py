"""Rule-independent game state, choices, events, and execution services."""

from .runtime import GameRuntime, handle_rule_effect

__all__ = ["GameRuntime", "handle_rule_effect"]

from .runtime import RuleEffectHandler

__all__ = ["GameRuntime", "RuleEffectHandler", "handle_rule_effect"]
