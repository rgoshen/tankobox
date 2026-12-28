"""Folders in the configuration folder that Tankobox can't write to, and what to do about them.

They are reported, not repaired: without root there is no safe way to take them over.
"""

import os
import stat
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
    theirs = forbidding = False
    for folder in folders:
        try:
            status = folder.stat()
        except OSError:
            # Inside another of them that may not be entered, which is looked at.
            continue
        theirs = theirs or status.st_uid != os.geteuid()
        forbidding = forbidding or status.st_mode & stat.S_IRWXU != stat.S_IRWXU
    give = f"sudo chown -R {user} config"
    allow = "sudo chmod -R u+rwX config"
    if theirs and forbidding:
        advice = (
            "Stop Tankobox, then give your config folder to that user and let its owner read,"
            f" write and open it: {give} && {allow}"
        )
    elif theirs:
        advice = f"Stop Tankobox, then give your config folder to that user: {give}"
    elif forbidding:
        advice = (
            f"Stop Tankobox, then let its owner read, write and open your config folder: {allow}"
        )
    else:
        advice = "Check that your config folder is not on a read-only disk."
    many = "folder" if len(folders) == 1 else "folders"
    return (
        f"Tankobox runs as {user} and can't write to {len(folders)} {many} of {what}, such as"
        f" {min(folders)}, so {what} there can't be saved. {advice}"
    )
