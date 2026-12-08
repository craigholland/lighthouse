param(
  [Parameter(Mandatory)][string]$PostgresBin,
  [Parameter(Mandatory)][string]$Python,
  [string]$NativeTestExecutable,
  [switch]$Focused
)
$ErrorActionPreference = 'Stop'
$pg = (Resolve-Path -LiteralPath $PostgresBin).Path
$pythonExe = (Resolve-Path -LiteralPath $Python).Path
if ($NativeTestExecutable) {
  $env:LIGHTHOUSE_TEST_NATIVE_ENROLLMENT_EXE = (Resolve-Path -LiteralPath $NativeTestExecutable).Path
}
$root = [IO.Path]::GetTempPath()
$base = Join-Path $root ('lighthouse-registry-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $base | Out-Null
$pw = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
$passwordFile = Join-Path $base 'pw'
$data = Join-Path $base 'data'
$log = Join-Path $base 'postgres.log'
$started = $false
try {
  [IO.File]::WriteAllText($passwordFile, $pw + [char]10)
  $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
  $listener.Start()
  $port = $listener.LocalEndpoint.Port
  $listener.Stop()
  & "$pg/initdb.exe" -D $data -U lighthouse_admin "--pwfile=$passwordFile" --auth-host=scram-sha-256 --auth-local=scram-sha-256 --encoding=UTF8 --no-locale --no-sync
  if ($LASTEXITCODE) { throw 'Disposable initdb failed' }
  Remove-Item -LiteralPath $passwordFile
  & "$pg/pg_ctl.exe" -D $data -l $log -o "-h 127.0.0.1 -p $port" -w -t 20 start
  if ($LASTEXITCODE) { throw 'Disposable PostgreSQL did not start' }
  $started = $true
  $env:LIGHTHOUSE_TEST_REGISTRY_ADMIN_URL = "postgresql+psycopg://lighthouse_admin:$pw@127.0.0.1:$port/postgres"
  $env:LIGHTHOUSE_TEST_DATABASE_URL = $env:LIGHTHOUSE_TEST_REGISTRY_ADMIN_URL
  if ($Focused) {
    & $pythonExe -W 'error::ResourceWarning' -m unittest tests.test_registry_enrollment_pg tests.test_postgres_persistence
  } else {
    & $pythonExe -W 'error::ResourceWarning' -m unittest discover -s tests
  }
  $testStatus = $LASTEXITCODE
} finally {
  Remove-Item Env:LIGHTHOUSE_TEST_REGISTRY_ADMIN_URL,Env:LIGHTHOUSE_TEST_DATABASE_URL -ErrorAction SilentlyContinue
  if ($started -or (Test-Path -LiteralPath "$data/postmaster.pid")) {
    & "$pg/pg_ctl.exe" -D $data -m fast -w -t 20 stop
    if ($LASTEXITCODE -or (Test-Path -LiteralPath "$data/postmaster.pid")) {
      throw 'Disposable PostgreSQL stop not confirmed; retaining fixture path for investigation'
    }
    $probe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $port)
    $probe.Start()
    $probe.Stop()
  }
  $resolved = (Resolve-Path -LiteralPath $base).Path
  if ($resolved -ne $base -or -not $base.StartsWith((Join-Path $root 'lighthouse-registry-'))) {
    throw 'Unrecognized fixture path; refusing recursive removal'
  }
  Remove-Item -LiteralPath $base -Recurse -Force
  if (Test-Path -LiteralPath $base) { throw 'Disposable cluster directory remains' }
}
exit $testStatus
