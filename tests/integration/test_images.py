import errno
import json
import os
import shutil
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import OperationalError

from archive_support import DATA, MAKERS, RAR_MAKERS, require_unar
from factories import comic_files, make_cb7, make_cbz, make_folder, make_pdf, page_image
from tankobox.application import images
from tankobox.application.cover_job import make_missing_cover
from tankobox.application.images import ImageService
from tankobox.application.jobs import JobContext, JobQueue, Lane
from tankobox.application.ports.comics import Limits, MissingToolError, ToolError, UnreadableComic
from tankobox.application.ports.unit_of_work import DatabaseFull
from tankobox.application.scanning import scan_library
from tankobox.config import Settings
from tankobox.domain import image_rules
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType
from tankobox.infrastructure import archives, image_drawing
from tankobox.infrastructure.archives import rar
from tankobox.infrastructure.archives.folder import FolderReader
from tankobox.infrastructure.archives.rar import RarReader
from tankobox.infrastructure.archives.zip import ZipReader
from tankobox.infrastructure.comicinfo import parse_comicinfo
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.image_drawing import CoverFiles, PillowDrawing, cover_path
from tankobox.infrastructure.jxl import Jxl
from tankobox.infrastructure.page_cache import PageCache
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.tables import Comic, Job, Library
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork
from tankobox.web.app import create_app

IMMUTABLE = "private, max-age=31536000, immutable"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "libraries" / "comics").mkdir(parents=True)
    # Where the ``engine`` fixture keeps its database.
    return Settings(config_dir=tmp_path, libraries_dir=tmp_path / "libraries")


@pytest.fixture
def folder(settings: Settings) -> Path:
    return settings.libraries_dir / "comics"


@pytest.fixture
def app(engine: Engine, settings: Settings) -> FastAPI:
    upgrade(engine)
    return create_app(settings)


@pytest.fixture
def admin_client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        auth = app.state.auth
        token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
        client.cookies.set("tankobox_session", token)
        yield client


@pytest.fixture
def service(app: FastAPI) -> ImageService:
    return app.state.images


@pytest.fixture
def queue(engine: Engine) -> JobQueue:
    return JobQueue(SqliteUnitOfWork(session_factory(engine)))


class Scanned:
    """Runs the real scan over the library folder, and returns comics by file name."""

    def __init__(self, engine: Engine, settings: Settings, queue: JobQueue) -> None:
        self.sessions = session_factory(engine)
        self.settings = settings
        self.queue = queue

    def __call__(self) -> dict[str, Comic]:
        with self.sessions() as session:
            library = session.scalar(select(Library))
            if library is None:
                library = Library(name="Comics", type=LibraryType.COMICS, root_path="comics")
                session.add(library)
                session.commit()
            library_id = library.id
        self.queue.enqueue("scan", {"library_id": library_id}, Lane.SCAN)
        job = self.queue.claim(Lane.SCAN, "test")
        assert job is not None
        context = JobContext(self.queue, job, threading.Event())
        scan_library(
            context,
            job.payload,
            uow=SqliteUnitOfWork(self.sessions),
            covers=CoverFiles(self.settings.config_dir),
            drawing=PillowDrawing(Jxl()),
            open_comic=archives.open_comic,
            parse_comicinfo=parse_comicinfo,
            storages=partial(storage_for, libraries_dir=self.settings.libraries_dir),
        )
        self.queue.finish(job)
        with self.sessions() as session:
            return {c.relative_path: c for c in session.scalars(select(Comic))}

    def change(self, comic: Comic, **values: object) -> None:
        with self.sessions() as session:
            session.execute(update(Comic).where(Comic.id == comic.id).values(**values))
            session.commit()

    def jobs(self, kind: str) -> list[Job]:
        with self.sessions() as session:
            return list(session.scalars(select(Job).where(Job.kind == kind).order_by(Job.id)))


@pytest.fixture
def scan(engine: Engine, settings: Settings, queue: JobQueue, app: FastAPI) -> Scanned:
    return Scanned(engine, settings, queue)


@pytest.fixture
def comic(folder: Path, scan: Scanned) -> Comic:
    make_cbz(folder / "a.cbz", pages=5, size=(1000, 1500))
    return scan()["a.cbz"]


def image_bytes(
    size: tuple[int, int], fmt: str = "PNG", mode: str = "RGB", **options: object
) -> bytes:
    buffer = BytesIO()
    Image.new(mode, size, "white" if mode != "RGBA" else (0, 0, 0, 0)).save(buffer, fmt, **options)
    return buffer.getvalue()


def decoded(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image


def url(comic: Comic, index: int, **params: object) -> str:
    query = "&".join(f"{name}={value}" for name, value in params.items())
    return f"/api/comics/{comic.id}/pages/{index}" + (f"?{query}" if query else "")


def error_of(response) -> tuple[int, str]:
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["detail"]
    return response.status_code, response.json()["code"]


def assert_placeholder(response) -> None:
    assert response.status_code == 200, response.text
    assert response.headers["x-page-error"] == "1"
    assert response.headers["cache-control"] == "no-store"
    assert "etag" not in response.headers
    assert response.headers["content-type"] == "image/webp"
    assert decoded(response.content).size == (800, 1200)


def cached_files(settings: Settings) -> list[Path]:
    return sorted(p for p in (settings.config_dir / "cache").rglob("*") if p.is_file())


# Serving pages


def test_original_page_is_served_as_it_is(
    admin_client: TestClient, comic: Comic, settings: Settings
) -> None:
    response = admin_client.get(url(comic, 1, v=comic.fingerprint))

    assert response.status_code == 200, response.text
    assert response.content == page_image(1, (1000, 1500))
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == IMMUTABLE
    assert response.headers["etag"] == f'"{comic.fingerprint}-1-original"'
    assert "x-page-error" not in response.headers


def test_pages_are_served_and_nothing_is_written_when_the_cache_is_a_link(
    admin_client: TestClient,
    service: ImageService,
    comic: Comic,
    settings: Settings,
    tmp_path: Path,
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (settings.config_dir / "cache").symlink_to(elsewhere, target_is_directory=True)
    # As the web process makes it when it starts.
    service.cache = PageCache(settings.config_dir / "cache" / "pages", images.CACHE_BYTES)

    for _ in range(2):
        response = admin_client.get(url(comic, 1))
        assert (response.status_code, response.content) == (200, page_image(1, (1000, 1500)))
    assert admin_client.get(url(comic, 2, width=800)).status_code == 200
    assert len(admin_client.get(f"/api/comics/{comic.id}/pages").json()) == 5

    assert list(elsewhere.iterdir()) == []


@pytest.mark.parametrize("v", [None, "v1:stale"])
def test_a_url_without_the_current_fingerprint_is_not_kept_forever(
    admin_client: TestClient, comic: Comic, v: str | None
) -> None:
    response = admin_client.get(url(comic, 0, **({"v": v} if v else {})))

    assert response.headers["cache-control"] == "private, no-cache"


def test_page_is_resized_but_never_enlarged(admin_client: TestClient, comic: Comic) -> None:
    smaller = admin_client.get(url(comic, 0, width=800))
    wider = admin_client.get(url(comic, 0, width=1200))

    assert smaller.headers["content-type"] == "image/jpeg"
    assert decoded(smaller.content).size == (800, 1200)
    assert wider.content == page_image(0, (1000, 1500))
    assert wider.headers["content-type"] == "image/png"
    assert smaller.headers["etag"] != wider.headers["etag"]


@pytest.mark.parametrize("width", [1234, 0, -800, "wide"])
def test_unlisted_width_is_refused(admin_client: TestClient, comic: Comic, width: object) -> None:
    assert admin_client.get(url(comic, 0, width=width)).status_code == 422


@pytest.mark.parametrize("width", [800, 1200, 1600, 2400])
def test_listed_widths_are_accepted(admin_client: TestClient, comic: Comic, width: int) -> None:
    assert admin_client.get(url(comic, 0, width=width)).status_code == 200


def test_a_resized_page_is_made_once(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawn = []
    real = image_drawing.resize
    monkeypatch.setattr(image_drawing, "resize", lambda *a: drawn.append(1) or real(*a))

    first = admin_client.get(url(comic, 0, width=800))
    second = admin_client.get(url(comic, 0, width=800))

    assert first.content == second.content
    assert len(drawn) == 1


@pytest.mark.parametrize("width", [None, 800])
def test_broken_page_returns_placeholder(
    admin_client: TestClient, folder: Path, scan: Scanned, width: int | None
) -> None:  # Review Focus 5
    files = [
        (name, b"not an image" if name == "p3.png" else data)
        for name, data in comic_files(5, size=(900, 1350))
    ]
    make_cbz(folder / "bad.cbz", files=files)
    comic = scan()["bad.cbz"]
    params = {"v": comic.fingerprint} | ({"width": width} if width else {})

    assert_placeholder(admin_client.get(url(comic, 2, **params)))
    for index in (1, 3):
        response = admin_client.get(url(comic, index, **params))
        assert response.status_code == 200
        assert "x-page-error" not in response.headers
        assert decoded(response.content).width == (width or 900)


def test_a_page_the_archive_cannot_give_is_a_placeholder(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    path = make_cbz(folder / "crc.cbz", pages=4)
    content = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("p2.png")
    # A byte of the stored data, so the checksum no longer matches.
    content[info.header_offset + 30 + len(info.filename) + 40] ^= 0xFF
    path.write_bytes(content)
    comic = scan()["crc.cbz"]

    assert_placeholder(admin_client.get(url(comic, 1)))
    assert admin_client.get(url(comic, 2)).content == page_image(2)


def test_a_cut_off_image_is_a_placeholder_when_it_has_to_be_drawn(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    whole = page_image(0, (900, 1350), noise=True)
    make_cbz(folder / "cut.cbz", files=[("p1.png", whole[: len(whole) // 2])])
    comic = scan()["cut.cbz"]

    assert_placeholder(admin_client.get(url(comic, 0, width=800)))


def test_oversized_image_is_a_placeholder(
    admin_client: TestClient, comic: Comic, service: ImageService
) -> None:
    service.limits = Limits(max_pixels=1000 * 1500 - 1)

    assert_placeholder(admin_client.get(url(comic, 0)))
    assert_placeholder(admin_client.get(url(comic, 0, width=800)))


def test_a_page_too_large_to_resize_is_served_as_it_is(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(image_rules, "MAX_RESIZE_PIXELS", 1000)

    response = admin_client.get(url(comic, 0, width=800))

    assert response.content == page_image(0, (1000, 1500))
    assert "x-page-error" not in response.headers


def one_page(folder: Path, scan: Scanned, name: str, data: bytes) -> Comic:
    make_cbz(folder / "one.cbz", files=[(name, data)])
    return scan()["one.cbz"]


def test_the_type_comes_from_the_content_not_the_extension(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    comic = one_page(folder, scan, "p1.png", image_bytes((100, 150), "JPEG"))

    assert admin_client.get(url(comic, 0)).headers["content-type"] == "image/jpeg"


def test_bmp_is_converted_to_webp(admin_client: TestClient, folder: Path, scan: Scanned) -> None:
    comic = one_page(folder, scan, "p1.bmp", image_bytes((100, 150), "BMP"))

    response = admin_client.get(url(comic, 0))

    assert response.headers["content-type"] == "image/webp"
    assert decoded(response.content).size == (100, 150)


def test_a_page_this_pillow_cannot_decode_is_a_placeholder(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    comic = one_page(folder, scan, "p1.jxl", b"\xff\x0a" + bytes(64))

    assert_placeholder(admin_client.get(url(comic, 0)))


def test_exif_orientation_is_honoured(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # shown turned a quarter clockwise
    stored = Image.new("RGB", (1500, 1000), "white")
    stored.paste("black", (0, 0, 200, 1000))  # its left edge is the top when shown
    buffer = BytesIO()
    stored.save(buffer, "JPEG", exif=exif)
    comic = one_page(folder, scan, "p1.jpg", buffer.getvalue())

    resized = decoded(admin_client.get(url(comic, 0, width=800)).content)
    sizes = admin_client.get(f"/api/comics/{comic.id}/pages").json()

    assert resized.size == (800, 1200)
    assert resized.convert("L").getpixel((400, 20)) < 40
    assert resized.convert("L").getpixel((400, 1180)) > 200
    assert sizes == [{"index": 0, "width": 1000, "height": 1500}]


def test_grayscale_stays_grayscale(admin_client: TestClient, folder: Path, scan: Scanned) -> None:
    comic = one_page(folder, scan, "p1.png", image_bytes((1000, 1500), mode="L"))

    assert decoded(admin_client.get(url(comic, 0, width=800)).content).mode == "L"


def test_transparency_is_flattened_on_white(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    comic = one_page(folder, scan, "p1.png", image_bytes((1000, 1500), mode="RGBA"))

    pixel = decoded(admin_client.get(url(comic, 0, width=800)).content).getpixel((5, 5))

    assert min(pixel) > 250


def test_an_animated_page_stays_animated(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    buffer = BytesIO()
    frames = [Image.new("RGB", (1000, 100), colour) for colour in ("red", "blue")]
    frames[0].save(buffer, "GIF", save_all=True, append_images=frames[1:])
    comic = one_page(folder, scan, "p1.gif", buffer.getvalue())

    for params in ({}, {"width": 800}):
        response = admin_client.get(url(comic, 0, **params))
        assert response.content == buffer.getvalue()
        assert response.headers["content-type"] == "image/gif"


def test_a_jpeg_holding_several_pictures_is_resized_like_any_other(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    buffer = BytesIO()
    pictures = [Image.new("RGB", (1000, 1500), colour) for colour in ("red", "blue")]
    pictures[0].save(buffer, "MPO", save_all=True, append_images=pictures[1:])
    comic = one_page(folder, scan, "p1.jpg", buffer.getvalue())

    assert admin_client.get(url(comic, 0)).headers["content-type"] == "image/jpeg"
    assert decoded(admin_client.get(url(comic, 0, width=800)).content).size == (800, 1200)


def test_a_matching_etag_answers_304_without_any_work(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    etag = f'"{comic.fingerprint}-0-800"'
    monkeypatch.setattr(admin_client.app.state.images, "_open_comic", None)  # calling it would fail

    for header in (etag, f'"other", W/{etag}'):
        response = admin_client.get(
            url(comic, 0, width=800, v=comic.fingerprint), headers={"If-None-Match": header}
        )
        assert (response.status_code, response.content) == (304, b"")
        assert response.headers["etag"] == etag
        assert response.headers["cache-control"] == IMMUTABLE


def test_head_is_answered(admin_client: TestClient, comic: Comic) -> None:
    for path, kind in (
        (url(comic, 0), "image/"),
        (f"/api/comics/{comic.id}/cover", "image/"),
        (f"/api/comics/{comic.id}/pages", "application/json"),
    ):
        response = admin_client.head(path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith(kind)
        assert int(response.headers["content-length"]) > 0


@pytest.mark.parametrize("path", ["cover", "pages", "pages/0"])
def test_signing_in_is_required(app: FastAPI, comic: Comic, path: str) -> None:
    with TestClient(app) as client:
        assert client.get(f"/api/comics/{comic.id}/{path}").status_code == 401


@pytest.mark.parametrize("make", MAKERS)
def test_every_format_serves_its_pages(
    admin_client: TestClient, folder: Path, scan: Scanned, make: Callable[..., Path]
) -> None:
    if make in RAR_MAKERS:
        require_unar()
    name = {make_cbz: "c.cbz", make_cb7: "c.cb7", make_pdf: "c.pdf", make_folder: "c"}
    file = name.get(make, "c.cbr")
    make(folder / file, pages=3)
    comic = scan()[file]

    pages = [admin_client.get(url(comic, index)) for index in range(3)]

    assert [r.status_code for r in pages] == [200] * 3
    assert not any("x-page-error" in r.headers for r in pages)
    assert [decoded(r.content).size for r in pages] == [(300, 450)] * 3
    assert len(admin_client.get(f"/api/comics/{comic.id}/pages").json()) == 3


# The page list


def test_pages_are_listed_with_their_sizes(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    make_cbz(
        folder / "mixed.cbz",
        files=[
            ("p1.png", image_bytes((100, 150))),
            ("p2.png", b"broken"),
            ("p3.png", image_bytes((300, 150))),
        ],
    )
    comic = scan()["mixed.cbz"]

    response = admin_client.get(f"/api/comics/{comic.id}/pages?v={comic.fingerprint}")

    assert response.json() == [
        {"index": 0, "width": 100, "height": 150},
        {"index": 1, "width": 800, "height": 1200},
        {"index": 2, "width": 300, "height": 150},
    ]
    # The broken page may be repaired, so this is not kept.
    assert response.headers["cache-control"] == "no-store"


def test_a_good_page_list_is_cached_and_survives_the_library_going(
    admin_client: TestClient, comic: Comic, folder: Path
) -> None:
    path = f"/api/comics/{comic.id}/pages?v={comic.fingerprint}"
    first = admin_client.get(path)
    shutil.rmtree(folder)
    second = admin_client.get(path)

    assert first.headers["cache-control"] == IMMUTABLE
    assert second.json() == first.json()
    assert len(second.json()) == 5


# Unpacking


def together(requests: list[Callable[[], object]]) -> list:
    with ThreadPoolExecutor(len(requests)) as pool:
        return [future.result(30) for future in [pool.submit(r) for r in requests]]


@pytest.fixture
def spy_extract(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    runs: list[int] = []
    real = RarReader._unpack

    def unpack(self: RarReader, pages: dict[int, int]):
        runs.append(1)
        return real(self, pages)

    monkeypatch.setattr(RarReader, "_unpack", unpack)
    return runs


def test_solid_rar_is_unpacked_once(
    admin_client: TestClient, folder: Path, scan: Scanned, spy_extract: list[int]
) -> None:
    require_unar()
    shutil.copy(DATA / "solid.cbr", folder / "solid.cbr")
    comic = scan()["solid.cbr"]
    spy_extract.clear()

    responses = together([lambda i=i: admin_client.get(url(comic, i)) for i in (4, 0, 3, 1, 2)])
    responses.append(admin_client.get(url(comic, 5)))

    assert [r.status_code for r in responses] == [200] * 6
    assert all(r.headers["content-type"] == "image/png" for r in responses)
    assert len({r.content for r in responses}) == 6
    assert len(spy_extract) == 1


class Gate:
    """Holds up reading one page of a ZIP until released."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, held: int) -> None:
        self.reached = threading.Event()
        self.release = threading.Event()
        self.opened = 0
        read_page, init = ZipReader.read_page, ZipReader.__init__

        def read(reader: ZipReader, index: int) -> bytes:
            if index == held:
                self.reached.set()
                assert self.release.wait(30)
            return read_page(reader, index)

        def opening(reader: ZipReader, *args: object) -> None:
            self.opened += 1
            init(reader, *args)

        monkeypatch.setattr(ZipReader, "read_page", read)
        monkeypatch.setattr(ZipReader, "__init__", opening)


def test_a_request_waits_only_for_its_own_page(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = Gate(monkeypatch, held=3)

    assert admin_client.get(url(comic, 1)).status_code == 200
    assert gate.reached.wait(30)
    with ThreadPoolExecutor(1) as pool:
        held = pool.submit(admin_client.get, url(comic, 3))
        assert not held.done()
        gate.release.set()
        assert held.result(30).status_code == 200

    assert gate.opened == 1


def test_a_page_asked_for_is_read_first(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = Gate(monkeypatch, held=0)

    response = admin_client.get(url(comic, 4))

    assert response.status_code == 200
    gate.release.set()


def test_closing_the_service_stops_an_unpack_and_releases_those_waiting(
    admin_client: TestClient,
    comic: Comic,
    service: ImageService,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Gate(monkeypatch, held=1)

    with ThreadPoolExecutor(2) as pool:
        waiting = pool.submit(admin_client.get, url(comic, 1))
        assert gate.reached.wait(30)
        closing = pool.submit(service.close)
        while not service.closed:
            threading.Event().wait(0.01)
        assert not closing.done()
        gate.release.set()
        closing.result(30)
        assert error_of(waiting.result(30)) == (503, "shutting_down")

    assert not [t for t in threading.enumerate() if t.name.startswith(("unpack", "image"))]
    assert not [p for p in cached_files(settings) if p.suffix == ".tmp"]
    assert error_of(admin_client.get(url(comic, 3))) == (503, "shutting_down")


def test_only_a_few_comics_are_unpacked_at_once(
    admin_client: TestClient, folder: Path, scan: Scanned, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("a", "b", "c", "d"):
        make_cbz(folder / f"{name}.cbz", pages=2, size=(100 + ord(name), 150))
    comics = list(scan().values())
    lock, running, most = threading.Lock(), [], []
    real = ZipReader.read_page

    def read(reader: ZipReader, index: int) -> bytes:
        with lock:
            running.append(1)
            most.append(len(running))
        threading.Event().wait(0.05)
        with lock:
            running.pop()
        return real(reader, index)

    monkeypatch.setattr(ZipReader, "read_page", read)

    responses = together([lambda c=c: admin_client.get(url(c, 1)) for c in comics])

    assert [r.status_code for r in responses] == [200] * 4
    assert max(most) == images.UNPACKS_AT_ONCE


# The cache


def test_cache_stays_under_its_limit(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    service: ImageService,
    settings: Settings,
) -> None:
    for n in range(4):
        make_cbz(folder / f"{n}.cbz", pages=3, size=(1000 + n, 1500), noise=False)
    comics = scan()
    service.cache.max_bytes = 60_000

    for comic in comics.values():
        for index in range(3):
            assert admin_client.get(url(comic, index)).status_code == 200
            assert admin_client.get(url(comic, index, width=800)).status_code == 200
        admin_client.get(f"/api/comics/{comic.id}/pages")

    assert 0 < sum(p.stat().st_size for p in cached_files(settings)) <= 60_000


@pytest.mark.parametrize("room", [0, 100_000])
def test_a_comic_larger_than_the_cache_can_still_be_read(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    service: ImageService,
    settings: Settings,
    room: int,
) -> None:
    make_cbz(folder / "big.cbz", pages=4, size=(200, 300), noise=True)
    comic = scan()["big.cbz"]
    service.cache.max_bytes = room

    for index in (3, 0, 1, 2, 3):
        response = admin_client.get(url(comic, index))
        assert response.content == page_image(index, (200, 300), noise=True)
    assert admin_client.get(url(comic, 0, width=800)).status_code == 200
    assert len(admin_client.get(f"/api/comics/{comic.id}/pages").json()) == 4
    assert sum(p.stat().st_size for p in cached_files(settings)) <= room + 1000


def test_a_full_config_disk_still_serves_pages(
    admin_client: TestClient,
    comic: Comic,
    service: ImageService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service.cache, "put", lambda *args: False)

    for index in (0, 4, 0):
        assert admin_client.get(url(comic, index)).content == page_image(index, (1000, 1500))
    assert admin_client.get(url(comic, 0, width=800)).status_code == 200


# What goes wrong


def test_missing_comic_gives_a_clear_404(
    admin_client: TestClient, comic: Comic, scan: Scanned
) -> None:
    scan.change(comic, file_status=FileStatus.MISSING)

    assert error_of(admin_client.get(url(comic, 0))) == (404, "comic_missing")
    assert error_of(admin_client.get(f"/api/comics/{comic.id}/pages")) == (404, "comic_missing")
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()
    assert error_of(admin_client.get(f"/api/comics/{comic.id}/cover")) == (404, "comic_missing")


def test_unknown_comics_and_pages_are_404(admin_client: TestClient, comic: Comic) -> None:
    assert error_of(admin_client.get("/api/comics/999/pages/0")) == (404, "comic_not_found")
    assert error_of(admin_client.get("/api/comics/999/cover")) == (404, "comic_not_found")
    assert error_of(admin_client.get(url(comic, 5))) == (404, "page_not_found")
    assert admin_client.get(url(comic, -1)).status_code == 422


def test_an_unreadable_comic_is_said_to_be(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    (folder / "junk.cbz").write_bytes(b"not a comic")
    comic = scan()["junk.cbz"]

    assert error_of(admin_client.get(url(comic, 0))) == (422, "comic_unreadable")
    assert_placeholder(admin_client.get(f"/api/comics/{comic.id}/cover"))


def test_a_displaced_comic_says_its_file_is_gone_and_waiting(
    admin_client: TestClient, comic: Comic, scan: Scanned, settings: Settings
) -> None:
    # A move can displace a comic: its record keeps a path no file can have
    # (scanning's ``_no_file``) until the library's card is answered.
    scan.change(comic, disk_path=f"/{comic.id}/a.cbz")

    response = admin_client.get(url(comic, 0))

    assert error_of(response) == (409, "file_gone")
    # A scan may bring it back before any card is answered, so the answer says both.
    assert "waiting for a scan" in response.json()["detail"]
    assert error_of(admin_client.get(f"/api/comics/{comic.id}/pages")) == (409, "file_gone")
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()
    assert error_of(admin_client.get(f"/api/comics/{comic.id}/cover")) == (409, "file_gone")
    assert str(settings.libraries_dir) not in response.text


def test_a_path_that_leaves_the_library_still_says_outside_library(
    admin_client: TestClient, comic: Comic, scan: Scanned
) -> None:
    scan.change(comic, disk_path="../a.cbz")

    assert error_of(admin_client.get(url(comic, 0))) == (409, "outside_library")


def test_a_cached_comic_stays_readable_while_its_library_is_offline(
    admin_client: TestClient, comic: Comic, folder: Path, settings: Settings, scan: Scanned
) -> None:
    admin_client.get(url(comic, 0))
    admin_client.get(f"/api/comics/{comic.id}/pages")  # waits for the whole unpack
    shutil.rmtree(folder)

    assert admin_client.get(url(comic, 3)).content == page_image(3, (1000, 1500))
    assert admin_client.get(url(comic, 3, width=800)).status_code == 200


def test_an_offline_library_gives_its_own_error(
    admin_client: TestClient, comic: Comic, folder: Path, settings: Settings
) -> None:
    shutil.rmtree(folder)

    response = admin_client.get(url(comic, 0))

    assert error_of(response) == (503, "library_offline")
    assert str(settings.libraries_dir) not in response.text


def test_a_file_that_has_gone_from_an_online_library(
    admin_client: TestClient, comic: Comic, folder: Path
) -> None:
    (folder / "a.cbz").unlink()

    assert error_of(admin_client.get(url(comic, 0))) == (503, "file_unavailable")


def test_a_missing_tool_gives_its_own_error(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: object) -> None:
        raise MissingToolError("unar is not installed")

    monkeypatch.setattr(admin_client.app.state.images, "_open_comic", missing)

    assert error_of(admin_client.get(url(comic, 0))) == (503, "tool_missing")


def test_a_full_disk_when_queueing_a_cover_gives_its_own_error(
    admin_client: TestClient, comic: Comic, scan: Scanned, monkeypatch: pytest.MonkeyPatch
) -> None:
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()

    def full(*args: object, **kwargs: object) -> None:
        raise DatabaseFull

    monkeypatch.setattr(JobQueue, "enqueue", full)

    assert error_of(admin_client.get(f"/api/comics/{comic.id}/cover")) == (507, "disk_full")


def test_a_file_changed_since_the_scan_is_neither_served_nor_cached(
    admin_client: TestClient, comic: Comic, folder: Path, scan: Scanned, settings: Settings
) -> None:
    make_cbz(folder / "a.cbz", pages=5, size=(500, 750))
    before = len(scan.jobs("scan"))

    response = admin_client.get(url(comic, 0, v=comic.fingerprint))

    assert error_of(response) == (409, "file_changed")
    assert cached_files(settings) == []
    assert len(scan.jobs("scan")) == before + 1


@pytest.mark.parametrize("path", ["pages/0", "pages"])
def test_a_full_disk_when_a_changed_file_is_noted_gives_its_own_error(
    admin_client: TestClient,
    comic: Comic,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
) -> None:
    make_cbz(folder / "a.cbz", pages=5, size=(500, 750))

    def full(*args: object, **kwargs: object) -> None:
        raise DatabaseFull

    monkeypatch.setattr(JobQueue, "enqueue_in", full)

    assert error_of(admin_client.get(f"/api/comics/{comic.id}/{path}")) == (507, "disk_full")


def test_a_half_copied_replacement_is_a_changed_file_too(
    admin_client: TestClient, comic: Comic, folder: Path, scan: Scanned
) -> None:
    whole = (folder / "a.cbz").read_bytes()
    (folder / "a.cbz").write_bytes(whole[: len(whole) // 2])
    before = len(scan.jobs("scan"))

    assert error_of(admin_client.get(url(comic, 0))) == (409, "file_changed")
    assert len(scan.jobs("scan")) == before + 1


@pytest.mark.parametrize("damage", ["another file", "half copied"])
def test_no_cached_page_is_served_once_the_file_is_known_to_have_changed(
    admin_client: TestClient, comic: Comic, folder: Path, settings: Settings, damage: str
) -> None:
    assert admin_client.get(url(comic, 0, width=800)).status_code == 200
    assert admin_client.get(f"/api/comics/{comic.id}/pages").status_code == 200
    [lost] = [path for path in cached_files(settings) if path.name == "2"]
    lost.unlink()
    if damage == "another file":
        make_cbz(folder / "a.cbz", pages=5, size=(500, 750))
    else:
        whole = (folder / "a.cbz").read_bytes()
        (folder / "a.cbz").write_bytes(whole[: len(whole) // 2])

    assert error_of(admin_client.get(url(comic, 2))) == (409, "file_changed")

    assert cached_files(settings) == []
    for after in (url(comic, 0), url(comic, 0, width=800), f"/api/comics/{comic.id}/pages"):
        assert error_of(admin_client.get(after)) == (409, "file_changed"), after


def test_a_comic_damaged_without_changing_its_size_or_time_is_unreadable(
    admin_client: TestClient, comic: Comic, folder: Path
) -> None:
    path = folder / "a.cbz"
    status = path.stat()
    path.write_bytes(bytes(status.st_size))
    os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns))

    assert error_of(admin_client.get(url(comic, 0))) == (422, "comic_unreadable")


def test_a_page_removed_between_being_stored_and_read_is_fetched_again(
    admin_client: TestClient,
    comic: Comic,
    service: ImageService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_client.get(f"/api/comics/{comic.id}/pages")
    real = service.cache.get
    missed: list[str] = []

    def get(key: str, name: str) -> bytes | None:
        # Gone at the first two looks, as if evicted and stored again meanwhile.
        if name == "2" and len(missed) < 2:
            missed.append(name)
            return None
        return real(key, name)

    monkeypatch.setattr(service.cache, "get", get)

    response = admin_client.get(url(comic, 2))

    assert response.content == page_image(2, (1000, 1500))


def test_a_file_replaced_while_it_is_unpacked_leaves_nothing_behind(
    admin_client: TestClient,
    comic: Comic,
    folder: Path,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = ZipReader.read_page

    def read(reader: ZipReader, index: int) -> bytes:
        if index == 2:
            os.utime(folder / "a.cbz", (1, 1))
        return real(reader, index)

    monkeypatch.setattr(ZipReader, "read_page", read)

    assert error_of(admin_client.get(url(comic, 2))) == (409, "file_changed")
    assert cached_files(settings) == []


# Covers


def cover_url(comic: Comic) -> str:
    return f"/api/comics/{comic.id}/cover?v={comic.fingerprint}"


def run_cover_job(scan: Scanned) -> None:
    job = scan.queue.claim(Lane.INTERACTIVE, "test")
    assert job is not None and job.kind == "cover"
    context = JobContext(scan.queue, job, threading.Event())
    make_missing_cover(
        context,
        job.payload,
        uow=SqliteUnitOfWork(scan.sessions),
        covers=CoverFiles(scan.settings.config_dir),
        drawing=PillowDrawing(Jxl()),
        open_comic=archives.open_comic,
        storages=partial(storage_for, libraries_dir=scan.settings.libraries_dir),
    )
    scan.queue.finish(job)


def test_a_cover_is_served(admin_client: TestClient, comic: Comic, settings: Settings) -> None:
    response = admin_client.get(cover_url(comic))

    assert response.content == cover_path(settings.config_dir, comic.fingerprint).read_bytes()
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"] == IMMUTABLE
    again = admin_client.get(cover_url(comic), headers={"If-None-Match": response.headers["etag"]})
    assert again.status_code == 304


def test_requested_cover_goes_to_the_interactive_lane(
    admin_client: TestClient, comic: Comic, scan: Scanned
) -> None:
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()

    responses = [admin_client.get(cover_url(comic)) for _ in range(3)]

    assert [r.status_code for r in responses] == [202] * 3
    assert responses[0].headers["cache-control"] == "no-store"
    assert responses[0].headers["retry-after"] == "1"
    [job] = scan.jobs("cover")
    assert (job.lane, job.payload, job.dedupe_key) == (
        Lane.INTERACTIVE,
        {"comic_id": comic.id, "fingerprint": comic.fingerprint},
        f"cover:{comic.fingerprint}",
    )

    run_cover_job(scan)
    assert admin_client.get(cover_url(comic)).status_code == 200


def test_cover_jobs_do_not_pile_up(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for n in range(5):
        make_cbz(folder / f"{n}.cbz", pages=1, size=(100 + n, 150))
    comics = scan()
    shutil.rmtree(scan.settings.config_dir / "thumbnails")
    monkeypatch.setattr(images, "MAX_QUEUED_COVERS", 3)

    for n in range(5):
        admin_client.get(cover_url(comics[f"{n}.cbz"]))

    # The newest are what is on screen.
    assert [job.payload["comic_id"] for job in scan.jobs("cover")] == [
        comics[f"{n}.cbz"].id for n in (2, 3, 4)
    ]


def test_a_cover_that_cannot_be_made_is_not_asked_for_again(
    admin_client: TestClient, folder: Path, scan: Scanned
) -> None:
    make_cbz(folder / "bad.cbz", files=[("p1.png", b"not an image")])
    comic = scan()["bad.cbz"]
    assert admin_client.get(cover_url(comic)).status_code == 202
    run_cover_job(scan)

    for _ in range(3):
        assert_placeholder(admin_client.get(cover_url(comic)))
    assert len(scan.jobs("cover")) == 1

    # Until the file is another one.
    scan.change(comic, mtime_ns=comic.mtime_ns + 1)
    assert admin_client.get(cover_url(comic)).status_code == 202


def test_a_passing_failure_is_reported_and_tried_again_later(
    admin_client: TestClient,
    comic: Comic,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()
    admin_client.get(cover_url(comic))

    def missing(*args: object) -> None:
        raise MissingToolError("unar is not installed")

    monkeypatch.setattr(archives, "open_comic", missing)
    run_cover_job(scan)

    assert error_of(admin_client.get(cover_url(comic))) == (503, "tool_missing")
    assert len(scan.jobs("cover")) == 1

    marker = cover_path(scan.settings.config_dir, comic.fingerprint).with_suffix(".failed")
    marker.write_text(json.dumps(json.loads(marker.read_text()) | {"at": 0}))
    assert admin_client.get(cover_url(comic)).status_code == 202


def test_no_cover_is_queued_for_an_offline_library(
    admin_client: TestClient, comic: Comic, scan: Scanned
) -> None:
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()
    with scan.sessions() as session:
        session.execute(update(Library).values(status=LibraryStatus.OFFLINE))
        session.commit()

    assert error_of(admin_client.get(cover_url(comic))) == (503, "library_offline")
    assert scan.jobs("cover") == []


@pytest.mark.parametrize("what", ["removed", "changed in the database", "changed on disk"])
def test_the_cover_job_does_nothing_for_a_comic_that_is_no_longer_that(
    admin_client: TestClient, comic: Comic, scan: Scanned, folder: Path, what: str
) -> None:
    path = cover_path(scan.settings.config_dir, comic.fingerprint)
    path.unlink()
    admin_client.get(cover_url(comic))
    if what == "removed":
        with scan.sessions() as session:
            session.delete(session.get_one(Comic, comic.id))
            session.commit()
    elif what == "changed in the database":
        scan.change(comic, fingerprint="v1:" + "0" * 64)
    else:
        make_cbz(folder / "a.cbz", pages=2, size=(70, 90))

    run_cover_job(scan)

    assert not path.exists()


# A page replaced in place, where no checksum is stored to catch it


def replace_after_fingerprint(monkeypatch: pytest.MonkeyPatch, page: Path, data: bytes) -> None:
    real = FolderReader.fingerprint

    def fingerprint(reader: FolderReader) -> str:
        found = real(reader)
        page.write_bytes(data)
        return found

    monkeypatch.setattr(FolderReader, "fingerprint", fingerprint)


@pytest.fixture
def folder_comic(folder: Path, scan: Scanned) -> Comic:
    make_folder(folder / "f", pages=3)
    return scan()["f"]


@pytest.mark.parametrize("width", [None, 800])
def test_a_page_replaced_in_place_is_never_served_as_the_old_one(
    admin_client: TestClient,
    folder: Path,
    folder_comic: Comic,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    width: int | None,
) -> None:
    page = sorted((folder / "f").glob("*.png"))[1]
    replace_after_fingerprint(monkeypatch, page, image_bytes((900, 1400)))

    response = admin_client.get(url(folder_comic, 1, **({"width": width} if width else {})))

    assert error_of(response) == (409, "file_changed")
    assert cached_files(settings) == []


def test_a_cover_is_not_saved_from_a_page_that_was_replaced(
    admin_client: TestClient,
    folder: Path,
    folder_comic: Comic,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = cover_path(scan.settings.config_dir, folder_comic.fingerprint)
    path.unlink()
    admin_client.get(cover_url(folder_comic))
    replace_after_fingerprint(
        monkeypatch, sorted((folder / "f").glob("*.png"))[0], image_bytes((900, 1400))
    )

    run_cover_job(scan)

    assert not path.exists()
    assert error_of(admin_client.get(cover_url(folder_comic))) == (409, "file_changed")


# Limits on what is decoded


def test_no_page_is_resized_or_converted_beyond_what_a_cover_may_be() -> None:
    assert image_rules.MAX_RESIZE_PIXELS <= image_rules.COVER_MAX_PIXELS
    assert image_rules.MAX_CONVERT_PIXELS <= image_rules.COVER_MAX_PIXELS


@pytest.mark.parametrize("width", [None, 800])
def test_a_page_too_large_to_convert_is_a_placeholder(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
    width: int | None,
) -> None:
    comic = one_page(folder, scan, "p1.bmp", image_bytes((1000, 1500), "BMP"))
    monkeypatch.setattr(image_rules, "MAX_CONVERT_PIXELS", 1000)
    monkeypatch.setattr(image_rules, "MAX_RESIZE_PIXELS", 1000)

    assert_placeholder(admin_client.get(url(comic, 0, **({"width": width} if width else {}))))


@pytest.mark.parametrize("limit", [None, 100_000_000])
def test_a_strip_too_tall_for_a_jpeg_is_served_as_it_is(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
    limit: int | None,
) -> None:
    data = image_bytes((1000, 90_000), mode="1")
    comic = one_page(folder, scan, "p1.png", data)
    if limit:
        monkeypatch.setattr(image_rules, "MAX_RESIZE_PIXELS", limit)

    response = admin_client.get(url(comic, 0, width=800))

    assert response.content == data
    assert "x-page-error" not in response.headers


# Failures that say nothing about the comic


def age_note(scan: Scanned, comic: Comic, seconds: float) -> None:
    note = cover_path(scan.settings.config_dir, comic.fingerprint).with_suffix(".failed")
    found = json.loads(note.read_text())
    note.write_text(json.dumps(found | {"at": time.time() - seconds}))


@pytest.mark.parametrize(
    "error",
    [
        ToolError("unar could not be started"),
        MemoryError(),
        OperationalError("insert", {}, Exception("database is locked")),
        RuntimeError("something of ours"),
    ],
    ids=["tool", "memory", "locked", "unknown"],
)
def test_a_cover_that_failed_for_no_fault_of_the_comic_is_tried_again(
    admin_client: TestClient,
    comic: Comic,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()
    admin_client.get(cover_url(comic))

    def failing(*args: object) -> None:
        raise error

    monkeypatch.setattr(CoverFiles, "save", failing)
    run_cover_job(scan)

    assert error_of(admin_client.get(cover_url(comic))) == (503, "cover_failed")
    age_note(scan, comic, 61)
    assert admin_client.get(cover_url(comic)).status_code == 202

    # Each failure waits longer than the last, so that it can't go round and round.
    run_cover_job(scan)
    age_note(scan, comic, 61)
    assert error_of(admin_client.get(cover_url(comic))) == (503, "cover_failed")
    age_note(scan, comic, 121)
    assert admin_client.get(cover_url(comic)).status_code == 202


def test_an_unar_that_takes_too_long_does_not_lose_the_cover(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_unar()
    shutil.copy(DATA / "solid.cbr", folder / "s.cbr")
    comic = scan()["s.cbr"]
    cover_path(scan.settings.config_dir, comic.fingerprint).unlink()
    admin_client.get(cover_url(comic))
    monkeypatch.setattr(rar, "UNAR_TIMEOUT", 0.0)

    run_cover_job(scan)

    assert error_of(admin_client.get(cover_url(comic))) == (503, "cover_failed")


def test_a_damaged_cover_is_tried_again_after_an_upgrade(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_cbz(folder / "bad.cbz", files=[("p1.png", b"not an image")])
    comic = scan()["bad.cbz"]
    admin_client.get(cover_url(comic))
    run_cover_job(scan)
    assert_placeholder(admin_client.get(cover_url(comic)))

    monkeypatch.setattr(image_drawing, "decoder", lambda: "a newer one")

    assert admin_client.get(cover_url(comic)).status_code == 202


# One failed write, or many bad pages, are not remembered for ever


def test_after_a_failed_write_the_comic_is_unpacked_whole_again(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    service: ImageService,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_cb7(folder / "s.cb7", pages=5)
    comic = scan()["s.cb7"]

    def full(self: Path, target: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as broken:
        broken.setattr(Path, "replace", full)
        assert admin_client.get(url(comic, 0)).status_code == 200
        admin_client.get(f"/api/comics/{comic.id}/pages")
    # The disk has room again, which the next page stored shows.
    admin_client.get(url(comic, 1))
    admin_client.get(url(comic, 0))  # the last page py7zr gives of the one unpack

    assert {p.name for p in cached_files(settings)} >= {"0", "1", "2", "3", "4"}


def test_every_bad_page_of_a_comic_is_remembered(
    admin_client: TestClient, comic: Comic, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[int] = []

    def bad(reader: ZipReader, index: int) -> bytes:
        reads.append(index)
        raise UnreadableComic("a file inside it is damaged")

    monkeypatch.setattr(images, "_REMEMBERED", 2)
    monkeypatch.setattr(ZipReader, "read_page", bad)

    assert_placeholder(admin_client.get(url(comic, 0)))
    admin_client.get(f"/api/comics/{comic.id}/pages")
    read = len(reads)
    assert_placeholder(admin_client.get(url(comic, 0)))
    assert_placeholder(admin_client.get(url(comic, 1)))

    assert len(reads) == read


# Slow work does not hold up what is wanted now


def test_closing_stops_an_unar_that_has_hung(
    admin_client: TestClient,
    folder: Path,
    scan: Scanned,
    service: ImageService,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_unar()
    shutil.copy(DATA / "solid.cbr", folder / "s.cbr")
    comic = scan()["s.cbr"]
    started = tmp_path / "started"
    hung = tmp_path / "hung-unar"
    hung.write_text(f"#!/bin/sh\ntouch '{started}'\nexec sleep 30\n")
    hung.chmod(0o755)
    monkeypatch.setattr(rar, "UNAR", str(hung))

    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(admin_client.get, url(comic, 0))
        while not started.exists():
            time.sleep(0.01)
        before = time.monotonic()
        service.close()
        assert time.monotonic() - before < 10
        assert error_of(waiting.result(10)) == (503, "shutting_down")
    service.close()  # asked again, as a server that lost patience may


def test_an_unpack_nobody_waits_for_gives_way(
    admin_client: TestClient, folder: Path, scan: Scanned, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(3):
        make_cbz(folder / f"{n}.cbz", pages=40, size=(100 + n, 150))
    comics = scan()
    real = ZipReader.read_page

    def slow(reader: ZipReader, index: int) -> bytes:
        if index:
            time.sleep(0.2)
        return real(reader, index)

    monkeypatch.setattr(ZipReader, "read_page", slow)
    for name in ("0.cbz", "1.cbz"):
        assert admin_client.get(url(comics[name], 0)).status_code == 200

    before = time.monotonic()
    assert admin_client.get(url(comics["2.cbz"], 0)).status_code == 200

    assert time.monotonic() - before < 3  # the others had 8 seconds left


def test_large_pages_do_not_hold_up_small_ones(
    admin_client: TestClient, folder: Path, scan: Scanned, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_cbz(folder / "large.cbz", pages=6, size=(1000, 1500))
    make_cbz(folder / "small.cbz", pages=1, size=(900, 100))
    comics = scan()
    monkeypatch.setattr(image_rules, "LARGE_PIXELS", 1_000_000)
    release = threading.Event()
    real = image_drawing.resize

    def held(data: bytes, info: image_rules.PageImage, width: int) -> bytes | None:
        if info.width == 1000:
            assert release.wait(30)
        return real(data, info, width)

    monkeypatch.setattr(image_drawing, "resize", held)

    with ThreadPoolExecutor(7) as pool:
        large = [
            pool.submit(admin_client.get, url(comics["large.cbz"], n, width=800)) for n in range(6)
        ]
        time.sleep(0.5)
        small = pool.submit(admin_client.get, url(comics["small.cbz"], 0, width=800))
        try:
            assert small.result(10).status_code == 200
        finally:
            release.set()
        assert [r.result(30).status_code for r in large] == [200] * 6


def test_image_errors_are_described_by_the_one_coded_error_schema(
    settings: Settings,
) -> None:
    document = create_app(settings).openapi()

    assert "ImageErrorResponse" not in document["components"]["schemas"]
    answers = document["paths"]["/api/comics/{comic_id}/cover"]["get"]["responses"]
    for status in ("401", "404", "409", "422", "503", "507"):
        schema = answers[status]["content"]["application/json"]["schema"]
        assert schema["$ref"].endswith("/CodedErrorResponse"), status


# Files of another owner in folders of ours, as copied in by root: see entrypoint.sh


not_as_root = pytest.mark.skipif(os.geteuid() == 0, reason="root may read it all the same")


@not_as_root
@pytest.mark.parametrize("noted", [False, True], ids=["cover", "cover and note"])
def test_a_cover_that_may_not_be_read_is_drawn_again(
    admin_client: TestClient, comic: Comic, scan: Scanned, settings: Settings, noted: bool
) -> None:
    cover = cover_path(settings.config_dir, comic.fingerprint)
    drawn = cover.read_bytes()
    cover.chmod(0o000)
    if noted:
        cover.with_suffix(".failed").write_text("root's")
        cover.with_suffix(".failed").chmod(0o000)

    assert admin_client.get(cover_url(comic)).status_code == 202
    run_cover_job(scan)

    assert admin_client.get(cover_url(comic)).content == drawn


@not_as_root
def test_a_note_that_may_not_be_read_is_replaced(
    admin_client: TestClient,
    comic: Comic,
    scan: Scanned,
    folder: Path,
    settings: Settings,
) -> None:
    cover = cover_path(settings.config_dir, comic.fingerprint)
    cover.unlink()
    note = cover.with_suffix(".failed")
    note.write_text("root's")
    note.chmod(0o000)
    path = folder / "a.cbz"
    status = path.stat()
    path.write_bytes(bytes(status.st_size))
    os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns))

    assert admin_client.get(cover_url(comic)).status_code == 202
    run_cover_job(scan)

    response = admin_client.get(cover_url(comic))
    assert response.headers["x-page-error"] == "1"
    assert scan.queue.claim(Lane.INTERACTIVE, "test") is None


@not_as_root
@pytest.mark.parametrize("mode", [0o000, 0o500], ids=["closed", "read only"])
@pytest.mark.parametrize("cover_there", [False, True], ids=["missing", "unreadable"])
def test_a_cover_folder_that_is_not_ours_queues_no_job(
    admin_client: TestClient,
    comic: Comic,
    scan: Scanned,
    settings: Settings,
    mode: int,
    cover_there: bool,
) -> None:
    cover = cover_path(settings.config_dir, comic.fingerprint)
    if cover_there:
        cover.chmod(0o000)
    else:
        cover.unlink()
    cover.parent.chmod(mode)

    try:
        response = admin_client.get(cover_url(comic))
    finally:
        cover.parent.chmod(0o755)

    assert error_of(response) == (503, "cover_failed")
    assert scan.queue.claim(Lane.INTERACTIVE, "test") is None


def test_a_cover_the_disk_fails_to_give_is_not_drawn_over(
    admin_client: TestClient,
    comic: Comic,
    scan: Scanned,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing(path: Path) -> bytes:
        raise OSError(errno.EIO, "I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", failing)
        response = admin_client.get(cover_url(comic))

    assert response.status_code == 500
    assert scan.queue.claim(Lane.INTERACTIVE, "test") is None


@not_as_root
def test_cached_files_that_may_not_be_read_are_made_again(
    admin_client: TestClient, comic: Comic, settings: Settings
) -> None:
    urls = [url(comic, 1), url(comic, 2, width=800), f"/api/comics/{comic.id}/pages"]
    before = [admin_client.get(each).content for each in urls]
    cached = cached_files(settings)
    for path in cached:
        path.chmod(0o000)

    for each, content in zip(urls, before, strict=True):
        response = admin_client.get(each)
        assert (response.status_code, response.content) == (200, content), each

    # Replaced by files of ours, which are then used.
    assert all(os.access(path, os.R_OK) for path in cached_files(settings))


@not_as_root
def test_a_page_is_still_served_from_a_cache_folder_that_is_not_ours(
    admin_client: TestClient, comic: Comic, settings: Settings
) -> None:
    content = admin_client.get(url(comic, 1)).content
    [page] = [path for path in cached_files(settings) if path.name == "1"]
    page.chmod(0o000)
    page.parent.chmod(0o500)

    try:
        for _ in range(2):
            response = admin_client.get(url(comic, 1))
            assert (response.status_code, response.content) == (200, content)
    finally:
        page.parent.chmod(0o755)
