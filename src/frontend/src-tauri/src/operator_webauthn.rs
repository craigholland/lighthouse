/*! Native registration for the private Owner operator, never exposed to the WebView. */

use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{ptr::NonNull, slice};
use uuid::Uuid;
use windows::{
    core::w,
    Win32::{Foundation::HWND, Networking::WindowsWebServices::*},
};

#[derive(Debug, PartialEq, Eq)]
pub(super) struct RegistrationError;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Options {
    rp: Rp,
    user: User,
    challenge: String,
    pub_key_cred_params: Vec<Parameter>,
    timeout: u32,
    attestation: String,
    authenticator_selection: Selection,
    #[serde(default)]
    exclude_credentials: Vec<Value>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Rp {
    id: String,
    name: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct User {
    id: String,
    name: String,
    display_name: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Parameter {
    #[serde(rename = "type")]
    kind: String,
    alg: i32,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Selection {
    authenticator_attachment: String,
    resident_key: String,
    #[serde(default)]
    require_resident_key: bool,
    user_verification: String,
}

struct Attestation(NonNull<WEBAUTHN_CREDENTIAL_ATTESTATION>);

impl Drop for Attestation {
    fn drop(&mut self) {
        // SAFETY: The API owns this single allocation; free it once.
        unsafe { WebAuthNFreeCredentialAttestation(Some(self.0.as_ptr())) }
    }
}

impl Options {
    fn checked(&self, owner: Uuid) -> Result<Vec<u8>, RegistrationError> {
        let selection = &self.authenticator_selection;
        if self.rp.id != "tauri.localhost"
            || self.rp.name != "Lighthouse"
            || self.user.name != "Owner"
            || self.user.display_name != "Owner"
            || self.user.id != URL_SAFE_NO_PAD.encode(owner.as_bytes())
            || owner.is_nil()
            || !valid_challenge(&self.challenge)
            || !(1..=120_000).contains(&self.timeout)
            || self.attestation != "none"
            || !self.exclude_credentials.is_empty()
            || selection.authenticator_attachment != "platform"
            || selection.require_resident_key
            || selection.resident_key != "discouraged"
            || selection.user_verification != "required"
            || self.pub_key_cred_params.len() != 1
            || self.pub_key_cred_params[0].kind != "public-key"
            || self.pub_key_cred_params[0].alg != WEBAUTHN_COSE_ALGORITHM_ECDSA_P256_WITH_SHA256
        {
            return Err(RegistrationError);
        }
        serde_json::to_vec(&json!({
            "type":"webauthn.create", "challenge":self.challenge,
            "origin":"https://tauri.localhost", "crossOrigin":false,
        }))
        .map_err(|_| RegistrationError)
    }
}

fn valid_challenge(raw: &str) -> bool {
    raw.len() == 43
        && URL_SAFE_NO_PAD
            .decode(raw)
            .is_ok_and(|bytes| bytes.len() == 32 && URL_SAFE_NO_PAD.encode(bytes) == raw)
}

/// Create one platform ES256 credential only after a trusted native caller requests it.
pub(super) fn register(
    window: HWND,
    owner: Uuid,
    options: Value,
) -> Result<Value, RegistrationError> {
    let options: Options = serde_json::from_value(options).map_err(|_| RegistrationError)?;
    let mut client_bytes = options.checked(owner)?;
    if window.0.is_null() {
        return Err(RegistrationError);
    }
    // SAFETY: This Windows API only reports availability; no input pointers.
    if unsafe { WebAuthNGetApiVersionNumber() } < WEBAUTHN_API_VERSION_4 {
        return Err(RegistrationError);
    }
    let rp = WEBAUTHN_RP_ENTITY_INFORMATION {
        dwVersion: WEBAUTHN_RP_ENTITY_INFORMATION_CURRENT_VERSION,
        pwszId: w!("tauri.localhost"),
        pwszName: w!("Lighthouse"),
        ..Default::default()
    };
    let mut user_id = *owner.as_bytes();
    let user = WEBAUTHN_USER_ENTITY_INFORMATION {
        dwVersion: WEBAUTHN_USER_ENTITY_INFORMATION_CURRENT_VERSION,
        cbId: user_id.len() as u32,
        pbId: user_id.as_mut_ptr(),
        pwszName: w!("Owner"),
        pwszDisplayName: w!("Owner"),
        ..Default::default()
    };
    let mut algorithm = WEBAUTHN_COSE_CREDENTIAL_PARAMETER {
        dwVersion: WEBAUTHN_COSE_CREDENTIAL_PARAMETER_CURRENT_VERSION,
        pwszCredentialType: WEBAUTHN_CREDENTIAL_TYPE_PUBLIC_KEY,
        lAlg: WEBAUTHN_COSE_ALGORITHM_ECDSA_P256_WITH_SHA256,
    };
    let algorithms = WEBAUTHN_COSE_CREDENTIAL_PARAMETERS {
        cCredentialParameters: 1,
        pCredentialParameters: &mut algorithm,
    };
    let client = WEBAUTHN_CLIENT_DATA {
        dwVersion: WEBAUTHN_CLIENT_DATA_CURRENT_VERSION,
        cbClientDataJSON: client_bytes.len() as u32,
        pbClientDataJSON: client_bytes.as_mut_ptr(),
        pwszHashAlgId: WEBAUTHN_HASH_ALGORITHM_SHA_256,
    };
    let native = WEBAUTHN_AUTHENTICATOR_MAKE_CREDENTIAL_OPTIONS {
        dwVersion: WEBAUTHN_AUTHENTICATOR_MAKE_CREDENTIAL_OPTIONS_VERSION_4,
        dwTimeoutMilliseconds: options.timeout,
        dwAuthenticatorAttachment: WEBAUTHN_AUTHENTICATOR_ATTACHMENT_PLATFORM,
        dwUserVerificationRequirement: WEBAUTHN_USER_VERIFICATION_REQUIREMENT_REQUIRED,
        dwAttestationConveyancePreference: WEBAUTHN_ATTESTATION_CONVEYANCE_PREFERENCE_NONE,
        ..Default::default()
    };
    // SAFETY: Every structure and owned buffer remains alive for the one synchronous call.
    let pointer = unsafe {
        WebAuthNAuthenticatorMakeCredential(window, &rp, &user, &algorithms, &client, Some(&native))
    }
    .map_err(|_| RegistrationError)?;
    Attestation(NonNull::new(pointer).ok_or(RegistrationError)?).envelope(&client_bytes)
}

impl Attestation {
    fn envelope(&self, client: &[u8]) -> Result<Value, RegistrationError> {
        let value = self.0.as_ptr();
        // SAFETY: Windows owns these documented version-one fields and counted buffers.
        let (id, attestation) = unsafe {
            if (*value).dwVersion < WEBAUTHN_CREDENTIAL_ATTESTATION_VERSION_1 {
                return Err(RegistrationError);
            }
            (
                encode((*value).pbCredentialId, (*value).cbCredentialId, 1024)?,
                encode(
                    (*value).pbAttestationObject,
                    (*value).cbAttestationObject,
                    16 * 1024,
                )?,
            )
        };
        Ok(json!({
            "id": id, "rawId": id, "type": "public-key",
            "response": {"clientDataJSON": URL_SAFE_NO_PAD.encode(client), "attestationObject": attestation},
        }))
    }
}

unsafe fn encode(bytes: *const u8, count: u32, limit: usize) -> Result<String, RegistrationError> {
    let len = count as usize;
    if bytes.is_null() || !(1..=limit).contains(&len) {
        return Err(RegistrationError);
    }
    // SAFETY: Caller supplies only the live, initialized buffer and its API-reported size.
    Ok(URL_SAFE_NO_PAD.encode(slice::from_raw_parts(bytes, len)))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn options(owner: Uuid) -> Value {
        json!({
            "rp":{"id":"tauri.localhost","name":"Lighthouse"},
            "user":{"id":URL_SAFE_NO_PAD.encode(owner.as_bytes()),"name":"Owner","displayName":"Owner"},
            "challenge": URL_SAFE_NO_PAD.encode([9;32]),"pubKeyCredParams":[{"type":"public-key","alg":-7}],
            "timeout":120000,"attestation":"none","authenticatorSelection":{
                "authenticatorAttachment":"platform","residentKey":"discouraged",
                "requireResidentKey":false,"userVerification":"required"
            }
        })
    }

    #[test]
    fn valid_profile_is_bound_to_exact_owner_and_requires_a_window() {
        let owner = Uuid::new_v4();
        let source: Options = serde_json::from_value(options(owner)).unwrap();
        let client: Value = serde_json::from_slice(&source.checked(owner).unwrap()).unwrap();
        assert_eq!(client["origin"], "https://tauri.localhost");
        assert_eq!(client["type"], "webauthn.create");
        assert_eq!(source.checked(Uuid::new_v4()), Err(RegistrationError));
        assert_eq!(
            register(HWND(std::ptr::null_mut()), owner, options(owner)),
            Err(RegistrationError)
        );
    }

    #[test]
    fn rejects_alternative_algorithm_and_discoverable_or_cross_device_request() {
        let owner = Uuid::new_v4();
        let mut modified = options(owner);
        modified["pubKeyCredParams"][0]["alg"] = json!(-257);
        assert!(serde_json::from_value::<Options>(modified)
            .unwrap()
            .checked(owner)
            .is_err());
        for (name, value) in [
            ("residentKey", "required"),
            ("authenticatorAttachment", "cross-platform"),
            ("userVerification", "preferred"),
        ] {
            let mut modified = options(owner);
            modified["authenticatorSelection"][name] = json!(value);
            assert!(serde_json::from_value::<Options>(modified)
                .unwrap()
                .checked(owner)
                .is_err());
        }
    }
}
