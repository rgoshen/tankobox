"""Entry point for the ``tankobox`` command.

What a command needs is imported when it is asked for: one process does not load what another
needs, and ``serve`` collects signals before the imports that take long.
"""

import argparse
import getpass
import os
import stat
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from tankobox.signals import noting_signals

if TYPE_CHECKING:
    from tankobox.config import Settings

_NOT_SET_UP = "Setup hasn't been done yet. Open Tankobox in a browser to create the admin account."


class _RefusedError(Exception):
    """Why a command could not be done, for the person who ran it."""


def _ask_new_password() -> str:
    from tankobox.application.auth import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH

    if not sys.stdin.isatty():
        # getpass would otherwise read it anyway, and show what is typed.
        raise _RefusedError("Run this in a terminal, for example with docker exec -it.")
    try:
        password = getpass.getpass("New password: ")
        again = getpass.getpass("The same again: ")
    except KeyboardInterrupt, EOFError:
        raise _RefusedError("Stopped. The password was not changed.") from None
    if password != again:
        raise _RefusedError("The passwords do not match.")
    if len(password) < PASSWORD_MIN_LENGTH:
        raise _RefusedError(f"A password needs at least {PASSWORD_MIN_LENGTH} characters.")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise _RefusedError(f"A password can have at most {PASSWORD_MAX_LENGTH} characters.")
    return password


def _run_as(owner: os.stat_result) -> _RefusedError:
    # The group too: without it Docker takes the root group for a user it knows nothing of.
    # The command ends the message, so that nothing else is copied with it.
    return _RefusedError(
        "Run this as the owner of the database, using your container's name if it isn't"
        f" tankobox: docker exec -it --user {owner.st_uid}:{owner.st_gid}"
        " tankobox tankobox reset-password"
    )


def _cannot_write(folder: Path) -> _RefusedError:
    return _RefusedError(
        f"{folder} can't be written, so the password can't be changed. Check that it isn't"
        " mounted read-only, and that its owner may write it and what is in it."
    )


def _take_on_the_database(database: Path) -> None:
    """Refuses a database that isn't there, or that this user may not change.

    ``docker exec`` runs as root, and would leave database files the server can't write, so root
    becomes the database's owner first. Its owner is told that it can't be written, and anyone
    else to run this as the owner.
    """
    not_set_up = f"{_NOT_SET_UP} (There is no database at {database}.)"
    try:
        found = database.stat()
    except FileNotFoundError, NotADirectoryError:
        raise _RefusedError(not_set_up) from None
    except PermissionError:
        # Its folder is closed to this user.
        folder = database.parent.stat()
        if folder.st_uid == os.geteuid():
            raise _cannot_write(database.parent) from None
        raise _run_as(folder) from None
    if not stat.S_ISREG(found.st_mode):
        raise _RefusedError(not_set_up)
    user = os.geteuid()
    if user == 0 and found.st_uid != 0:
        try:
            # The groups first, as only root may change them.
            os.setgroups([])
            os.setgid(found.st_gid)
            os.setuid(found.st_uid)
        except OSError:
            raise _run_as(found) from None
        user = found.st_uid
    # SQLite also makes files of its own beside the database.
    if not (
        os.access(database, os.R_OK | os.W_OK) and os.access(database.parent, os.W_OK | os.X_OK)
    ):
        raise _cannot_write(database.parent) if user == found.st_uid else _run_as(found)


def _reset_password(settings: Settings) -> str:
    """Safe while the server is running."""
    from tankobox.application.auth import AuthService, NoAdminError
    from tankobox.application.ports.unit_of_work import DatabaseUnavailable
    from tankobox.infrastructure.db import make_engine, session_factory
    from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

    # Before it is opened: opening one that isn't there would create an empty one.
    _take_on_the_database(settings.database_path)
    engine = make_engine(settings.database_path)
    try:
        auth = AuthService(SqliteUnitOfWork(session_factory(engine)))
        try:
            username = auth.admin_name()
        except DatabaseUnavailable as error:
            if "no such table" not in str(error.__cause__):
                raise
            raise _RefusedError(_NOT_SET_UP) from None
        if username is None:
            raise _RefusedError(_NOT_SET_UP)
        try:
            auth.reset_password(_ask_new_password())
        except NoAdminError:
            raise _RefusedError(_NOT_SET_UP) from None
        return f"The password for {username} is changed, and every browser is signed out."
    finally:
        engine.dispose()


def _serve() -> int:
    # Until then a "docker stop" would end Python where it is, and Docker report a failure.
    # Only the interpreter's own start is left before this, a few hundredths of a second.
    with noting_signals() as received:
        from tankobox import supervisor

        return supervisor.serve(received=received)


def _web() -> int:
    from tankobox.web import app

    app.run()
    return 0


def _worker() -> int:
    from tankobox.worker import main as worker

    worker.run()
    return 0


def _reset() -> int:
    from tankobox.config import Settings

    try:
        print(_reset_password(Settings()))
    except _RefusedError as refusal:
        print(refusal, file=sys.stderr)
        return 1
    return 0


_COMMANDS = {
    "serve": (_serve, "run the server: the web and worker processes, restarted if they end"),
    "web": (_web, "run only the web process, on a database that is up to date"),
    "worker": (_worker, "run only the worker process, on a database that is up to date"),
    "reset-password": (_reset, "set a new admin password and sign everyone out"),
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tankobox", description="Organize and read comics and manga."
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    for name, (_, description) in _COMMANDS.items():
        commands.add_parser(name, help=description)
    command = parser.parse_args(argv).command
    if command is None:
        parser.print_help()
        return 0
    run, _ = _COMMANDS[command]
    return run()


if __name__ == "__main__":
    sys.exit(main())
