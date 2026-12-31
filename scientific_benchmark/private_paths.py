"""Local benchmark paths on a trusted workstation. No Git subprocess required."""

import os
import re
import stat
from pathlib import Path, PureWindowsPath

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _outside_git(path: Path, root: Path) -> None:
    if path.is_relative_to(root) or any(
        part.casefold() == ".git" for part in path.parts
    ):
        raise ValueError("Private files must be outside Git")
    for parent in path.parents:
        try:
            (parent / ".git").lstat()
        except FileNotFoundError:
            continue
        # Both ordinary checkouts and worktrees (a .git file) count.
        raise ValueError("Private files must be outside Git")


def check_regular(path: Path, *, optional: bool) -> None:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        if optional:
            return
        raise
    if not stat.S_ISREG(mode):
        raise ValueError("Expected a regular file")


def private_file(
    path: Path, *, optional: bool = False, root: Path = PROJECT_ROOT
) -> Path:
    """Validate a regular file or a prospective private file before use."""
    # Reject device namespaces and DOS aliases before any filesystem access.
    windows = PureWindowsPath(path)
    if windows.drive.startswith("\\\\") or any(
        ":" in part
        or "?" in part
        or part.endswith((" ", "."))
        or re.fullmatch(
            r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|CLOCK\$|(?:COM|LPT)[1-9¹²³]",
            part.partition(".")[0].rstrip().upper(),
        )
        for part in windows.parts
        if part not in (windows.anchor, "..")
    ):
        raise ValueError("Invalid private file")
    try:
        check_regular(path, optional=optional)
        # Check both the requested location and the destination of parent links.
        requested = Path(os.path.abspath(path))
        resolved = path.resolve()
        _outside_git(requested, root)
        if resolved != requested:
            _outside_git(resolved, root)
    except (OSError, RuntimeError):
        raise ValueError("Cannot verify private file location") from None
    return resolved


def new_output(path: Path, *, root: Path = PROJECT_ROOT) -> Path:
    """Fail before reading inputs. The writer must still use exclusive creation."""
    output = private_file(path, optional=True, root=root)
    if output.exists():
        raise FileExistsError("Private output already exists")
    return output
