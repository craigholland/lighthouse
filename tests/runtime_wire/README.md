# Disposable Pass 3 Runtime wire acceptance

This harness uses the repository's actual paired API entrypoint, candidate
Caddyfile and Alembic migration chain. No credentials, hostname, Docker service,
database or UI from an existing installation are inputs. Do not run it against
live Compose or pass a deployed image's credential directories to it.

Run on the Windows test host with PowerShell 7.6/.NET 10, the already approved
WSL mirrored network, Docker, and the pinned local PostgreSQL/Caddy images.
Prepare a local test-only Python image from [tests/linux.Dockerfile](../linux.Dockerfile)
with the repository's current lockfiles; the harness never pulls images.
Use the explicitly selected WSL distribution, for example:

```powershell
wsl -d Ubuntu-22.04 -- docker build -f tests/linux.Dockerfile -t lighthouse-runtime-wire:fixture .
python -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-runtime-wire:fixture
```

An optional `--deps` directory overlays the matching Linux fixture-only pinned
packages if using an existing disposable verification image. It is not a
production configuration input.

The test process creates random, named, user-scoped software CNG signing and
Machine TLS keys (no private export), issues fixture-only certificates, and
proves the certificate store returned the expected CNG handle. The Windows
Schannel client dials only the Caddy loopback port, keeping the configured SNI
and signed hostname. The Linux client uses separate software keys and a
verified TLS connection to only the fixture Caddy ingress network. The Caddy
proxy leaf is pinned by the backend; its private key is never mounted there.
The API and database publish no host ports in this fixture.

The Owner side is synthetic: it adds two disposable registrations and
authorizations through real services, without interactive Owner confirmation.
The Runtime performs real observed Machine admission, signed enrollment,
Session creation, signed inspection and explicit replacement. A test-only
wrapper withholds each committed create/replacement body, not the DB result.
The clients recover with fresh signed challenges, compare the exact persisted
UID/fence/expiry and never repeat a mutation to settle uncertain delivery.
It also checks denied Machine credentials, exact Caddy routes, ambiguous or
unsupported headers and a wrong execution secret. It makes no physical
second-host or operational-readiness claims.

Cleanup stops the paired API, removes the named disposable resources, deletes
only the added leaves/keys and temporary fixture files and compares the
Windows firewall/source scope at start and end. These checks neither install
trust roots nor provision actual Agent credentials.

Add `--journaled-client` to run the assembled Pass 4 protected Windows client
in the same disposable topology, or `--native-helper` for the original
fixture plus a pinned helper inspection and wrong-server-CA negative.
