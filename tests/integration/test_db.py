import shutil
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, event, func, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError
from sqlalchemy.orm import Session

from tankobox.application import catalog
from tankobox.domain import search
from tankobox.domain.comic import (
    ComicFormat,
    FileStatus,
    LibraryStatus,
    LibraryType,
    Source,
)
from tankobox.domain.search import sort_keys
from tankobox.infrastructure import db
from tankobox.infrastructure.db import upgrade
from tankobox.infrastructure.tables import (
    Admin,
    Base,
    Comic,
    ComicField,
    Job,
    JobItem,
    Library,
    LoginSession,
    ReadingProgress,
    Setting,
    include_name,
)
from tankobox.infrastructure.unit_of_work import SqliteRepositories


def comic_row(library: Library, path: str) -> Comic:
    return Comic(
        library_id=library.id,
        relative_path=path,
        disk_path=path,
        format=ComicFormat.CBZ,
        size=1,
        mtime_ns=1,
    )


def test_connections_use_wal_and_foreign_keys(engine: Engine) -> None:
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_upgrade_creates_every_table(engine: Engine) -> None:
    upgrade(engine)
    assert {
        "library",
        "comic",
        "comic_field",
        "reading_progress",
        "comic_read",
        "job",
        "job_item",
        "admin",
        "session",
        "setting",
        "comic_search",
        "comic_search_trigram",
    } <= set(inspect(engine).get_table_names())


def test_upgrade_can_run_again(engine: Engine) -> None:
    upgrade(engine)
    upgrade(engine)


def test_models_match_migrations(engine: Engine) -> None:
    upgrade(engine)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_name": include_name})
        assert compare_metadata(context, Base.metadata) == []


def test_same_path_twice_in_a_library_is_rejected(session: Session, library: Library) -> None:
    session.add_all([comic_row(library, "a.cbz"), comic_row(library, "a.cbz")])
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_new_library_is_local_and_online(session: Session, library: Library) -> None:
    session.refresh(library)
    assert library.location == "local"
    assert library.connection_id is None
    assert library.status is LibraryStatus.ONLINE


def test_a_comic_can_be_listed_before_it_is_read(session: Session, library: Library) -> None:
    before = datetime.now(UTC)
    comic = comic_row(library, "a.cbz")
    session.add(comic)
    session.commit()

    assert comic.fingerprint is None
    assert comic.page_count is None
    assert comic.file_status is FileStatus.PRESENT
    assert comic.added_at.tzinfo is UTC
    assert before <= comic.added_at <= datetime.now(UTC)


def test_field_source_keeps_its_rank(session: Session, library: Library) -> None:
    comic = comic_row(library, "a.cbz")
    session.add(comic)
    session.flush()
    session.add(ComicField(comic_id=comic.id, name="Series", value="Saga", source=Source.PLUGIN))
    session.commit()

    field = session.scalars(select(ComicField)).one()
    assert field.source is Source.PLUGIN
    assert field.source > Source.FILE
    assert field.locked is False


def test_times_are_stored_in_utc(session: Session) -> None:
    tokyo = timezone(timedelta(hours=9))
    session.add(LoginSession(token_hash="h", expires_at=datetime(2030, 1, 1, 9, 0, tzinfo=tokyo)))
    session.commit()

    stored = session.execute(text("SELECT expires_at FROM session")).scalar_one()
    assert stored.startswith("2030-01-01 00:00:00")
    assert session.scalars(select(LoginSession)).one().expires_at == datetime(
        2030, 1, 1, tzinfo=UTC
    )


def test_a_time_without_a_zone_is_refused(session: Session) -> None:
    session.add(LoginSession(token_hash="h", expires_at=datetime(2030, 1, 1)))
    with pytest.raises(StatementError, match="time zone"):
        session.flush()


def test_jobs_admin_and_settings_round_trip(session: Session) -> None:
    job = Job(kind="scan", payload={"library_id": 1}, lane="scan")
    session.add_all([job, Admin(username="admin", password_hash="x")])
    session.add(Setting(key="worker_heartbeat", value="now"))
    session.flush()
    session.add(JobItem(job_id=job.id, item="a.cbz", reason="damaged"))
    session.commit()

    assert job.payload == {"library_id": 1}
    assert (job.state, job.attempts, job.done, job.total, job.message) == ("queued", 0, 0, 0, "")
    assert job.dedupe_key is None
    assert job.worker_id is None
    assert job.heartbeat_at is None


def test_removing_a_library_removes_its_records(session: Session, library: Library) -> None:
    comic = comic_row(library, "a.cbz")
    session.add(comic)
    session.flush()
    session.add_all(
        [
            ComicField(comic_id=comic.id, name="Series", value="Saga", source=Source.FILE),
            ReadingProgress(comic_id=comic.id, last_page=3, last_read_at=datetime.now(UTC)),
        ]
    )
    session.commit()

    session.delete(library)
    session.commit()

    for table in (Comic, ComicField, ReadingProgress):
        assert session.scalar(select(func.count()).select_from(table)) == 0


def test_search_ignores_case_and_accents(session: Session) -> None:
    session.execute(text("INSERT INTO comic_search (rowid, series) VALUES (1, 'Astérix')"))
    found = session.execute(
        text("SELECT rowid FROM comic_search WHERE comic_search MATCH 'asterix'")
    ).scalars()
    assert list(found) == [1]


def test_removing_comics_removes_what_is_indexed_of_them(
    session: Session, library: Library
) -> None:
    other = Library(name="Other", type=LibraryType.COMICS, root_path="other")
    session.add(other)
    session.flush()
    comics = [comic_row(library, "a.cbz"), comic_row(library, "b.cbz"), comic_row(other, "c.cbz")]
    session.add_all(comics)
    session.flush()
    for comic in comics:
        catalog.reindex(SqliteRepositories(session), comic.id)
    session.commit()

    def indexed(table: str) -> list[int]:
        return list(session.scalars(text(f"SELECT rowid FROM {table} ORDER BY rowid")))

    session.execute(text("DELETE FROM comic WHERE id = :id"), {"id": comics[0].id})
    for table in ("comic_search", "comic_search_trigram"):
        assert indexed(table) == [comics[1].id, comics[2].id]
    # Removed by the foreign key, not by any statement of ours.
    session.execute(text("DELETE FROM library WHERE id = :id"), {"id": library.id})
    for table in ("comic_search", "comic_search_trigram"):
        assert indexed(table) == [comics[2].id]


def migrate_to(engine: Engine, revision: str) -> None:
    config = Config()
    config.set_main_option("script_location", str(db.migrations_dir()))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def test_comics_already_scanned_are_indexed_quickly(engine: Engine) -> None:
    migrate_to(engine, "0006")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing, unread_files) VALUES (1, 'L', 'comics', 'local', '', 'online', 0,"
            " 0, '{}')"
        )
        connection.exec_driver_sql(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20000)"
            " INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, file_status, added_at, series_sort)"
            " SELECT i, 1, 'file ' || i || '.cbz', 'x', 'cbz', 1, 1, 'present',"
            " '2026-01-01 00:00:00', 'old' FROM n"
        )
        connection.exec_driver_sql(
            "INSERT INTO comic_field SELECT id, 'Series', 'Sérié 進撃の巨人', 2, 0 FROM comic"
        )

    started = time.monotonic()
    upgrade(engine)

    assert time.monotonic() - started < 20
    with engine.connect() as connection:

        def scalar(query: str) -> object:
            return connection.exec_driver_sql(query).scalar()

        match = "SELECT count(*) FROM comic_search WHERE comic_search MATCH 'serie'"
        assert scalar(match) == 20000
        match = "SELECT count(*) FROM comic_search_trigram WHERE text LIKE '%巨人%'"
        assert scalar(match) == 20000
        assert scalar("SELECT series_sort FROM comic WHERE id = 7") == "serie 進撃の巨人"
        # Shown by its series, and sorted so, with the file's name to part those alike.
        assert str(scalar("SELECT title_sort FROM comic WHERE id = 7")).startswith(
            "serie 進撃の巨人\x01"
        )


def test_the_search_migration_does_not_change_with_the_code(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrate_to(engine, "0006")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing) VALUES (1, 'L', 'comics', 'local', '', 'online', 0, 0)"
        )
        connection.exec_driver_sql(
            "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, file_status, added_at)"
            " VALUES (1, 1, 'Saga 001.cbz', 'x', 'cbz', 1, 1, 'present', '2026-01-01 00:00:00')"
        )
    # What a later version of the search could look like.
    monkeypatch.setattr(search, "SEARCH_COLUMNS", (*search.SEARCH_COLUMNS, "story_arc"))
    monkeypatch.setattr(search, "_COLUMNS", {**search._COLUMNS, "story_arc": ("StoryArc",)})
    monkeypatch.setattr(search, "fold", lambda text: "changed")

    migrate_to(engine, "0007")

    with engine.connect() as connection:
        query = "SELECT count(*) FROM comic_search WHERE comic_search MATCH 'saga'"
        assert connection.exec_driver_sql(query).scalar() == 1


def fill_at_0007(engine: Engine) -> None:
    """Rows in every table that has to do with a comic or library id, with gaps in the ids."""
    migrate_to(engine, "0007")
    with engine.begin() as connection:
        for statement in [
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing, waiting_ids, approved_ids) VALUES"
            " (1, 'L', 'comics', 'local', 'l', 'online', 1, 1, '[41]', '[]'),"
            " (3, 'M', 'manga', 'local', 'm', 'offline', 0, 0, '[]', '[57]')",
            "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, page_count, fingerprint, file_status, added_at, series_sort) VALUES"
            " (2, 1, 'a.cbz', 'a', 'cbz', 1, 2, 3, 'ff', 'present', '2026-01-01', 's'),"
            " (9, 3, 'b.cbz', 'b', 'cbz', 1, 2, NULL, NULL, 'missing', '2026-01-02', NULL)",
            "INSERT INTO comic_field VALUES (2, 'Series', 'S', 2, 0), (9, 'Title', 'T', 4, 1)",
            "INSERT INTO reading_progress VALUES (2, 1, 0, '2026-01-03', 'r', 5)",
            "INSERT INTO comic_search (rowid, series) VALUES (2, 's'), (9, 't')",
            "INSERT INTO comic_search_trigram (rowid, text) VALUES (2, 'sss'), (9, 'ttt')",
            "INSERT INTO job (id, kind, payload, lane, state, attempts, done, total, message,"
            " created_at) VALUES"
            " (1, 'cover', '{\"comic_id\": 30}', 'interactive', 'done', 0, 0, 0, '', '2026-01-01'),"
            " (2, 'scan', '{\"library_id\": 8}', 'scan', 'done', 0, 0, 0, '', '2026-01-01')",
        ]:
            connection.exec_driver_sql(statement)


def snapshot(engine: Engine) -> dict[str, object]:
    with engine.connect() as connection:
        tables = ["library", "comic", "comic_field", "reading_progress", "job"]
        rows: dict[str, object] = {
            table: connection.exec_driver_sql(f"SELECT * FROM {table} ORDER BY 1, 2").all()
            for table in tables
        }
        for table in ["comic_search", "comic_search_trigram"]:
            query = f"SELECT rowid, * FROM {table} ORDER BY rowid"
            rows[table] = connection.exec_driver_sql(query).all()
        for table in ["library", "comic"]:
            inspector = inspect(connection)
            rows[f"{table} shape"] = (
                [
                    (c["name"], str(c["type"]), c["nullable"], c["default"])
                    for c in inspector.get_columns(table)
                ],
                inspector.get_indexes(table),
                inspector.get_unique_constraints(table),
                inspector.get_foreign_keys(table),
                inspector.get_pk_constraint(table)["constrained_columns"],
            )
    return rows


def without_title_keys(rows: dict[str, object]) -> dict[str, object]:
    """A later migration works the title keys out again; all else is as it was."""
    comics: list[Any] = rows["comic"]  # type: ignore[assignment]
    kept = [{k: v for k, v in row._mapping.items() if k != "title_sort"} for row in comics]
    return {**rows, "comic": kept}


def test_ids_are_never_used_again_after_the_upgrade(engine: Engine) -> None:
    fill_at_0007(engine)
    before = snapshot(engine)

    upgrade(engine)

    # A later migration adds a time to the progress; what was there is as it was.
    after = snapshot(engine)
    progress: list[tuple[object, ...]] = after["reading_progress"]  # type: ignore[assignment]
    after["reading_progress"] = [row[:6] for row in progress]
    # A later migration marks libraries as just moved; what was there is as it was.
    library: list[Any] = after["library"]  # type: ignore[assignment]
    after["library"] = [row[:-1] for row in library]
    shape: tuple[Any, ...] = after["library shape"]  # type: ignore[assignment]
    after["library shape"] = (shape[0][:-1], *shape[1:])
    assert without_title_keys(after) == without_title_keys(before)
    with engine.begin() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        add_library = (
            "INSERT INTO library (name, type, location, root_path, status, writable,"
            " pending_missing) VALUES ('N', 'comics', 'local', 'n', 'online', 0, 0) RETURNING id"
        )
        add_comic = (
            "INSERT INTO comic (library_id, relative_path, disk_path, format, size, mtime_ns,"
            " file_status, added_at) VALUES (1, 'n.cbz', 'n', 'cbz', 1, 1, 'present',"
            " '2026-01-01') RETURNING id"
        )
        # Above every id ever seen, in a row, a job or a list of comics waiting.
        assert connection.exec_driver_sql(add_library).scalar() == 9
        first = connection.exec_driver_sql(add_comic).scalar_one()
        assert first == 58
        # The trigger and the cascades still work.
        connection.exec_driver_sql("DELETE FROM comic WHERE id = 2")
        connection.exec_driver_sql("DELETE FROM library WHERE id = 3")
        for table in ("comic_field", "reading_progress"):
            assert connection.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0
        for table in ("comic_search", "comic_search_trigram"):
            assert connection.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0
        connection.exec_driver_sql(f"DELETE FROM comic WHERE id = {first}")
        add_comic = add_comic.replace("'n.cbz'", "'o.cbz'")
        assert connection.exec_driver_sql(add_comic).scalar() == first + 1


def test_an_empty_database_gets_ids_from_one(engine: Engine) -> None:
    upgrade(engine)
    with engine.connect() as connection:
        query = "SELECT count(*) FROM sqlite_sequence WHERE seq != 0"
        assert connection.exec_driver_sql(query).scalar() == 0


def test_a_failure_after_the_tables_are_rebuilt_changes_nothing(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fill_at_0007(engine)
    before = snapshot(engine)
    add_migration(monkeypatch, tmp_path, '    op.execute("SELECT * FROM no_such_table")\n')

    with pytest.raises(OperationalError):
        upgrade(engine)

    assert snapshot(engine) == before
    with engine.connect() as connection:
        schema = connection.exec_driver_sql("SELECT sql FROM sqlite_master").scalars().all()
        assert not any("AUTOINCREMENT" in (sql or "") for sql in schema)


def test_progress_already_saved_is_given_the_time_it_was_last_read(engine: Engine) -> None:
    """From a database as the version before this column made it."""
    # Empty on the way there, as this is not how an upgrade turns foreign keys off.
    migrate_to(engine, "0008")
    with engine.begin() as connection:
        for statement in [
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing) VALUES (1, 'L', 'comics', 'local', '', 'online', 0, 0)",
            "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, page_count, file_status, added_at) VALUES"
            " (2, 1, 'a.cbz', 'a', 'cbz', 1, 2, 9, 'present', '2026-01-01'),"
            " (3, 1, 'b.cbz', 'b', 'cbz', 1, 2, 9, 'missing', '2026-01-02')",
            "INSERT INTO reading_progress VALUES"
            " (2, 4, 0, '2026-02-03 04:05:06.000007', 'tab', 12),"
            " (3, 0, 1, '2026-03-04 05:06:07.000000', NULL, NULL)",
        ]:
            connection.exec_driver_sql(statement)
    before = snapshot(engine)

    upgrade(engine)

    after = snapshot(engine)
    assert after.pop("reading_progress") == [
        (2, 4, 0, "2026-02-03 04:05:06.000007", "tab", 12, "2026-02-03 04:05:06.000007", 0),
        (3, 0, 1, "2026-03-04 05:06:07.000000", None, None, "2026-03-04 05:06:07.000000", 0),
    ]
    del before["reading_progress"]
    # A later migration marks libraries as just moved; what was there is as it was.
    library: list[Any] = after["library"]  # type: ignore[assignment]
    after["library"] = [row[:-1] for row in library]
    shape: tuple[Any, ...] = after["library shape"]  # type: ignore[assignment]
    after["library shape"] = (shape[0][:-1], *shape[1:])
    assert without_title_keys(after) == without_title_keys(before)


def test_each_comic_already_finished_is_given_one_read(engine: Engine) -> None:
    migrate_to(engine, "0008")
    with engine.begin() as connection:
        for statement in [
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing) VALUES (1, 'L', 'comics', 'local', '', 'online', 0, 0)",
            "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, page_count, file_status, added_at) VALUES"
            " (2, 1, 'a.cbz', 'a', 'cbz', 1, 2, 9, 'present', '2026-01-01'),"
            " (3, 1, 'b.cbz', 'b', 'cbz', 1, 2, 9, 'missing', '2026-01-02'),"
            " (4, 1, 'c.cbz', 'c', 'cbz', 1, 2, 9, 'present', '2026-01-02')",
            "INSERT INTO reading_progress VALUES"
            " (2, 8, 1, '2026-02-03 04:05:06.000007', 'tab', 12),"
            " (3, 0, 1, '2026-03-04 05:06:07.000000', NULL, NULL),"
            " (4, 5, 0, '2026-03-05 05:06:07.000000', 'tab', 3)",
        ]:
            connection.exec_driver_sql(statement)

    upgrade(engine)

    with engine.connect() as connection:
        reads = connection.exec_driver_sql(
            "SELECT comic_id, read_at, reading FROM comic_read ORDER BY comic_id"
        ).all()
        again = connection.exec_driver_sql("SELECT again FROM reading_progress").scalars().all()
    assert reads == [
        (2, "2026-02-03 04:05:06.000007", "tab"),
        (3, "2026-03-04 05:06:07.000000", None),
    ]
    assert again == [0, 0, 0]


def add_migration(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> None:
    """Gives upgrade() a copy of the migrations with one more revision at the end."""
    copy = tmp_path / "migrations"
    shutil.copytree(db.migrations_dir(), copy, ignore=shutil.ignore_patterns("__pycache__"))
    (copy / "versions" / "9999_test.py").write_text(
        "import sqlalchemy as sa\n"
        "from alembic import op\n"
        'revision = "9999"\n'
        'down_revision = "0014"\n'
        "branch_labels = depends_on = None\n"
        f"def upgrade():\n{body}"
    )
    monkeypatch.setattr(db, "migrations_dir", lambda: copy)


def test_rebuilding_a_table_keeps_the_rows_that_point_at_it(
    session: Session,
    library: Library,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    comic = comic_row(library, "a.cbz")
    session.add(comic)
    session.flush()
    session.add(ComicField(comic_id=comic.id, name="Series", value="Saga", source=Source.USER))
    session.commit()
    session.close()

    add_migration(
        monkeypatch,
        tmp_path,
        '    with op.batch_alter_table("comic", recreate="always") as batch:\n'
        '        batch.add_column(sa.Column("note", sa.String()))\n',
    )
    upgrade(engine)

    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT count(*) FROM comic_field").scalar() == 1
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


@pytest.mark.parametrize(
    "body, error",
    [
        (
            '    op.create_table("half_done", sa.Column("id", sa.Integer()))\n'
            '    op.execute("SELECT * FROM no_such_table")\n',
            OperationalError,
        ),
        (
            '    op.create_table("half_done", sa.Column("id", sa.Integer()))\n'
            '    op.execute("INSERT INTO job_item (job_id, item, reason)'
            " VALUES (99, 'a', 'b')\")\n",
            RuntimeError,
        ),
    ],
    ids=["failed statement", "broken reference"],
)
def test_a_failed_upgrade_changes_nothing(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    body: str,
    error: type[Exception],
) -> None:
    upgrade(engine)
    add_migration(monkeypatch, tmp_path, body)

    with pytest.raises(error):
        upgrade(engine)

    assert "half_done" not in inspect(engine).get_table_names()
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0014"
        assert c.exec_driver_sql("SELECT count(*) FROM job_item").scalar() == 0


def test_libraries_from_before_have_not_just_moved(engine: Engine) -> None:
    migrate_to(engine, "0013")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing, unread_files) VALUES (1, 'L', 'comics', 'local', '', 'online', 0,"
            " 0, '{}')"
        )

    upgrade(engine)

    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT just_moved FROM library").scalar() == 0


def test_failed_statements_do_not_report_their_values(session: Session) -> None:
    session.add_all(
        [Admin(username="a", password_hash="x"), Admin(username="a", password_hash="y")]
    )

    with pytest.raises(IntegrityError) as failure:
        session.commit()

    assert "parameters hidden" in str(failure.value)


def test_the_ids_migration_writes_the_sequence_with_bound_parameters(engine: Engine) -> None:
    fill_at_0007(engine)
    statements: list[str] = []

    def record(conn: object, cursor: object, statement: str, *rest: object) -> None:
        if "sqlite_sequence" in statement:
            statements.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        upgrade(engine)
    finally:
        event.remove(Engine, "before_cursor_execute", record)

    assert statements
    for statement in statements:
        assert "?" in statement
        assert "'comic'" not in statement and "'library'" not in statement


def library_of_revision(engine: Engine, revision: str) -> None:
    migrate_to(engine, revision)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO library (id, name, type, location, root_path, status, writable,"
            " pending_missing) VALUES (1, 'L', 'comics', 'local', '', 'online', 0, 0)"
        )


# A database made while 0011 still held the rules has keys of its first ones.
@pytest.mark.parametrize("revision", ["0010", "0011"])
def test_the_title_keys_are_worked_out_again(engine: Engine, revision: str) -> None:
    library_of_revision(engine, revision)
    comics: list[tuple[str, str, dict[str, str]]] = [
        ("z1.cbz", "present", {"Title": "Part 10", "Series": "Zed"}),
        ("z2.cbz", "present", {"Series": "Ängel 2", "Volume": "1", "Number": "1½"}),
        ("z3.cbz", "missing", {"Series": "Ängel 2", "Number": "-1"}),
        ("/4/dir/Name 3.cbz", "missing", {"Number": "3"}),
        ("A folder v1.5", "unreadable", {}),
        ("b.cbz", "present", {"Series": "Saga", "Number": "Annual 1"}),
        ("a.cbz", "present", {"Series": "Saga", "Number": "Annual 2"}),
        ("c.cbz", "present", {"Series": "Saga", "Volume": "Book 1", "Number": "1B"}),
        ("d.cbz", "present", {"Series": "Saga", "Volume": "Annual 2", "Number": "1"}),
        ("same.cbz", "present", {}),
        ("same.pdf", "present", {}),
    ]
    with engine.begin() as connection:
        for comic_id, (path, status, fields) in enumerate(comics, 1):
            connection.exec_driver_sql(
                "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
                " mtime_ns, file_status, added_at, series_sort, volume_sort, number_sort,"
                " title_sort) VALUES (?, 1, ?, 'x', 'cbz', 1, 1, ?, '2026-01-01 00:00:00',"
                " 'kept', 7, 8, 'old')",
                (comic_id, path, status),
            )
            for name, value in fields.items():
                connection.exec_driver_sql(
                    "INSERT INTO comic_field VALUES (?, ?, ?, 2, 0)", (comic_id, name, value)
                )
    others = (
        "SELECT id, relative_path, file_status, series_sort, volume_sort, number_sort"
        " FROM comic ORDER BY id"
    )
    with engine.connect() as connection:
        before = connection.exec_driver_sql(others).all()

    upgrade(engine)

    with engine.connect() as connection:
        keys = connection.exec_driver_sql("SELECT title_sort FROM comic ORDER BY id").scalars()
        # As a scan would write them now.
        assert list(keys) == [sort_keys(fields, path)[3] for path, _, fields in comics]
        assert connection.exec_driver_sql(others).all() == before


def test_the_title_migration_does_not_change_with_the_code(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    library_of_revision(engine, "0010")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, file_status, added_at)"
            " VALUES (1, 1, 'Saga 001.cbz', 'x', 'cbz', 1, 1, 'present', '2026-01-01 00:00:00')"
        )
    monkeypatch.setattr(search, "fold", lambda text: "changed")

    upgrade(engine)

    with engine.connect() as connection:
        query = "SELECT title_sort FROM comic"
        assert connection.exec_driver_sql(query).scalar() == (
            "saga 0000000001\x01saga 0000000001.cbz"
        )


def test_title_keys_of_a_large_library_are_worked_out_quickly(engine: Engine) -> None:
    library_of_revision(engine, "0010")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20000)"
            " INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
            " mtime_ns, file_status, added_at)"
            " SELECT i, 1, 'file ' || i || '.cbz', 'x', 'cbz', 1, 1, 'present',"
            " '2026-01-01 00:00:00' FROM n"
        )
        for name, value in (("Series", "'Sérié 進撃の巨人'"), ("Volume", "'2'"), ("Number", "id")):
            connection.exec_driver_sql(
                f"INSERT INTO comic_field SELECT id, '{name}', {value}, 2, 0 FROM comic"
            )

    started = time.monotonic()
    upgrade(engine)

    print(f"20,000 title keys: {time.monotonic() - started:.2f} s")
    assert time.monotonic() - started < 20


def test_only_names_the_new_rule_may_change_are_marked_to_be_read_again(engine: Engine) -> None:
    library_of_revision(engine, "0012")
    paths = [
        "Kaiju No. 8 - 12巻/c001.cbz",
        # The placeholder path of a comic whose own went to another.
        "/2/Kaiju No. 8 - 12巻/c002.cbz",
        "Saga 001.cbz",
    ]
    with engine.begin() as connection:
        for comic_id, path in enumerate(paths, 1):
            connection.exec_driver_sql(
                "INSERT INTO comic (id, library_id, relative_path, disk_path, format, size,"
                " mtime_ns, file_status, added_at, filename_type)"
                " VALUES (?, 1, ?, 'x', 'cbz', 1, 1, 'present', '2026-01-01 00:00:00', 'manga')",
                (comic_id, path),
            )
            connection.exec_driver_sql(
                "INSERT INTO comic_field VALUES (?, 'Series', 'Kaiju No.', 1, 0)", (comic_id,)
            )
        connection.exec_driver_sql(
            "INSERT INTO reading_progress (comic_id, last_page, finished, last_read_at, again)"
            " VALUES (1, 2, 0, '2026-02-03 04:05:06.000007', 0)"
        )

    def types_and_the_rest() -> tuple[list[str | None], dict[str, object]]:
        rows = snapshot(engine)
        comics: list[Any] = rows["comic"]  # type: ignore[assignment]
        kept = [dict(row._mapping) for row in comics]
        return [comic.pop("filename_type") for comic in kept], {**rows, "comic": kept}

    _, before = types_and_the_rest()

    # Not to the newest, so that later migrations don't break this.
    migrate_to(engine, "0013")

    types, after = types_and_the_rest()
    assert types == [None, None, "manga"]
    assert after == before
