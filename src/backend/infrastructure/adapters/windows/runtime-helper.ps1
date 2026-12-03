# Lighthouse Runtime helper entrypoint. Private binding arrives only through inherited stdin.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    if (-not $IsWindows -or $PSVersionTable.PSVersion.ToString() -ne '7.6.9' -or
        [System.Runtime.InteropServices.RuntimeInformation]::FrameworkDescription -ne '.NET 10.0.14') {
        exit 2
    }
    $references = @(
        'System.Runtime', 'System.Runtime.InteropServices', 'System.IO.FileSystem',
        'System.IO.FileSystem.DriveInfo', 'System.IO.FileSystem.AccessControl',
        'System.Security.AccessControl', 'System.Security.Principal.Windows', 'System.Security.Claims',
        'System.Collections', 'System.Collections.NonGeneric', 'System.Security.Cryptography',
        'System.Security.Cryptography.ProtectedData', 'System.Text.Json', 'System.Text.RegularExpressions',
        'System.Memory', 'System.Net.Http', 'System.Net.Primitives', 'System.Net.Sockets',
        'System.Net.Security', 'System.Security.Cryptography.X509Certificates',
        'System.Threading', 'System.Threading.Tasks', 'System.Console', 'System.Net.WebSockets', 'System.Net.WebSockets.Client'
    )
    $sources = @((Join-Path $PSScriptRoot 'RuntimeJournal.cs'), (Join-Path $PSScriptRoot 'RuntimeHelper.cs'), (Join-Path $PSScriptRoot 'RuntimeObserver.cs'))
    Add-Type -LiteralPath $sources -ReferencedAssemblies $references | Out-Null
    exit [LighthouseRuntimeHelper]::Serve()
} catch {
    # Never echo a compile error, configuration value, credential, or private path.
    exit 3
}
