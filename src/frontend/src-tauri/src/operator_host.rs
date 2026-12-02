/*! Checked local Windows host capabilities for the private operator. */
use std::{
    fs::{self, File},
    io::{Read, Write},
    mem::size_of,
    os::windows::io::FromRawHandle,
    path::{Path, PathBuf},
};
use uuid::Uuid;
use windows::{
    core::PCWSTR,
    Win32::{
        Foundation::{CloseHandle, GENERIC_READ, GENERIC_WRITE, HANDLE, HWND},
        Security::{GetTokenInformation, TokenElevation, TOKEN_ELEVATION, TOKEN_QUERY},
        Storage::FileSystem::{
            CreateDirectoryW, CreateFileW, MoveFileExW, CREATE_NEW, FILE_ATTRIBUTE_NORMAL,
            FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_MODE, MOVEFILE_REPLACE_EXISTING,
            MOVEFILE_WRITE_THROUGH, OPEN_ALWAYS,
        },
        System::{
            Console::{
                GetConsoleMode, GetConsoleWindow, GetStdHandle, ReadConsoleW, SetConsoleMode,
                WriteConsoleW, CONSOLE_MODE, ENABLE_ECHO_INPUT, ENABLE_LINE_INPUT,
                STD_ERROR_HANDLE, STD_INPUT_HANDLE, STD_OUTPUT_HANDLE,
            },
            Threading::{GetCurrentProcess, OpenProcessToken},
        },
        UI::WindowsAndMessaging::IsWindowVisible,
    },
};
use zeroize::Zeroizing;

use super::owner_trust::{
    program_data, regular, verify_file, verify_security, wide, with_security, HostError, LOCAL_DIR,
    LOCAL_FILE, LOCK_ACL,
};

const MAX_CONTROL: usize = 8192;
const MAX_INVENTORY: usize = 4 * 1024 * 1024;

struct Token(HANDLE);
impl Drop for Token {
    fn drop(&mut self) {
        // SAFETY: The process-token call opened this one handle.
        unsafe {
            let _ = CloseHandle(self.0);
        }
    }
}

pub(super) struct PrivateConsole {
    pub hwnd: HWND,
    input: HANDLE,
    output: HANDLE,
}

impl PrivateConsole {
    pub fn open() -> Result<Self, HostError> {
        // SAFETY: These process/console accessors require no borrowed memory.
        unsafe {
            let mut token = HANDLE::default();
            OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token)
                .map_err(|_| HostError::PrivateConsole)?;
            let token = Token(token);
            let mut elevation = TOKEN_ELEVATION::default();
            let mut used = 0;
            GetTokenInformation(
                token.0,
                TokenElevation,
                Some((&mut elevation as *mut TOKEN_ELEVATION).cast()),
                size_of::<TOKEN_ELEVATION>() as u32,
                &mut used,
            )
            .map_err(|_| HostError::PrivateConsole)?;
            let hwnd = GetConsoleWindow();
            if elevation.TokenIsElevated == 0
                || hwnd.0.is_null()
                || !IsWindowVisible(hwnd).as_bool()
            {
                return Err(HostError::PrivateConsole);
            }
            let input = GetStdHandle(STD_INPUT_HANDLE).map_err(|_| HostError::PrivateConsole)?;
            let output = GetStdHandle(STD_OUTPUT_HANDLE).map_err(|_| HostError::PrivateConsole)?;
            let error = GetStdHandle(STD_ERROR_HANDLE).map_err(|_| HostError::PrivateConsole)?;
            for channel in [input, output, error] {
                GetConsoleMode(channel, &mut CONSOLE_MODE::default())
                    .map_err(|_| HostError::PrivateConsole)?;
            }
            Ok(Self {
                hwnd,
                input,
                output,
            })
        }
    }

    pub fn say(&self, message: &str) -> Result<(), HostError> {
        let text = Zeroizing::new(message.encode_utf16().collect::<Vec<_>>());
        let mut written = 0;
        // SAFETY: The owned buffer remains valid through this call.
        unsafe { WriteConsoleW(self.output, &text, Some(&mut written), None) }
            .map_err(|_| HostError::PrivateConsole)?;
        if written as usize != text.len() {
            return Err(HostError::PrivateConsole);
        }
        Ok(())
    }

    pub fn read(&self, message: &str, hidden: bool) -> Result<Zeroizing<String>, HostError> {
        self.say(message)?;
        // SAFETY: The buffer has 128 writable u16 items, and the mode handle is local.
        unsafe {
            let mut original = CONSOLE_MODE::default();
            GetConsoleMode(self.input, &mut original).map_err(|_| HostError::PrivateConsole)?;
            let selected = if hidden {
                (original | ENABLE_LINE_INPUT) & !ENABLE_ECHO_INPUT
            } else {
                original | ENABLE_LINE_INPUT | ENABLE_ECHO_INPUT
            };
            SetConsoleMode(self.input, selected).map_err(|_| HostError::PrivateConsole)?;
            let change = ConsoleModeRestore(self.input, original);
            let mut text = Zeroizing::new([0u16; 128]);
            let mut read = 0;
            let result = ReadConsoleW(
                self.input,
                text.as_mut_ptr().cast(),
                text.len() as u32,
                &mut read,
                None,
            );
            drop(change);
            if hidden {
                self.say("\r\n")?;
            }
            result.map_err(|_| HostError::PrivateConsole)?;
            let Some(line) = text.get(..read as usize) else {
                return Err(HostError::PrivateConsole);
            };
            if line.last() != Some(&10) || line.len() >= text.len() {
                return Err(HostError::PrivateConsole);
            }
            let content = line
                .strip_suffix(&[13, 10])
                .or_else(|| line.strip_suffix(&[10]))
                .ok_or(HostError::PrivateConsole)?;
            String::from_utf16(content)
                .map(Zeroizing::new)
                .map_err(|_| HostError::PrivateConsole)
        }
    }
}

struct ConsoleModeRestore(HANDLE, CONSOLE_MODE);
impl Drop for ConsoleModeRestore {
    fn drop(&mut self) {
        // SAFETY: Original console mode and process-owned handle are valid here.
        unsafe {
            let _ = SetConsoleMode(self.0, self.1);
        }
    }
}

pub(super) struct ControlDirectory {
    root: PathBuf,
    _exclusive: File,
}

impl ControlDirectory {
    pub fn open(_: &PrivateConsole, provision: bool) -> Result<Self, HostError> {
        let system = program_data()?;
        regular(&system, true)?;
        let parent = system.join("Lighthouse");
        check_directory(&parent, provision)?;
        let root = parent.join("owner-control");
        check_directory(&root, provision)?;
        let lock = root.join("operator.lock");
        if lock.exists() {
            verify_file(&lock, LOCK_ACL)?;
        }
        let exclusive = protected_file(&lock, LOCK_ACL, false)?;
        verify_file(&lock, LOCK_ACL)?;
        Ok(Self {
            root,
            _exclusive: exclusive,
        })
    }

    pub fn ca(&self) -> Result<PathBuf, HostError> {
        let path = self.root.join("backend-ca.pem");
        verify_file(&path, LOCAL_FILE)?;
        Ok(path)
    }

    pub fn read_control(&self) -> Result<Option<Vec<u8>>, HostError> {
        self.read_verified("control.json")
    }

    pub fn read_restore_intent(&self) -> Result<Option<Vec<u8>>, HostError> {
        self.read_verified("restore-intent.json")
    }

    pub fn write_restore_intent(&self, bytes: &[u8]) -> Result<(), HostError> {
        self.write_verified("restore-intent.json", bytes, false, MAX_CONTROL)
    }

    pub fn clear_restore_intent(&self, expected: &[u8]) -> Result<(), HostError> {
        if self.read_restore_intent()?.as_deref() != Some(expected) {
            return Err(HostError::ProtectedStorage);
        }
        let intent = self.root.join("restore-intent.json");
        fs::remove_file(intent).map_err(|_| HostError::ProtectedStorage)
    }

    pub fn read_enrollment_intent(&self) -> Result<Option<Vec<u8>>, HostError> {
        self.read_verified("enrollment-intent.json")
    }

    pub fn write_enrollment_intent(&self, bytes: &[u8]) -> Result<(), HostError> {
        self.write_verified("enrollment-intent.json", bytes, false, MAX_CONTROL)
    }

    pub fn clear_enrollment_intent(&self, expected: &[u8]) -> Result<(), HostError> {
        if self.read_enrollment_intent()?.as_deref() != Some(expected) {
            return Err(HostError::ProtectedStorage);
        }
        fs::remove_file(self.root.join("enrollment-intent.json"))
            .map_err(|_| HostError::ProtectedStorage)
    }

    pub fn remove_uninitialized_control(&self, expected: &[u8]) -> Result<(), HostError> {
        if self.read_control()?.as_deref() != Some(expected) {
            return Err(HostError::ProtectedStorage);
        }
        fs::remove_file(self.root.join("control.json")).map_err(|_| HostError::ProtectedStorage)
    }

    pub fn read_inventory(&self, restore: bool) -> Result<Option<Vec<u8>>, HostError> {
        self.read_verified_bounded(Self::inventory_name(restore), MAX_INVENTORY)
    }

    pub fn write_inventory(&self, restore: bool, bytes: &[u8]) -> Result<(), HostError> {
        let replace = self.read_inventory(restore)?.is_some();
        self.write_verified(Self::inventory_name(restore), bytes, replace, MAX_INVENTORY)?;
        if self.read_inventory(restore)?.as_deref() != Some(bytes) {
            return Err(HostError::ProtectedStorage);
        }
        Ok(())
    }

    fn inventory_name(restore: bool) -> &'static str {
        if restore {
            "runtime-trust-restore.json"
        } else {
            "runtime-trust-recovery.json"
        }
    }

    fn read_verified(&self, name: &str) -> Result<Option<Vec<u8>>, HostError> {
        self.read_verified_bounded(name, MAX_CONTROL)
    }

    fn read_verified_bounded(
        &self,
        name: &str,
        limit: usize,
    ) -> Result<Option<Vec<u8>>, HostError> {
        let path = self.root.join(name);
        match fs::symlink_metadata(&path) {
            Ok(_) => verify_file(&path, LOCAL_FILE)?,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
            Err(_) => return Err(HostError::ProtectedStorage),
        }
        let mut bytes = Vec::new();
        File::open(path)
            .map_err(|_| HostError::ProtectedStorage)?
            .take((limit + 1) as u64)
            .read_to_end(&mut bytes)
            .map_err(|_| HostError::ProtectedStorage)?;
        if bytes.is_empty() || bytes.len() > limit {
            return Err(HostError::ProtectedStorage);
        }
        Ok(Some(bytes))
    }

    pub fn write_control(&self, bytes: &[u8], replace: bool) -> Result<(), HostError> {
        self.write_verified("control.json", bytes, replace, MAX_CONTROL)
    }

    pub fn install_ca(&self, bytes: &[u8]) -> Result<(), HostError> {
        self.write_verified("backend-ca.pem", bytes, false, 32_768)
    }

    fn write_verified(
        &self,
        name: &str,
        bytes: &[u8],
        replace: bool,
        limit: usize,
    ) -> Result<(), HostError> {
        if bytes.is_empty() || bytes.len() > limit {
            return Err(HostError::ProtectedStorage);
        }
        let target = self.root.join(name);
        if replace {
            verify_file(&target, LOCAL_FILE)?;
        }
        let temp = self.root.join(format!("control.{}.tmp", Uuid::new_v4()));
        let mut file = protected_file(&temp, LOCAL_FILE, true)?;
        let result = file.write_all(bytes).and_then(|_| file.sync_all());
        drop(file);
        let flags = if replace {
            MOVEFILE_WRITE_THROUGH | MOVEFILE_REPLACE_EXISTING
        } else {
            MOVEFILE_WRITE_THROUGH
        };
        let result = result
            .map_err(|_| HostError::ProtectedStorage)
            .and_then(|_| {
                // SAFETY: Both exact paths lie in the same checked protected directory.
                unsafe {
                    MoveFileExW(
                        PCWSTR(wide(&temp).as_ptr()),
                        PCWSTR(wide(&target).as_ptr()),
                        flags,
                    )
                }
                .map_err(|_| HostError::ProtectedStorage)
            });
        if result.is_err() {
            let _ = fs::remove_file(&temp);
        }
        result?;
        verify_file(&target, LOCAL_FILE)
    }
}

fn check_directory(path: &Path, provision: bool) -> Result<(), HostError> {
    match fs::symlink_metadata(path) {
        Ok(_) => {}
        Err(e) if provision && e.kind() == std::io::ErrorKind::NotFound => {
            with_security(LOCAL_DIR, |attributes| {
                // SAFETY: The descriptor and path remain valid through the syscall.
                unsafe { CreateDirectoryW(PCWSTR(wide(path).as_ptr()), Some(attributes)) }
                    .map_err(|_| HostError::ProtectedStorage)
            })?;
        }
        Err(_) => return Err(HostError::ProtectedStorage),
    }
    regular(path, true)?;
    verify_security(path, LOCAL_DIR)
}

fn protected_file(path: &Path, acl: PCWSTR, create_new: bool) -> Result<File, HostError> {
    let handle = with_security(acl, |attributes| {
        // SAFETY: The owned path and descriptor outlive the call; no inherited handle.
        unsafe {
            CreateFileW(
                PCWSTR(wide(path).as_ptr()),
                GENERIC_READ.0 | GENERIC_WRITE.0,
                FILE_SHARE_MODE(0),
                Some(attributes),
                if create_new { CREATE_NEW } else { OPEN_ALWAYS },
                FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT,
                None,
            )
        }
        .map_err(|_| HostError::ProtectedStorage)
    })?;
    // SAFETY: CreateFileW produced a uniquely owned handle now transferred to File.
    Ok(unsafe { File::from_raw_handle(handle.0.cast()) })
}
