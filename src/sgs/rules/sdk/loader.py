from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from .content import (
    ContentBundle,
    ContentError,
    ContentRegistry,
    PackagePin,
)
from .content import source_digest as _content_source_digest
from .types import ExtensionPackage

ENTRYPOINT_ATTRIBUTE = "SGS_EXTENSION"


class ExtensionLoadError(Exception):
    """An extension module could not be located, imported, or validated."""


def source_digest(path: Path) -> str:
    """Content digest used for pins; reports bad sources as loading errors."""

    try:
        return _content_source_digest(path)
    except ContentError as error:
        raise ExtensionLoadError(str(error)) from error


@dataclass(frozen=True)
class LoadedExtension:
    package: ExtensionPackage
    pin: PackagePin
    digest: str
    module_name: str
    source: Path


class ExtensionLoader:
    """Loads trusted Python rule extensions with importlib under digest-scoped names.

    Importing Python executes arbitrary code. This loader provides version
    isolation and reproducibility, not a security sandbox; untrusted strategy
    and agent code must run in a separately restricted worker.
    """

    def __init__(self, registry: ContentRegistry | None = None) -> None:
        self.registry = ContentRegistry() if registry is None else registry
        self.loaded: list[LoadedExtension] = []

    def load_source(self, source: str | Path) -> LoadedExtension:
        path = Path(source).resolve()
        if path.is_dir():
            location = path / "__init__.py"
            if not location.is_file():
                msg = f"extension package {path} has no __init__.py"
                raise ExtensionLoadError(msg)
            search_locations: list[str] | None = [str(path)]
        else:
            location = path
            search_locations = None
        try:
            digest = source_digest(path)
        except OSError as error:
            raise ExtensionLoadError(f"cannot read extension {path}: {error}") from error
        module_name = f"_sgs_extension_{digest[:24]}"
        existing = sys.modules.get(module_name)
        if existing is not None:
            # Digest-named modules are import-cache entries too. Reuse them so
            # loading identical sources twice yields identical definitions
            # (bound skill methods are part of those values).
            module = existing
        else:
            spec = importlib.util.spec_from_file_location(
                module_name,
                location,
                submodule_search_locations=search_locations,
            )
            if spec is None or spec.loader is None:
                msg = f"cannot create an import spec for {path}"
                raise ExtensionLoadError(msg)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception as error:
                sys.modules.pop(module_name, None)
                msg = f"importing extension {path} failed: {error}"
                raise ExtensionLoadError(msg) from error
        try:
            package = self._entrypoint(module, path)
        except ExtensionLoadError:
            if existing is None:
                sys.modules.pop(module_name, None)
            raise
        try:
            pin = self.registry.install(package, digest=digest)
        except ContentError as error:
            if existing is None:
                sys.modules.pop(module_name, None)
            raise ExtensionLoadError(str(error)) from error
        loaded = LoadedExtension(package, pin, digest, module_name, path)
        self.loaded.append(loaded)
        return loaded

    def load_paths(self, sources: Sequence[str | Path]) -> ContentBundle:
        for source in sources:
            self.load_source(source)
        try:
            return self.registry.resolve()
        except ContentError as error:
            msg = f"extension set cannot be resolved: {error}"
            raise ExtensionLoadError(msg) from error

    @staticmethod
    def _entrypoint(module: ModuleType, path: Path) -> ExtensionPackage:
        package = getattr(module, ENTRYPOINT_ATTRIBUTE, None)
        if not isinstance(package, ExtensionPackage):
            msg = f"{path} must export {ENTRYPOINT_ATTRIBUTE}: ExtensionPackage"
            raise ExtensionLoadError(msg)
        return package
