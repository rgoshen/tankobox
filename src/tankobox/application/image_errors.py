"""Why an image can't be given."""


class ImageError(Exception):
    """An image that can't be given. ``code`` is for the web app to translate."""

    status = 500
    code = "failed"
    detail = "Something went wrong. The log has the details."

    def __init__(self) -> None:
        super().__init__(self.detail)


class ComicNotFoundError(ImageError):
    status, code, detail = 404, "comic_not_found", "There is no such comic."


class ComicMissingError(ImageError):
    status, code, detail = 404, "comic_missing", "This comic's file is missing."


class PageNotFoundError(ImageError):
    status, code, detail = 404, "page_not_found", "There is no such page."


class ComicUnreadableError(ImageError):
    status, code, detail = 422, "comic_unreadable", "This comic's file can't be read."


class FileChangedError(ImageError):
    status, code = 409, "file_changed"
    detail = "This comic's file has changed. It is being scanned again."


class OutsideLibraryError(ImageError):
    status, code = 409, "outside_library"
    detail = "This comic's file is not inside its library. Scan the library again."


class FileGoneError(ImageError):
    # A move displaced the comic: its record waits under a path no file can have,
    # until a scan finds it again or the question on the library's card is answered.
    status, code = 409, "file_gone"
    detail = (
        "This comic's file is gone. It is waiting for a scan, "
        "or for an answer on the library's card."
    )


class LibraryOfflineError(ImageError):
    status, code, detail = 503, "library_offline", "This comic's library is offline."


class FileUnavailableError(ImageError):
    status, code, detail = 503, "file_unavailable", "This comic's file can't be opened."


class CoverFailedError(ImageError):
    status, code = 503, "cover_failed"
    detail = "The cover couldn't be made just now. It will be tried again."


class ToolMissingError(ImageError):
    status, code = 503, "tool_missing"
    detail = "A program Tankobox needs to read this comic is not installed."


class DiskFullError(ImageError):
    status, code, detail = 507, "disk_full", "The disk holding Tankobox's settings is full."


class ShuttingDownError(ImageError):
    status, code, detail = 503, "shutting_down", "Tankobox is shutting down."


# The failures of a cover job that are reported for a while and then tried again.
PASSING = {
    error.code: error
    for error in (
        FileChangedError,
        OutsideLibraryError,
        LibraryOfflineError,
        FileUnavailableError,
        CoverFailedError,
        ToolMissingError,
        DiskFullError,
    )
}
