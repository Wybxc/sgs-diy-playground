"""Built-in content assembly for the non-official runtime fixture.

The concrete generals live outside the simulator package in the repository's
top-level ``generals/`` directory. This module only knows where that trusted
content directory is; it has no names or behaviour of individual generals.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from sgs.rules.sdk.content import ContentBundle, ContentRegistry, source_digest
from sgs.rules.sdk.loader import ExtensionLoader, LoadedExtension
from sgs.rules.sdk.types import ExtensionPackage

GENERALS_DIRECTORY = Path(__file__).resolve().parents[4] / "generals"


@cache
def _load_generals() -> LoadedExtension:
    return ExtensionLoader().load_source(GENERALS_DIRECTORY)


def fixture_package() -> ExtensionPackage:
    return _load_generals().package


def fixture_digest() -> str:
    """Digest of the external general-content directory in this checkout."""

    return source_digest(GENERALS_DIRECTORY)


@cache
def fixture_bundle() -> ContentBundle:
    loaded = _load_generals()
    registry = ContentRegistry()
    registry.install(loaded.package, digest=loaded.digest)
    return registry.resolve()
