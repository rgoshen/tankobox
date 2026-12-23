"""Entry point for the ``tankobox`` command."""

import argparse
import getpass
import sys
from collections.abc import Sequence

from tankobox.application.auth import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    AuthService,
    NoAdminError,
)
from tankobox.application.ports.unit_of_work import DatabaseUnavailable
from tankobox.config import Settings
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

_NOT_SET_UP = "Setup hasn't been done yet. Open Tankobox in a browser to create the admin account."


class _RefusedError(Exception):
    """Why a command could not be done, for the person who ran it."""


def _ask_new_password() -> str:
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


def _reset_password(settings: Settings) -> str:
    """Safe while the server is running."""
    # Opening a database that isn't there would create an empty one.
    if not settings.database_path.is_file():
        raise _RefusedError(f"{_NOT_SET_UP} (There is no database at {settings.database_path}.)")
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tankobox", description="Organize and read comics and manga."
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("reset-password", help="set a new admin password and sign everyone out")
    command = parser.parse_args(argv).command
    if command is None:
        parser.print_help()
        return 0
    try:
        print(_reset_password(Settings()))
    except _RefusedError as refusal:
        print(refusal, file=sys.stderr)
        return 1
    return 0
