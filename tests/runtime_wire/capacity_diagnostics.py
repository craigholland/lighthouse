"""Instrument only an explicitly enabled disposable capacity backend."""

from collections import Counter
from contextvars import ContextVar
from datetime import timedelta
from itertools import count
import json
from threading import Lock
from time import monotonic
from types import SimpleNamespace

from sqlalchemy import text

from src.backend.domain.errors.runtime_presence import PresenceAdmissionExhaustedError
from src.backend.infrastructure.database.repositories.registry_repository import SqlRegistryRepository
from src.backend.infrastructure.database.repositories.runtime_presence_issuance import SqlRuntimePresenceIssuanceStore
from src.backend.services.runtime_presence_issuance import RuntimePresenceIssuance

_trace = ContextVar("fixture_capacity_issuance",default=None)
_ROLLING = timedelta(seconds=60)


def install():
    """Add bounded read-only diagnostics to the private fixture process, never admission decisions."""
    issue = RuntimePresenceIssuance.issue
    replay = RuntimePresenceIssuance._replay
    serialize = SqlRegistryRepository.serialize
    open_counts = SqlRuntimePresenceIssuanceStore.open_counts
    charge = SqlRuntimePresenceIssuanceStore._charge
    serial, counts, lock = count(1),Counter(),Lock()
    samples = 0

    def observe_issue(self, request, machine_fingerprint):
        nonlocal samples
        with lock:
            ordinal = next(serial)
        state = SimpleNamespace(start=monotonic(),id=ordinal,stage=request.purpose,mode="new",
                                wait_ms=None,now=None,open=None,cause=None,windows=None)
        slot = _trace.set(state)
        outcome = "failed_other"
        try:
            result = issue(self,request,machine_fingerprint)
            outcome = state.mode
            return result
        except PresenceAdmissionExhaustedError:
            outcome = "denied"
            raise
        finally:
            _trace.reset(slot)
            with lock:
                counts[outcome] += 1
                if outcome == "denied" and samples < 24:
                    samples += 1
                    print("fixture-capacity-sample "+json.dumps({
                        "request":state.id,"stage":state.stage,"outcome":"denied",
                        "cause":state.cause,"post_lock_pg_epoch_s":state.now.timestamp() if state.now else None,
                        "open_counts":state.open,"windows":state.windows,"registry_wait_ms":state.wait_ms,
                        "request_ms":round((monotonic()-state.start)*1000,3),
                    }),flush=True)
                if ordinal % 100 == 0:
                    print("fixture-capacity-counts "+json.dumps(dict(counts)),flush=True)

    def observe_replay(self,*args):
        state = _trace.get()
        if state is not None:
            state.mode = "exact_replayed"
        return replay(self,*args)

    def observe_lock(self):
        state = _trace.get()
        started = monotonic()
        result = serialize(self)
        if state is not None:
            state.wait_ms = round((monotonic()-started)*1000,3)
        return result

    def observe_open(self, runtime, certificate, now):
        result = open_counts(self,runtime,certificate,now)
        state = _trace.get()
        if state is not None:
            state.open = dict(zip(("presence_global","presence_pair","legacy_pair"),result,strict=True))
            state.now = now
            if result[0]>=400 or result[1]+result[2]>=4:
                state.cause = "open_global" if result[0]>=400 else "open_pair"
                if samples < 24:
                    state.windows = window_snapshot(self,certificate,now)
            state.certificate = certificate  # Process memory only; never emitted.
        return result

    def observe_charge(self, certificate, now):
        state = _trace.get()
        try:
            return charge(self,certificate,now)
        except PresenceAdmissionExhaustedError:
            if state is not None:
                state.cause = "global_window" if certificate is None else "certificate_window"
                if samples < 24:
                    state.windows = window_snapshot(self,state.certificate,now)
            raise

    RuntimePresenceIssuance.issue = observe_issue
    RuntimePresenceIssuance._replay = observe_replay
    SqlRegistryRepository.serialize = observe_lock
    SqlRuntimePresenceIssuanceStore.open_counts = observe_open
    SqlRuntimePresenceIssuanceStore._charge = observe_charge


def window_snapshot(store, certificate, now):
    """Inspect only the two locked fixture windows; report counts and first expiry delay."""
    result = {}
    for global_scope, accepted in store._db.execute(text("""
        SELECT machine_certificate_uid IS NULL, accepted
        FROM runtime_presence_admission
        WHERE machine_certificate_uid IS NULL OR machine_certificate_uid=:certificate
    """),{"certificate":certificate}):
        live = [value for value in accepted if value>now-_ROLLING]
        result["global" if global_scope else "certificate"] = {
            "count":len(live),"oldest_expiry_ms":round((live[0]+_ROLLING-now).total_seconds()*1000,3) if live else None,
        }
    return result
