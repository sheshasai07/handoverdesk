"""Small, exclusive-use pool of remote connections; no local database replica."""
from dataclasses import dataclass, field
from threading import Condition
from time import monotonic, perf_counter

from .connection import connect


@dataclass
class ConnectionLease:
    connection: object
    actor_cache: dict = field(default_factory=dict)
    queries: int = 0
    db_ms: float = 0
    broken: bool = False

    def execute(self, *args, **kwargs):
        self.queries += 1
        started = perf_counter()
        try:
            return self.connection.execute(*args, **kwargs)
        except Exception:
            self.broken = True
            raise
        finally:
            self.db_ms += (perf_counter() - started) * 1000

    def __getattr__(self, name):
        return getattr(self.connection, name)


class ConnectionPool:
    def __init__(self, factory=connect, *, max_size=6, idle_seconds=5, timeout=10):
        if max_size < 1:
            raise ValueError("Pool must allow at least one connection")
        self.factory, self.max_size = factory, max_size
        self.idle_seconds, self.timeout = idle_seconds, timeout
        self._condition = Condition()
        self._idle = []
        self._size = 0
        self._closed = False

    @staticmethod
    def _close(connection):
        try:
            connection.close()
        except Exception:
            pass

    def acquire(self):
        deadline = monotonic() + self.timeout
        while True:
            expired = None
            with self._condition:
                if self._closed:
                    raise RuntimeError("Connection pool is closed")
                if self._idle:
                    connection, returned_at = self._idle.pop()
                    if monotonic() - returned_at <= self.idle_seconds:
                        return ConnectionLease(connection)
                    self._size -= 1
                    expired = connection
                elif self._size < self.max_size:
                    self._size += 1
                    break
                else:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Database is busy; retry shortly")
                    self._condition.wait(remaining)
            if expired is not None:
                self._close(expired)
        try:
            connection = self.factory()
        except BaseException:
            with self._condition:
                self._size -= 1
                self._condition.notify()
            raise

        with self._condition:
            closed = self._closed
            if closed:
                self._size -= 1
                self._condition.notify()
        if closed:
            self._close(connection)
            raise RuntimeError("Connection pool is closed")
        return ConnectionLease(connection)

    def release(self, lease):
        connection = lease.connection
        discard = lease.broken
        try:
            if connection.in_transaction:
                connection.rollback()
        except Exception:
            discard = True
        lease.actor_cache.clear()
        with self._condition:
            if discard or self._closed:
                self._size -= 1
                discard = True
            else:
                self._idle.append((connection, monotonic()))
            self._condition.notify()
        if discard:
            self._close(connection)

    def close(self):
        with self._condition:
            self._closed = True
            idle, self._idle = self._idle, []
            self._size -= len(idle)
            self._condition.notify_all()
        for connection, _ in idle:
            self._close(connection)
