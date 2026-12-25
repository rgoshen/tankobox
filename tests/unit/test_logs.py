import json
import logging

import pytest

from tankobox.logs import configure_logging


def lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, str]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_each_record_is_one_json_line(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    logging.getLogger("tankobox.test").info("scanned %s comics", 3)

    (line,) = lines(capsys)

    assert line["level"] == "INFO"
    assert line["logger"] == "tankobox.test"
    assert line["message"] == "scanned 3 comics"
    assert line["time"].endswith("+00:00")


def test_text_from_outside_cannot_start_a_new_line(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    forged = 'x\n{"level": "CRITICAL"}\r\u2028y'
    logging.getLogger("tankobox.test").info("name: %s", forged)

    output = capsys.readouterr().out

    assert len(output.splitlines()) == 1
    assert json.loads(output)["message"] == f"name: {forged}"


def test_a_traceback_stays_on_the_same_line(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    try:
        raise RuntimeError("broken")
    except RuntimeError:
        logging.getLogger("tankobox.test").exception("failed")

    (line,) = lines(capsys)

    assert "RuntimeError: broken" in line["exception"]


@pytest.mark.parametrize("name", ["uvicorn", "uvicorn.error", "uvicorn.access"])
def test_uvicorn_logs_the_same_way(capsys: pytest.CaptureFixture[str], name: str) -> None:
    logger = logging.getLogger(name)
    logger.addHandler(logging.StreamHandler())
    logger.propagate = False

    configure_logging()
    logger.info("started")

    assert [line["logger"] for line in lines(capsys)] == [name]
    assert capsys.readouterr().err == ""
