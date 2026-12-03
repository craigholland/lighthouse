"""Exercise only disposable, pre-warmed synthetic capacity Sessions through Caddy."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPSConnection
import json
from math import ceil
from secrets import token_bytes
import socket
import ssl
import subprocess
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver, algorithms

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


class FixtureLoopback(HTTPSConnection):
    """Dial only the nominated disposable 127.0.0.1 port with verified fixture SNI."""

    def connect(self):
        raw = socket.create_connection(("127.0.0.1",self.port),timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class SyntheticPulse:
    """Keep one synthetic identity and signer in process, without disk state."""

    def __init__(self, https, port, host, origin, facts, private, secret, *, reuse=False):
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
        self.connection = FixtureLoopback(host,port,context=https,timeout=8) if reuse else None
        self.reused_requests = 0

    def close(self):
        """Close only this synthetic client's owned keep-alive connection."""
        if self.connection is not None:
            self.connection.close()

    def post(self, path, payload, proof=None, *, timeout=8):
        assert path in _PATHS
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
        client = persistent or FixtureLoopback(self.host,self.port,context=self.https,timeout=timeout)
        client.timeout = timeout
        if client.sock is not None:
            client.sock.settimeout(timeout)
            self.reused_requests += 1
        try:
            client.request("POST",path,body=body,headers=headers)
            r = client.getresponse()
            raw = r.read(32769)
            if path == _ISSUE and r.status == 429 and 0<len(raw)<=512:
                if json.loads(raw).get("code") == "presence_rate_limited":
                    raise FixturePresenceLimited()
            if r.status != 200 or not 0<len(raw)<=32768:
                raise AssertionError(f"Capacity transport {path} returned status {r.status}")
            return json.loads(raw)
        except FixturePresenceLimited:
            raise  # The complete bounded 429 body was read; the channel is still reusable.
        except Exception:
            client.close()
            raise
        finally:
            if persistent is None:
                client.close()

    def issue_presence(self, descriptor, *, deadline):
        """Retry only an exact unchanged 429 descriptor; never replay a signed write."""
        for attempt in range(5):
            remaining = deadline-monotonic()
            if remaining <= 0:
                raise TimeoutError("Fixture presence issuance deadline expired")
            try:
                return self.post(_ISSUE,descriptor,timeout=remaining)
            except FixturePresenceLimited:
                self.rate_denials += 1
                if attempt == 4 or remaining <= self.retry_delay:
                    raise
                sleep(min(self.retry_delay,max(0,deadline-monotonic())))
        raise AssertionError("Unreachable fixture retry state")

    def parent(self):
        number = self.sequence+1
        intent = uuid5(UUID(self.facts["session_uid"]),f"lighthouse-presence-intent-v1:{number}")
        return self.facts | {"purpose":"heartbeat","execution_verifier":token(sha256(self.secret).digest()),
                            "intent_number":number,"intent_uid":str(intent),"expected_sequence":self.sequence,
                            "proposed_sequence":number,"sample_uid":str(uuid4()),"recovery_number":None,"recovery_uid":None}

    def pulse(self, recover):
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
        proof = self.issue_presence(parent, deadline=started+5)
        assert proof["status"]=="issued" and proof["intent_uid"]==parent["intent_uid"]
        write = {k:v for k,v in parent.items() if k!="sample_uid"} | {"challenge_uid":proof["challenge_uid"],"observation":sample}
        receipt = self.post(_WRITE,write,proof)
        latency = monotonic()-started
        assert receipt["sequence"]==number and receipt["session_uid"]==self.facts["session_uid"]
        accepted, expires = (datetime.fromisoformat(receipt[field]) for field in ("accepted_at","current_lease_expires_at"))
        assert (expires-accepted).total_seconds()==60
        self.sequence = number
        if recover:
            child = parent | {"purpose":"heartbeat_recovery","recovery_number":1,
                "recovery_uid":str(uuid5(UUID(parent["intent_uid"]),"lighthouse-presence-recovery-v1:1"))}
            proof = self.issue_presence(child, deadline=started+9)
            reconciled = self.post(_RECOVER,child | {"challenge_uid":proof["challenge_uid"]},proof)
            assert reconciled["outcome"]=="accepted" and reconciled["receipt"]==receipt
        return latency

    def legacy_inspect(self):
        """Keep Pass 3 traffic active alongside the exact dedicated presence class."""
        legacy = {k:v for k,v in self.facts.items() if k not in ("installation_uid","session_fence")}
        legacy |= {"purpose":"session_inspect","execution_verifier":token(sha256(self.secret).digest())}
        proof = self.post(_ISSUE,legacy)
        signed = {k:v for k,v in legacy.items() if k!="execution_verifier"} | {
            "challenge_uid":proof["challenge_uid"],"session_fence":self.facts["session_fence"]}
        reply = self.post(_INSPECT,signed,proof)
        assert reply["session"]["uid"]==self.facts["session_uid"]


def warm_clients(stack, seeds, count, host, *, reuse=False):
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
            client = SyntheticPulse(tls,stack.port,host,stack.origin,facts,key,secret,reuse=reuse)
            stack.resources.callback(client.close)
            clients.append(client)
    fingerprints = {client.fingerprint for client in clients}
    assert len(fingerprints) == (count if stack.split_certificates else 1)
    return clients


def scheduled_pulse(client, scheduled, recover):
    """Use a fixed schedule independent of one client's previous response time."""
    delay = scheduled-monotonic()
    if delay>0:
        sleep(delay)
    return client.pulse(recover)


def capacity(stack, seeds, count, seconds, vm_hold, fixture_boot, *, phased=False, reuse=False):
    """Verify one chosen cell and fail if a healthy Session expires."""
    if count not in (1,5,10,25,50,100) or seconds not in (10,60,900):
        raise ValueError("Unsupported bounded capacity cell")
    host = "runtime-pass3-fixture.invalid"
    clients = warm_clients(stack, seeds, count, host, reuse=reuse)
    phase_span = min(15.0,seconds*0.75) if phased else 0.0
    start, round_no, recoveries, latencies, lock_samples = monotonic(),0,0,[],[]
    with ThreadPoolExecutor(max_workers=count+2) as workers:
        while True:
            round_start = start+round_no*15
            wait = round_start-monotonic()
            if wait>0:
                sleep(wait)
            legacy = workers.submit(clients[0].legacy_inspect)
            recovery_choices = [(index+round_no)%2==0 for index in range(count)]
            results = [
                workers.submit(scheduled_pulse, client, round_start + phase_span*index/count, recover)
                for index,(client,recover) in enumerate(zip(clients,recovery_choices,strict=True))
            ]
            waits = workers.submit(stack.admin,"capacity-locks",{})
            try:
                latencies.extend(result.result() for result in results)
                legacy.result()
                lock_samples.append(waits.result()["lock_waiters"])
                recoveries += sum(recovery_choices)
            except Exception:
                try:
                    stable = stack.check_fixture_vm(vm_hold) == fixture_boot
                    print(f"Fixture boot unchanged after error: {stable}", flush=True)
                except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as error:
                    print(f"Fixture VM diagnostic unavailable: {type(error).__name__}", flush=True)
                print(f"First failed capacity round: {round_no + 1}; elapsed {monotonic() - start:.3f}s; "
                      f"issuance 429s so far: {sum(client.rate_denials for client in clients)}", flush=True)
                raise
            round_no += 1
            if monotonic()>=start+seconds or start+round_no*15>=start+seconds:
                break
    remaining = start+seconds-monotonic()
    if remaining>0:
        sleep(remaining)
    if stack.check_fixture_vm(vm_hold) != fixture_boot:
        raise RuntimeError("Disposable WSL boot changed during measurement")
    measured = monotonic()-start
    limits = stack.admin("capacity-counts",{})
    assert limits["healthy"]==count and limits["pending"]==0 and limits["issuance_high_water"]<=600
    p99 = sorted(latencies)[ceil(len(latencies)*.99)-1]
    print(json.dumps({"cell":"separate" if stack.split_certificates else "all_shared",
                      "starts":"phased" if phased else "synchronized","phase_span_seconds":phase_span,
                      "tls_reuse":reuse,"requests_on_reused_tls":sum(client.reused_requests for client in clients),
                      "runtimes":count,"scheduled_seconds":seconds,"elapsed_seconds":round(measured,3),
                      "heartbeats":len(latencies),"recoveries":recoveries,"legacy_inspections":round_no,
                      "max_sampled_lock_waiters":max(lock_samples),"lock_samples":len(lock_samples),
                      "issuance_429s":sum(client.rate_denials for client in clients),
                      "p99_seconds":round(p99,4),
                      "max_seconds":round(max(latencies),4),**limits}),flush=True)
    if p99>=5:
        raise AssertionError("Issue-to-commit p99 exceeded design target")
