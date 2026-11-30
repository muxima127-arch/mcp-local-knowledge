"""Path confinement: every path the server touches must resolve inside the root."""

from __future__ import annotations

from pathlib import Path

ALLOWED_SUFFIXES = frozenset({".md", ".markdown", ".txt"})


class PathRefusedError(Exception):
    """Raised when a path is outside the authorized folder or otherwise not allowed."""


def resolve_root(root: str | Path) -> Path:
    """Return the canonical absolute root, which must be an existing directory."""
    resolved = Path(root).expanduser().resolve(strict=True)
    if not resolved.is_dir():
        raise NotADirectoryError(f"root is not a directory: {resolved.name}")
    return resolved


def is_inside(root: Path, candidate: Path) -> bool:
    """True if the fully resolved candidate is root itself or lives below it."""
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def safe_resolve(root: Path, user_path: str) -> Path:
    """Resolve a user supplied path (relative to root, or absolute) and confine it.

    Symlinks are followed before the check, so a link that points outside the
    root is refused even when its own location is inside the root.
    """
    if not user_path or "\x00" in user_path:
        raise PathRefusedError("empty path or null byte")
    raw = Path(user_path)
    candidate = raw if raw.is_absolute() else root / raw
    try:
        resolved = candidate.resolve(strict=True)
    except (FileNotFoundError, OSError, RuntimeError) as exc:
        # A missing target and an escaping target look the same from outside.
        raise PathRefusedError("path does not exist or cannot be resolved") from exc
    if not is_inside(root, resolved):
        raise PathRefusedError("path resolves outside the authorized folder")
    if not resolved.is_file():
        raise PathRefusedError("path is not a regular file")
    if resolved.suffix.lower() not in ALLOWED_SUFFIXES:
        raise PathRefusedError("only .md, .markdown and .txt files are served")
    return resolved
