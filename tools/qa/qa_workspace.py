"""Fixed, private QA workspace. Never accept a CLI or manifest filesystem root.

Paths are anchored to the checkout containing this script. Reject symlinked
workspace/child paths, and use exclusive directory creation for evidence.
This is a local owner-controlled tool, not an isolation boundary against a
different local process racing a filesystem operation.
"""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = REPO_ROOT / ".sable-qa"


def directory(path: Path) -> Path:
    """Require an existing non-symlink directory."""
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a real QA directory (no symlinks)")
    return path


def file(path: Path) -> Path:
    """Require an existing regular file (no following symlinks)."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular QA input file (no symlinks)")
    return path


def workspace() -> Path:
    # The repository root is resolved from the script, never from argv or cwd.
    WORKSPACE.mkdir(mode=0o700, exist_ok=True)
    return directory(WORKSPACE)


def fresh(path: Path) -> Path:
    """Exclusive mkdir: an existing directory, file or link is never replaced."""
    directory(path.parent)
    path.mkdir(mode=0o700)
    return path
