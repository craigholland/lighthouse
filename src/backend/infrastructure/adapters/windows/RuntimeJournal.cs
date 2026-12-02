#nullable enable

using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.Json;

public sealed class LighthouseRuntimeJournal : IDisposable
{
    private const int MaxPlaintext = 96 * 1024;
    private const int MaxCiphertext = 128 * 1024;
    private readonly string _root;
    private readonly string _data;
    private readonly byte[] _entropy;
    private readonly SecurityIdentifier _owner;
    private readonly FileStream _ownership;

    public LighthouseRuntimeJournal(string root, byte[] bindingEntropy)
    {
        if (!Path.IsPathFullyQualified(root) || root.StartsWith(@"\\", StringComparison.Ordinal)
            || bindingEntropy.Length != 32)
            throw new InvalidDataException();
        _root = Path.TrimEndingDirectorySeparator(Path.GetFullPath(root));
        if (string.Equals(_root, Path.GetPathRoot(_root), StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException();
        var drive = new DriveInfo(Path.GetPathRoot(_root)!);
        if (drive.DriveType != DriveType.Fixed || drive.DriveFormat != "NTFS") throw new InvalidDataException();
        _entropy = (byte[])bindingEntropy.Clone();
        _owner = WindowsIdentity.GetCurrent().User ?? throw new InvalidDataException();
        RequireDirectory();
        _data = Path.Combine(_root, "runtime-journal.dpapi");
        string lockPath = Path.Combine(_root, "runtime-journal.lock");
        if (Present(lockPath)) RequireFile(lockPath);
        _ownership = new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        try { RequireFile(lockPath); RequireUnlinked(_ownership.SafeFileHandle); }
        catch { _ownership.Dispose(); throw; }
    }

    public byte[]? Read()
    {
        RequireDirectory();
        if (!Present(_data)) return null;
        RequireFile(_data);
        using var stream = new FileStream(_data, FileMode.Open, FileAccess.Read, FileShare.Read);
        RequireUnlinked(stream.SafeFileHandle);
        if (stream.Length is <= 0 or > MaxCiphertext) throw new InvalidDataException();
        byte[] encrypted = new byte[checked((int)stream.Length)];
        stream.ReadExactly(encrypted);
        if (stream.ReadByte() != -1) throw new InvalidDataException();
        byte[] plain = ProtectedData.Unprotect(encrypted, _entropy, DataProtectionScope.CurrentUser);
        try { ParseRevision(plain); return plain; }
        catch { CryptographicOperations.ZeroMemory(plain); throw; }
    }

    public void Replace(byte[] contents, long? expected)
    {
        long revision = ParseRevision(contents);
        long next = expected == null ? 1L : checked(expected.Value + 1L);
        if (revision != next) throw new InvalidDataException();
        byte[]? current = Read();
        try {
            if ((current == null) != (expected == null) ||
                (current != null && ParseRevision(current) != expected))
                throw new InvalidDataException();
        } finally {
            if (current != null) CryptographicOperations.ZeroMemory(current);
        }
        byte[] encrypted = ProtectedData.Protect(contents, _entropy, DataProtectionScope.CurrentUser);
        if (encrypted.Length > MaxCiphertext) throw new InvalidDataException();
        string stage = Path.Combine(_root, ".stage-" + Guid.NewGuid().ToString("N"));
        bool ownedStage = false;
        try {
            using (var stream = new FileStream(stage, FileMode.CreateNew, FileAccess.Write,
                                               FileShare.None, 4096, FileOptions.WriteThrough)) {
                ownedStage = true;
                RequireFile(stage);
                RequireUnlinked(stream.SafeFileHandle);
                stream.Write(encrypted);
                stream.Flush(flushToDisk: true);
            }
            RequireDirectory();
            if (expected == null) File.Move(stage, _data, overwrite: false);
            else {
                RequireFile(_data);
                File.Replace(stage, _data, destinationBackupFileName: null, ignoreMetadataErrors: false);
            }
            ownedStage = false;
            byte[]? confirmed = Read();
            try {
                if (confirmed == null || !CryptographicOperations.FixedTimeEquals(contents, confirmed))
                    throw new InvalidDataException();
            } finally {
                if (confirmed != null) CryptographicOperations.ZeroMemory(confirmed);
            }
        } finally {
            if (ownedStage) File.Delete(stage);
        }
    }

    public void Dispose()
    {
        _ownership.Dispose();
        CryptographicOperations.ZeroMemory(_entropy);
    }

    private static long ParseRevision(byte[] data)
    {
        if (data.Length is <= 0 or > MaxPlaintext) throw new InvalidDataException();
        using var doc = JsonDocument.Parse(data, new JsonDocumentOptions { MaxDepth = 16 });
        var root = doc.RootElement;
        if (root.ValueKind != JsonValueKind.Object) throw new InvalidDataException();
        int versions = 0, revisions = 0;
        long value = 0;
        foreach (var field in root.EnumerateObject()) {
            if (field.NameEquals("version") && (++versions != 1 || field.Value.GetInt32() != 1))
                throw new InvalidDataException();
            if (field.NameEquals("revision") &&
                (++revisions != 1 || !field.Value.TryGetInt64(out value) || value < 1))
                throw new InvalidDataException();
        }
        if (versions != 1 || revisions != 1) throw new InvalidDataException();
        return value;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct FileIdentity
    {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Creation, LastAccess, LastWrite;
        public uint Volume, SizeHigh, SizeLow, LinkCount, IndexHigh, IndexLow;
    }

    [DllImport("kernel32.dll", ExactSpelling = true, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetFileInformationByHandle(SafeFileHandle handle, out FileIdentity info);

    private static void RequireUnlinked(SafeFileHandle handle)
    {
        if (!GetFileInformationByHandle(handle, out var info) || info.LinkCount != 1 ||
            (info.Attributes & (uint)FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException();
    }

    private static bool Present(string path)
    {
        try { File.GetAttributes(path); return true; }
        catch (FileNotFoundException) { return false; }
    }

    private void RequireDirectory()
    {
        var selected = new DirectoryInfo(_root);
        for (DirectoryInfo? segment = selected; segment != null; segment = segment.Parent) {
            FileAttributes flags = File.GetAttributes(segment.FullName);
            if ((flags & FileAttributes.Directory) == 0 || (flags & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException();
        }
        RequireOwner(selected.GetAccessControl(), checkProtected: true);
    }

    private void RequireFile(string path)
    {
        var flags = File.GetAttributes(path);
        if ((flags & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
            throw new InvalidDataException();
        RequireOwner(new FileInfo(path).GetAccessControl(), checkProtected: false);
    }

    private void RequireOwner(FileSystemSecurity security, bool checkProtected)
    {
        if ((checkProtected && !security.AreAccessRulesProtected) ||
            !Equals(security.GetOwner(typeof(SecurityIdentifier)), _owner))
            throw new InvalidDataException();
        bool ownerHasAccess = false;
        foreach (FileSystemAccessRule rule in security.GetAccessRules(true, true, typeof(SecurityIdentifier))) {
            if (!Equals(rule.IdentityReference, _owner) || rule.AccessControlType != AccessControlType.Allow)
                throw new InvalidDataException();
            if ((rule.FileSystemRights & FileSystemRights.FullControl) == FileSystemRights.FullControl)
                ownerHasAccess = true;
        }
        if (!ownerHasAccess) throw new InvalidDataException();
    }
}
