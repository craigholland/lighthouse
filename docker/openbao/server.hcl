ui = false
api_addr = "https://openbao:8200"
cluster_addr = "https://openbao:8201"

storage "raft" {
  path = "/openbao/file"
  node_id = "lighthouse-1"
}

listener "tcp" {
  address = "0.0.0.0:8200"
  cluster_address = "0.0.0.0:8201"
  tls_cert_file = "/run/secrets/bao_certificate"
  tls_key_file = "/run/secrets/bao_private_key"
  tls_min_version = "tls12"
}

# Shamir is the default. No seal/initialize stanza, dev mode or auto-unseal.
# API-created audit devices remain disabled by the vendor default.
audit "file" "lighthouse" {
  description = "Protected Lighthouse vault audit trail"
  options {
    file_path = "/openbao/logs/audit.json"
    log_raw = "false"
    mode = "0600"
  }
}
