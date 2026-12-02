/*! Exact local backend trust identity, shared by desktop and the private operator. */
use std::{
    ffi::{c_void, OsString},
    fs,
    mem::size_of,
    os::windows::{
        ffi::{OsStrExt, OsStringExt},
        fs::MetadataExt,
    },
    path::{Path, PathBuf},
};
use windows::{
    core::{w, PCWSTR, PWSTR},
    Win32::{
        Foundation::{LocalFree, HLOCAL},
        Security::{
            Authorization::{
                ConvertSecurityDescriptorToStringSecurityDescriptorW,
                ConvertStringSecurityDescriptorToSecurityDescriptorW, GetNamedSecurityInfoW,
                SE_FILE_OBJECT,
            },
            DACL_SECURITY_INFORMATION, OWNER_SECURITY_INFORMATION, PSECURITY_DESCRIPTOR,
            SECURITY_ATTRIBUTES,
        },
        Storage::FileSystem::FILE_ATTRIBUTE_REPARSE_POINT,
        System::Com::CoTaskMemFree,
        UI::Shell::{FOLDERID_ProgramData, SHGetKnownFolderPath, KF_FLAG_DEFAULT},
    },
};

#[derive(Debug, Copy, Clone, PartialEq, Eq)]
pub(super) enum HostError {
    #[cfg(feature = "owner-operator")]
    PrivateConsole,
    ProtectedStorage,
}

pub(super) const LOCAL_DIR: PCWSTR =
    w!("O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;AU)");
pub(super) const LOCAL_FILE: PCWSTR = w!("O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;0x120089;;;AU)");
#[cfg(feature = "owner-operator")]
pub(super) const LOCK_ACL: PCWSTR = w!("O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)");
struct LocalAllocation(*mut c_void);
impl Drop for LocalAllocation {
    fn drop(&mut self) {
        if !self.0.is_null() {
            // SAFETY: Windows allocated this pointer with LocalAlloc.
            unsafe {
                let _ = LocalFree(Some(HLOCAL(self.0)));
            }
        }
    }
}

pub(super) fn program_data() -> Result<PathBuf, HostError> {
    // SAFETY: The shell returns an allocated, terminated string on success.
    let result = unsafe { SHGetKnownFolderPath(&FOLDERID_ProgramData, KF_FLAG_DEFAULT, None) }
        .map_err(|_| HostError::ProtectedStorage)?;
    if result.0.is_null() {
        return Err(HostError::ProtectedStorage);
    }
    let path = PathBuf::from(OsString::from_wide(unsafe { result.as_wide() }));
    unsafe {
        CoTaskMemFree(Some(result.0.cast()));
    }
    if !path.is_absolute() {
        return Err(HostError::ProtectedStorage);
    }
    Ok(path)
}

pub(super) fn wide(path: &Path) -> Vec<u16> {
    path.as_os_str().encode_wide().chain([0]).collect()
}

pub(super) fn regular(path: &Path, directory: bool) -> Result<(), HostError> {
    let info = fs::symlink_metadata(path).map_err(|_| HostError::ProtectedStorage)?;
    if info.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT.0 != 0
        || (if directory {
            !info.is_dir()
        } else {
            !info.is_file()
        })
    {
        return Err(HostError::ProtectedStorage);
    }
    Ok(())
}

pub(super) fn verify_file(path: &Path, acl: PCWSTR) -> Result<(), HostError> {
    regular(path, false)?;
    verify_security(path, acl)
}

pub(super) fn verify_security(path: &Path, expected: PCWSTR) -> Result<(), HostError> {
    let flags = OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION;
    let mut actual = PSECURITY_DESCRIPTOR::default();
    // SAFETY: Path is terminated and the OS writes an allocated descriptor.
    unsafe {
        GetNamedSecurityInfoW(
            PCWSTR(wide(path).as_ptr()),
            SE_FILE_OBJECT,
            flags,
            None,
            None,
            None,
            None,
            &mut actual,
        )
    }
    .ok()
    .map_err(|_| HostError::ProtectedStorage)?;
    let actual_owner = LocalAllocation(actual.0);
    with_security(expected, |template| {
        if descriptor_text(actual)?
            != descriptor_text(PSECURITY_DESCRIPTOR(template.lpSecurityDescriptor))?
        {
            return Err(HostError::ProtectedStorage);
        }
        let _ = &actual_owner;
        Ok(())
    })
}

fn descriptor_text(descriptor: PSECURITY_DESCRIPTOR) -> Result<Vec<u16>, HostError> {
    let mut raw = PWSTR::null();
    // SAFETY: A live descriptor is held by the caller; Windows allocates output.
    unsafe {
        ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor,
            1,
            OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
            &mut raw,
            None,
        )
    }
    .map_err(|_| HostError::ProtectedStorage)?;
    if raw.0.is_null() {
        return Err(HostError::ProtectedStorage);
    }
    let _owned = LocalAllocation(raw.0.cast());
    Ok(unsafe { raw.as_wide() }.to_vec())
}

pub(super) fn with_security<T>(
    sddl: PCWSTR,
    action: impl FnOnce(&SECURITY_ATTRIBUTES) -> Result<T, HostError>,
) -> Result<T, HostError> {
    let mut descriptor = PSECURITY_DESCRIPTOR::default();
    // SAFETY: The constant is terminated, and Windows supplies an allocated descriptor.
    unsafe { ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, &mut descriptor, None) }
        .map_err(|_| HostError::ProtectedStorage)?;
    let _allocation = LocalAllocation(descriptor.0);
    action(&SECURITY_ATTRIBUTES {
        nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: descriptor.0,
        bInheritHandle: false.into(),
    })
}

/// Reject a user-created trust anchor even before first Owner provisioning.
pub(super) fn verify_device_ca(path: &Path) -> Result<(), HostError> {
    let system = program_data()?;
    let parent = system.join("Lighthouse");
    let root = parent.join("owner-control");
    if path != root.join("backend-ca.pem") {
        return Err(HostError::ProtectedStorage);
    }
    regular(&system, true)?;
    for directory in [&parent, &root] {
        regular(directory, true)?;
        verify_security(directory, LOCAL_DIR)?;
    }
    verify_file(path, LOCAL_FILE)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn noncanonical_trust_location_is_rejected_before_open() {
        let path = program_data().unwrap().join("different-ca.pem");
        assert_eq!(verify_device_ca(&path), Err(HostError::ProtectedStorage));
    }
}
