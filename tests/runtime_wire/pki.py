"""Issue short-lived test-only PKI, with Windows leaves bound to submitted CSRs."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path("/fixture")
HOST = "runtime-pass3-fixture.invalid"


def subject(name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])


def issue(name, pub, issuer, key, *, ca=False, dns=None, client=False, not_before=None):
    now = datetime.now(UTC)
    builder = (x509.CertificateBuilder().subject_name(subject(name)).issuer_name(issuer)
               .public_key(pub).serial_number(x509.random_serial_number())
               .not_valid_before(not_before or now-timedelta(minutes=5)).not_valid_after(now+timedelta(hours=1))
               .add_extension(x509.BasicConstraints(ca, 0 if ca else None), True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub), False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), False)
               .add_extension(x509.KeyUsage(not ca, False, False, False, False, ca, ca, None, None), True))
    if not ca:
        builder = builder.add_extension(x509.ExtendedKeyUsage([
            ExtendedKeyUsageOID.CLIENT_AUTH if client else ExtendedKeyUsageOID.SERVER_AUTH
        ]), False)
    if dns:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), False)
    return builder.sign(key, hashes.SHA256())


def pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


def write_key(path, key):
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))


def capacity_leaves(edge, ca_name, ca_key, tag, count):
    """Create independent fixture identities; only public leaves go to Caddy/backend."""
    if not 0 <= count <= 100:
        raise ValueError("Unsupported disposable certificate count")
    for number in range(count):
        private = ec.generate_private_key(ec.SECP256R1())
        name = f"capacity-{number:03d}"
        leaf = issue(f"{tag}-{name}", private.public_key(), ca_name, ca_key, client=True)
        (edge/"admitted"/f"{name}.pem").write_bytes(pem(leaf))
        write_key(ROOT/f"{name}.key", private)


def setup():
    tag = os.environ["FIXTURE_TAG"]
    edge, internal = ROOT/"edge", ROOT/"internal"
    for path in (edge, edge/"admitted", internal):
        path.mkdir()
    for name, host, dest in (("edge", HOST, edge), ("internal", "backend", internal)):
        ca_key = ec.generate_private_key(ec.SECP256R1())
        ca_name = subject(f"{tag}-{name}-ca")
        ca = issue(f"{tag}-{name}-ca", ca_key.public_key(), ca_name, ca_key, ca=True)
        (dest/"ca.pem").write_bytes(pem(ca))
        key = ec.generate_private_key(ec.SECP256R1())
        (dest/"server.pem").write_bytes(pem(issue(host, key.public_key(), ca_name, ca_key, dns=host)))
        write_key(dest/"server.key", key)
        if name == "edge":
            (ROOT/"edge-ca.der").write_bytes(ca.public_bytes(serialization.Encoding.DER))
            linux = ec.generate_private_key(ec.SECP256R1())
            machine = ec.generate_private_key(ec.SECP256R1())
            (ROOT/"linux.spki").write_bytes(linux.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
            ))
            write_key(ROOT/"linux-signing.key", linux)
            write_key(ROOT/"linux-machine.key", machine)
            linux_leaf = issue(f"{tag}-linux-machine", machine.public_key(), ca_name, ca_key, client=True)
            (edge/"admitted"/"linux.pem").write_bytes(pem(linux_leaf))
            capacity_leaves(edge, ca_name, ca_key, tag, int(os.environ.get("FIXTURE_SPLIT_CERTIFICATES", "0")))
            for kind in ("machine", "wrong"):
                csr = x509.load_der_x509_csr((ROOT/f"{kind}.csr").read_bytes())
                assert csr.is_signature_valid and csr.subject == subject(f"{tag}-{kind}")
                leaf = issue(f"{tag}-{kind}", csr.public_key(), ca_name, ca_key, client=True)
                (ROOT/f"{kind}.der").write_bytes(leaf.public_bytes(serialization.Encoding.DER))
                if kind == "machine":
                    (edge/"admitted"/"machine.pem").write_bytes(pem(leaf))
        else:
            for kind in ("proxy", "wrong-proxy"):
                proxy_key = ec.generate_private_key(ec.SECP256R1())
                proxy = issue(f"{tag}-{kind}", proxy_key.public_key(), ca_name, ca_key, client=True)
                (edge/f"{kind}.pem").write_bytes(pem(proxy))
                write_key(edge/f"{kind}.key", proxy_key)
                if kind == "proxy":
                    (dest/"allowed-proxy.pem").write_bytes(pem(proxy))
            (edge/"backend-ca.pem").write_bytes(pem(ca))


if __name__ == '__main__':
    setup()
