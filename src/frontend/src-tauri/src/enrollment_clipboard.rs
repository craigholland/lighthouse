//! Explicit one-time transport to the Windows clipboard with bounded own-value cleanup.

use sha2::{Digest, Sha256};
use std::{ptr, slice};
use windows::{
    core::w,
    Win32::{
        Foundation::{GlobalFree, HANDLE, HGLOBAL, HWND},
        System::{
            DataExchange::{
                CloseClipboard, EmptyClipboard, GetClipboardData, GetClipboardSequenceNumber,
                OpenClipboard, RegisterClipboardFormatW, SetClipboardData,
            },
            Memory::{GlobalAlloc, GlobalLock, GlobalSize, GlobalUnlock, GMEM_MOVEABLE},
        },
    },
};
use zeroize::{Zeroize, Zeroizing};

const UNICODE_TEXT: u32 = 13;
const UNITS: usize = 44; // 43 fixed ASCII characters plus the terminator.

#[derive(Clone, Copy)]
pub(super) struct ClipboardMarker {
    sequence: u32,
    digest: [u8; 32],
}

struct Open;
impl Drop for Open {
    fn drop(&mut self) {
        // SAFETY: This guard is created only after opening on the same thread.
        let _ = unsafe { CloseClipboard() };
    }
}

fn put(format: u32, bytes: &[u8]) -> Result<(), ()> {
    // SAFETY: Clipboard requires a movable handle. Ownership transfers only on success.
    unsafe {
        let global = GlobalAlloc(GMEM_MOVEABLE, bytes.len()).map_err(|_| ())?;
        let dst = GlobalLock(global).cast::<u8>();
        if dst.is_null() {
            let _ = GlobalFree(Some(global));
            return Err(());
        }
        ptr::copy_nonoverlapping(bytes.as_ptr(), dst, bytes.len());
        let _ = GlobalUnlock(global);
        if SetClipboardData(format, Some(HANDLE(global.0))).is_err() {
            let dst = GlobalLock(global).cast::<u8>();
            if !dst.is_null() {
                slice::from_raw_parts_mut(dst, bytes.len()).zeroize();
                let _ = GlobalUnlock(global);
            }
            let _ = GlobalFree(Some(global));
            return Err(());
        }
        Ok(())
    }
}

fn token_bytes(token: &str) -> Result<Zeroizing<Vec<u8>>, ()> {
    if token.len() != UNITS - 1
        || !token
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
    {
        return Err(());
    }
    let mut bytes = Zeroizing::new(Vec::with_capacity(UNITS * 2));
    for unit in token.encode_utf16().chain([0]) {
        bytes.extend_from_slice(&unit.to_le_bytes());
    }
    Ok(bytes)
}

fn actual_digest(content: &[u8]) -> Option<[u8; 32]> {
    let value = content.get(..UNITS * 2)?;
    if value[UNITS * 2 - 2..] != [0, 0]
        || value.chunks_exact(2).take(UNITS - 1).any(|unit| {
            unit[1] != 0 || !(unit[0].is_ascii_alphanumeric() || unit[0] == b'-' || unit[0] == b'_')
        })
    {
        return None;
    }
    Some(Sha256::digest(value).into())
}

pub(super) fn copy(window: HWND, token: &str) -> Result<ClipboardMarker, ()> {
    if window.0.is_null() {
        return Err(());
    }
    let text = token_bytes(token)?;
    let digest = actual_digest(&text).ok_or(())?;
    // SAFETY: Static wide literals, and a current native window from the broker.
    let flags = unsafe {
        [
            (
                RegisterClipboardFormatW(w!("ExcludeClipboardContentFromMonitorProcessing")),
                1u32,
            ),
            (
                RegisterClipboardFormatW(w!("CanIncludeInClipboardHistory")),
                0,
            ),
            (RegisterClipboardFormatW(w!("CanUploadToCloudClipboard")), 0),
        ]
    };
    if flags.iter().any(|(format, _)| *format == 0) {
        return Err(());
    }
    // SAFETY: A live native owner is required for writing. The guard closes on all paths.
    unsafe {
        OpenClipboard(Some(window)).map_err(|_| ())?;
    }
    let _open = Open;
    // SAFETY: The thread has exclusive clipboard access.
    unsafe {
        EmptyClipboard().map_err(|_| ())?;
    }
    let published = (|| {
        for (format, flag) in flags {
            put(format, &flag.to_le_bytes())?;
        }
        put(UNICODE_TEXT, &text)
    })();
    if published.is_err() {
        // SAFETY: Clear only this failed publication while still owning the open clipboard.
        let _ = unsafe { EmptyClipboard() };
        return Err(());
    }
    // SAFETY: Observe sequence while still holding exclusive access.
    let sequence = unsafe { GetClipboardSequenceNumber() };
    Ok(ClipboardMarker { sequence, digest })
}

impl ClipboardMarker {
    pub(super) fn clear(self) {
        // SAFETY: Cleanup uses the current thread's temporary read/empty ownership only.
        if self.sequence == 0 || unsafe { OpenClipboard(None) }.is_err() {
            return;
        }
        let _open = Open;
        // SAFETY: Check the sequence and exact bounded value inside one exclusive access.
        unsafe {
            if GetClipboardSequenceNumber() != self.sequence {
                return;
            }
            let Ok(handle) = GetClipboardData(UNICODE_TEXT) else {
                return;
            };
            let global = HGLOBAL(handle.0);
            if GlobalSize(global) < UNITS * 2 {
                return;
            }
            let src = GlobalLock(global).cast::<u8>();
            if src.is_null() {
                return;
            }
            let matches = actual_digest(slice::from_raw_parts(src, UNITS * 2)) == Some(self.digest);
            let _ = GlobalUnlock(global);
            if matches {
                let _ = EmptyClipboard();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_exact_fixed_width_own_value_can_match_cleanup() {
        let token = "A".repeat(43);
        let mut body = token_bytes(&token).unwrap();
        let original = actual_digest(&body).unwrap();
        body[0] = b'B';
        assert_ne!(actual_digest(&body), Some(original));
        body[1] = 1;
        assert!(actual_digest(&body).is_none());
        assert!(token_bytes(&" ".repeat(43)).is_err());
    }
}
