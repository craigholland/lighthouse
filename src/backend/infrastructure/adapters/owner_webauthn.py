"""Validate Owner WebAuthn responses using the pinned upstream verifier."""

import json
from uuid import UUID

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    parse_attestation_object,
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AttestationFormat,
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.services.contracts.owner_webauthn import VerifiedOwnerCredential

_RP = "tauri.localhost"
_ORIGIN = "https://tauri.localhost"
_TIMEOUT_MS = 120_000
_MAX_RESPONSE_BYTES = 16_384


def _fields(items: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate keys before interpreting protocol fields."""
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate WebAuthn field.")
        result[key] = value
    return result


def _parse(response: bytes) -> dict:
    """Parse one bounded JSON object without exposing submitted data."""
    if not 0 < len(response) <= _MAX_RESPONSE_BYTES:
        raise ValueError("WebAuthn response exceeds bounds.")
    value = json.loads(response.decode("utf-8"), object_pairs_hook=_fields)
    if not isinstance(value, dict):
        raise ValueError("WebAuthn response must be an object.")
    return value


def _validate_client_context(raw: bytes) -> None:
    """Reject cross-origin and duplicate-key client data before signature verification."""
    client = _parse(raw)
    if client.get("crossOrigin", False) is not False or "topOrigin" in client:
        raise ValueError("Unexpected cross-origin WebAuthn client.")


class OwnerWebAuthn:
    """Pin the packaged Tauri origin, RP and platform-credential policy."""

    def registration_options(self, owner_uid: UUID, challenge: bytes) -> str:
        """Request a non-discoverable platform credential, requiring verification."""
        return options_to_json(generate_registration_options(
            rp_id=_RP, rp_name="Lighthouse", user_name="Owner", user_id=owner_uid.bytes,
            challenge=challenge, timeout=_TIMEOUT_MS,
            supported_pub_key_algs=[COSEAlgorithmIdentifier.ECDSA_SHA_256],
            attestation=AttestationConveyancePreference.NONE,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                resident_key=ResidentKeyRequirement.DISCOURAGED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
        ))

    def assertion_options(self, credential_ids: tuple[bytes, ...], challenge: bytes) -> str:
        """Request a verified assertion from an enrolled credential only."""
        if not credential_ids:
            raise OwnerAuthorizationError()
        return options_to_json(generate_authentication_options(
            rp_id=_RP, challenge=challenge, timeout=_TIMEOUT_MS,
            allow_credentials=[PublicKeyCredentialDescriptor(id=x) for x in credential_ids],
            user_verification=UserVerificationRequirement.REQUIRED,
        ))

    def verify_registration(self, response: bytes, challenge: bytes) -> VerifiedOwnerCredential:
        """Accept verified, unbacked ES256 credential material; do not claim attestation."""
        try:
            parsed = parse_registration_credential_json(_parse(response))
            _validate_client_context(parsed.response.client_data_json)
            attestation = parse_attestation_object(parsed.response.attestation_object)
            if attestation.fmt != AttestationFormat.NONE:
                raise ValueError("Unexpected attestation format.")
            verified = verify_registration_response(
                credential=parsed, expected_challenge=challenge, expected_rp_id=_RP,
                expected_origin=_ORIGIN, require_user_presence=True,
                require_user_verification=True,
                supported_pub_key_algs=[COSEAlgorithmIdentifier.ECDSA_SHA_256],
            )
            if (
                verified.credential_device_type != CredentialDeviceType.SINGLE_DEVICE
                or verified.credential_backed_up
                or verified.credential_id != parsed.raw_id
                or not 0 < len(verified.credential_id) <= 1024
            ):
                raise ValueError("Unexpected registered credential.")
        except Exception:
            # External parser/crypto failures must not include response contents.
            raise OwnerAuthorizationError() from None
        return VerifiedOwnerCredential(
            verified.credential_id, verified.credential_public_key, verified.sign_count,
        )

    def verify_assertion(
        self, response: bytes, challenge: bytes, credential: VerifiedOwnerCredential,
        owner_uid: UUID,
    ) -> int:
        """Check the enrolled credential, exact origin and fresh signed assertion."""
        try:
            parsed = parse_authentication_credential_json(_parse(response))
            _validate_client_context(parsed.response.client_data_json)
            if (
                parsed.raw_id != credential.credential_id
                or parsed.response.user_handle not in (None, owner_uid.bytes)
            ):
                raise ValueError("Unexpected assertion identity.")
            verified = verify_authentication_response(
                credential=parsed, expected_challenge=challenge, expected_rp_id=_RP,
                expected_origin=_ORIGIN, credential_public_key=credential.public_key,
                credential_current_sign_count=credential.sign_count, require_user_verification=True,
            )
            if (
                verified.credential_device_type != CredentialDeviceType.SINGLE_DEVICE
                or verified.credential_backed_up or not verified.user_verified
            ):
                raise ValueError("Unexpected assertion state.")
        except Exception:
            raise OwnerAuthorizationError() from None
        return verified.new_sign_count
