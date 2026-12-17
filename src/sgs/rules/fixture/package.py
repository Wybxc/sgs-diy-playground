from __future__ import annotations

from pathlib import Path

from sgs.rules.sdk.content import ContentBundle, ContentRegistry, source_digest
from sgs.rules.sdk.types import ExtensionPackage

from .constants import FIXTURE_CARDS, GAME_VERSION
from .generals import FIXTURE_GENERALS
from .skills import fixture_skill_definitions

PACKAGE_NAME = "sgs.fixture.standard-skills"


def fixture_package() -> ExtensionPackage:
    return ExtensionPackage(
        name=PACKAGE_NAME,
        version=GAME_VERSION,
        skills=fixture_skill_definitions(),
        generals=FIXTURE_GENERALS,
        cards=FIXTURE_CARDS,
    )


def fixture_digest() -> str:
    # The digest covers every Python source of this built-in extension package.
    return source_digest(Path(__file__).resolve().parent)


def fixture_bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(fixture_package(), digest=fixture_digest())
    return registry.resolve()
