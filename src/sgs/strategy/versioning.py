"""Stable configuration digests for versioned strategy heuristics."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any


def strategy_config_digest(manifest: Mapping[str, Any], *, length: int = 12) -> str:
    """Hash the effective behavioral configuration, not just its author label."""

    if not 1 <= length <= 64:
        raise ValueError("strategy configuration digest length must be within [1, 64]")
    payload = json.dumps(
        manifest,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:length]


__all__ = ["strategy_config_digest"]
