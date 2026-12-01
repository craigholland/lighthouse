"""Test-owned transaction capabilities for pure orchestration and legacy fixtures."""

from contextlib import contextmanager


class NoopTransactions:
    """Declare that a pure test double has no external transaction/resource lifetime.

    This is never production wiring or PostgreSQL transaction evidence. Actual
    atomicity, readonly enforcement and concurrency use the real PostgreSQL fixture.
    """

    @contextmanager
    def transaction(self, *, read_only=False):
        yield


class MemoryTransactions:
    """Roll back immutable dictionary values for focused account-registration tests."""

    def __init__(self, *repositories):
        self.repositories = repositories
        self.depth = 0
        self.failed = False
        self.lose_commit_ack = False

    @contextmanager
    def transaction(self, *, read_only=False):
        outer = self.depth == 0
        if outer:
            self.failed = False
            snapshots = [repository.rows.copy() for repository in self.repositories]
        self.depth += 1
        try:
            yield
            if outer and self.failed:
                raise RuntimeError("Fixture transaction is rollback-only")
        except BaseException:
            self.failed = True
            if outer:
                for repository, snapshot in zip(self.repositories, snapshots):
                    repository.rows.clear()
                    repository.rows.update(snapshot)
            raise
        finally:
            self.depth -= 1
        if outer and self.lose_commit_ack:
            self.lose_commit_ack = False
            raise OSError("Fixture committed before acknowledgement failed")
