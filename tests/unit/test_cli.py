from types import ModuleType

import pytest

from tankobox import cli
from tankobox.web import app as web
from tankobox.worker import main as worker


def test_no_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 0
    assert "usage: tankobox" in capsys.readouterr().out


def test_unknown_command_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["shred"])
    assert exit_info.value.code == 2
    assert "shred" in capsys.readouterr().err


def test_help_lists_the_commands_without_reading_any_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TANKOBOX_PORT", "not a number")

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])

    assert exit_info.value.code == 0
    output = capsys.readouterr().out
    assert all(name in output for name in ("serve", "web", "worker", "reset-password"))


@pytest.mark.parametrize("name, module", [("web", web), ("worker", worker)])
def test_each_process_has_a_command(
    name: str, module: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[str] = []
    monkeypatch.setattr(module, "run", lambda: started.append(name))

    assert cli.main([name]) == 0

    assert started == [name]
