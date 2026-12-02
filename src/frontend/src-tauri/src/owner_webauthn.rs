/*! Windows platform assertion adapter. The server, not this module, verifies proof. */
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{ptr::NonNull, slice};
use windows::{
    core::w,
    Win32::{Foundation::HWND, Networking::WindowsWebServices::*},
};

const RP: &str = "tauri.localhost";
const ORIGIN: &str = "https://tauri.localhost";
const MAX_ID: usize = 1024;
const MAX_CREDENTIALS: usize = 8;

#[derive(Debug, PartialEq, Eq)]
pub(super) struct AssertionError;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Options {
    rp_id: String,
    challenge: String,
    timeout: u32,
    user_verification: String,
    allow_credentials: Vec<Descriptor>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Descriptor {
    id: String,
    #[serde(rename = "type")]
    kind: String,
}

#[derive(Serialize)]
pub(super) struct Proof {
    pub credential_id: String,
    pub credential: Value,
}

struct NativeAssertion(NonNull<WEBAUTHN_ASSERTION>);

impl Drop for NativeAssertion {
    fn drop(&mut self) {
        // SAFETY: Only a successfully returned allocation is wrapped, once.
        unsafe { WebAuthNFreeAssertion(self.0.as_ptr()) }
    }
}

impl Options {
    fn validate(&self) -> Result<Vec<Vec<u8>>, AssertionError> {
        if self.rp_id != RP
            || self.user_verification != "required"
            || !(1..=120_000).contains(&self.timeout)
            || !(1..=MAX_CREDENTIALS).contains(&self.allow_credentials.len())
            || decode(&self.challenge, 32)?.len() != 32
        {
            return Err(AssertionError);
        }
        self.allow_credentials
            .iter()
            .map(|item| {
                if item.kind != "public-key" {
                    return Err(AssertionError);
                }
                decode(&item.id, MAX_ID)
            })
            .collect()
    }

    fn client_data(&self) -> Result<Vec<u8>, AssertionError> {
        serde_json::to_vec(&json!({
            "type": "webauthn.get",
            "challenge": self.challenge,
            "origin": ORIGIN,
            "crossOrigin": false
        }))
        .map_err(|_| AssertionError)
    }
}

/// Require canonical unpadded base64url to avoid equivalent wire encodings.
fn decode(value: &str, max: usize) -> Result<Vec<u8>, AssertionError> {
    if value.is_empty() || value.len() > max * 2 {
        return Err(AssertionError);
    }
    let bytes = URL_SAFE_NO_PAD.decode(value).map_err(|_| AssertionError)?;
    if bytes.len() > max || URL_SAFE_NO_PAD.encode(&bytes) != value {
        return Err(AssertionError);
    }
    Ok(bytes)
}

/// Invoke one Windows Hello platform assertion for a verified backend's challenge.
pub(super) fn assert_with_hello(window: HWND, options: Value) -> Result<Proof, AssertionError> {
    let options: Options = serde_json::from_value(options).map_err(|_| AssertionError)?;
    let mut allowed = options.validate()?;
    let mut client_json = options.client_data()?;
    let client = WEBAUTHN_CLIENT_DATA {
        dwVersion: WEBAUTHN_CLIENT_DATA_CURRENT_VERSION,
        cbClientDataJSON: client_json.len() as u32,
        pbClientDataJSON: client_json.as_mut_ptr(),
        pwszHashAlgId: WEBAUTHN_HASH_ALGORITHM_SHA_256,
    };
    let mut descriptors: Vec<_> = allowed
        .iter_mut()
        .map(|id| WEBAUTHN_CREDENTIAL_EX {
            dwVersion: WEBAUTHN_CREDENTIAL_EX_CURRENT_VERSION,
            cbId: id.len() as u32,
            pbId: id.as_mut_ptr(),
            pwszCredentialType: WEBAUTHN_CREDENTIAL_TYPE_PUBLIC_KEY,
            dwTransports: WEBAUTHN_CTAP_TRANSPORT_INTERNAL,
        })
        .collect();
    let mut pointers: Vec<_> = descriptors.iter_mut().map(|item| item as *mut _).collect();
    let mut list = WEBAUTHN_CREDENTIAL_LIST {
        cCredentials: pointers.len() as u32,
        ppCredentials: pointers.as_mut_ptr(),
    };
    let native = WEBAUTHN_AUTHENTICATOR_GET_ASSERTION_OPTIONS {
        dwVersion: WEBAUTHN_AUTHENTICATOR_GET_ASSERTION_OPTIONS_VERSION_4,
        dwTimeoutMilliseconds: options.timeout,
        dwAuthenticatorAttachment: WEBAUTHN_AUTHENTICATOR_ATTACHMENT_PLATFORM,
        dwUserVerificationRequirement: WEBAUTHN_USER_VERIFICATION_REQUIREMENT_REQUIRED,
        pAllowCredentialList: &mut list,
        ..Default::default()
    };
    if window.0.is_null() {
        return Err(AssertionError);
    }
    // SAFETY: all buffer/pointer storage above lives through the synchronous call.
    if unsafe { WebAuthNGetApiVersionNumber() } < WEBAUTHN_API_VERSION_4 {
        return Err(AssertionError);
    }
    let raw = unsafe {
        WebAuthNAuthenticatorGetAssertion(window, w!("tauri.localhost"), &client, Some(&native))
    }
    .map_err(|_| AssertionError)?;
    let response = NativeAssertion(NonNull::new(raw).ok_or(AssertionError)?);
    response.proof(&allowed, &client_json)
}

impl NativeAssertion {
    fn proof(&self, allowed: &[Vec<u8>], client_json: &[u8]) -> Result<Proof, AssertionError> {
        // SAFETY: The allocation and its API-owned buffers stay live until self drops.
        let value = unsafe { self.0.as_ref() };
        let id = self.encode(value.Credential.pbId, value.Credential.cbId, MAX_ID)?;
        if !allowed
            .iter()
            .any(|item| URL_SAFE_NO_PAD.encode(item) == id)
        {
            return Err(AssertionError);
        }
        let user = if value.cbUserId == 0 {
            None
        } else {
            Some(self.encode(value.pbUserId, value.cbUserId, 64)?)
        };
        Ok(Proof {
            credential: json!({
                "id": id, "rawId": id, "type": "public-key",
                "response": {
                    "clientDataJSON": URL_SAFE_NO_PAD.encode(client_json),
                    "authenticatorData": self.encode(value.pbAuthenticatorData, value.cbAuthenticatorData, 8192)?,
                    "signature": self.encode(value.pbSignature, value.cbSignature, 1024)?,
                    "userHandle": user,
                }
            }),
            credential_id: id,
        })
    }

    fn encode(&self, ptr: *const u8, len: u32, maximum: usize) -> Result<String, AssertionError> {
        let size = len as usize;
        if ptr.is_null() || !(1..=maximum).contains(&size) {
            return Err(AssertionError);
        }
        // SAFETY: callers use only initialized, counted API-owned byte buffers.
        Ok(URL_SAFE_NO_PAD.encode(unsafe { slice::from_raw_parts(ptr, size) }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn options() -> Value {
        json!({
            "rpId": "tauri.localhost",
            "challenge": URL_SAFE_NO_PAD.encode([7; 32]),
            "timeout": 120000,
            "userVerification": "required",
            "allowCredentials": [{"type": "public-key", "id": "AQID"}],
        })
    }

    #[test]
    fn exact_rp_and_enrolled_credential_only() {
        let parsed: Options = serde_json::from_value(options()).unwrap();
        assert_eq!(parsed.validate().unwrap(), vec![vec![1, 2, 3]]);
        let data: Value = serde_json::from_slice(&parsed.client_data().unwrap()).unwrap();
        assert_eq!(data["origin"], ORIGIN);
        assert_eq!(data["crossOrigin"], false);
        let mut changed = options();
        changed["rpId"] = json!("localhost");
        assert!(serde_json::from_value::<Options>(changed)
            .unwrap()
            .validate()
            .is_err());
        let mut changed = options();
        changed["allowCredentials"] = json!([]);
        assert!(serde_json::from_value::<Options>(changed)
            .unwrap()
            .validate()
            .is_err());
    }

    #[test]
    fn no_window_handle_cannot_invoke_the_platform() {
        assert!(assert_with_hello(HWND(std::ptr::null_mut()), options()).is_err());
    }
}
