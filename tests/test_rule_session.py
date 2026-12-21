"""The per-game RuleSession owns immutable configuration and domain ledgers."""

from __future__ import annotations

import inspect

import pytest

from sgs.rules.domain import RuleContext
from sgs.rules.domain.context_profiles import ContextProfiles
from sgs.rules.domain.session import ensure_session, get_session
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.session_state import StandardMilitaryState
from tests.test_standard_military_basic_rules import _runtime


def test_session_owns_profile_and_ledgers_shared_by_all_context_views() -> None:
    runtime, rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    session = get_session(runtime)

    first = RuleContext(runtime)
    second = RuleContext.wrap(runtime)
    third = rules.context

    assert session.runtime is runtime
    assert isinstance(session.mode_state, StandardMilitaryState)
    assert first.card_uses is second.card_uses is third.card_uses is session.card_uses
    assert first.resolutions is second.resolutions is third.resolutions is session.resolutions
    assert first.rule_effects is second.rule_effects is third.rule_effects is session.rule_effects
    assert not hasattr(runtime, "_domain_context_profiles")
    assert not hasattr(runtime, "_domain_damage_resolver")
    assert not hasattr(runtime, "_domain_rule_query_provider")
    assert not hasattr(runtime, "_domain_card_use_ledger")
    assert not hasattr(runtime, "_domain_resolution_ledger")
    assert not hasattr(runtime, "_domain_rule_effect_ledger")
    assert not hasattr(runtime, "_domain_identity_deaths")
    assert not hasattr(runtime, "_domain_identity_victory")
    assert not hasattr(runtime, "_domain_identity_interrupted")
    assert not hasattr(runtime, "_domain_delayed_trick_uses")


def test_session_rejects_a_second_different_profile_in_the_same_game() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    original = get_session(runtime).profile

    with pytest.raises(ValueError, match="cannot be changed"):
        ensure_session(runtime, ContextProfiles())

    assert get_session(runtime).profile == original


def test_constructing_standard_rules_twice_is_idempotent_and_hooks_once() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    first = get_session(runtime)
    hook_count = len(runtime._post_move_hooks)

    BasicCardRules(runtime)

    assert get_session(runtime) is first
    assert len(runtime._post_move_hooks) == hook_count == 2


def test_context_uses_only_the_installed_session_profile() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=(1, 2))
    session = get_session(runtime)

    context = RuleContext(runtime)

    assert context._effective_damage_resolver() is session.profile.damage_resolver
    assert context.queries._provider is session.profile.query_provider
    assert tuple(inspect.signature(RuleContext).parameters) == ("runtime",)
