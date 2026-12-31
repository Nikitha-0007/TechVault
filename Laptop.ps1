param([switch]$Check, [switch]$VerifyArchive)
if (!$Check -and !$VerifyArchive) { & "$PSScriptRoot\rag\Launch.ps1"; return }
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.local\release-env\Scripts\python.exe'
if (!(Test-Path $python)) { $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe' }
if (!(Test-Path $python)) { throw 'Install the Python environment described in README.md first.' }
$env:PYTHONPATH = ''
$env:TV_SCAN_ENGINE = 'defender'
$env:TV_SMTP_HOST = ''
$env:TV_S3_BUCKET = ''
$env:TV_S3_QUARANTINE = ''
$env:TV_LOCAL_MODEL = ''
$env:TV_HTTPS = '0'
$folder = 'D:\TechVault-Data'
if (!$Check) {
    foreach ($file in @('laptop.db','keys.dpapi','audit-backup.db')) {
        $required = Join-Path $folder $file
        if (!(Test-Path -LiteralPath $required -PathType Leaf) -or (Get-Item -LiteralPath $required).Length -le 0) {
            throw "Missing data file $required. Restore the original files before starting TechVault."
        }
    }
}
if ($Check) { $folder = Join-Path $env:TEMP ('tv-check-' + [guid]::NewGuid()) }
[IO.Directory]::CreateDirectory($folder) | Out-Null
$env:TECHVAULT_DATABASE = Join-Path $folder 'laptop.db'
$keyFile = Join-Path $folder 'keys.dpapi'
if ($VerifyArchive -and !(Test-Path -LiteralPath $keyFile)) {throw 'Original Windows key file required'}
Add-Type -AssemblyName System.Security
if (!(Test-Path $keyFile)) {
    if (Test-Path $env:TECHVAULT_DATABASE) {throw 'Restore the original key file before continuing.'}
    $bytes = New-Object byte[] 64
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $sealed = [Security.Cryptography.ProtectedData]::Protect($bytes,$null,'CurrentUser')
    $stream = [IO.File]::Open($keyFile,'CreateNew','Write')
    try { $stream.Write($sealed,0,$sealed.Length) } finally { $stream.Dispose() }
}
$keys = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($keyFile),$null,'CurrentUser')
if ($keys.Length -ne 64) {throw 'Invalid key file'}
$env:TECHVAULT_KEY = [Convert]::ToBase64String($keys,0,32).Replace('+','-').Replace('/','_')
$env:TV_AUDIT_KEY = [Convert]::ToBase64String($keys,32,32)
if ($VerifyArchive) {
    & $python laptop_audit.py --verify-archive
    if ($LASTEXITCODE) {throw 'Archive verification failed'}
    exit
}
if ($Check) {
    & $python main.py migrate
    if ($LASTEXITCODE) {throw 'Migration failed'}
    & $python laptop_account.py
    if ($LASTEXITCODE -ne 3) {throw 'First launch failed'}
    & $python laptop_check.py
    if ($LASTEXITCODE) {throw 'Smoke check failed'}
    & $python laptop_account.py
    if ($LASTEXITCODE) {throw 'Smoke check failed'}
    & $python laptop_audit.py
    if ($LASTEXITCODE) {throw 'Audit backup failed'}
    & $python laptop_audit.py --verify-archive
    if ($LASTEXITCODE) {throw 'Archive verification failed'}
    foreach ($file in @($keyFile,$env:TECHVAULT_DATABASE,(Join-Path $folder 'audit-backup.db'))) {Remove-Item -LiteralPath $file}
    [IO.Directory]::Delete($folder)
    exit
}
$pilotLock = Join-Path $folder 'pilot.lock'
try {
    $lock = [IO.File]::Open($pilotLock,'OpenOrCreate','ReadWrite','None')
} catch {
    throw 'TechVault may already be running. Open http://127.0.0.1:8000/ before starting another session.'
}
try {
$existing = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {
    $_.ExecutablePath -eq $python -and $_.CommandLine -match 'worker[.]py|uvicorn main:app'
}
if ($existing) { throw 'Close the previous TechVault session before restarting. If a worker remains, restart Windows once.' }
& $python main.py migrate
if ($LASTEXITCODE) {throw 'Database setup failed'}
& $python laptop_account.py
if ($LASTEXITCODE -eq 3) {
    & $python main.py
    if ($LASTEXITCODE) {throw 'Account setup failed'}
} elseif ($LASTEXITCODE) {throw 'Account check failed'}
function Save-TechVaultAudit {
    & $python laptop_audit.py
    if ($LASTEXITCODE) {Write-Warning 'Audit backup failed. Preserve the database, backup and keys for review.'}
}
Save-TechVaultAudit
$env:TV_LAPTOP_BACKUP = "1"
$worker = Start-Process -FilePath $python -ArgumentList 'worker.py' -WindowStyle Hidden -PassThru
try {
    & $python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
} finally {
    if (!$worker.HasExited) {
        $taskkill = Join-Path $env:SystemRoot 'System32\taskkill.exe'
        & $taskkill /PID $worker.Id /T /F | Out-Null
        if (!$LASTEXITCODE) { $worker.WaitForExit() }
    }
    Save-TechVaultAudit
}

} finally { $lock.Dispose() }
