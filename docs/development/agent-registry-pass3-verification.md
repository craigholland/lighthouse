# Agent Registry Pass 3 disposable verification

[Issue #73](https://github.com/craigholland/lighthouse/issues/73) tracks the
authorized implementation. This evidence does not authorize provisioning,
actual Agent enrollment, deployment, Pass 4, or a repository merge. The
[Pass 1 verification and limits](agent-registry-pass1-preflight.md) are not
replaced by a synthetic Owner fence. Physical second-host and production
acceptance are not established here.

## Git and inputs

- Development baseline: `dfa83675b26e55c3177b4ef3c4b164f1782395f6`.
- Preparation commits imported in order:
  `23523eba050cae0817b3d62dc164eff2abe928be`,
  `1f01a8e7f6da358429e50027f04dea4338747979`,
  `02a621362502be0f5e533bc846d5ce1c9df1b371`.
- Historical archive tree unchanged:
  `8b3e35e4520e79a361e4813126471e06d931dca7`.
- Verified [RFC 9421 client contract](agent-registry-runtime-client-contract.md)
  using `http-message-signatures==3.0.0` and `http-sf==1.5.0`.

## Loopback feasibility and assembled wire checkpoint

[Initial feasibility](https://github.com/craigholland/lighthouse/issues/73#issuecomment-7350706808)
proved non-exportable Windows signing and Machine mTLS before workflow work.
The [assembled checkpoint](https://github.com/craigholland/lighthouse/issues/73#issuecomment-7353597369)
then passed at `62a8665de832d02deca3bc65206bcc214c44dc86` using the maintained
[disposable harness](../../tests/runtime_wire/README.md), actual paired backend
entrypoint, the [candidate Caddyfile](../../docker/caddy/Caddyfile.runtime), and
PostgreSQL 17.12. KEVEN had Windows Python 3.15.1, PowerShell 7.6.9/.NET 10.0.14,
WSL Ubuntu-22.04 in mirrored mode and Docker Engine 29.0.0. The standard
Caddy 2.11.9 Alpine image used the repository's pinned digest. The cached
disposable Python 3.15.1 test image used the two pinned Linux signing-library
dependencies via the fixture-only `--deps` overlay.

- Windows Schannel connected to `127.0.0.1:62221` for the final recorded
  checkpoint; Caddy alone published that disposable port. The TLS name and
  signed URL used `runtime-pass3-fixture.invalid`. No backend or DB port was
  published. The Caddy upstream pinned client leaf and Caddy-observed Machine
  witness were distinct inputs. Names and fixture ports are not live bindings.
- CNG used the Microsoft Software Key Storage Provider, not a claimed TPM or
  Windows Hello hardware key. Runtime signing and Machine TLS used separate
  user-scoped non-exportable keys. The Linux client used a separate software
  signer and verified TLS identity and dialed only the test Caddy ingress.
- Both platforms performed Machine admission, real signed enrollment, signed
  inspection, and exact Session create/replacement. The synthetic Owner
  authorization fixture exercised the real transaction services without
  interactive Owner verification. HTTP/1.1 and HTTP/2 worked with Schannel.
- For each platform, the test discarded a real committed create and
  replacement response. Fresh proofs returned exactly the original UID, fence
  and deadline. A wrong execution secret and old inspection after replacement
  were denied; recovering old history did not renew a lease or make it current.
- Absent and unlisted same-CA Machine certificates, unsupported framing,
  duplicate protected headers and disallowed routes were rejected. The
  preliminary upstream check also rejected missing and unpinned proxy leaves.
- The first assembled run delivered the Windows receipt checks but caught the
  Linux harness treating an empty truncated 200 as a complete message. After
  validating completeness, both platforms passed twice. Final SIGTERM took
  1.60 seconds; resources, TLS fixture files and the exact Windows additions
  were removed. Start/end read-only firewall/source-scope hashes matched.

No commands in the fixture enroll real agents, modify live data or trust,
publish a backend listener, widen a firewall or use production credentials.

## Finite recovery retention

Session recovery checks the exact key, Machine certificate, binding and execution
secret during the configured window. After cutoff, a fresh key-bound proof of
the same operation returns only HTTP 410 with the fixed retention code. No
expired Session UID, fence or lease is returned; no execution secret is accepted
as authority after cutoff. Enrollment recovery applies the same receipt-only
boundary to its original candidate key and Machine binding.

The paired process runs bounded expiry-only sweeps while the installation is
admitted. The runtime role can invoke a fixed security-definer function but
cannot write verifier columns directly. PostgreSQL guards reject early removal,
replacement, rehydration or changes to terminal evidence. The sweeps clear
expired recovery/nonce verifiers, keep operation/Session identifiers and outcome
history, and never close or create a Session, change a fence or grant access.
A fixed cutoff protects responses even if maintenance is delayed or held.

## Final candidate regression

- Disposable PostgreSQL 17.12: 347 tests discovered, 338 passed, nine external
  OpenBao integration tests skipped. This includes one-way verifier expiry,
  signed historical Session and enrollment receipts, and actual PostgreSQL
  advisory-lock wait expiry without nonce consumption or fence advancement.
- Frontend: 173 tests passed; TypeScript and Vite production build passed.
- Native: 34 offline Rust tests passed (14 private-operator, 20 workspace).
  These do not launch native authentication or a real Owner ceremony.
- Both assembled clients passed again after adding retention. Caddy published
  only disposable loopback port 64229; backend/DB ports remained unpublished.
  All four post-commit responses were withheld and recovered. The paired
  service stopped in 0.87 seconds; test containers, networks, TLS files,
  added leaves and CNG keys were removed and firewall/source scope was unchanged.
- Structural Caddy checks, tracked active Markdown local targets and Git
  whitespace passed; the historical Git subtree stayed byte-for-byte unchanged.
