"""``tankobox serve``: the supervisor, with real child processes."""

import inspect
import itertools
import json
import os
import signal
import socket
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from tankobox import cli, supervisor
from tankobox.config import Settings
from tankobox.supervisor import serve, supervise

# Every child: notes its pid, one line for each run, and can count its own runs.
_PRELUDE = """
import os, signal, subprocess, sys, time
from pathlib import Path
here = Path(sys.argv[1])
with here.joinpath(NAME + ".pids").open("a") as file:
    file.write(f"{os.getpid()}\\n")
with here.joinpath(NAME + ".times").open("a") as file:
    file.write(f"{time.monotonic()}\\n")
run = len(here.joinpath(NAME + ".pids").read_text().split())
def stop_supervisor():
    os.kill(os.getppid(), signal.SIGTERM)
    time.sleep(60)
def ready():
    here.joinpath(NAME + ".ready").touch()
def grandchild(ignore=False):
    code = "import signal, time\\n"
    if ignore:
        code += "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
    code += "print(flush=True)\\ntime.sleep(60)"
    started = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    started.stdout.readline()
    with here.joinpath(NAME + ".grandchildren").open("a") as file:
        file.write(f"{started.pid}\\n")
    return started.pid
def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # One that has ended and that nobody has reaped runs nothing.
    stat = Path(f"/proc/{pid}/stat")
    return not stat.exists() or stat.read_bytes().rpartition(b")")[2].split()[0] != b"Z"
"""

_SLEEP = "ready()\ntime.sleep(60)"
_STUBBORN = "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" + _SLEEP


@pytest.fixture(autouse=True)
def harmless_signals() -> Iterator[None]:
    """So that a supervisor that fails to catch a signal doesn't take pytest with it."""

    def ignore(signum: int, frame: FrameType | None) -> None:
        pass

    previous = {number: signal.signal(number, ignore) for number in (signal.SIGTERM, signal.SIGINT)}
    yield
    for number, handler in previous.items():
        signal.signal(number, handler)


def command(folder: Path, name: str, body: str) -> list[str]:
    script = folder / f"{name}.py"
    script.write_text(f"NAME = {name!r}\n{_PRELUDE}\n{textwrap.dedent(body)}")
    return [sys.executable, str(script), str(folder)]


def numbers(folder: Path, file: str) -> list[float]:
    path = folder / file
    return [float(line) for line in path.read_text().split()] if path.exists() else []


def pids(folder: Path, name: str, kind: str = "pids") -> list[int]:
    return [int(number) for number in numbers(folder, f"{name}.{kind}")]


def alive(pid: int) -> bool:
    """Whether it is running: one that has ended and that nobody has reaped is not."""
    try:
        os.kill(pid, 0)
        stat = Path(f"/proc/{pid}/stat").read_bytes()
    except ProcessLookupError:
        return False
    except FileNotFoundError:
        # There is no /proc, as on macOS, which reaps orphans at once.
        return True
    return stat.rpartition(b")")[2].split()[0] != b"Z"


def wait_for(check: Callable[[], object], seconds: float = 20.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def all_gone(folder: Path, *names: str) -> None:
    started = [
        p for name in names for kind in ("pids", "grandchildren") for p in pids(folder, name, kind)
    ]
    assert started
    # A grandchild is reaped by whoever it was handed to, which takes a moment.
    wait_for(lambda: not any(alive(pid) for pid in started), 5)


def test_restarts_a_crashed_process(tmp_path: Path) -> None:
    commands = {
        "web": command(tmp_path, "web", _SLEEP),
        "worker": command(
            tmp_path,
            "worker",
            """
            if run == 1:
                sys.exit(7)
            stop_supervisor()
            """,
        ),
    }

    assert supervise(commands, first_delay=0.01) == 0

    assert len(pids(tmp_path, "worker")) == 2
    assert len(pids(tmp_path, "web")) == 1, "the other process is left running"
    all_gone(tmp_path, "web", "worker")


def test_exits_with_1_after_too_many_crashes(tmp_path: Path) -> None:
    commands = {
        "web": command(tmp_path, "web", _SLEEP),
        "worker": command(tmp_path, "worker", "sys.exit(1)"),
    }

    assert supervise(commands, max_restarts=2, first_delay=0.3) == 1

    assert len(pids(tmp_path, "worker")) == 3
    all_gone(tmp_path, "web", "worker")


def test_the_limits_are_five_restarts_in_a_minute_and_twenty_seconds_to_stop() -> None:
    defaults = {p.name: p.default for p in inspect.signature(supervise).parameters.values()}
    assert defaults["max_restarts"] == 5
    assert defaults["window_seconds"] == 60
    assert defaults["stop_seconds"] == 20


def test_a_clean_exit_that_nobody_asked_for_is_a_crash(tmp_path: Path) -> None:
    commands = {"web": command(tmp_path, "web", "sys.exit(0)")}

    assert supervise(commands, max_restarts=1, first_delay=0.01) == 1

    assert len(pids(tmp_path, "web")) == 2


def test_each_restart_waits_longer(tmp_path: Path) -> None:
    commands = {"web": command(tmp_path, "web", "sys.exit(1)")}

    assert supervise(commands, max_restarts=3, first_delay=0.2) == 1

    times = numbers(tmp_path, "web.times")
    gaps = [later - earlier for earlier, later in itertools.pairwise(times)]
    assert gaps[0] >= 0.2 and gaps[1] >= 0.4 and gaps[2] >= 0.8


def test_crashes_older_than_the_window_are_forgotten(tmp_path: Path) -> None:
    commands = {
        "web": command(
            tmp_path,
            "web",
            """
            if run < 4:
                time.sleep(0.3)
                sys.exit(1)
            stop_supervisor()
            """,
        )
    }

    assert supervise(commands, max_restarts=1, window_seconds=0.2, first_delay=0.01) == 0

    assert len(pids(tmp_path, "web")) == 4


def test_a_replacement_waits_until_the_old_one_and_its_children_are_gone(tmp_path: Path) -> None:
    commands = {
        "worker": command(
            tmp_path,
            "worker",
            """
            if run == 1:
                grandchild(ignore=True)
                os.kill(os.getpid(), signal.SIGKILL)
            old = int(here.joinpath("worker.grandchildren").read_text())
            here.joinpath("old_still_running").write_text(str(int(alive(old))))
            stop_supervisor()
            """,
        )
    }

    assert supervise(commands, first_delay=0.01) == 0

    assert (tmp_path / "old_still_running").read_text() == "0"


def test_one_that_ended_and_that_nobody_reaps_does_not_hold_up_the_replacement() -> None:
    # A process whose child ends in a group of its own, and which never waits for it.
    code = (
        "import os, time\n"
        "pid = os.fork()\n"
        "if pid == 0:\n"
        "    os.setsid()\n"
        "    os._exit(0)\n"
        "os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)\n"
        "print(pid, flush=True)\n"
        "time.sleep(60)"
    )
    with subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE) as parent:
        try:
            assert parent.stdout is not None
            group = int(parent.stdout.readline())

            assert supervisor._group_gone(group)
        finally:
            parent.kill()


def test_a_leftover_that_cannot_be_killed_is_reported_once_while_the_replacement_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # As one stuck on a network share that is gone, which not even SIGKILL ends.
    looks: list[int] = []

    def stuck(group: int) -> bool:
        looks.append(group)
        if len(looks) == 30:
            os.kill(os.getpid(), signal.SIGTERM)
        return False

    monkeypatch.setattr(supervisor, "_group_gone", stuck)
    monkeypatch.setattr(supervisor, "_STUCK_SECONDS", 0.2, raising=False)
    monkeypatch.setattr(supervisor, "_REAP_SECONDS", 0.1)

    assert supervise({"worker": command(tmp_path, "worker", "sys.exit(1)")}, first_delay=0.01) == 0

    assert len(pids(tmp_path, "worker")) == 1, "no second one beside what is left of the first"
    said = [r.message for r in caplog.records if "not started again" in r.message]
    assert said == [
        "something the worker process left running cannot be killed, so it is not started again"
        " until that ends"
    ]


def refuse_to_signal(group: int, number: int) -> None:
    raise PermissionError


@pytest.mark.parametrize(
    ("platform", "states", "gone"),
    [
        ("linux", [b"S"], False),
        ("linux", [b"Z"], True),
        ("linux", [], True),
        # macOS refuses a group that holds only ended processes.
        ("darwin", [], True),
    ],
)
def test_a_group_that_may_not_be_signalled_is_gone_only_once_nothing_in_it_runs(
    monkeypatch: pytest.MonkeyPatch, platform: str, states: list[bytes], gone: bool
) -> None:
    monkeypatch.setattr(supervisor.os, "killpg", refuse_to_signal)
    monkeypatch.setattr(supervisor.sys, "platform", platform)
    monkeypatch.setattr(supervisor, "_states", lambda group: iter(states))

    assert supervisor._kill_group(12345) is not gone


def test_no_replacement_starts_while_what_is_left_may_not_be_signalled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[int] = []

    def states(group: int) -> Iterator[bytes]:
        # Of the first run only: the replacement is looked at when the supervisor stops.
        if group != pids(tmp_path, "worker")[0]:
            return
        assert len(pids(tmp_path, "worker")) == 1, "a replacement was started too soon"
        looks.append(group)
        # Running for a few looks, then ended.
        yield b"S" if len(looks) < 5 else b"Z"

    monkeypatch.setattr(supervisor.os, "killpg", refuse_to_signal)
    monkeypatch.setattr(supervisor.sys, "platform", "linux")
    monkeypatch.setattr(supervisor, "_states", states)
    body = """
        if run == 1:
            sys.exit(1)
        stop_supervisor()
        """

    assert supervise({"worker": command(tmp_path, "worker", body)}, first_delay=0.01) == 0

    assert len(looks) >= 5
    assert len(pids(tmp_path, "worker")) == 2


def test_what_a_stopped_process_leaves_running_is_killed(tmp_path: Path) -> None:
    body = "grandchild(ignore=True)\ntime.sleep(0.2)\nstop_supervisor()"

    assert supervise({"worker": command(tmp_path, "worker", body)}) == 0

    all_gone(tmp_path, "worker")


def _supervising(
    folder: Path, commands: dict[str, list[str]], **options: Any
) -> subprocess.Popen[str]:
    code = (
        "import json, sys\n"
        "from tankobox.logs import configure_logging\n"
        "from tankobox.supervisor import supervise\n"
        "configure_logging()\n"
        "commands, options = json.loads(sys.argv[1])\n"
        "sys.exit(supervise(commands, **options))"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, json.dumps([commands, options])],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        wait_for(lambda: all((folder / f"{name}.ready").exists() for name in commands))
    except AssertionError:
        process.kill()
        raise
    return process


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_sigterm_stops_both_and_exits_0(tmp_path: Path, number: signal.Signals) -> None:
    commands = {name: command(tmp_path, name, _SLEEP) for name in ("web", "worker")}
    process = _supervising(tmp_path, commands)

    process.send_signal(number)
    process.communicate(timeout=10)

    assert process.returncode == 0
    assert len(pids(tmp_path, "web")) == len(pids(tmp_path, "worker")) == 1
    all_gone(tmp_path, "web", "worker")


def test_a_process_that_ignores_sigterm_is_killed_after_the_limit(tmp_path: Path) -> None:
    commands = {
        "web": command(tmp_path, "web", _SLEEP),
        "worker": command(tmp_path, "worker", "grandchild(ignore=True)\n" + _STUBBORN),
    }
    process = _supervising(tmp_path, commands, stop_seconds=1.0)

    asked = time.monotonic()
    process.send_signal(signal.SIGTERM)
    output, _ = process.communicate(timeout=10)

    assert process.returncode == 0
    assert time.monotonic() - asked >= 1.0
    assert "worker process did not stop" in output
    all_gone(tmp_path, "web", "worker")


def test_each_death_is_logged_as_one_line_of_json(tmp_path: Path) -> None:
    commands = {
        "web": command(tmp_path, "web", "sys.exit(3)"),
        "worker": command(tmp_path, "worker", "os.kill(os.getpid(), signal.SIGKILL)"),
    }
    code = (
        "import json, sys\n"
        "from tankobox.logs import configure_logging\n"
        "from tankobox.supervisor import supervise\n"
        "configure_logging()\n"
        "name, command = json.loads(sys.argv[1])\n"
        "sys.exit(supervise({name: command}, max_restarts=0))"
    )

    messages = []
    for name, started in commands.items():
        done = subprocess.run(
            [sys.executable, "-c", code, json.dumps([name, started])],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert done.returncode == 1
        messages += [json.loads(line)["message"] for line in done.stdout.splitlines()]

    assert "the web process exited with code 3" in messages
    assert "the worker process was killed by SIGKILL" in messages


def test_a_signal_before_the_processes_start_starts_nothing(tmp_path: Path) -> None:
    commands = {"web": command(tmp_path, "web", _SLEEP)}

    assert supervise(commands, received=[signal.SIGTERM]) == 0

    assert pids(tmp_path, "web") == []


def test_a_signal_between_the_two_starts_starts_only_the_first_and_stops_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    popen = subprocess.Popen
    started: list[subprocess.Popen[bytes]] = []

    def start(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
        started.append(popen(*args, **kwargs))
        os.kill(os.getpid(), signal.SIGTERM)
        return started[-1]

    monkeypatch.setattr(supervisor.subprocess, "Popen", start)
    commands = {name: command(tmp_path, name, _SLEEP) for name in ("web", "worker")}

    assert supervise(commands) == 0

    assert len(started) == 1
    assert started[0].returncode is not None


def test_a_process_that_cannot_be_started_leaves_nothing_running(tmp_path: Path) -> None:
    commands = {
        "web": command(tmp_path, "web", _SLEEP),
        "worker": [str(tmp_path / "no-such-program")],
    }

    with pytest.raises(OSError):
        supervise(commands)

    wait_for(lambda: not any(alive(pid) for pid in pids(tmp_path, "web")), 5)


# serve


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("config", "libraries"):
        (tmp_path / name).mkdir()
        monkeypatch.setenv(f"TANKOBOX_{name.upper()}_DIR", str(tmp_path / name))
    return tmp_path


@pytest.fixture
def supervised(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, list[str]]]:
    """What ``serve`` asked to have supervised, without starting it."""
    asked: list[dict[str, list[str]]] = []

    def record(commands: dict[str, list[str]], **options: Any) -> int:
        asked.append(commands)
        return 0

    monkeypatch.setattr(supervisor, "supervise", record)
    return asked


def logged(capsys: pytest.CaptureFixture[str]) -> list[dict[str, str]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_serve_migrates_and_then_runs_web_and_worker(
    folders: Path, supervised: list[dict[str, list[str]]]
) -> None:
    assert serve() == 0

    assert Settings().database_path.is_file()
    assert supervised == [
        {
            "web": [sys.executable, "-m", "tankobox.cli", "web"],
            "worker": [sys.executable, "-m", "tankobox.cli", "worker"],
        }
    ]


def test_a_failed_migration_starts_nothing(
    folders: Path,
    supervised: list[dict[str, list[str]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    Settings().database_path.write_bytes(b"this is not a database" * 100)

    assert serve() == 1

    assert supervised == []
    last = logged(capsys)[-1]
    assert last["level"] == "ERROR"
    assert "nothing was started" in last["message"]


def test_sigterm_during_the_migration_starts_nothing(
    folders: Path, supervised: list[dict[str, list[str]]], monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade = supervisor.upgrade

    def interrupted(engine: Any) -> None:
        os.kill(os.getpid(), signal.SIGTERM)
        upgrade(engine)

    monkeypatch.setattr(supervisor, "upgrade", interrupted)

    assert serve() == 0

    assert supervised == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_config_folder_that_cannot_be_written_is_explained(
    folders: Path,
    supervised: list[dict[str, list[str]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    (folders / "config").chmod(0o500)
    try:
        assert serve() == 1
    finally:
        (folders / "config").chmod(0o700)

    assert supervised == []
    (entry,) = logged(capsys)
    assert "cannot write to" in entry["message"] and "PUID" in entry["message"]
    assert "exception" not in entry


def test_a_missing_libraries_folder_is_explained_and_does_not_stop_the_server(
    folders: Path,
    supervised: list[dict[str, list[str]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    (folders / "libraries").rmdir()

    assert serve() == 0

    assert supervised
    assert any("there is no folder" in entry["message"] for entry in logged(capsys))


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
def test_a_library_folder_that_cannot_be_read_is_named(
    folders: Path,
    supervised: list[dict[str, list[str]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    locked = folders / "libraries" / "comics"
    locked.mkdir(mode=0)
    (folders / "libraries" / "manga").mkdir()
    try:
        assert serve() == 0
    finally:
        locked.chmod(0o700)

    warnings = [e["message"] for e in logged(capsys) if e["level"] == "WARNING"]
    (warning,) = warnings
    assert str(locked) in warning and "may not read" in warning


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as answer:
            return bool(answer.status == 200)
    except OSError, urllib.error.URLError:
        return False


def serving(folders: Path, port: int) -> subprocess.Popen[bytes]:
    with (folders / "log").open("wb") as log:
        return subprocess.Popen(
            [sys.executable, "-m", "tankobox.cli", "serve"],
            stdout=log,
            stderr=subprocess.STDOUT,
            env=os.environ | {"TANKOBOX_PORT": str(port)},
        )


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_signal_while_serve_is_still_importing_starts_nothing(
    folders: Path, number: signal.Signals
) -> None:
    # Sent as SQLAlchemy is first imported, which is early in the slow part of starting.
    code = textwrap.dedent(f"""
        import os, sys

        class Signal:
            def find_spec(self, name, path=None, target=None):
                if name == "sqlalchemy":
                    sys.meta_path.remove(self)
                    os.kill(os.getpid(), {int(number)})

        sys.meta_path.insert(0, Signal())
        from tankobox import cli

        sys.exit(cli.main(["serve"]))
    """)

    ended = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)

    assert ended.returncode == 0, ended.stderr
    assert "told to stop while starting" in ended.stdout
    assert ended.stderr == ""


def test_serve_runs_a_healthy_server_and_stops_it_on_sigterm(folders: Path) -> None:
    port = free_port()
    process = serving(folders, port)
    try:
        wait_for(lambda: healthy(port), 30)
        process.send_signal(signal.SIGTERM)
        assert process.wait(25) == 0
    finally:
        process.kill()

    assert not healthy(port)
    log = (folders / "log").read_text()
    assert "Setup code" in log
    assert "did not stop" not in log and "Traceback" not in log


def test_a_web_process_that_cannot_listen_exits_with_3(folders: Path) -> None:
    with socket.socket() as taken:
        taken.bind(("0.0.0.0", 0))
        taken.listen()
        process = serving(folders, int(taken.getsockname()[1]))
        try:
            wait_for(
                lambda: "the web process exited with code 3" in (folders / "log").read_text(), 30
            )
            process.send_signal(signal.SIGTERM)
            assert process.wait(25) == 0
        finally:
            process.kill()


def test_the_command_line_runs_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(supervisor, "serve", lambda received: 1)

    assert cli.main(["serve"]) == 1
