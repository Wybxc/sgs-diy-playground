"""Compatibility facade for the content loader, now owned by the rule SDK."""

from sgs.rules.sdk.loader import (
    ENTRYPOINT_ATTRIBUTE,
    ExtensionLoader,
    ExtensionLoadError,
    LoadedExtension,
    source_digest,
)

__all__ = [
    "ENTRYPOINT_ATTRIBUTE",
    "ExtensionLoadError",
    "ExtensionLoader",
    "LoadedExtension",
    "source_digest",
]
