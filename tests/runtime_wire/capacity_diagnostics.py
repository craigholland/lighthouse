"""Instrument only an explicitly enabled disposable capacity backend."""

from collections import Counter, deque
from contextvars import ContextVar
from datetime import timedelta
from itertools import count
import json
from pathlib import Path
from threading import Lock
from time import monotonic
from types import SimpleNamespace

from sqlalchemy import text

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import PresenceAdmissionExhaustedError, PresenceAdmissionHeldError
from src.backend.infrastructure.database.repositories.registry_repository import SqlRegistryRepository
from src.backend.infrastructure.database.repositories.runtime_presence_issuance import SqlRuntimePresenceIssuanceStore
from src.backend.services.runtime_presence_issuance import RuntimePresenceIssuance

_trace = ContextVar("fixture_capacity_issuance",default=None)
_ROLLING = timedelta(seconds=60)
_SAMPLE_LIMIT = 24
_FAILURE_RING = Path('/state/capacity-failures.json')


def install():
    """Add bounded read-only diagnostics to the private fixture process, never admission decisions."""
    issue = RuntimePresenceIssuance.issue
    replay = RuntimePresenceIssuance._replay
    serialize = SqlRegistryRepository.serialize
    open_counts = SqlRuntimePresenceIssuanceStore.open_counts
    charge = SqlRuntimePresenceIssuanceStore._charge
    serial, counts, lock = count(1),Counter(),Lock()
    samples = 0
    recent = deque(maxlen=_SAMPLE_LIMIT)

    def observe_issue(self, request, machine_fingerprint):
        nonlocal samples
        with lock:
            ordinal = next(serial)
        state = SimpleNamespace(start=monotonic(),id=ordinal,stage=request.purpose,mode="new",
                                wait_ms=None,now=None,open=None,cause=None,windows=None,
                                last_step="entry",certificate=None)
        slot = _trace.set(state)
        outcome = "failed_other"
        try:
            result = issue(self,request,machine_fingerprint)
            outcome = state.mode
            return result
        except PresenceAdmissionExhaustedError:
            outcome = "denied"
            raise
        except PresenceAdmissionHeldError:
            outcome = "admission_held"
            raise
        except PersistenceError:
            outcome = "storage_unconfirmed"
            raise
        except OwnerRecoveryRequiredError:
            outcome = "recovery_required"
            raise
        finally:
            _trace.reset(slot)
            with lock:
                counts[outcome] += 1
                if outcome not in {"new", "exact_replayed"}:
                    record = {
                        "request":state.id,"stage":state.stage,"outcome":outcome,
                        "mode":state.mode,"intent_number":request.intent_number,
                        "recovery_number":request.recovery_number,"last_step":state.last_step,
                        "cause":state.cause,"post_lock_pg_epoch_s":state.now.timestamp() if state.now else None,
                        "open_counts":state.open,"windows":state.windows,"registry_wait_ms":state.wait_ms,
                        "request_ms":round((monotonic()-state.start)*1000,3),
                    }
                    recent.append(record)
                    try:
                        temporary = _FAILURE_RING.with_suffix(".tmp")
                        temporary.write_text(json.dumps(list(recent)),encoding="utf-8")
                        temporary.replace(_FAILURE_RING)
                        if samples < _SAMPLE_LIMIT:
                            samples += 1
                            print("fixture-capacity-sample "+json.dumps(record),flush=True)
                    except OSError:
                        pass  # Diagnostics never replace the application's failure.
                if ordinal % 100 == 0:
                    try:
                        print("fixture-capacity-counts "+json.dumps(dict(counts)),flush=True)
                    except OSError:
                        pass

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
            state.last_step = "registry_locked"
            state.wait_ms = round((monotonic()-started)*1000,3)
        return result

    def observe_open(self, runtime, certificate, now):
        result = open_counts(self,runtime,certificate,now)
        state = _trace.get()
        if state is not None:
            state.last_step = "open_counts"
            state.open = dict(zip(("presence_global","presence_pair","legacy_pair"),result,strict=True))
            state.now = now
            if result[0]>=400 or result[1]+result[2]>=4:
                state.cause = "open_global" if result[0]>=400 else "open_pair"
                state.windows = safe_window_snapshot(self,certificate,now)
            state.certificate = certificate  # Process memory only; never emitted.
        return result

    def observe_charge(self, certificate, now):
        state = _trace.get()
        try:
            result = charge(self,certificate,now)
            if state is not None:
                state.last_step = "global_charged" if certificate is None else "certificate_charged"
            return result
        except PresenceAdmissionExhaustedError:
            if state is not None:
                state.cause = "global_window" if certificate is None else "certificate_window"
                state.windows = safe_window_snapshot(self,state.certificate,now)
            raise

    RuntimePresenceIssuance.issue = observe_issue
    RuntimePresenceIssuance._replay = observe_replay
    SqlRegistryRepository.serialize = observe_lock
    SqlRuntimePresenceIssuanceStore.open_counts = observe_open
    SqlRuntimePresenceIssuanceStore._charge = observe_charge


def safe_window_snapshot(store, certificate, now):
    """Do not replace the original denial if measurement is unavailable."""
    try:
        with store._db.no_autoflush:
            return window_snapshot(store, certificate, now)
    except Exception:
        return None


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
