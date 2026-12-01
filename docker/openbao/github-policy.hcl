# Exactly one explicitly referenced GitHub pair; no list, sys or other namespaces.
path "lighthouse/data/github/+" {
  capabilities = ["create", "read", "update"]
}
path "lighthouse/metadata/github/+" {
  capabilities = ["delete"]
}
path "auth/token/renew-self" {
  capabilities = ["update"]
}
