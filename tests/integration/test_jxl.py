"""JPEG XL pages, decoded by ``djxl``. The files in ``tests/data`` were made once with ``cjxl``."""

# The fixtures imported below are used by naming them as parameters.
# ruff: noqa: F811

import http.client
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from functools import partial
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from sqlalchemy import select

# The fixtures and helpers of the image tests.
from test_images import (  # noqa: F401
    Scanned,
    admin_client,
    age_note,
    app,
    assert_placeholder,
    cover_url,
    decoded,
    error_of,
    folder,
    queue,
    run_cover_job,
    scan,
    service,
    settings,
    url,
)

from archive_support import DATA, require_djxl
from factories import make_cbz
from tankobox.application import cover_job
from tankobox.application.images import ImageService
from tankobox.application.jobs import JobContext, JobStopped, Lane
from tankobox.application.ports.comics import (
    AbortedError,
    DecoderStoppedError,
    MissingToolError,
    UnpackTimeoutError,
    UnreadableComic,
)
from tankobox.application.scanning import scan_library
from tankobox.config import Settings
from tankobox.domain import image_rules
from tankobox.domain.comic import LibraryType
from tankobox.infrastructure import archives, image_drawing, jxl
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.comicinfo import parse_comicinfo
from tankobox.infrastructure.image_drawing import CoverFiles, PillowDrawing, cover_path, make_cover
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.tables import Comic, Library
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

PAGE = (DATA / "page.jxl").read_bytes()  # 900x1400
ROTATED = (DATA / "rotated.jxl").read_bytes()  # stored 100x150, shown 150x100
ANIMATED = (DATA / "animated.jxl").read_bytes()  # 100x150, two frames
FRAMES = (DATA / "frames.jxl").read_bytes()  # 200x200, ninety frames
LAYERS = (DATA / "layers.jxl").read_bytes()  # 2000x2000, a still of five layers

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="limits are set with prlimit")


def jxl_comic(folder: Path, scan: Scanned, data: bytes, name: str = "j.cbz") -> Comic:
    make_cbz(folder / name, files=[("p1.jxl", data)])
    return scan()[name]


def script(path: Path, body: str) -> str:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)
    return str(path)


def fake_tools(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, djxl: str, size: str = "900x1400"
) -> None:
    """Stands in for both programs, so that what is done with them can be tested anywhere."""
    info = script(tmp_path / "fake-jxlinfo", f"echo 'JPEG XL image, {size}, lossless, 8-bit RGB'")
    monkeypatch.setattr(jxl, "JXLINFO", info)
    monkeypatch.setattr(jxl, "DJXL", script(tmp_path / "fake-djxl", djxl))


# With the real programs


def test_a_jxl_page_is_served_in_a_format_browsers_show(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    require_djxl()
    comic = jxl_comic(folder, scan, PAGE)

    whole = admin_client.get(url(comic, 0, v=comic.fingerprint))
    narrow = admin_client.get(url(comic, 0, width=800))
    sizes = admin_client.get(f"/api/comics/{comic.id}/pages").json()

    assert whole.headers["content-type"] == "image/webp"
    assert decoded(whole.content).size == (900, 1400)
    assert decoded(whole.content).convert("RGB").getpixel((5, 5)) == (30, 90, 200)
    assert "immutable" in whole.headers["cache-control"]
    assert narrow.headers["content-type"] == "image/jpeg"
    assert decoded(narrow.content).size == (800, 1244)
    assert sizes == [{"index": 0, "width": 900, "height": 1400}]


def test_a_rotated_jxl_is_turned_once(
    admin_client: TestClient, folder: Path, scan: Scanned, settings
) -> None:
    require_djxl()
    comic = jxl_comic(folder, scan, ROTATED)

    page = admin_client.get(url(comic, 0))
    sizes = admin_client.get(f"/api/comics/{comic.id}/pages").json()

    assert decoded(page.content).size == (150, 100)
    assert (sizes[0]["width"], sizes[0]["height"]) == (150, 100)
    with Image.open(cover_path(settings.config_dir, comic.fingerprint)) as cover:
        assert cover.size == (150, 100)


@pytest.mark.parametrize(
    "data", [ANIMATED, FRAMES, LAYERS], ids=["two frames", "ninety frames", "five layers"]
)
def test_an_animated_jxl_is_never_decoded(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    data: bytes,
) -> None:
    require_djxl()
    ran = tmp_path / "ran"
    monkeypatch.setattr(jxl, "DJXL", script(tmp_path / "fake-djxl", f"touch '{ran}'"))
    comic = jxl_comic(folder, scan, data)

    with caplog.at_level(logging.INFO):
        assert_placeholder(admin_client.get(url(comic, 0)))
        assert_placeholder(admin_client.get(url(comic, 0, width=800)))

    assert not ran.exists()
    assert any("animated or layered" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize(
    "told",
    [
        "JPEG XL animation, 9x9, lossless, 8-bit RGB",
        "JPEG XL image, 9x9, lossless, 8-bit RGB\nAnimation length: 0.2 seconds",
        "JPEG XL picture, 9x9",
        "JPEG XL image, 9x9, lossless, 8-bit RGB\\nlayer: full image size",
        "",
    ],
    ids=["animation", "says both", "other words", "layers", "nothing"],
)
def test_what_is_not_shown_to_be_a_still_image_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, told: str
) -> None:
    ran = tmp_path / "ran"
    fake_tools(monkeypatch, tmp_path, f"touch '{ran}'")
    info = script(tmp_path / "info", f"printf '%b\\n' '{told}'")
    monkeypatch.setattr(jxl, "JXLINFO", info)

    with pytest.raises(UnreadableComic):
        jxl.Jxl().to_png(PAGE, 40_000_000)

    assert not ran.exists()


@pytest.mark.parametrize(
    "data",
    [PAGE[:40], PAGE[:-10], b"\xff\x0a" + b"\xff" * 20, b"\xff\x0a"],
    ids=["header", "cut-off", "junk", "empty"],
)
def test_a_damaged_jxl_is_a_placeholder(
    admin_client: TestClient, folder: Path, scan: Scanned, data: bytes
) -> None:
    require_djxl()
    comic = jxl_comic(folder, scan, data)

    assert_placeholder(admin_client.get(url(comic, 0)))
    assert_placeholder(admin_client.get(url(comic, 0, width=800)))


def test_a_jxl_over_the_limit_is_never_decoded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ran = tmp_path / "ran"
    fake_tools(monkeypatch, tmp_path, f"touch '{ran}'", size="20000x20000")

    with pytest.raises(UnreadableComic):
        jxl.Jxl().to_png(PAGE, image_rules.MAX_CONVERT_PIXELS)

    assert not ran.exists()


# Without them, or with ones that misbehave


def test_without_djxl_a_jxl_page_is_a_placeholder_and_the_log_says_why(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(jxl, "JXLINFO", "no-such-jxlinfo")
    monkeypatch.setattr(jxl, "DJXL", "no-such-djxl")
    monkeypatch.setattr(image_drawing, "_missing_logged", False)
    comic = jxl_comic(folder, scan, PAGE)

    with caplog.at_level(logging.WARNING):
        assert_placeholder(admin_client.get(url(comic, 0)))
        assert_placeholder(admin_client.get(url(comic, 0, width=800)))

    said = [r for r in caplog.records if "JPEG XL" in r.getMessage()]
    assert len([r for r in said if r.name == "tankobox.infrastructure.image_drawing"]) == 1
    cover = admin_client.get(cover_url(comic))
    assert cover.status_code == 202
    run_cover_job(scan)
    assert error_of(admin_client.get(cover_url(comic))) == (503, "tool_missing")
    with pytest.raises(MissingToolError):
        jxl.Jxl().header(PAGE)


def test_a_cover_is_not_turned_again_by_what_djxl_notes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A PNG that says, as some versions of djxl do, how the JPEG XL was turned.
    turned = "\nexif\n      32\n4578696600004d4d002a00000008000101120003000000010006000000000000\n"
    notes = PngImagePlugin.PngInfo()
    notes.add_text("Raw profile type exif", turned, zip=True)
    output = tmp_path / "output.png"
    Image.new("RGB", (150, 100), "red").save(output, pnginfo=notes)
    fake_tools(monkeypatch, tmp_path, f"for last; do :; done; cp '{output}' \"$last\"")

    with open_comic(make_cbz(tmp_path / "x.cbz", files=[("p1.jxl", PAGE)])) as comic:
        cover = make_cover(comic)

    with Image.open(BytesIO(cover)) as drawn:
        assert drawn.size == (150, 100)


def test_a_djxl_that_takes_too_long_is_killed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_tools(monkeypatch, tmp_path, "exec sleep 30")
    monkeypatch.setattr(jxl, "TIMEOUT", 0.5)
    before = time.monotonic()

    with pytest.raises(UnpackTimeoutError):
        jxl.Jxl().to_png(PAGE, 40_000_000)

    assert time.monotonic() - before < 10


def test_closing_kills_a_running_djxl(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    service: ImageService,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = tmp_path / "started"
    fake_tools(monkeypatch, tmp_path, "exit 1")
    comic = jxl_comic(folder, scan, PAGE)
    fake_tools(monkeypatch, tmp_path, f"touch '{started}'\nexec sleep 30")

    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(admin_client.get, url(comic, 0))
        while not started.exists():
            time.sleep(0.01)
        before = time.monotonic()
        service.close()
        assert time.monotonic() - before < 10
        assert error_of(waiting.result(10)) == (503, "shutting_down")
    assert not [t for t in threading.enumerate() if t.name.startswith(("unpack", "image"))]


def test_nothing_is_started_after_an_abort() -> None:
    tool = jxl.Jxl()
    tool.abort()

    with pytest.raises(AbortedError):
        tool.header(PAGE)


def test_output_over_the_cap_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_tools(monkeypatch, tmp_path, 'for last; do :; done; head -c 5000 /dev/zero > "$last"')
    monkeypatch.setattr(jxl, "MAX_OUTPUT_BYTES", 1000)

    with pytest.raises(UnreadableComic):
        jxl.Jxl().to_png(PAGE, 40_000_000)


@linux_only
def test_the_programs_run_with_limited_memory_and_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = tmp_path / "limits"
    fake_tools(monkeypatch, tmp_path, f"cat /proc/self/limits > '{seen}'; exit 1")

    with pytest.raises(UnreadableComic):
        jxl.Jxl().to_png(PAGE, 40_000_000)

    limits = {line[:25].strip(): line[25:].split()[0] for line in seen.read_text().splitlines()[1:]}
    assert limits["Max address space"] == str(jxl.MEMORY_BYTES)
    assert limits["Max file size"] == str(jxl.MAX_OUTPUT_BYTES)


def test_no_temporary_file_is_left(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(temporary))
    fake_tools(monkeypatch, tmp_path, "exit 1")

    with pytest.raises(UnreadableComic):
        jxl.Jxl().to_png(PAGE, 40_000_000)

    assert list(temporary.iterdir()) == []


# One decoder at a time


def test_only_one_djxl_runs_at_a_time(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    lock, overlap = tmp_path / "lock", tmp_path / "overlap"
    fake_tools(
        monkeypatch,
        tmp_path,
        f"mkdir '{lock}' 2>/dev/null || touch '{overlap}'; sleep 0.3; rmdir '{lock}'; exit 1",
    )

    def decode(_: int) -> None:
        with pytest.raises(UnreadableComic):
            jxl.Jxl().to_png(PAGE, 40_000_000)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(decode, range(3)))

    assert not overlap.exists()


@pytest.mark.parametrize("how", ["stopped", "aborted"])
def test_waiting_for_the_decoder_can_be_stopped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, how: str
) -> None:
    started = tmp_path / "started"
    fake_tools(monkeypatch, tmp_path, f"touch '{started}'\nexec sleep 30")
    stop = threading.Event()
    first, second = jxl.Jxl(), jxl.Jxl(stop.is_set)

    with ThreadPoolExecutor(2) as pool:
        running = pool.submit(first.to_png, PAGE, 40_000_000)
        while not started.exists():
            time.sleep(0.01)
        waiting = pool.submit(second.to_png, PAGE, 40_000_000)
        time.sleep(0.3)
        assert not waiting.done()
        if how == "stopped":
            stop.set()
        else:
            second.abort()
        with pytest.raises(AbortedError):
            waiting.result(5)
        first.abort()
        with pytest.raises(AbortedError):
            running.result(5)


def test_a_running_djxl_is_killed_when_its_caller_stops(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_tools(monkeypatch, tmp_path, "exec sleep 30")
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    before = time.monotonic()

    with pytest.raises(AbortedError):
        jxl.Jxl(stop.is_set).to_png(PAGE, 40_000_000)

    assert time.monotonic() - before < 10


def test_jxl_pages_waiting_do_not_hold_up_other_drawing(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    service: ImageService,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tools(monkeypatch, tmp_path, "exit 1")
    make_cbz(folder / "j.cbz", files=[(f"p{n}.jxl", PAGE) for n in range(6)])
    make_cbz(folder / "plain.cbz", pages=1, size=(900, 100))
    comics = scan()
    started = tmp_path / "started"
    fake_tools(monkeypatch, tmp_path, f"touch '{started}'\nexec sleep 30")

    with ThreadPoolExecutor(7) as pool:
        held = [pool.submit(admin_client.get, url(comics["j.cbz"], n)) for n in range(6)]
        while not started.exists():
            time.sleep(0.01)
        time.sleep(0.5)
        try:
            plain = pool.submit(admin_client.get, url(comics["plain.cbz"], 0, width=800))
            assert plain.result(10).status_code == 200
        finally:
            service.close()
        assert {r.result(10).status_code for r in held} == {503}


def test_a_cancelled_scan_does_not_wait_for_the_decoder(
    folder: Path, scan: Scanned, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = tmp_path / "started"
    fake_tools(monkeypatch, tmp_path, f"touch '{started}'\nexec sleep 30")
    # Read first, so that the scan is under way and waiting on the others when it is stopped.
    make_cbz(folder / "a.cbz", pages=1)
    for name in ("b", "c", "d"):
        make_cbz(folder / f"{name}.cbz", files=[("p1.jxl", PAGE)])
    with scan.sessions() as session:
        session.add(Library(name="Comics", type=LibraryType.COMICS, root_path="comics"))
        session.commit()
        library_id = session.scalar(select(Library.id))
    scan.queue.enqueue("scan", {"library_id": library_id}, Lane.SCAN)
    job = scan.queue.claim(Lane.SCAN, "test")
    assert job is not None
    stopping = threading.Event()
    before = time.monotonic()

    def cancel() -> None:
        while not started.exists() and time.monotonic() - before < 5:
            time.sleep(0.01)
        time.sleep(0.3)
        stopping.set()

    threading.Thread(target=cancel).start()

    with pytest.raises(JobStopped):
        scan_library(
            JobContext(scan.queue, job, stopping),
            job.payload,
            uow=SqliteUnitOfWork(scan.sessions),
            covers=CoverFiles(scan.settings.config_dir),
            drawing=PillowDrawing(jxl.Jxl()),
            open_comic=archives.open_comic,
            parse_comicinfo=parse_comicinfo,
            storages=partial(storage_for, libraries_dir=scan.settings.libraries_dir),
        )

    assert time.monotonic() - before < 10


# A decoder that was stopped from outside, or had no room


def killing(signal_name: str) -> str:
    return f"kill -{signal_name} $$"


@pytest.mark.parametrize("name", ["KILL", "TERM"])
def test_a_djxl_killed_from_outside_says_nothing_about_the_comic(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    fake_tools(monkeypatch, tmp_path, killing(name))

    with pytest.raises(DecoderStoppedError):
        jxl.Jxl().to_png(PAGE, 40_000_000)


@pytest.mark.parametrize("name", ["SEGV", "ABRT", "XFSZ", "XCPU"])
def test_a_djxl_that_the_file_brings_down_marks_it_unreadable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    fake_tools(monkeypatch, tmp_path, killing(name))

    with pytest.raises(UnreadableComic):
        jxl.Jxl().to_png(PAGE, 40_000_000)


@pytest.mark.parametrize("when", ["before", "during"])
def test_a_full_temporary_disk_says_nothing_about_the_comic(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, when: str
) -> None:
    ran = tmp_path / "ran"
    fake_tools(monkeypatch, tmp_path, f"touch '{ran}'; exit 1")
    real = shutil.disk_usage

    def usage(path: str) -> object:
        full = when == "before" or ran.exists()
        return real(path)._replace(free=0) if full else real(path)

    monkeypatch.setattr(shutil, "disk_usage", usage)

    with pytest.raises(DecoderStoppedError):
        jxl.Jxl().to_png(PAGE, 40_000_000)

    assert ran.exists() == (when == "during")


def test_a_cover_whose_decoder_keeps_being_killed_is_given_up_in_the_end(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tools(monkeypatch, tmp_path, killing("KILL"))
    comic = jxl_comic(folder, scan, PAGE)

    for attempt in range(cover_job.MAX_DECODER_TRIES):
        assert admin_client.get(cover_url(comic)).status_code == 202, attempt
        run_cover_job(scan)
        if attempt < cover_job.MAX_DECODER_TRIES - 1:
            assert error_of(admin_client.get(cover_url(comic))) == (503, "cover_failed")
            age_note(scan, comic, 4000)

    age_note(scan, comic, 100_000)
    assert_placeholder(admin_client.get(cover_url(comic)))


def test_the_decoder_version_is_part_of_what_a_cover_note_names_and_is_read_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked = tmp_path / "asked"
    fake_tools(monkeypatch, tmp_path, f"echo x >> '{asked}'; echo 'djxl v9.8.7 [TEST]'")
    jxl._told_version.cache_clear()
    try:
        assert "9.8.7" in image_drawing.decoder()
        assert "9.8.7" in image_drawing.decoder()
        assert asked.read_text() == "x\n"
    finally:
        jxl._told_version.cache_clear()


def test_a_version_djxl_did_not_tell_is_asked_for_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ready = tmp_path / "ready"
    fake_tools(monkeypatch, tmp_path, f"test -e '{ready}' && echo 'djxl v9.8.7 [TEST]'")
    jxl._told_version.cache_clear()
    try:
        assert jxl.version() == "unknown"
        ready.touch()
        assert jxl.version() == "9.8.7"
    finally:
        jxl._told_version.cache_clear()


# The server as a whole

SERVE = """
import sys
from pathlib import Path
from tankobox.config import Settings
from tankobox.infrastructure import jxl
from tankobox.web.app import run

jxl.JXLINFO, jxl.DJXL = sys.argv[4], sys.argv[5]
settings = Settings(
    config_dir=Path(sys.argv[1]), libraries_dir=Path(sys.argv[2]), port=int(sys.argv[3])
)
run(settings, host="127.0.0.1")
"""


def test_the_server_stops_soon_while_a_request_waits_on_a_hung_program(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tools(monkeypatch, tmp_path, "exit 1")
    comic = jxl_comic(folder, scan, PAGE)
    started = tmp_path / "started"
    fake_tools(monkeypatch, tmp_path, f"echo $$ > '{started}'\nexec sleep 45")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    token = admin_client.cookies["tankobox_session"]
    arguments = [settings.config_dir, settings.libraries_dir, port, jxl.JXLINFO, jxl.DJXL]
    server = subprocess.Popen([sys.executable, "-c", SERVE, *map(str, arguments)])
    address = f"http://127.0.0.1:{port}"

    def ask() -> None:
        request = urllib.request.Request(
            address + url(comic, 0), headers={"Cookie": f"tankobox_session={token}"}
        )
        # Whether it is answered or cut off is all the same here.
        try:
            urllib.request.urlopen(request, timeout=60).read()
        except urllib.error.HTTPError as answer:
            answer.close()
        except OSError, http.client.HTTPException:
            pass

    try:
        until = time.monotonic() + 20
        while True:
            # Any answer will do, and with no worker running it is not a good one.
            with suppress(urllib.error.URLError):
                try:
                    urllib.request.urlopen(address + "/api/health", timeout=1).close()
                except urllib.error.HTTPError as answer:
                    answer.close()
                break
            assert time.monotonic() < until
            time.sleep(0.05)
        waiting = threading.Thread(target=ask)
        waiting.start()
        while not started.exists() or not started.read_text().strip():
            assert time.monotonic() < until
            time.sleep(0.05)
        before = time.monotonic()
        server.send_signal(signal.SIGTERM)
        server.wait(40)
        took = time.monotonic() - before
        waiting.join(10)
    finally:
        server.kill()
        server.wait()

    # Docker gives a container ten seconds before it kills it.
    assert took < 8
    with pytest.raises(ProcessLookupError):
        os.kill(int(started.read_text()), 0)
