"""Finite timing and cancellation primitives for the disposable wire fixture."""

from queue import Empty, Queue
import socket
from threading import Lock, Thread
from time import monotonic


DRAIN_SECONDS = 20
CLEANUP_SECONDS = 60


def remaining(deadline, ceiling, *, clock=monotonic):
    """Return a positive budget clipped to both the local and outer limits."""
    amount = min(ceiling, deadline - clock())
    if amount <= 0:
        raise TimeoutError("Fixture deadline exhausted")
    return amount


class OwnedSockets:
    """Track only active sockets of the synthetic capacity fixture."""

    def __init__(self):
        self._lock = Lock()
        self._active = {}
        self._cancelled = False

    def replace(self, owner, channel):
        """Publish a socket before its first blocking operation."""
        with self._lock:
            if self._cancelled:
                channel.close()
                raise TimeoutError("Capacity transport cancelled")
            self._active[owner] = channel

    def remove(self, owner):
        """Forget a connection being closed by its owning worker."""
        with self._lock:
            self._active.pop(owner, None)

    def cancel(self):
        """Interrupt read, write and handshake for this exact set of sockets."""
        with self._lock:
            self._cancelled = True
            channels = tuple(self._active.values())
            self._active.clear()
        for channel in channels:
            try:
                channel.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            finally:
                channel.close()


def run_lanes(actions, deadline, stop, cancel, *, clock=monotonic):
    """Wait for lane results, cancel on failure, and never join past the drain."""
    replies = Queue()

    def invoke(action):
        try:
            action()
        except BaseException as error:
            stop.set()
            replies.put(error)
        else:
            replies.put(None)

    workers = [Thread(target=invoke, args=(action,), daemon=True) for action in actions]
    error = None
    try:
        for worker in workers:
            worker.start()
        # Keep a small part of the outer budget for socket cancellation and joins.
        for _ in workers:
            try:
                outcome = replies.get(timeout=remaining(deadline - .25, float("inf"), clock=clock))
            except (Empty, TimeoutError):
                error = TimeoutError("Capacity drain did not finish")
                break
            if outcome is not None:
                error = outcome
                break
    finally:
        stop.set()
        cancel()
        for worker in workers:
            if worker.ident is not None and worker.is_alive():
                worker.join(max(0, deadline - clock()))
    unfinished = sum(worker.is_alive() for worker in workers)
    if unfinished and error is None:
        error = TimeoutError("Capacity lanes did not acknowledge cancellation")
    return error, unfinished


def bounded_cleanup(action, deadline, *, clock=monotonic):
    """Never report cleanup verified until its complete verification returns."""
    reply = Queue(maxsize=1)

    def invoke():
        try:
            action()
        except BaseException as error:
            reply.put(error)
        else:
            reply.put(None)

    worker = Thread(target=invoke, daemon=True)
    worker.start()
    try:
        error = reply.get(timeout=remaining(deadline, float("inf"), clock=clock))
    except (Empty, TimeoutError) as error:
        raise TimeoutError("Disposable fixture cleanup unconfirmed at deadline") from error
    if error is not None:
        raise RuntimeError("Disposable fixture cleanup unconfirmed") from error


def check_cleanup_steps(steps, deadline, report, *, clock=monotonic):
    """Record independent step results while the shared budget permits."""
    results = {}
    for name, check in steps:
        if clock() >= deadline:
            result = "unconfirmed_budget"
        else:
            try:
                result = check()
            except (TimeoutError, OSError):
                result = "unconfirmed_io"
            except Exception:
                result = "unconfirmed_check"
        results[name] = result
        report(name,result)
    return results
