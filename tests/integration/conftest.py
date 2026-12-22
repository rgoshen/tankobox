import pytest

from archive_support import require_unar


@pytest.fixture
def unar() -> None:
    require_unar()
