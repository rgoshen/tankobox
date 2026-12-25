"""Which names in a library are looked at, and which can be kept."""

# Folders that NAS boxes and operating systems keep for themselves. Compared without case.
_SYSTEM_NAMES = frozenset(
    name.casefold()
    for name in (
        "@eaDir",
        "#recycle",
        "#snapshot",
        "$RECYCLE.BIN",
        "System Volume Information",
        "lost+found",
        "__MACOSX",
    )
)


def is_ignored(name: str) -> bool:
    """True for hidden names and system folders, which are never looked at."""
    return name.startswith(".") or name.casefold() in _SYSTEM_NAMES


def is_utf8(name: str) -> bool:
    """False for a name the file system holds that can't be stored or sent."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True
