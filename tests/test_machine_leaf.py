"""Exercise local public PKI policy with disposable certificates and real chain validation."""

from datetime import UTC, datetime, timedelta
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.infrastructure.adapters.machine_leaf import MachineLeafVerifier


def _issue(*, key, issuer_key, subject, issuer, now, root=False, client=True):
    details = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
               .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
               .not_valid_after(now+timedelta(hours=1))
               .add_extension(x509.BasicConstraints(ca=root,path_length=0 if root else None),critical=True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),critical=False)
               .add_extension(x509.KeyUsage(not root,False,False,False,False,root,root,None,None),critical=True))
    if not root:
        details = details.add_extension(x509.ExtendedKeyUsage([
            ExtendedKeyUsageOID.CLIENT_AUTH if client else ExtendedKeyUsageOID.SERVER_AUTH,
        ]),critical=False)
    return details.sign(issuer_key,hashes.SHA256())


def _name(value):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,value)])


class MachineLeafTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.root_key = ec.generate_private_key(ec.SECP256R1())
        self.root = _issue(key=self.root_key,issuer_key=self.root_key,subject=_name("Fixture CA"),
                           issuer=_name("Fixture CA"),now=self.now,root=True)
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.leaf = _issue(key=self.key,issuer_key=self.root_key,subject=_name("Fixture client"),
                           issuer=self.root.subject,now=self.now)
        self.verifier = MachineLeafVerifier(self.root.public_bytes(serialization.Encoding.PEM))

    def test_verified_machine_leaf_is_public_fingerprint_evidence(self):
        data = self.verifier.verify(self.leaf.public_bytes(serialization.Encoding.PEM),now=self.now)
        self.assertEqual(data.fingerprint,self.leaf.fingerprint(hashes.SHA256()).hex())
        self.assertEqual(data.issuer_fingerprint,self.root.fingerprint(hashes.SHA256()).hex())
        self.assertEqual(data.not_after,self.now+timedelta(hours=1))

    def test_wrong_issuer_usage_expiry_and_noncertificate_material_rejected(self):
        bad_usage = _issue(key=self.key,issuer_key=self.root_key,subject=_name("Wrong usage"),
                           issuer=self.root.subject,now=self.now,client=False)
        bad_issuer = _issue(key=self.key,issuer_key=self.key,subject=_name("Self signed"),
                            issuer=_name("Self signed"),now=self.now)
        for cert in (bad_usage,bad_issuer,self.root):
            with self.subTest(subject=cert.subject), self.assertRaises(RuntimeProofError):
                self.verifier.verify(cert.public_bytes(serialization.Encoding.PEM),now=self.now)
        with self.assertRaises(RuntimeProofError):
            self.verifier.verify(self.leaf.public_bytes(serialization.Encoding.PEM),now=self.now+timedelta(hours=1))
        with self.assertRaises(RuntimeProofError):
            self.verifier.verify(self.leaf.public_bytes(serialization.Encoding.PEM)+b"not a certificate",now=self.now)
