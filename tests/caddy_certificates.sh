#!/bin/sh
# Synthetic integration-test PKI only. Never issue production machine identities here.
# Host OpenSSL generates CA keys outside Docker; no keys/certificates enter Git/images.
set -eu
umask 077
test_directory=${1:?Supply a new private absolute test directory outside the checkout}
case "$test_directory" in /*) ;; *) exit 2 ;; esac
test ! -e "$test_directory"
mkdir -p "$test_directory/allowed" "$test_directory/removed" "$test_directory/newcerts"
chmod 700 "$test_directory"

for issuer in server client untrusted; do
  openssl req -x509 -newkey rsa:3072 -nodes -days 30 \
    -keyout "$test_directory/${issuer}_ca.key" -out "$test_directory/${issuer}_ca.crt" \
    -subj "/CN=Lighthouse disposable $issuer CA" \
    -addext 'basicConstraints=critical,CA:TRUE' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign' >/dev/null 2>&1
done

printf '%s\n' 'basicConstraints=critical,CA:FALSE' \
  'keyUsage=critical,digitalSignature,keyEncipherment' 'extendedKeyUsage=serverAuth' \
  'subjectAltName=DNS:lighthouse.test' > "$test_directory/server.ext"
openssl req -newkey rsa:3072 -nodes -keyout "$test_directory/server.key" \
  -out "$test_directory/server.csr" -subj '/CN=lighthouse.test' >/dev/null 2>&1
openssl x509 -req -in "$test_directory/server.csr" -CA "$test_directory/server_ca.crt" \
  -CAkey "$test_directory/server_ca.key" -CAcreateserial -days 7 \
  -extfile "$test_directory/server.ext" -out "$test_directory/server.crt" >/dev/null 2>&1

for machine in a b unlisted untrusted selfsigned wrongusage expired replacement samekey; do
  if [ "$machine" = samekey ]; then
    # Same machine/key/subject, different signed DER must still require enrollment.
    cp "$test_directory/a.csr" "$test_directory/samekey.csr"
  else
    openssl req -newkey rsa:2048 -nodes -keyout "$test_directory/$machine.key" \
      -out "$test_directory/$machine.csr" -subj "/CN=synthetic-machine-$machine" >/dev/null 2>&1
  fi
  printf '%s\n' 'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature' \
    'extendedKeyUsage=clientAuth' "subjectAltName=URI:urn:lighthouse:test-machine:$machine" > "$test_directory/client.ext"
  issuer=client
  if [ "$machine" = untrusted ]; then issuer=untrusted; fi
  if [ "$machine" = wrongusage ]; then
    sed 's/clientAuth/serverAuth/' "$test_directory/client.ext" > "$test_directory/wrong.ext"
    ext=wrong.ext
  else ext=client.ext; fi
  openssl x509 -req -in "$test_directory/$machine.csr" -CA "$test_directory/${issuer}_ca.crt" \
    -CAkey "$test_directory/${issuer}_ca.key" -CAcreateserial -days 7 \
    -extfile "$test_directory/$ext" -out "$test_directory/$machine.crt" >/dev/null 2>&1
done

# A genuinely self-signed client and a genuinely expired client are allowed as leaves
# deliberately, so rejection must still be enforced by chain/time/EKU validation.
openssl x509 -req -in "$test_directory/selfsigned.csr" -signkey "$test_directory/selfsigned.key" \
  -days 7 -extfile "$test_directory/client.ext" -out "$test_directory/selfsigned.crt" >/dev/null 2>&1
touch "$test_directory/index"
printf '%s\n' 1000 > "$test_directory/serial"
cat > "$test_directory/expired.cnf" <<EOF
[ca]
default_ca = fixture
[fixture]
database = $test_directory/index
new_certs_dir = $test_directory/newcerts
serial = $test_directory/serial
private_key = $test_directory/client_ca.key
certificate = $test_directory/client_ca.crt
default_md = sha256
policy = subject
[subject]
commonName = supplied
[client_leaf]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = clientAuth
EOF
openssl ca -batch -config "$test_directory/expired.cnf" -extensions client_leaf \
  -startdate 20200101000000Z -enddate 20200102000000Z \
  -in "$test_directory/expired.csr" -out "$test_directory/expired.crt" >/dev/null 2>&1

for machine in a b untrusted selfsigned wrongusage expired; do
  cp "$test_directory/$machine.crt" "$test_directory/allowed/$machine.pem"
done
chmod 755 "$test_directory/allowed"
chmod 444 "$test_directory/allowed/"* "$test_directory/"*.crt
chmod 400 "$test_directory/"*.key
# Only leaf keys/public trust reach the synthetic test client, never CA signing keys.
mkdir "$test_directory/clients"
for machine in a b unlisted untrusted selfsigned wrongusage expired replacement; do
  cp "$test_directory/$machine.key" "$test_directory/clients/"
done
cp "$test_directory/"*.crt "$test_directory/clients/"
chmod 700 "$test_directory/clients"
chmod 400 "$test_directory/clients/"*.key
chmod 444 "$test_directory/clients/"*.crt
printf '%s\n' 'Disposable two-issuer PKI and adversarial client fixtures created; values withheld.'
