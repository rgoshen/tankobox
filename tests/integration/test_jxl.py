"""JPEG XL pages, decoded by ``djxl``. The files in ``tests/data`` were made once with ``cjxl``."""

# The fixtures imported below are used by naming them as parameters.
# ruff: noqa: F811

import http.client
import logging
import os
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
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

# The fixtures and helpers of the image tests.
from test_images import (  # noqa: F401
    Scanned,
    admin_client,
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
from tankobox.application import image_drawing
from tankobox.application.image_drawing import cover_path, make_cover
from tankobox.application.images import ImageService
from tankobox.config import Settings
from tankobox.infrastructure import jxl
from tankobox.infrastructure.archives import (
    AbortedError,
    MissingToolError,
    UnpackTimeoutError,
    UnreadableComic,
    open_comic,
)
from tankobox.infrastructure.tables import Comic

PAGE = (DATA / "page.jxl").read_bytes()  # 900x1400
ROTATED = (DATA / "rotated.jxl").read_bytes()  # stored 100x150, shown 150x100
ANIMATED = (DATA / "animated.jxl").read_bytes()  # 100x150, two frames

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


def test_an_animated_jxl_keeps_its_frames(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    require_djxl()
    comic = jxl_comic(folder, scan, ANIMATED)

    response = admin_client.get(url(comic, 0, width=800))

    assert response.headers["content-type"] == "image/png"
    assert Image.open(BytesIO(response.content)).is_animated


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
        jxl.Jxl().to_png(PAGE, image_drawing.MAX_CONVERT_PIXELS)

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
    assert len([r for r in said if r.name == image_drawing.__name__]) == 1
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
