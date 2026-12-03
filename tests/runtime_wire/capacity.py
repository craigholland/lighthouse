"""Exercise only disposable, pre-warmed synthetic capacity Sessions through Caddy."""

from base64 import b64encode
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import json
from math import ceil
from secrets import token_bytes
import socket
import ssl
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver, algorithms

from src.backend.domain.runtime_presence_admission import PRESENCE_ISSUANCE_LIMIT
from tests.runtime_wire.bounds import DRAIN_SECONDS, OwnedSockets, remaining, run_lanes
from tests.runtime_wire.exercise import token

_ISSUE = "/runtime/v1/challenges"
_WRITE = "/runtime/v1/heartbeats"
_RECOVER = "/runtime/v1/heartbeats/recover"
_INSPECT = "/runtime/v1/sessions/inspect"
_PATHS = {_ISSUE,_WRITE,_RECOVER,_INSPECT}
_FIELDS = ("@method","@authority","@target-uri","content-type","content-digest",
           "lighthouse-runtime","lighthouse-machine-certificate","authorization")


class FixturePresenceLimited(Exception):
    """The disposable server returned its exact recoverable issuance denial."""


class FixtureIncompleteResponse(HTTPException):
    """The edge acknowledged HTTP status but supplied no usable result body."""


_DIAGNOSTIC_CODES = frozenset({
    "presence_rate_limited","presence_admission_unavailable","runtime_recovery_required","runtime_storage_unconfirmed",
    "runtime_proof_rejected","runtime_operation_held","presence_intent_conflict","invalid_runtime_request",
})


def safe_fixture_error(body):
    """Classify only predefined public error codes, never echo response contents."""
    if body == b"Request unavailable.":
        return "edge_generated"
    if not 0 < len(body) <= 512:
        return "unclassified"
    try:
        result = json.loads(body)
        code = result.get("code") if isinstance(result,dict) and len(result)==1 else None
        return code if isinstance(code,str) and code in _DIAGNOSTIC_CODES else "unclassified"
    except (ValueError,UnicodeDecodeError,RecursionError):
        return "unclassified"


class FixtureLoopback(HTTPSConnection):
    """Dial only the nominated disposable 127.0.0.1 port with verified fixture SNI."""

    def __init__(self, *args, owned=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owned = owned
        self.deadline = float("inf")

    def arm(self):
        timeout = remaining(self.deadline, 8, clock=monotonic)
        if self.sock is not None:
            self.sock.settimeout(timeout)
        return timeout

    def connect(self):
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        channel = raw
        try:
            if self.owned is not None:
                self.owned.replace(self, raw)
            raw.settimeout(self.arm())
            raw.connect(("127.0.0.1", self.port))
            channel = self._context.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
            if self.owned is not None:
                self.owned.replace(self, channel)
            self.sock = channel
            self.arm()
            channel.do_handshake()
        except BaseException:
            self.close()
            channel.close()
            raw.close()
            raise



class SyntheticPulse:
    """Keep one synthetic identity and signer in process, without disk state."""

    def __init__(self, https, port, host, origin, facts, private, secret, *, reuse=False, owned=None):
        self.owned = owned
        self.https,self.port,self.host,self.origin = https,port,host,origin
        self.facts = {k:v for k,v in facts.items() if k!="fingerprint"}
        self.key = facts["authentication_key_uid"]
        self.fingerprint,self.secret = facts["fingerprint"],secret
        self.signer = HTTPMessageSigner(signature_algorithm=algorithms.ECDSA_P256_SHA256,
                                       key_resolver=MappingKeyResolver(private_keys={self.key:private},public_keys={}))
        self.sequence = 0
        self.rate_denials = 0
        self.retry_delay = 0.25 + (UUID(self.facts["runtime_uid"]).int % 100)/400
        self.observer = str(uuid4())
        self.stage = "not_started"
        self.last_issuance_attempts = 0
        self.latencies = []
        self.recoveries = 0
        self.max_start_lateness = 0.0
        self.connection = FixtureLoopback(host,port,context=https,timeout=8,owned=owned) if reuse else None
        self.reused_requests = 0

    def close(self):
        """Close only this synthetic client's owned keep-alive connection."""
        if self.connection is not None:
            self.connection.close()

    def post(self, path, payload, proof=None, *, timeout=8):
        assert path in _PATHS
        deadline = monotonic() + min(timeout, 8)
        body = json.dumps(payload,separators=(",",":"),allow_nan=False).encode()
        headers = {"Content-Type":"application/json"}
        if proof is not None:
            headers |= {"Lighthouse-Runtime":self.facts["runtime_uid"],"Lighthouse-Machine-Certificate":self.fingerprint,
                        "Authorization":"Bearer "+token(self.secret)}
            msg = SimpleNamespace(method="POST",url=self.origin+path,headers=headers)
            self.signer.sign(msg,key_id=self.key,body=body,label="runtime",tag="lighthouse-runtime-v1",
                             nonce=proof["nonce"],created=datetime.fromtimestamp(proof["issued_at"],UTC),
                             expires=datetime.fromtimestamp(proof["expires_at"],UTC),covered_component_ids=_FIELDS)
        persistent = self.connection if path != _INSPECT and payload.get("purpose") != "session_inspect" else None
        client = persistent or FixtureLoopback(self.host,self.port,context=self.https,timeout=timeout,owned=self.owned)
        client.deadline = deadline
        try:
            if client.sock is not None:
                self.reused_requests += 1
            client.arm()
            client.request("POST",path,body=body,headers=headers)
            client.arm()
            response_socket = client.sock
            with client.getresponse() as response:
                # Connection: close can transfer socket ownership to the response.
                # The registry still holds the exact socket for aggregate cancel.
                response_socket.settimeout(remaining(deadline,8,clock=monotonic))
                raw = response.read(32769)
                status = response.status
            remaining(deadline,8,clock=monotonic)
            if status == 200 and not raw:
                raise FixtureIncompleteResponse("Fixture received an empty HTTP 200 result")
            if status != 200 or not 0<len(raw)<=32768:
                code = safe_fixture_error(raw)
                if path == _ISSUE and status == 429 and code == "presence_rate_limited":
                    raise FixturePresenceLimited()
                raise AssertionError(f"Capacity transport {path} returned status {status} ({code})")
            return json.loads(raw)
        except FixturePresenceLimited:
            raise  # The complete bounded 429 body was read; the channel is still reusable.
        except Exception:
            client.close()
            raise
        finally:
            if persistent is None or client.sock is None:
                client.close()
                if self.owned is not None:
                    self.owned.remove(client)

    def issue_presence(self, descriptor, *, deadline):
        """Retry only the unchanged issuance and keep bounded per-stage timing."""
        stage = "parent_issue" if descriptor["purpose"] == "heartbeat" else "recovery_issue"
        self.stage = stage
        self.last_issuance_attempts = 0
        retry = lambda: setattr(self,"rate_denials",self.rate_denials+1)

        def send(timeout):
            self.last_issuance_attempts += 1
            return self.post(_ISSUE,descriptor,timeout=timeout)

        return exact_issuance(send, deadline, delay=self.retry_delay, denied=retry)

    def parent(self):
        number = self.sequence+1
        intent = uuid5(UUID(self.facts["session_uid"]),f"lighthouse-presence-intent-v1:{number}")
        return self.facts | {"purpose":"heartbeat","execution_verifier":token(sha256(self.secret).digest()),
                            "intent_number":number,"intent_uid":str(intent),"expected_sequence":self.sequence,
                            "proposed_sequence":number,"sample_uid":str(uuid4()),"recovery_number":None,"recovery_uid":None}

    def pulse(self, recover, *, hard_deadline=None):
        """Measure the real challenge to committed reply and separately recover half the originals."""
        parent = self.parent()
        number = parent["proposed_sequence"]
        dimension = lambda value: {"sample_uid":str(uuid4()),"sequence":number,"age_ms":0,
                                   "source":"adapter_observed","value":value,"inference":None,"diagnostic_code":None}
        sample = {"sample_uid":parent["sample_uid"],"sequence":number,"observer_generation_uid":self.observer,
                  "context_generation_uid":None,"context_generation_source":"unknown","adapter_version":"capacity",
                  "environment_fingerprint":"b"*64,"manifest_revision_uid":None,"capability_proposals":[],"technical_reports":[],
                  "connector_health":dimension("healthy"),"context_availability":dimension("available"),
                  "operational_state":dimension("idle")}
        started = monotonic()
        bound = hard_deadline if hard_deadline is not None else float("inf")

        def remaining():
            available = min(8,bound-monotonic())
            if available <= 0:
                raise TimeoutError("Diagnostic cell deadline reached")
            return available

        proof = self.issue_presence(parent, deadline=min(started+5,bound))
        assert proof["status"]=="issued" and proof["intent_uid"]==parent["intent_uid"]
        write = {k:v for k,v in parent.items() if k!="sample_uid"} | {"challenge_uid":proof["challenge_uid"],"observation":sample}
        self.stage = "heartbeat_commit"
        receipt = self.post(_WRITE,write,proof,timeout=remaining())
        latency = monotonic()-started
        assert receipt["sequence"]==number and receipt["session_uid"]==self.facts["session_uid"]
        accepted, expires = (datetime.fromisoformat(receipt[field]) for field in ("accepted_at","current_lease_expires_at"))
        assert (expires-accepted).total_seconds()==60
        self.sequence = number
        self.latencies.append(latency)
        if recover:
            child = parent | {"purpose":"heartbeat_recovery","recovery_number":1,
                "recovery_uid":str(uuid5(UUID(parent["intent_uid"]),"lighthouse-presence-recovery-v1:1"))}
            proof = self.issue_presence(child, deadline=min(started+9,bound))
            self.stage = "recovery_commit"
            reconciled = self.post(_RECOVER,child | {"challenge_uid":proof["challenge_uid"]},proof,timeout=remaining())
            assert reconciled["outcome"]=="accepted" and reconciled["receipt"]==receipt
            self.recoveries += 1
        self.stage = "complete"
        return latency

    def legacy_inspect(self, deadline):
        """Keep Pass 3 traffic active alongside the exact dedicated presence class."""
        legacy = {k:v for k,v in self.facts.items() if k not in ("installation_uid","session_fence")}
        legacy |= {"purpose":"session_inspect","execution_verifier":token(sha256(self.secret).digest())}
        proof = self.post(_ISSUE,legacy,timeout=remaining(deadline,8,clock=monotonic))
        signed = {k:v for k,v in legacy.items() if k!="execution_verifier"} | {
            "challenge_uid":proof["challenge_uid"],"session_fence":self.facts["session_fence"]}
        reply = self.post(_INSPECT,signed,proof,timeout=remaining(deadline,8,clock=monotonic))
        assert reply["session"]["uid"]==self.facts["session_uid"]


def warm_clients(stack, seeds, count, host, *, reuse=False, owned=None):
    """Warm selected fixture topology before issuing any signed heartbeat."""
    shared = ssl.create_default_context(cafile=str(stack.workspace/"edge/ca.pem"))
    shared.load_cert_chain(stack.workspace/"edge/admitted/linux.pem",stack.workspace/"linux-machine.key")
    legacy_target = {"machine":seeds["linux"]["machine_uid"],
                     "certificate":seeds["linux"]["machine_certificate_uid"]}
    selection = [legacy_target] * count
    if stack.split_certificates:
        selection = [target for first in range(0,count,16)
                     for target in stack.admin("capacity-machines",
                         {"first":first, "size":min(16,count-first)})["machines"]]
    pending = [(ec.generate_private_key(ec.SECP256R1()),token_bytes(32)) for _ in range(count)]
    clients = []
    for first in range(0,count,16):
        batch = pending[first:first+16]
        rows = [selection[first+index] | {"spki":b64encode(key.public_key().public_bytes(
                    serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).decode(),
                    "verifier":sha256(secret).hexdigest()} for index,(key,secret) in enumerate(batch)]
        reply = stack.admin("capacity-warm",{"rows":rows})
        for index,(facts,(key,secret)) in enumerate(zip(reply["identities"],batch,strict=True),first):
            tls = shared
            if stack.split_certificates:
                tls = ssl.create_default_context(cafile=str(stack.workspace/"edge/ca.pem"))
                leaf = f"capacity-{index:03d}"
                tls.load_cert_chain(stack.workspace/f"edge/admitted/{leaf}.pem",stack.workspace/f"{leaf}.key")
            client = SyntheticPulse(tls,stack.port,host,stack.origin,facts,key,secret,reuse=reuse,owned=owned)
            stack.resources.callback(client.close)
            clients.append(client)
    fingerprints = {client.fingerprint for client in clients}
    assert len(fingerprints) == (count if stack.split_certificates else 1)
    return clients


def exact_issuance(send, deadline, *, delay, denied, clock=monotonic, pause=sleep):
    """Retain a finite envelope through the original absolute issuance deadline."""
    if not 0.25 <= delay <= 0.5:
        raise ValueError("Invalid bounded fixture backoff")
    for attempt in range(37):
        remaining = deadline-clock()
        if remaining <= 0:
            raise TimeoutError("Fixture presence issuance deadline expired")
        try:
            return send(remaining)
        except FixturePresenceLimited:
            denied()
            if attempt == 36 or deadline-clock() <= delay:
                raise
            pause(delay)
    raise AssertionError("Unreachable fixture retry state")


def drive_lane(run_pulse, start, first_phase, rounds, stop, *, clock=monotonic, cutoff=float("inf")):
    """Use absolute ticks, independent of other lanes; serialize only this lane."""
    for index in range(rounds):
        target = start + first_phase + 15*index
        if stop.is_set() or stop.wait(max(0,target-clock())):
            return
        try:
            now = clock()
            if now >= cutoff:
                raise TimeoutError("A scheduled capacity tick missed the measurement window")
            run_pulse(index,max(0,now-target))
        except Exception:
            stop.set()
            raise


def capacity(stack, seeds, count, seconds, vm_hold, fixture_boot, *, phased=False, reuse=False, diagnostic=False):
    """Verify one topology; stop future pulses after the first unexpected failure."""
    if count not in (1,5,10,25,50,100) or seconds not in (10,60,120,900):
        raise ValueError("Unsupported bounded capacity cell")
    owned = OwnedSockets()
    clients = warm_clients(stack, seeds, count, "runtime-pass3-fixture.invalid", reuse=reuse, owned=owned)
    span = min(15.0,seconds*0.75) if phased else 0.0
    stop, start, rounds = Event(),monotonic()+0.25,ceil(seconds/15)
    cutoff = start + seconds
    drain = cutoff + DRAIN_SECONDS
    stack.measurement_limits(start, drain)
    lock_samples = []
    legacy_inspections = 0
    failures = []

    def runtime_lane(client,index):
        def tick(round_index,lateness):
            client.max_start_lateness = max(lateness,client.max_start_lateness)
            client.pulse((index+round_index)%2==0,hard_deadline=drain)
        try:
            drive_lane(tick,start,span*index/count,rounds,stop,cutoff=cutoff)
        except Exception as error:
            failures.append({"lane":index,"stage":client.stage,"attempts":client.last_issuance_attempts,
                             "elapsed_seconds":round(monotonic()-start,4),"kind":type(error).__name__})
            raise

    def legacy_lane():
        def tick(_index,_lateness):
            nonlocal legacy_inspections
            clients[0].legacy_inspect(drain)
            legacy_inspections += 1
            if not stop.is_set() and monotonic() < cutoff:
                lock_samples.append(stack.admin("capacity-locks",{},deadline=min(cutoff,drain))["lock_waiters"])
        try:
            drive_lane(tick,start,0,rounds,stop,cutoff=cutoff)
        except Exception as error:
            failures.append({"lane":"legacy","stage":"legacy_inspect_or_sample",
                             "elapsed_seconds":round(monotonic()-start,4),"kind":type(error).__name__})
            raise

    actions = [lambda client=client,index=index: runtime_lane(client,index)
               for index,client in enumerate(clients)]
    actions.append(legacy_lane)
    error, unfinished = run_lanes(actions,drain,stop,owned.cancel)
    if error is None:
        sleep(max(0,cutoff-monotonic()))
    elapsed = monotonic()-start
    latencies = sorted(value for client in clients for value in client.latencies)
    recoveries = sum(client.recoveries for client in clients)
    limits = {}
    try:
        limits = stack.admin("capacity-counts",{},deadline=drain)
        if diagnostic:
            stack.capacity_diagnostics(deadline=drain)
        if stack.check_fixture_vm(vm_hold,deadline=drain) != fixture_boot:
            raise RuntimeError("Disposable WSL boot changed during measurement")
    except Exception as exc:
        if error is None:
            error = exc
        else:
            print(f"Fixture aggregate diagnostics unavailable: {type(exc).__name__}",flush=True)
    p99 = latencies[ceil(len(latencies)*.99)-1] if latencies else None
    expected_recoveries = sum((index+round_number)%2==0 for index in range(count) for round_number in range(rounds))
    complete = (error is None and not unfinished and len(latencies)==count*rounds
                and recoveries==expected_recoveries and legacy_inspections==rounds
                and limits.get("healthy")==count and limits.get("pending")==0
                and limits.get("issuance_high_water", PRESENCE_ISSUANCE_LIMIT + 1) <= PRESENCE_ISSUANCE_LIMIT
                and p99 is not None and p99<5)
    print(json.dumps({"cell":"separate" if stack.split_certificates else "all_shared",
                      "starts":"phased" if phased else "synchronized","phase_span_seconds":span,
                      "diagnostic":diagnostic,"complete":complete,"unfinished_lanes":unfinished,
                      "tls_reuse":reuse,"requests_on_reused_tls":sum(client.reused_requests for client in clients),
                      "runtimes":count,"scheduled_seconds":seconds,"elapsed_seconds":round(elapsed,3),
                      "heartbeats":len(latencies),"recoveries":recoveries,"legacy_inspections":legacy_inspections,
                      "max_sampled_lock_waiters":max(lock_samples,default=0),"lock_samples":len(lock_samples),
                      "max_start_lateness_seconds":round(max(client.max_start_lateness for client in clients),4),
                      "issuance_429s":sum(client.rate_denials for client in clients),
                      "p99_seconds":round(p99,4) if p99 is not None else None,
                      "max_seconds":round(latencies[-1],4) if latencies else None,
                      "earliest_worker_failure":min(failures,key=lambda item:item["elapsed_seconds"],default=None),
                      "controller_error":type(error).__name__ if error is not None else None,
                      **limits}),flush=True)
    if error is not None:
        raise error
    assert complete and recoveries==expected_recoveries
    assert limits["healthy"]==count and limits["pending"]==0
    assert limits["issuance_high_water"] <= PRESENCE_ISSUANCE_LIMIT
    if p99 is None or p99>=5:
        raise AssertionError("Issue-to-commit p99 exceeded design target")
