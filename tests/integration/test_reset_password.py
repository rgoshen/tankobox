import errno
import getpass
import os
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tankobox import cli
from tankobox.application.auth import AuthService
from tankobox.application.ports.unit_of_work import DatabaseBusy, DatabaseUnavailable
from tankobox.config import Settings
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork
from tankobox.web.app import create_app

OLD = "the old password"
NEW = "the new password"


@pytest.fixture(autouse=True)
def config_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("TANKOBOX_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    return tmp_path


@pytest.fixture
def auth(engine: Engine) -> AuthService:
    upgrade(engine)
    return AuthService(SqliteUnitOfWork(session_factory(engine)))


@pytest.fixture
def admin(auth: AuthService) -> AuthService:
    code = auth.issue_setup_code()
    assert code
    auth.create_admin(code, "rick", OLD)
    return auth


def answer(monkeypatch: pytest.MonkeyPatch, *answers: str) -> Iterator[str]:
    replies = iter(answers)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(replies))
    return replies


def test_the_password_is_changed_and_every_session_ends_while_the_server_runs(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    headers = {"X-Tankobox": "1"}
    app = create_app(Settings())
    with TestClient(app, client=("203.0.113.5", 1), headers=headers) as client:
        login = {"username": "rick", "password": OLD}
        assert client.post("/api/login", json=login).status_code == 200
        answer(monkeypatch, NEW, NEW)

        assert cli.main(["reset-password"]) == 0

        assert client.get("/api/me").status_code == 401
        assert client.post("/api/login", json=login).status_code == 401
        assert client.post("/api/login", json=login | {"password": NEW}).status_code == 200
    output = capsys.readouterr()
    assert "rick" in output.out
    assert NEW not in output.out + output.err


@pytest.mark.parametrize(
    "answers, message",
    [
        ((NEW, "something else!"), "do not match"),
        (("elevenchars", "elevenchars"), "at least 12"),
        (("x" * 1025, "x" * 1025), "at most 1024"),
    ],
)
def test_a_refused_password_changes_nothing(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answers: tuple[str, str],
    message: str,
) -> None:
    answer(monkeypatch, *answers)

    assert cli.main(["reset-password"]) == 1

    assert message in capsys.readouterr().err
    assert admin.log_in("rick", OLD)


@pytest.mark.parametrize("interruption", [KeyboardInterrupt, EOFError])
def test_giving_up_at_the_prompt_changes_nothing(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    interruption: type[BaseException],
) -> None:
    def interrupt(prompt: str) -> str:
        raise interruption

    monkeypatch.setattr(getpass, "getpass", interrupt)

    assert cli.main(["reset-password"]) == 1

    assert "not changed" in capsys.readouterr().err
    assert admin.log_in("rick", OLD)


def test_without_a_terminal_nothing_is_read(
    admin: AuthService, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # getpass would read and echo it instead.
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    unread = answer(monkeypatch, NEW, NEW)

    assert cli.main(["reset-password"]) == 1

    assert "terminal" in capsys.readouterr().err
    assert next(unread) == NEW


@pytest.mark.parametrize("state", ["no database", "empty database", "no admin"])
def test_it_says_when_setup_has_not_been_done(
    request: pytest.FixtureRequest,
    config_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    state: str,
) -> None:
    database = config_dir / "tankobox.db"
    if state == "empty database":
        database.touch()
    if state == "no admin":
        request.getfixturevalue("auth")
    unread = answer(monkeypatch, NEW)

    assert cli.main(["reset-password"]) == 1

    assert "Setup hasn't been done yet" in capsys.readouterr().err
    assert next(unread) == NEW
    assert database.exists() == (state != "no database")


@pytest.mark.parametrize("fault", ["locked", "broken"])
def test_another_database_fault_is_not_taken_for_a_missing_setup(
    admin: AuthService, config_dir: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    answer(monkeypatch, NEW, NEW)
    other = sqlite3.connect(config_dir / "tankobox.db")
    if fault == "locked":
        # Met only when the password is written, after the busy timeout.
        other.execute("BEGIN IMMEDIATE")
    else:
        other.execute("ALTER TABLE admin RENAME COLUMN username TO name")
    expected = DatabaseBusy if fault == "locked" else DatabaseUnavailable
    try:
        with pytest.raises(expected):
            cli.main(["reset-password"])
    finally:
        other.close()


def test_the_password_cannot_be_given_as_an_argument(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["reset-password", NEW])

    assert exit_info.value.code == 2


# ``docker exec`` runs as root, whose files the server could not write.


def as_root(monkeypatch: pytest.MonkeyPatch, refused: bool = False) -> list[tuple[str, object]]:
    """Makes the command think it is root, and notes what it gives up instead of doing so."""
    given_up: list[tuple[str, object]] = []

    def note(name: str) -> Callable[[object], None]:
        def call(value: object) -> None:
            if refused:
                raise PermissionError(errno.EPERM, "Operation not permitted")
            given_up.append((name, value))

        return call

    monkeypatch.setattr(os, "geteuid", lambda: 0)
    for name in ("setgroups", "setgid", "setuid"):
        monkeypatch.setattr(os, name, note(name))
    return given_up


@pytest.mark.skipif(os.geteuid() == 0, reason="the database must belong to someone else")
def test_as_root_it_first_becomes_the_owner_of_the_database(
    admin: AuthService, monkeypatch: pytest.MonkeyPatch, config_dir: Path
) -> None:
    owner = (config_dir / "tankobox.db").stat()
    given_up = as_root(monkeypatch)

    def ask(prompt: str) -> str:
        assert given_up, "the owner is taken on before the database is opened or changed"
        return NEW

    monkeypatch.setattr(getpass, "getpass", ask)

    assert cli.main(["reset-password"]) == 0

    # The groups go first, as only root may change them.
    assert given_up == [("setgroups", []), ("setgid", owner.st_gid), ("setuid", owner.st_uid)]


@pytest.mark.skipif(os.geteuid() == 0, reason="the database must belong to someone else")
def test_root_that_may_not_change_user_changes_nothing(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config_dir: Path,
) -> None:
    as_root(monkeypatch, refused=True)

    assert cli.main(["reset-password"]) == 1

    database = (config_dir / "tankobox.db").stat()
    command = f"docker exec -it --user {database.st_uid}:{database.st_gid} tankobox"
    assert capsys.readouterr().err.endswith(f": {command} tankobox reset-password\n")
    assert admin.log_in("rick", OLD)


CLOSED = pytest.mark.parametrize(
    "closed, mode",
    [(".", 0o000), (".", 0o500), ("tankobox.db", 0o400)],
    ids=["a folder it may not enter", "a folder it may not write", "a database it may not write"],
)


@contextmanager
def closed_off(path: Path, mode: int) -> Iterator[None]:
    before = path.stat().st_mode
    path.chmod(mode)
    try:
        yield
    finally:
        path.chmod(before)


@pytest.mark.skipif(os.geteuid() == 0, reason="root may do it all the same")
@CLOSED
def test_a_user_who_may_not_change_the_database_is_told_whom_to_run_it_as(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config_dir: Path,
    closed: str,
    mode: int,
) -> None:
    answer(monkeypatch, NEW, NEW)
    # Of the database, or of its folder where the database can't be looked at. Docker would
    # give a user named without a group the root group, and SQLite's own files with it.
    found = (config_dir / closed).stat()
    owner = found.st_uid
    monkeypatch.setattr(os, "geteuid", lambda: owner + 1)

    with closed_off(config_dir / closed, mode):
        assert cli.main(["reset-password"]) == 1

    # The whole command, with nothing after it that would be copied along.
    command = f"docker exec -it --user {owner}:{found.st_gid} tankobox tankobox reset-password"
    assert capsys.readouterr().err.endswith(f": {command}\n")
    assert admin.log_in("rick", OLD)


@pytest.mark.skipif(os.geteuid() == 0, reason="root may do it all the same")
@CLOSED
def test_the_owner_who_may_not_write_is_told_that_the_folder_cannot_be_written(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config_dir: Path,
    closed: str,
    mode: int,
) -> None:
    answer(monkeypatch, NEW, NEW)

    with closed_off(config_dir / closed, mode):
        assert cli.main(["reset-password"]) == 1

    said = capsys.readouterr().err
    assert f"{config_dir} can't be written" in said
    assert "--user" not in said
    assert admin.log_in("rick", OLD)


@pytest.mark.skipif(os.geteuid() == 0, reason="root may do it all the same")
def test_root_is_told_when_the_folder_cannot_be_written_by_anyone(
    admin: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config_dir: Path,
) -> None:
    # As a folder mounted read-only is to root too, once it has become the database's owner.
    answer(monkeypatch, NEW, NEW)
    given_up = as_root(monkeypatch)

    with closed_off(config_dir, 0o500):
        assert cli.main(["reset-password"]) == 1

    assert given_up
    assert f"{config_dir} can't be written" in capsys.readouterr().err
    assert admin.log_in("rick", OLD)
