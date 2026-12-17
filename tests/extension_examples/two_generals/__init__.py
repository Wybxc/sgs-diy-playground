"""Test-only extension package assembled from production skill definitions.

It exists to prove that extension packages are loaded dynamically and that the
runtime uses only the content snapshot, not the fixture's convenience bundle.
"""

from sgs.rules.fixture.generals import SUN_QUAN, ZHANG_FEI
from sgs.rules.fixture.skills import fixture_skill_definitions
from sgs.rules.sdk.types import ExtensionPackage

_BY_ID = {definition.id: definition for definition in fixture_skill_definitions()}

SGS_EXTENSION = ExtensionPackage(
    name="test.two-generals",
    version="1.0.0",
    skills=(_BY_ID[SUN_QUAN.skills[0]], _BY_ID[ZHANG_FEI.skills[0]]),
    generals=(SUN_QUAN, ZHANG_FEI),
    cards=("杀",),
)
