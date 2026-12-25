import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from tankobox.config import Settings


@pytest.fixture(autouse=True)
def no_tankobox_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.upper().startswith("TANKOBOX_"):
            monkeypatch.delenv(name)


def test_defaults_match_container_paths() -> None:
    s = Settings()
    assert (s.config_dir, s.libraries_dir, s.port) == (Path("/config"), Path("/libraries"), 8080)
    assert (s.output_dir, s.scan_interval_minutes, s.trusted_proxies) == (Path("/output"), 60, [])


def test_values_come_from_tankobox_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TANKOBOX_CONFIG_DIR", "/data/config")
    monkeypatch.setenv("TANKOBOX_LIBRARIES_DIR", "/data/libraries")
    monkeypatch.setenv("TANKOBOX_OUTPUT_DIR", "/data/output")
    monkeypatch.setenv("TANKOBOX_PORT", "9000")
    monkeypatch.setenv("TANKOBOX_SCAN_INTERVAL_MINUTES", "15")
    monkeypatch.setenv("TANKOBOX_TRUSTED_PROXIES", '["10.0.0.1", "10.0.0.2"]')

    s = Settings()

    assert s.config_dir == Path("/data/config")
    assert s.libraries_dir == Path("/data/libraries")
    assert s.output_dir == Path("/data/output")
    assert s.port == 9000
    assert s.scan_interval_minutes == 15
    assert s.trusted_proxies == ["10.0.0.1", "10.0.0.2"]


@pytest.mark.parametrize(
    "name, value",
    [
        ("TANKOBOX_PORT", "0"),
        ("TANKOBOX_PORT", "65536"),
        ("TANKOBOX_PORT", "http"),
        ("TANKOBOX_SCAN_INTERVAL_MINUTES", "0"),
    ],
)
def test_impossible_values_are_refused(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_empty_variable_keeps_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TANKOBOX_CONFIG_DIR", "")
    assert Settings().config_dir == Path("/config")


@pytest.mark.parametrize(
    "value, expected",
    [
        ("10.0.0.1, 172.16.0.0/12", ["10.0.0.1", "172.16.0.0/12"]),
        ("10.0.0.1", ["10.0.0.1"]),
        ("fd00::1,::ffff:10.0.0.1,", ["fd00::1", "::ffff:10.0.0.1"]),
        ('["10.0.0.0/8"]', ["10.0.0.0/8"]),
    ],
)
def test_trusted_proxies_may_be_separated_by_commas(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: list[str]
) -> None:
    monkeypatch.setenv("TANKOBOX_TRUSTED_PROXIES", value)
    assert Settings().trusted_proxies == expected


@pytest.mark.parametrize("value", ["proxy.local", "*", "10.0.0.1 10.0.0.2", "[10.0.0.1", "[1]"])
def test_a_proxy_that_is_not_an_address_is_refused(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("TANKOBOX_TRUSTED_PROXIES", value)
    with pytest.raises(ValidationError, match="IP addresses or networks"):
        Settings()
