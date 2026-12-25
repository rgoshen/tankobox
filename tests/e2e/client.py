"""What ``test_container.sh`` asks of a running server, with only the standard library.

It runs on the machine that runs Docker, so it keeps to what Python 3.12 understands. The
server's address and the signed-in session are kept in the file named by ``CLIENT_STATE``, and
the password comes from ``CLIENT_PASSWORD``.
"""

import http.client
import json
import os
import re
import sys
import time
from pathlib import Path

STATE = Path(os.environ.get("CLIENT_STATE", "client.json"))


def load() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(**changes: object) -> None:
    STATE.write_text(json.dumps(load() | changes))


def request(method: str, path: str, body: object = None) -> tuple:
    state = load()
    connection = http.client.HTTPConnection("127.0.0.1", state["port"], timeout=120)
    headers = {"X-Tankobox": "1", "Accept": "text/html" if path == "/" else "*/*"}
    if cookie := state.get("cookie"):
        headers["Cookie"] = cookie
    payload = None
    if body is not None:
        payload, headers["Content-Type"] = json.dumps(body), "application/json"
    connection.request(method, path, payload, headers)
    answer = connection.getresponse()
    data = answer.read()
    if set_cookie := answer.getheader("set-cookie"):
        save(cookie=set_cookie.split(";")[0])
    connection.close()
    return answer.status, {k.lower(): v for k, v in answer.getheaders()}, data


def fetch(method: str, path: str, body: object = None, expect: tuple = (200, 201, 202)) -> object:
    status, _, data = request(method, path, body)
    check(status in expect, f"{method} {path} answered {status}: {data[:300]!r}")
    return json.loads(data) if data else None


def check(true: object, message: str) -> None:
    if not true:
        sys.exit(f"FAILED: {message}")


def wait_for(found, what: str, seconds: float = 180.0):
    deadline = time.monotonic() + seconds
    while not (result := found()):
        check(time.monotonic() < deadline, f"timed out waiting for {what}")
        time.sleep(0.5)
    return result


def port(number: str) -> None:
    save(port=int(number))


def setup(code: str) -> None:
    body = {"code": code, "username": "admin", "password": os.environ["CLIENT_PASSWORD"]}
    fetch("POST", "/api/setup", body)


def login(expected: str = "200") -> None:
    body = {"username": "admin", "password": os.environ["CLIENT_PASSWORD"]}
    status, _, data = request("POST", "/api/login", body)
    check(status == int(expected), f"signing in answered {status}, not {expected}: {data!r}")


def signed_out() -> None:
    fetch("GET", "/api/me", expect=(401,))


def web_app() -> None:
    status, _, page = request("GET", "/")
    check(status == 200 and b'id="root"' in page, "the web app's page was not served")
    script = re.search(rb'src="(/assets/[^"]+\.js)"', page)
    check(script, "the page names no script")
    status, headers, _ = request("GET", script[1].decode())
    check(status == 200 and "immutable" in headers["cache-control"], "its script was not served")


def folders(*expected: str) -> None:
    listed = fetch("GET", "/api/folders")
    names = sorted(folder["name"] for folder in listed["folders"])
    check(listed["mounted"] and names == sorted(expected), f"the libraries folder lists {names}")


def add(name: str, kind: str, path: str) -> None:
    fetch("POST", "/api/libraries", {"name": name, "type": kind, "path": path})


def library_id(name: str) -> int:
    return next(lib["id"] for lib in fetch("GET", "/api/libraries") if lib["name"] == name)


def scan_of(name: str) -> dict:
    wanted = library_id(name)
    jobs = fetch("GET", "/api/jobs/latest-scans")
    return next((job for job in jobs if job["library_id"] == wanted), {})


def scan(name: str) -> None:
    fetch("POST", f"/api/libraries/{library_id(name)}/scan")


def scanned(name: str, count: str) -> None:
    def done() -> dict:
        job = scan_of(name)
        return job if job.get("state") not in (None, "queued", "running") else {}

    job = wait_for(done, f"the scan of {name}")
    check(job["state"] == "done", f"the scan of {name} ended {job['state']}: {job['failures']}")
    total = fetch("GET", f"/api/comics?library={library_id(name)}&limit=1")["total"]
    check(total == int(count), f"{name} holds {total} comics, not {count}")


def running_scan(name: str) -> None:
    """Waits for the scan to be part way through, and prints its job id."""

    def part_way() -> dict:
        job = scan_of(name)
        return job if job.get("state") == "running" and job["done"] >= 1 else {}

    print(wait_for(part_way, f"the scan of {name} to be running")["id"])


def finished(job: str) -> None:
    def ended() -> dict:
        found = next(j for j in fetch("GET", "/api/jobs") if j["id"] == int(job))
        return found if found["state"] not in ("queued", "running") else {}

    found = wait_for(ended, f"job {job}", 240)
    check(found["state"] == "done", f"job {job} ended {found['state']}: {found['failures']}")


def comics(library: str) -> list:
    return fetch("GET", f"/api/comics?library={library_id(library)}&limit=100")["items"]


def image(path: str, what: str) -> None:
    """Fetches a real image: a placeholder or an error is never kept by a browser."""

    def made() -> tuple:
        answer = request("GET", path)
        return answer if answer[0] != 202 else ()

    status, headers, data = wait_for(made, what)
    check(status == 200, f"{what} answered {status}: {data[:200]!r}")
    check(headers["content-type"].startswith("image/"), f"{what} is {headers['content-type']}")
    check("immutable" in headers["cache-control"], f"{what} is a placeholder")


def images(library: str, width: str) -> None:
    """The cover of every comic, and its first page as it is and resized."""
    found = comics(library)
    check(found, f"{library} is empty")
    for comic in found:
        base, name = f"/api/comics/{comic['id']}", comic["file_name"]
        version = f"v={comic['fingerprint']}"
        image(f"{base}/cover?{version}", f"the cover of {name}")
        image(f"{base}/pages/0?{version}", f"the first page of {name}")
        image(f"{base}/pages/0?width={width}&{version}", f"the resized first page of {name}")


def draw(library: str, width: str, count: str) -> None:
    """Asks for pages to be drawn, without minding how it goes: the server may be stopping."""
    for comic in comics(library)[: int(count)]:
        try:
            request("GET", f"/api/comics/{comic['id']}/pages/0?width={width}")
        except OSError:
            return
        except http.client.HTTPException:
            return


if __name__ == "__main__":
    globals()[sys.argv[1].replace("-", "_")](*sys.argv[2:])
