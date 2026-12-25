"""Which value of a metadata field a scan keeps."""

import unicodedata
from dataclasses import dataclass

from tankobox.domain.comic import Source

# The sources of values that were chosen rather than read, which a scan must not throw away.
CHOSEN_SOURCES = (Source.PLUGIN, Source.USER)


@dataclass(frozen=True)
class FieldValue:
    value: str
    source: Source
    locked: bool = False


@dataclass(frozen=True)
class MergeResult:
    fields: dict[str, FieldValue]
    conflicts: set[str]


def merge_scan(
    stored: dict[str, FieldValue], file: dict[str, str], filename: dict[str, str]
) -> MergeResult:
    """Add what a scan read from a file and its name to the stored fields.

    A locked field never changes, and a lower source never replaces a higher one. A field the file
    no longer has keeps its value. ``conflicts`` names the fields where the file disagrees with a
    user edit or plugin result.
    """
    fields = dict(stored)
    conflicts: set[str] = set()
    for source, values in ((Source.FILE, file), (Source.FILENAME, filename)):
        for name, value in values.items():
            current = fields.get(name)
            if not value:
                continue
            if current is None or (not current.locked and current.source <= source):
                fields[name] = FieldValue(value, source)
            elif (
                source is Source.FILE
                and current.source > source
                and _nfc(current.value) != _nfc(value)
            ):
                conflicts.add(name)
    return MergeResult(fields, conflicts)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)
