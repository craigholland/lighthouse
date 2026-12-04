# Pass 4 G1 final engineering results

Issue #75 / PR #77. Checked implementation and test source: **`6d09f5f1be6eb907d2b1779b8addeaf4996f0d36`**.
Craig requested the remaining acceptance checks and selected installed Codex 0.173 for offline profile preparation. These are engineering results for G1. **G2 actual-context/native-Owner walkthrough acceptance and G3 production activation remain CLOSED.** Craig retains final acceptance and merge authority.

## Verification

| Check | Actual result and evidence limit |
| --- | --- |
| Linux Python 3.15.1 / PostgreSQL 17.12 / restricted application role / actual TLS OpenBao 2.7.3 | **451 passed / 456**, five Windows-only skips, **149.389 s**. All nine real-vault cases ran. Test-vault root revoked before the suite; exact containers/network/TLS workspace removed. |
| Windows Python 3.15.1 portable discovery | **267 passed / 456**, 189 explicit external/native skips, no failures. Actual Linux and native Windows runs below cover their applicable cases; skips are not passes. |
| Actual Windows Python 3.15.1 native journal/observer | **Five tests passed**, 20.190 s; seven malformed/version/EOF/context/notification subcases, no approval response, exact DPAPI restart, crash after durable stage flush before atomic promotion, and suspended owned-helper cleanup with an independent surviving witness. The native files are unchanged between this run and the checked head. |
| Frontend / native Rust | **176 frontend tests**, typecheck/Vite build; **39 Rust tests** (24 desktop + 15 operator). Required rustfmt drift corrected by formatting only; these frontend/Rust trees are unchanged at the checked head. Node 24.13.0, npm 11.8.0, Rust/cargo 1.93.0. |
| Source checks | Eleven changed Python modules parsed with absolute imports; four packaged native source digests match. Whitespace passed. Archive, migrations, dependency locks, project metadata, deployment and machine configuration unchanged by this follow-up. No CI claim. |
The configured Linux suite uses the maintained unittest discovery with `-W error::ResourceWarning`, explicit disposable `LIGHTHOUSE_TEST_DATABASE_URL`, `LIGHTHOUSE_TEST_OWNER_RUNTIME=1`, and the four `LIGHTHOUSE_TEST_OPENBAO_*` bindings. Credentials and machine paths remain private. Actual Windows native tests use `LIGHTHOUSE_TEST_NATIVE_HELPER=1` with `python -B -W error::ResourceWarning -m unittest tests.test_windows_runtime_journal tests.test_windows_metadata_observer -v`.

## Assembled G1 cases

| Case | Actual result | Log SHA256 |
| --- | --- | --- |
| journaled | PASS. Protected CNG/Schannel/DPAPI client; four committed Session replies and one heartbeat reply withheld, original identity/fence/lease recovered, superseded original receipt retained. | `83dab0aec2b7deef68bee6cf2a7ba5d9d2539dc890b649ce8f726040a2fa1450` |
| saturation | PASS. 27 synthetic Runtimes share one certificate: 25 noisy lanes fill the real 750-issuance window, sibling gets typed 429 then authoritative post-expiry 401 without grace; eight reserved legacy inspections progress. | `4d066cbb77714eb8969ba0ecb326c9e5e25c6d38dc649e5f81f59083ceae7660` |
| connector | PASS. Actual pinned Windows observer blocked; autonomous Connector accepts three signed PG/Caddy pulses with a live lease and no desktop. Independent host stand-in remains alive after Connector stop. Synthetic one-second schedule, not an actual Agent/UI walkthrough. | `dce62ae680f48d418fed50d6414ff97d846a24e2f933d5ff999faf9ec916b67b` |
| wire | PASS. Actual pre-/post-commit heartbeat delivery loss; lost recovery issuance returns exact retained proof identity; delayed old mutation denied. Revoked originating leaf denied on the already-established TLS connection, unrelated certificate control still succeeds. | `cf33503bca1b1feb790d68c373d4320037a80b004672e1349f2ced2bb4bccdd8` |

Each case has at most 120 s setup, 180 s execution and independent 60 s cleanup. The maintained capacity runner supplies exact teardown witnesses. Namespaced containers/networks, Windows/WSL listeners, three temporary CNG keys/leaves, TLS workspace and WSL hold are absent; same-run firewall digest matched and the WSL boot stayed unchanged. An indeterminate supplemental loopback probe is never used as absence evidence. No host setting/time-service changes, Hello/UAC or installed Agent operation occurred.

## Scaling matrix

All **23 remaining cells passed** on the checked head: 1/5/10/25/50 Runtime cells are **10-second smoke checks**, and the three outstanding 100-Runtime cells are **120-second rolling-window checks**. Each uses real PG/HTTP/signatures/TLS through loopback-only Caddy, reused TLS, nominal 15-second cadence, predetermined 50% extra recovery (rounded up in odd smoke populations), and overlapping legacy inspection. These durations are not a soak at every scale.
| Cell | Runtimes | Certificates | Starts | Seconds | Heartbeat/recovery/legacy | p99 s |
| --- | ---: | --- | --- | ---: | --- | ---: |
| 00 | 100 | shared | synchronized | 120 | 800/400/8 | 3.9555 |
| 01 | 100 | separate | synchronized | 120 | 800/400/8 | 3.6583 |
| 02 | 100 | separate | phased | 120 | 800/400/8 | 0.1064 |
| 03 | 1 | shared | synchronized | 10 | 1/1/1 | 0.2268 |
| 04 | 1 | shared | phased | 10 | 1/1/1 | 0.1763 |
| 05 | 1 | separate | synchronized | 10 | 1/1/1 | 0.2280 |
| 06 | 1 | separate | phased | 10 | 1/1/1 | 0.1874 |
| 07 | 5 | shared | synchronized | 10 | 5/3/1 | 0.3550 |
| 08 | 5 | shared | phased | 10 | 5/3/1 | 0.1787 |
| 09 | 5 | separate | synchronized | 10 | 5/3/1 | 0.3560 |
| 10 | 5 | separate | phased | 10 | 5/3/1 | 0.1919 |
| 11 | 10 | shared | synchronized | 10 | 10/5/1 | 0.5862 |
| 12 | 10 | shared | phased | 10 | 10/5/1 | 0.2036 |
| 13 | 10 | separate | synchronized | 10 | 10/5/1 | 0.5400 |
| 14 | 10 | separate | phased | 10 | 10/5/1 | 0.1972 |
| 15 | 25 | shared | synchronized | 10 | 25/13/1 | 1.1736 |
| 16 | 25 | shared | phased | 10 | 25/13/1 | 0.2145 |
| 17 | 25 | separate | synchronized | 10 | 25/13/1 | 1.2074 |
| 18 | 25 | separate | phased | 10 | 25/13/1 | 0.1616 |
| 19 | 50 | shared | synchronized | 10 | 50/25/1 | 2.4103 |
| 20 | 50 | shared | phased | 10 | 50/25/1 | 0.1661 |
| 21 | 50 | separate | synchronized | 10 | 50/25/1 | 2.2167 |
| 22 | 50 | separate | phased | 10 | 50/25/1 | 0.1628 |

All cells completed their planned counts, retained every expected live lease, had zero pending/unfinished work and zero issuance 429s, and passed exact cleanup. Worst p99: **3.9555 s**, under 5 s. `issuance_high_water` is the final maximum row cardinality across scopes, not a sampled temporal peak; application and SQL enforce the 750 ceiling independently.
The fourth 100-Runtime topology (shared certificate / phased) has the previously published **120-second and 900-second PASS at `e1d25733cd0a731e0cd5303e206904dbaa4a6267`**, [with full counts and cleanup](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7393876100). Its 900 s result was 6,000/3,000/60, 100 healthy, zero pending/denials, p99 0.3599 s. It was not rerun here. Since that proof, the only production-code changes are the separately tested read-only Codex observer/profile pins; presence/signature/Session/admission/persistence/transport policy code and migrations are unchanged. The fixture gained explicit empty-response classification and bounded fault cases; those do not alter the earlier successful workload. Do not describe that long proof as executed at the newer head. Together these witnesses cover all 24 scale/certificate/start cells.
Commands use the already pinned local Python image, Caddy 2.11.9 and PostgreSQL 17.12, with no pull/install/rebuild. Matrix entry is `python -B -W error::ResourceWarning -m tests.runtime_wire.run --distribution <selected> --python-image <pinned> --deps <private-overlay> --capacity N --capacity-certificates shared|separate --capacity-starts synchronized|phased --capacity-reuse-tls --capacity-seconds 10|120`; the 100/120 cells add `--capacity-diagnostic`. Assembled cases use the same fixed fixture through `python -m tests.runtime_wire.g1_acceptance --distribution <selected> --python-image <pinned> --deps <private-overlay> --case journaled|saturation|connector|wire`. These are recorded commands, not a new execution release.

## Current Codex profile

Owner-selected CLI **0.173.0-alpha.4.1**, binary SHA256 `47240fce05f01962ab3b12ee04b2cccdb225e8f9b7be1da8143da0ff7422f30e`; aggregate non-experimental schema `b10b8bc4435e24ea060b2b3f5e6126f651f6412f5c94929d3eea742b5b9d1387`. Six consumed initialization/read/status definitions match the historical snapshot. This is scoped static compatibility and synthetic native conformance; no actual context/TUI/model was started. Unknown incarnation, strict version/schema failure, metadata-only reads and no approval answering remain. See the [investigation](agent-registry-pass4-investigation.md) and [client contract](agent-registry-runtime-client-contract.md).

## Retained failures and boundary

The earlier new-fixture attempts are retained with their actual outcomes. Journal/observer test compilation needed corrected references/token use; HTTP 200 with no body required explicit unconfirmed-response classification; saturation controls needed live-Session scheduling, independent socket ownership and a fresh terminal TLS channel. Vault setup first used the wrong executable, then a nonmatching directory owner and an incomplete synthetic certificate; the final fixture uses its directory owner and the maintained strict PKI helper. The new exact-context test initially lacked mounted Owner routes. The private regression wrapper initially did not propagate unittest failure, so later native cases began; its guard was fixed and the complete suite plus all four assembled cases were repeated successfully before the matrix. One transient leftover fixture network was independently found empty and removed before further fixtures. No failed attempt was relabeled as a pass or used to weaken a requirement.
The [49-case closure map](agent-registry-pass4-g1-closure.md) retains actual G2 context/approval/TUI coexistence, physical host/UI walkthrough and private Hello/UAC portions as pending. The 656 proof upper bound follows the separately enforced 400 presence / 256 reserved legacy limits plus the four-per-pair guard; it is not a claim that this run populated 656 simultaneous proofs. G3 production provisioning/deployment remains excluded. No automatic handoff, permissions/roles, real capability demonstration, Issue closure or merge is claimed.

## Raw-log integrity

Raw logs and qualified per-case receipts are retained privately; they contain no real credentials or private Agent content. Full configured suite log SHA256: `768e3a59c1f93ca51f5f4c5b337897277a1afc9ad1e6df39717f0d9c48e9ac7a`.

- Cell 00: `9de38b0b39aa47e349f5c72d388ef0fbc75cb05f0e8b14680204c609174298ea`.
- Cell 01: `f5cf706f806042cd777b61284d260bcc55073ba53b55831690690389239b65a8`.
- Cell 02: `6c5b70a7f4a536cdebb93f14b91696c65f335e46e859b713a8d4004ae2e8e73d`.
- Cell 03: `300901b70802478a8736559118f50af5ce91a27a442b30fe33d7c9b343a4dc48`.
- Cell 04: `75332fcf200733711bb2bfd0976049bc61fa5af601b7edbc6f46a1e64fa10487`.
- Cell 05: `a0ff3bf7650a7bcd0d69f20eaff661a893342edb0805f58e1b0527ccca2e7cd9`.
- Cell 06: `9c3242f2000e42b2fd118e2075c83a063728aa64bc05cf655bd783820d4eb22c`.
- Cell 07: `a4e38963e64d27e746f9c7a8853f31e31bcf97999e633be9c8da72b871da9108`.
- Cell 08: `5b8357a1ef45682d9813c3c775f1797f35d4b4bd96e57e727e7d5e2a3839bc73`.
- Cell 09: `dbe19c12feb25395c5252f793022af427ace43f152638fadc5d39c7b081a47ad`.
- Cell 10: `ffcc58b8f89764fe6572e0c35f454573980636465230b8e1ea45cb120ce69994`.
- Cell 11: `ab4020e2418ebf4e78196a917681c7d5ae6d9aff6b0bca9767bb4d4a74325fd5`.
- Cell 12: `10d97a20b6573957e0a44432b1b3dbcbea4cabc8576ea407af6c7b2854ad96ad`.
- Cell 13: `56be39a62c815c8d8e1d4c9665fb70694284f004cad2405c3a12e72022a96e1b`.
- Cell 14: `37e1f0423261b50af624d4f5634957966ec33906789f31bea4808750e00b4c08`.
- Cell 15: `4571996b397359ae986587047fb4a2599c4d9ba9beefe982b6b5eb5fe4d68dba`.
- Cell 16: `a9278a3cccf9a12a33cecca259dbae656c02554dc8bd14d33722ea90c66f243b`.
- Cell 17: `c7d4cc7338268d2301b6d2f2b0395111d88a217debb22a6361e1b523c8ff9af5`.
- Cell 18: `365a6c08b1b0a0f5dbd7d747b511414265fb681b0db55b64c0e7c32a6316ebc9`.
- Cell 19: `558655d5fd1827009d0b0c59b113d713a7010d9d0978124c6cad8d08a7690fa1`.
- Cell 20: `a7f573897923d570dd92a77630340524a0cd1650b7185de0f25cdd8112de2f85`.
- Cell 21: `c3e32173c35203bf699be734531171c8f3989d29da1860fb3026de76f9c4b316`.
- Cell 22: `fbacde7653b14028d18da9daa3bc78bb631c7fcdb28da1c0776a8a5a33929d4f`.
