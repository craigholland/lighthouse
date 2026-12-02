# Pass 3 KEVEN platform checkpoint

This is the initial isolated feasibility proof for
[Issue #73](https://github.com/craigholland/lighthouse/issues/73), not acceptance
of assembled enrollment, Session creation/inspection/recovery or deployment.
The [Issue checkpoint](https://github.com/craigholland/lighthouse/issues/73#issuecomment-7350706808)
records the initial witness. Development was `dfa83675b26e55c3177b4ef3c4b164f1782395f6`;
the three design commits were imported unchanged, ending at
`02a621362502be0f5e533bc846d5ce1c9df1b371`.

## Platform result

- KEVEN, Windows 11 in the existing ordinary Windows account; PowerShell 7.6.9,
  .NET 10.0.14 Schannel; Ubuntu 22.04 WSL mirrored networking, Docker Engine
  29.0.0; Caddy 2.11.9 Alpine, Uvicorn 0.55.0 and Python 3.15.1.
- The Runtime signing key and both test Machine keys were independent,
  user-scoped P-256 CNG keys with export policy zero. Private export actually
  failed; the Machine leaf was reacquired by exact thumbprint from
  CurrentUser/My and linked to its named CNG key. No trust-root store change.
- The Windows client dialed only Caddy at an ephemeral IPv4 loopback port
  while retaining TLS name `runtime-pass3-fixture.invalid` and the signed
  authority/target. The backend had no published ports and trusted only
  the exact proxy client leaf. Both HTTP/1.1 and HTTP/2 verified a CNG
  signature and body digest. Caddy replaced the caller's fingerprint with
  its TLS-derived value and excluded Origin/forwarding headers.
- Missing or same-CA unlisted Machine certificates and the wrong server
  name failed TLS. Missing or same-CA unpinned proxy certificates were
  denied by the internal listener. Bad signatures returned 422; a query
  and an Owner route returned 404 in both HTTP versions.
- Read-only before/after snapshots from
  `netsh advfirewall firewall show rule name=all verbose` matched, including
  source-scope lines. The first PowerShell address-filter query was denied
  without elevation; it was not counted as source-scope evidence.
- Both fixture listeners shut down cleanly in 0.66 seconds. Exact synthetic
  certificate-store leaves, named CNG keys, containers, networks and
  temporary TLS private key files were cleaned up.

## First source integration

A second disposable trial routed the same type of CNG/Schannel requests
through Caddy to the newly implemented listener supervisor and the
fixed-origin RFC 9421/9530 verification adapter. Both HTTP versions and the
negative probes passed again; the two listeners shut down in 0.67 seconds.
This was a synthetic signed `/runtime/v1/sessions/inspect` handler, not the
application's Session implementation. No proof of nonce consumption,
application authority or lease/fence behavior is claimed here.

The fixture runner was invoked as `python <disposable-root>/run.py` in Dot's
checkout. Source-only fixture and public witness were retained locally.
The focused adapter tests use `python -m unittest tests.test_runtime_signatures -v`
with the approved dependencies. No production service, Windows Hello, actual
Agent enrollment, firewall rule, Caddy binding or private Owner gate changed.


## Durable Session increment

A later local increment adds migration `20261202_09` (following `20261202_08`),
typed audit context, constrained Runtime authority tables, and a worker-local
repository. The original signed proposal determines the only eligible Session
UID and fence. Tests used the real non-superuser role and actual PostgreSQL
17, with temporary fixture identities and P-256 signing keys. Two concurrent
proposals left one Session and one counter advance; the stale receipt
invalidated remaining proofs. Audit failure rolled back the lease, fence,
receipt and proof consumption. An ASGI fixture discarded a committed response
and recovered the original Session and expiry through the application handler.
This is not yet the combined CNG/Schannel lost-response proof or a live export.

The Linux backend run discovered 318 tests: 309 passed and nine external
TLS OpenBao checks skipped. Two additional focused Machine leaf adapter tests
passed separately, using real disposable X.509 chain verification. Enrollment,
Machine certificate lifecycle, assembled deployment and recovery inventory
work are not established by these checks.


## Initial enrollment application increment

Disposable PostgreSQL and the separated Runtime ASGI routes verified a
registered Machine certificate remains non-authoritative until observed
and explicitly activated. Two concurrent uploads of one enrollment
credential produced one candidate and one rejection. Upload did not
activate the Runtime or create a Session. A fresh candidate-bound proof
activated exactly that Runtime; proof replay denied, and authenticated
recovery returned the original public result. Explicit revocation
invalidated pending proof and kept the Runtime unenrolled.

The isolated Owner API tests used software-signed WebAuthn fixture
assertions and the real exact-body/CSRF gates. A modified body and
missing CSRF failed, the once-returned value matched only a stored
SHA-256 verifier, replay conflicted, and no metadata read returned
the value. This did not invoke interactive Windows Hello or prove
native secret presentation, live enrollment or deployed TLS wiring.
The 321-test Linux backend run passed 312 and skipped nine external
TLS OpenBao checks. Three later focused real-PG tests passed for
the final enrollment change set; fixture cleanup was verified.
