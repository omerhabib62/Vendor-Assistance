"""Archive file naming. A saved quote is never overwritten by a different one."""
from __future__ import annotations

import re
from pathlib import Path

MAX_NAME = 80


def safe_filename(name: str) -> str:
    """Sanitize a filename, keeping the extension when the name has to be shortened."""
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    suffix = Path(clean).suffix[:10]
    stem = clean[: len(clean) - len(suffix)] if suffix else clean
    return stem[: MAX_NAME - len(suffix)] + suffix


def write_unique(directory: Path, name: str, data: bytes) -> Path:
    """Write data as directory/name. If that name holds different content, add _2, _3, ...
    Identical content reuses the existing file, so collecting twice adds nothing."""
    directory.mkdir(parents=True, exist_ok=True)
    first = Path(safe_filename(name))
    path = directory / first.name
    n = 1
    while path.exists() and path.read_bytes() != data:
        n += 1
        path = directory / f"{first.stem}_{n}{first.suffix}"
    path.write_bytes(data)
    return path
