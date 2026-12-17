"""Compatibility name for rule violations raised by the fixture delegates."""

from sgs.rules.domain.errors import RuleViolation

FixtureRuleError = RuleViolation

__all__ = ["FixtureRuleError"]
