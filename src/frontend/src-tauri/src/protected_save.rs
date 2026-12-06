//! Create exactly one new destination with restrictions set before any bytes exist.

use std::{io, path::Path};

#[cfg(windows)]
pub fn save_exclusive(path: &Path, data: &[u8]) -> io::Result<()> {
    use std::{
        fs::File,
        io::Write,
        os::windows::{ffi::OsStrExt, io::FromRawHandle},
        ptr,
    };

    use windows_sys::Win32::{
        Foundation::{LocalFree, INVALID_HANDLE_VALUE},
        Security::{
            Authorization::ConvertStringSecurityDescriptorToSecurityDescriptorW,
            SECURITY_ATTRIBUTES,
        },
        Storage::FileSystem::{
            CreateFileW, FileDispositionInfo, GetVolumeInformationByHandleW,
            SetFileInformationByHandle, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, FILE_DISPOSITION_INFO,
            FILE_GENERIC_WRITE,
        },
    };

    // OWNER RIGHTS has access, without inheriting any broader parent-directory ACE.
    const OWNER_ONLY: &str = "D:P(A;;GA;;;OW)";
    const DELETE_ACCESS: u32 = 0x0001_0000;
    const FILE_PERSISTENT_ACLS: u32 = 0x0000_0008;
    let mut name: Vec<u16> = path.as_os_str().encode_wide().collect();
    if name.contains(&0) || !path.is_absolute() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    name.push(0);
    let sddl: Vec<u16> = OWNER_ONLY.encode_utf16().chain([0]).collect();
    unsafe {
        let mut descriptor = ptr::null_mut();
        if ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            1,
            &mut descriptor,
            ptr::null_mut(),
        ) == 0
        {
            return Err(io::Error::last_os_error());
        }
        let attrs = SECURITY_ATTRIBUTES {
            nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
            lpSecurityDescriptor: descriptor,
            bInheritHandle: 0,
        };
        let handle = CreateFileW(
            name.as_ptr(),
            FILE_GENERIC_WRITE | DELETE_ACCESS,
            0,
            &attrs,
            CREATE_NEW,
            FILE_ATTRIBUTE_NORMAL,
            ptr::null_mut(),
        );
        let open_error = (handle == INVALID_HANDLE_VALUE).then(io::Error::last_os_error);
        LocalFree(descriptor);
        if let Some(error) = open_error {
            return Err(error);
        }
        let mut file = File::from_raw_handle(handle.cast());
        let mut flags = 0;
        let result = if GetVolumeInformationByHandleW(
            handle,
            ptr::null_mut(),
            0,
            ptr::null_mut(),
            ptr::null_mut(),
            &mut flags,
            ptr::null_mut(),
            0,
        ) == 0
            || flags & FILE_PERSISTENT_ACLS == 0
        {
            Err(io::ErrorKind::PermissionDenied.into())
        } else {
            file.write_all(data).and_then(|()| file.sync_all())
        };
        if result.is_err() {
            // Delete via the still-exclusive handle, not by a replaceable path.
            let remove = FILE_DISPOSITION_INFO { DeleteFile: true };
            SetFileInformationByHandle(
                handle,
                FileDispositionInfo,
                (&remove as *const FILE_DISPOSITION_INFO).cast(),
                size_of::<FILE_DISPOSITION_INFO>() as u32,
            );
        }
        result
    }
}

#[cfg(not(windows))]
pub fn save_exclusive(_path: &Path, _data: &[u8]) -> io::Result<()> {
    // KEVEN is the only supported verification target in this increment.
    Err(io::ErrorKind::Unsupported.into())
}

#[cfg(all(test, windows))]
mod tests {
    use super::save_exclusive;
    use std::{ffi::OsStr, os::windows::ffi::OsStrExt, path::Path, ptr};
    use windows_sys::Win32::{
        Foundation::LocalFree,
        Security::{
            Authorization::{
                ConvertSecurityDescriptorToStringSecurityDescriptorW, GetNamedSecurityInfoW,
                SE_FILE_OBJECT,
            },
            DACL_SECURITY_INFORMATION,
        },
    };

    fn effective_dacl(path: &Path) -> String {
        let name: Vec<u16> = OsStr::new(path).encode_wide().chain([0]).collect();
        unsafe {
            let mut descriptor = ptr::null_mut();
            assert_eq!(
                GetNamedSecurityInfoW(
                    name.as_ptr(),
                    SE_FILE_OBJECT,
                    DACL_SECURITY_INFORMATION,
                    ptr::null_mut(),
                    ptr::null_mut(),
                    ptr::null_mut(),
                    ptr::null_mut(),
                    &mut descriptor
                ),
                0
            );
            let mut value = ptr::null_mut();
            let mut length = 0;
            let converted = ConvertSecurityDescriptorToStringSecurityDescriptorW(
                descriptor,
                1,
                DACL_SECURITY_INFORMATION,
                &mut value,
                &mut length,
            );
            LocalFree(descriptor);
            assert_ne!(converted, 0);
            let text = String::from_utf16_lossy(std::slice::from_raw_parts(value, length as usize));
            LocalFree(value.cast());
            text.trim_end_matches('\0').to_owned()
        }
    }

    #[test]
    fn exclusive_save_has_owner_only_effective_dacl() {
        let directory = tempfile::tempdir().unwrap();
        let file = directory.path().join("fixture.pem");
        save_exclusive(&file, b"synthetic fixture").unwrap();
        let dacl = effective_dacl(&file);
        assert!(dacl.starts_with("D:P"), "Unprotected DACL: {dacl}");
        assert_eq!(dacl.matches('(').count(), 1, "Unexpected ACE: {dacl}");
        assert!(dacl.ends_with(";;;OW)"), "Non-owner ACE: {dacl}");
        assert!(save_exclusive(&file, b"replacement").is_err());
        assert_eq!(std::fs::read(&file).unwrap(), b"synthetic fixture");
    }
}
