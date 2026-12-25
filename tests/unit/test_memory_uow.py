"""Where the in-memory unit of work is stricter than SQLite, to catch mistakes early."""

import pytest

from memory_uow import MemoryUnitOfWork


@pytest.mark.parametrize("kind", ["read", "write"])
def test_repositories_cannot_be_used_after_their_block_ends(kind: str) -> None:
    uow = MemoryUnitOfWork()
    with getattr(uow, kind)() as repos:
        pass

    for use in (repos.admins.exists, repos.setup_code.clear, repos.login_sessions.delete_all):
        with pytest.raises(RuntimeError, match="ended"):
            use()


def test_the_state_is_restored_when_a_nested_block_ends() -> None:
    uow = MemoryUnitOfWork()

    with uow.write():
        with uow.read():
            assert uow.active and uow.writing
        assert uow.active and uow.writing

    with uow.read():
        assert uow.active and not uow.writing
    assert not uow.active and not uow.writing
