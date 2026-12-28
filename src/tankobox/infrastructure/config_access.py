"""Folders in the configuration folder that Tankobox can't write to, and what to do about them.

They are reported, not repaired: without root there is no safe way to take them over.
"""

import os
from collections.abc import Collection
from pathlib import Path


def closed_folder(folder: Path) -> Path | None:
    """``folder``, or if it has not been made the nearest there is, which it would be made in,
    if files can't be made there. None if they can.
    """
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return None if os.access(folder, os.W_OK | os.X_OK) else folder


def not_writable(what: str, folders: Collection[Path]) -> str:
    """What to log of the folders of ``what`` that can't be written to. ``folders`` is not
    empty.
    """
    user = f"{os.geteuid()}:{os.getegid()}"
    many = "folder" if len(folders) == 1 else "folders"
    return (
        f"Tankobox runs as {user} and can't write to {len(folders)} {many} of {what}, such as"
        f" {min(folders)}, so {what} there can't be saved. Stop Tankobox, then give your config"
        f" folder to that user: sudo chown -R {user} config"
    )
