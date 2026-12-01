# Actual Caddy integration fixture

Run from repository root in the Linux Engine environment with existing OpenSSL,
the built backend image and candidate Caddy image. These are synthetic TLS tests,
not production enrollment, LAN exposure or Owner firewall changes. Choose new
private absolute paths, explicit test names and a fresh project; never reuse a
live deployment. No CA signing key enters a container.

```sh
# Set these explicitly; do not use a directory inside the checkout.
export LIGHTHOUSE_CADDY_TEST_PKI=/absolute/new/private/lighthouse-test-pki
export LIGHTHOUSE_CADDY_TEST_NETWORK=lighthouse-caddy-proof
export LIGHTHOUSE_CADDY_TEST_IMAGE=lighthouse-caddy:2.11.9-pass4
export LIGHTHOUSE_CADDY_TEST_BACKEND=lighthouse-backend:0.1.0-openbao-pass3
sh tests/caddy_certificates.sh "$LIGHTHOUSE_CADDY_TEST_PKI"
sudo chown 10002:10002 "$LIGHTHOUSE_CADDY_TEST_PKI/server.key"
docker network create --internal "$LIGHTHOUSE_CADDY_TEST_NETWORK"
docker volume create lighthouse_caddy_proof_logs
docker run -d --name lighthouse-caddy-proof-observer \
  --network "$LIGHTHOUSE_CADDY_TEST_NETWORK" --network-alias observer \
  --read-only --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=bind,src=$PWD/tests,dst=/app/tests,readonly" \
  --entrypoint python "$LIGHTHOUSE_CADDY_TEST_BACKEND" -m tests.caddy.observer
docker run -d --name lighthouse-caddy-proof-proxy \
  --network "$LIGHTHOUSE_CADDY_TEST_NETWORK" --network-alias caddy-security \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 256m --memory-swap 256m --cpus 1 --pids-limit 128 \
  --tmpfs /run/caddy:rw,noexec,nosuid,size=1m,uid=10002,gid=10002,mode=0700 \
  --tmpfs /data:rw,noexec,nosuid,size=8m,uid=10002,gid=10002,mode=0700 \
  --tmpfs /config:rw,noexec,nosuid,size=1m,uid=10002,gid=10002,mode=0700 \
  --mount "type=bind,src=$LIGHTHOUSE_CADDY_TEST_PKI/server.crt,dst=/run/secrets/lan_certificate,readonly" \
  --mount "type=bind,src=$LIGHTHOUSE_CADDY_TEST_PKI/server.key,dst=/run/secrets/lan_private_key,readonly" \
  --mount "type=bind,src=$LIGHTHOUSE_CADDY_TEST_PKI/client_ca.crt,dst=/run/secrets/lan_client_ca,readonly" \
  --mount "type=bind,src=$LIGHTHOUSE_CADDY_TEST_PKI/allowed,dst=/run/lighthouse/clients,readonly" \
  --mount type=volume,src=lighthouse_caddy_proof_logs,dst=/var/log/caddy \
  --env LIGHTHOUSE_LAN_HOST=lighthouse.test --env LIGHTHOUSE_LAN_HTTPS_PORT=18443 \
  --env LIGHTHOUSE_CADDY_BACKEND=observer:8000 "$LIGHTHOUSE_CADDY_TEST_IMAGE"
docker run --rm --network "$LIGHTHOUSE_CADDY_TEST_NETWORK" \
  --read-only --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=bind,src=$PWD/tests,dst=/app/tests,readonly" \
  --mount "type=bind,src=$LIGHTHOUSE_CADDY_TEST_PKI/clients,dst=/clients,readonly" \
  --env LIGHTHOUSE_TEST_CADDY_HOST=caddy-security --env LIGHTHOUSE_TEST_CADDY_PORT=18443 \
  --env LIGHTHOUSE_TEST_CADDY_CERTIFICATES=/clients --env LIGHTHOUSE_TEST_CADDY_OBSERVER=observer \
  --entrypoint python "$LIGHTHOUSE_CADDY_TEST_BACKEND" \
  -W error::ResourceWarning -m unittest tests.caddy.proxy_checks -v
python3 -m unittest tests.caddy.deployment_checks -v
```

The positive TLS control and readability of every client identity are prerequisites;
a missing key, wrong file permission, DNS failure or unavailable service is not
certificate rejection proof. The observer records actual upstream admission,
not a mocked reverse proxy. It is never packaged in the production image.
No host ports are published by this fixture; it is intentionally independent of
the approved production ingress bridge. Use the separate disposable full Compose
deployment for real-backend, publication, network and persistence verification.

For manual lifecycle tests use the [operator commands](../../docs/development/caddy.md#revocation-replacement-and-ca-rotation),
substituting `docker exec lighthouse-caddy-proof-proxy` for Compose exec. Remove
`allowed/a.pem`, force-reload and verify A fails/B succeeds. Restore A to test a
malformed public PEM/failed reload retaining the previous policy. Empty the leaf
directory to prove fail-closed; then enroll `replacement.crt` and B only, proving
new A works/old A fails. Backups belong in `removed/`, never inside recursive
`allowed/`. Recheck real fingerprints against DER SHA256 and all runtime/access
logs for the suite's synthetic canaries, including an unavailable observer.
Do not interpret client-session reuse attempts as successful TLS resumption:
the selected Caddy disables tickets under client authentication.

Stop/remove only the explicitly named fixture containers when finished; preserve
its log volume and private evidence for review. This increment does not authorize
volume deletion, pruning or changes to a live database/vault. Actual remote,
firewall and host/WSL restart tests remain distinct acceptance gates.
