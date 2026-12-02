using namespace System.Security.Cryptography
using namespace System.Security.Cryptography.X509Certificates

param([ValidateSet('create','serve','cleanup')][string]$Stage,[string]$Root,[string]$Tag,[int]$Port)
$ErrorActionPreference='Stop'

$provider=[CngProvider]::MicrosoftSoftwareKeyStorageProvider
function RequireNonExportable([CngKey]$key) {
    if ([int]$key.ExportPolicy -ne 0) { throw 'Unexpected CNG export policy' }
    try { $bytes=$key.Export([CngKeyBlobFormat]::Pkcs8PrivateBlob) }
    catch [System.Security.Cryptography.CryptographicException] { return }
    throw 'Fixture private export unexpectedly succeeded'
}
function OpenKey([string]$name) { return [CngKey]::Open("$Tag-$name",$provider) }
function LoadLeaf([string]$name) { return [X509CertificateLoader]::LoadCertificateFromFile((Join-Path $Root "$name.der")) }
$names=@('machine','wrong','runtime')
if ($Stage -eq 'create') {
    foreach ($n in $names) {
        $parameters=[CngKeyCreationParameters]::new()
        $parameters.Provider=$provider
        $parameters.ExportPolicy=[CngExportPolicies]::None
        $parameters.KeyUsage=[CngKeyUsages]::Signing
        $k=[CngKey]::Create([CngAlgorithm]::ECDsaP256,"$Tag-$n",$parameters)
        try {
            RequireNonExportable $k
            $e=[ECDsaCng]::new($k)
            try {
                if ($n -eq 'runtime') { [IO.File]::WriteAllBytes((Join-Path $Root 'runtime.spki'),$e.ExportSubjectPublicKeyInfo()) }
                else {
                    $csr=[CertificateRequest]::new("CN=$Tag-$n",$e,[HashAlgorithmName]::SHA256)
                    [IO.File]::WriteAllBytes((Join-Path $Root "$n.csr"),$csr.CreateSigningRequest())
                }
            } finally { $e.Dispose() }
        } finally { $k.Dispose() }
    }
    'PASS: three separate user-scoped P-256 software CNG keys, private export denied'
    exit
}
$store=[X509Store]::new([StoreName]::My,[StoreLocation]::CurrentUser)
$store.Open([OpenFlags]::ReadWrite -bor [OpenFlags]::OpenExistingOnly)
try {
    if ($Stage -eq 'cleanup') {
        foreach ($n in @('machine','wrong')) {
            if (Test-Path -LiteralPath (Join-Path $Root "$n.der")) {
                $leaf=LoadLeaf $n
                try {
                    foreach ($existing in $store.Certificates.Find([X509FindType]::FindByThumbprint,$leaf.Thumbprint,$false)) {
                        if ($existing.Subject -ne "CN=$Tag-$n") { throw 'Unexpected fixture certificate subject' }
                        $store.Remove($existing)
                        $existing.Dispose()
                    }
                    if ($store.Certificates.Find([X509FindType]::FindByThumbprint,$leaf.Thumbprint,$false).Count -ne 0) { throw 'Fixture leaf remains' }
                } finally { $leaf.Dispose() }
            }
        }
        foreach ($n in $names) {
            if ([CngKey]::Exists("$Tag-$n",$provider)) {
                $k=OpenKey $n
                try { $k.Delete() } finally { $k.Dispose() }
            }
            if ([CngKey]::Exists("$Tag-$n",$provider)) { throw 'Fixture key remains' }
        }
        'PASS: exact fixture leaves and all three CNG keys absent'
        exit
    }
    $certs=@{}
    foreach ($n in @('machine','wrong')) {
        $leaf=LoadLeaf $n
        try {
            if ($leaf.Subject -ne "CN=$Tag-$n") { throw 'Unexpected fixture certificate subject' }
            $k=OpenKey $n
            try {
                $e=[ECDsaCng]::new($k)
                try {
                    $attached=[ECDsaCertificateExtensions]::CopyWithPrivateKey($leaf,$e)
                    try { $store.Add($attached) } finally { $attached.Dispose() }
                } finally { $e.Dispose() }
            } finally { $k.Dispose() }
            $matched=$store.Certificates.Find([X509FindType]::FindByThumbprint,$leaf.Thumbprint,$false)
            if ($matched.Count -ne 1 -or !$matched[0].HasPrivateKey) { throw 'Unusable certificate-store handle' }
            $certs[$n]=$matched[0]
            $storeKey=[ECDsaCertificateExtensions]::GetECDsaPrivateKey($certs[$n])
            try {
                if ($storeKey -isnot [ECDsaCng] -or $storeKey.Key.KeyName -ne "$Tag-$n") { throw 'Not the expected persisted CNG handle' }
                RequireNonExportable $storeKey.Key
            } finally { $storeKey.Dispose() }
        } finally { $leaf.Dispose() }
    }
    Add-Type -TypeDefinition (Get-Content (Join-Path $Root 'Transport.cs') -Raw)
    $k=OpenKey 'runtime'
    try {
        $signer=[ECDsaCng]::new($k)
        try {
            [FixtureTransport]::Serve($Root,$Port,$signer,$certs['machine'],$certs['wrong'])
        } finally { $signer.Dispose() }
    } finally { $k.Dispose() }
} finally {
    if ($certs) { foreach ($c in $certs.Values) { $c.Dispose() } }
    $store.Dispose()
}
