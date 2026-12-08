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

#[cfg(target_os = "linux")]
fn effective_uid() -> u32 {
    unsafe extern "C" {
        fn geteuid() -> u32;
    }
    // Linux uid_t is unsigned; this call has no input or side effects.
    unsafe { geteuid() }
}

#[cfg(target_os = "linux")]
pub fn validate_private_directory(path: &Path) -> io::Result<()> {
    use std::os::unix::fs::MetadataExt;

    if !path.is_absolute() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let directory = path.symlink_metadata()?;
    if !directory.is_dir()
        || directory.uid() != effective_uid()
        || directory.mode() & 0o7777 != 0o700
    {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    Ok(())
}

#[cfg(target_os = "linux")]
pub fn save_exclusive(path: &Path, data: &[u8]) -> io::Result<()> {
    use std::{
        fs::{self, OpenOptions},
        io::Write,
        os::unix::fs::{MetadataExt, OpenOptionsExt},
    };

    // Repeat the pre-issue check after the RPCs and never follow an existing file.
    validate_private_directory(path.parent().ok_or(io::ErrorKind::InvalidInput)?)?;
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)?;
    let result = (|| {
        let saved = file.metadata()?;
        if !saved.is_file() || saved.uid() != effective_uid() || saved.mode() & 0o7777 != 0o600 {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        file.write_all(data)?;
        file.sync_all()
    })();
    if result.is_err() {
        // The parent is restricted to this user; never remove a pre-existing file.
        let _ = fs::remove_file(path);
    }
    result
}

#[cfg(not(any(windows, target_os = "linux")))]
pub fn save_exclusive(_path: &Path, _data: &[u8]) -> io::Result<()> {
    Err(io::ErrorKind::Unsupported.into())
}

#[cfg(all(test, target_os = "linux"))]
mod linux_tests {
    use super::{effective_uid, save_exclusive, validate_private_directory};
    use std::os::unix::fs::{symlink, MetadataExt, PermissionsExt};
    use std::{fs, io};

    #[test]
    fn linux_save_sets_0600_and_never_overwrites() {
        let directory = tempfile::tempdir().unwrap();
        fs::set_permissions(directory.path(), fs::Permissions::from_mode(0o700)).unwrap();
        let file = directory.path().join("fixture.pem");
        save_exclusive(&file, b"synthetic").unwrap();
        let metadata = file.metadata().unwrap();
        assert_eq!(metadata.uid(), effective_uid());
        assert_eq!(metadata.mode() & 0o7777, 0o600);
        assert_eq!(
            save_exclusive(&file, b"replacement").unwrap_err().kind(),
            io::ErrorKind::AlreadyExists
        );
        assert_eq!(fs::read(&file).unwrap(), b"synthetic");
    }

    #[test]
    fn linux_save_refuses_shared_directory_and_symlink() {
        let directory = tempfile::tempdir().unwrap();
        let shared = directory.path().join("shared");
        fs::create_dir(&shared).unwrap();
        fs::set_permissions(&shared, fs::Permissions::from_mode(0o750)).unwrap();
        let destination = shared.join("key.pem");
        assert_eq!(
            save_exclusive(&destination, b"synthetic")
                .unwrap_err()
                .kind(),
            io::ErrorKind::PermissionDenied
        );
        assert!(!destination.exists());

        let private = directory.path().join("private");
        fs::create_dir(&private).unwrap();
        fs::set_permissions(&private, fs::Permissions::from_mode(0o700)).unwrap();
        let alias = directory.path().join("alias");
        symlink(&private, &alias).unwrap();
        assert_eq!(
            validate_private_directory(&alias).unwrap_err().kind(),
            io::ErrorKind::PermissionDenied
        );
        let destination = private.join("key.pem");
        symlink(private.join("absent"), &destination).unwrap();
        assert_eq!(
            save_exclusive(&destination, b"synthetic")
                .unwrap_err()
                .kind(),
            io::ErrorKind::AlreadyExists
        );
        assert!(!private.join("absent").exists());
    }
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
