"""Checks for values that end up as file or folder names.

Robot serials, map/upload ids and uploaded file names come from the network
(robots authenticate only by serial). Before such a value becomes part of a
path below the data directory it must be a single, harmless path component;
otherwise "../" or an absolute name would write or read outside of it.
"""
from __future__ import annotations

import re
from pathlib import Path

# serials look like "GPC48318-4c3fd33e5419", ids like "2026-12-22T11:31:08Z"
# or a UUID; ':' is kept because gen3 map ids are ISO timestamps
_SAFE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:+-]{0,127}")


def safe_name(value: object) -> str | None:
    """value as a path component, or None if it is not a plain name."""
    if not isinstance(value, str) or not _SAFE.fullmatch(value) or ".." in value:
        return None
    return value


def inside(base: Path, *parts: str) -> Path | None:
    """base/parts, or None if any part is unsafe or the result leaves base."""
    names = [safe_name(p) for p in parts]
    if any(n is None for n in names):
        return None
    path = base.joinpath(*names)  # type: ignore[arg-type]
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        return None
    return path
