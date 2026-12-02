# Synthetic native fixture only. Never supply a production journal or DPAPI payload.
param([Parameter(Mandatory)][string]$JournalSource)
$ErrorActionPreference = 'Stop'
$refs = @(
    'System.Runtime', 'System.Runtime.InteropServices', 'System.IO.FileSystem',
    'System.IO.FileSystem.DriveInfo', 'System.IO.FileSystem.AccessControl',
    'System.Security.AccessControl', 'System.Security.Principal.Windows', 'System.Security.Claims',
    'System.Collections.NonGeneric', 'System.Security.Cryptography', 'System.Text.Json',
    'System.Memory', 'System.Security.Cryptography.ProtectedData'
)
Add-Type -Path $JournalSource -ReferencedAssemblies $refs
$root = Join-Path ([IO.Path]::GetTempPath()) ("lighthouse-dot75-journal-" + [Guid]::NewGuid().ToString('N'))
$absolute = [IO.Path]::GetFullPath($root)
if ([IO.Path]::GetDirectoryName($absolute) -ne [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetTempPath()) -or
    [IO.Path]::GetFileName($absolute) -notmatch '^lighthouse-dot75-journal-[a-f0-9]{32}$') { throw 'Unexpected fixture root' }
$canary = "synthetic-" + [Guid]::NewGuid().ToString('N')
[byte[]]$entropy = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
$directory = [IO.Directory]::CreateDirectory($absolute)
$owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
$access = [Security.AccessControl.DirectorySecurity]::new()
$access.SetOwner($owner)
$access.SetAccessRuleProtection($true, $false)
$access.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
    $owner, [Security.AccessControl.FileSystemRights]::FullControl,
    [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
    [Security.AccessControl.PropagationFlags]::None, [Security.AccessControl.AccessControlType]::Allow))
[IO.FileSystemAclExtensions]::SetAccessControl($directory, $access)

function Expect-Hold([ScriptBlock]$Action) {
    $denied = $false
    try { & $Action | Out-Null } catch { $denied = $true }
    if (-not $denied) { throw 'Fixture operation unexpectedly succeeded' }
}
function Journal-Bytes([int]$Revision) {
    return ,([Text.Encoding]::UTF8.GetBytes((@{version=1;revision=$Revision;synthetic=$canary} | ConvertTo-Json -Compress)))
}
$journal = $null
try {
    $journal = [LighthouseRuntimeJournal]::new($absolute, $entropy)
    if ($null -ne $journal.Read()) { throw 'Fresh fixture was not empty' }
    $journal.Replace((Journal-Bytes 1), $null)
    Expect-Hold { $other = [LighthouseRuntimeJournal]::new($absolute, $entropy); $other.Dispose() }
    Expect-Hold { $journal.Replace((Journal-Bytes 1), $null) }
    $journal.Replace((Journal-Bytes 2), [long]1)
    $raw = [IO.File]::ReadAllBytes((Join-Path $absolute 'runtime-journal.dpapi'))
    if ([Text.Encoding]::UTF8.GetString($raw).Contains($canary)) { throw 'Synthetic canary leaked' }
    if (@(Get-ChildItem -LiteralPath $absolute -Force -Filter '.stage-*').Count) { throw 'Staging file remains' }
    $journal.Dispose(); $journal = $null

    $bad = [LighthouseRuntimeJournal]::new($absolute, [Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
    try { Expect-Hold { $bad.Read() } } finally { $bad.Dispose() }
    $journal = [LighthouseRuntimeJournal]::new($absolute, $entropy)
    $result = [Text.Encoding]::UTF8.GetString($journal.Read()) | ConvertFrom-Json -AsHashtable
    if ($result.revision -ne 2 -or $result.synthetic -cne $canary) { throw 'Restart readback differs' }
    $journal.Dispose(); $journal = $null

    $data = Join-Path $absolute 'runtime-journal.dpapi'
    $link = Join-Path $absolute 'synthetic-hardlink'
    New-Item -ItemType HardLink -Path $link -Target $data | Out-Null
    $journal = [LighthouseRuntimeJournal]::new($absolute, $entropy)
    Expect-Hold { $journal.Read() }
    $journal.Dispose(); $journal = $null
    Remove-Item -LiteralPath $link

    $raw[([int]([Math]::Floor($raw.Length / 2)))] = $raw[([int]([Math]::Floor($raw.Length / 2)))] -bxor 16
    [IO.File]::WriteAllBytes($data, $raw)
    $journal = [LighthouseRuntimeJournal]::new($absolute, $entropy)
    Expect-Hold { $journal.Read() }
    'PASS: current-user DPAPI, exact revision, readback/restart, lock, wrong binding, hardlink/tamper denial'
}
finally {
    if ($null -ne $journal) { $journal.Dispose() }
    Remove-Item -LiteralPath $absolute -Recurse -Force
    if (Test-Path -LiteralPath $absolute) { throw 'Synthetic fixture cleanup failed' }
    'PASS: synthetic fixture removed'
}
