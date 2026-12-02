"""Validate bounded public X.509 client chains without any runtime trust-store I/O."""

from datetime import UTC, datetime
from hashlib import sha256
import re

from OpenSSL import crypto
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.x509.oid import ExtendedKeyUsageOID

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.machine_certificate import MachineLeaf

_PEM = re.compile(rb"-----BEGIN CERTIFICATE-----[\r\n]+[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----")
_CERT_LIMIT = 32 * 1024


def _certificate_list(wire: bytes, limit: int) -> list[x509.Certificate]:
    """Parse only bounded certificate PEM blocks and ASCII whitespace."""
    if not 1 <= len(wire) <= _CERT_LIMIT:
        raise ValueError
    chunks = list(_PEM.finditer(wire))
    if not 1 <= len(chunks) <= limit:
        raise ValueError
    until = 0
    result: list[x509.Certificate] = []
    for chunk in chunks:
        if wire[until:chunk.start()].strip():
            raise ValueError
        result.append(x509.load_pem_x509_certificate(chunk.group()))
        until = chunk.end()
    if wire[until:].strip():
        raise ValueError
    return result


class MachineLeafVerifier:
    """Pin the configured public CA set, never OS roots or caller authorities."""

    def __init__(self, ca_pem: bytes) -> None:
        """Validate configured CA certificates at listener construction."""
        try:
            roots = _certificate_list(ca_pem, 8)
            if not all(c.extensions.get_extension_for_class(x509.BasicConstraints).value.ca for c in roots):
                raise ValueError
            self._roots = tuple(roots)
        except (ValueError, x509.ExtensionNotFound, x509.DuplicateExtension):
            raise RuntimeProofError("Invalid Machine certificate CA configuration") from None

    def verify(self, pem: bytes, *, now: datetime) -> MachineLeaf:
        """Validate public leaf, finite validity, usage and chain to configured CA.

        The caller verifies outside a database transaction and rechecks the
        returned bounds using fresh database time before any registration.
        """
        try:
            leaf, *intermediates = _certificate_list(pem, 6)
            basic = leaf.extensions.get_extension_for_class(x509.BasicConstraints).value
            usage = leaf.extensions.get_extension_for_class(x509.KeyUsage).value
            eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            if (basic.ca or not usage.digital_signature or ExtendedKeyUsageOID.CLIENT_AUTH not in eku
                    or not leaf.not_valid_before_utc <= now < leaf.not_valid_after_utc
                    or leaf.serial_number <= 0):
                raise ValueError
            store = crypto.X509Store()
            store.set_flags(crypto.X509StoreFlags.X509_STRICT)
            store.set_time(now.astimezone(UTC))
            for root in self._roots:
                store.add_cert(crypto.X509.from_cryptography(root))
            checked = crypto.X509StoreContext(store,crypto.X509.from_cryptography(leaf),
                           [crypto.X509.from_cryptography(c) for c in intermediates]).get_verified_chain()
            if len(checked) < 2:
                raise ValueError
            issuer = checked[1].to_cryptography()
            key = leaf.public_key().public_bytes(
                serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            return MachineLeaf(leaf.fingerprint(hashes.SHA256()).hex(),
                               issuer.fingerprint(hashes.SHA256()).hex(), sha256(key).hexdigest(),
                               format(leaf.serial_number,"x"),leaf.not_valid_before_utc,leaf.not_valid_after_utc)
        except (ValueError, TypeError, crypto.Error, crypto.X509StoreContextError,
                x509.ExtensionNotFound, x509.DuplicateExtension):
            raise RuntimeProofError("Machine certificate rejected") from None
