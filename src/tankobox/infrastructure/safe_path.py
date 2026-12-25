"""Keeps paths that come from outside inside the folder they are meant for."""

from pathlib import Path


class PathOutsideRoot(ValueError):  # noqa: N818 (the name the design uses)
    """The path is not, or would not stay, inside its root."""


def resolve_inside(root: Path, relative: str) -> Path:
    """``relative``, which uses ``/``, below ``root``, with every link resolved.

    ``..``, absolute paths and links that lead outside are refused. The path need not exist.
    """
    if "\0" in relative or relative.startswith("/") or ".." in relative.split("/"):
        raise PathOutsideRoot(relative)
    try:
        base = root.resolve()
        target = (base / relative).resolve()
    except ValueError:
        # A name the operating system can't be given, such as a lone surrogate.
        raise PathOutsideRoot(relative) from None
    if not target.is_relative_to(base):
        raise PathOutsideRoot(relative)
    return target
