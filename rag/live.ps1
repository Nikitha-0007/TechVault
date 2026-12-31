$ErrorActionPreference='Stop'
Set-Location D:\TechVault
$dir='D:\TechVault-Data\PG16'
$env:PYTHONPATH=''
$env:TV_SCAN_ENGINE='defender'
$env:TV_HTTPS='0'
$env:TV_SMTP_HOST=''
$env:TV_S3_BUCKET=''
$env:TV_S3_QUARANTINE=''
$env:TV_LOCAL_MODEL=''
$env:TV_PROFILE6='1'
$env:TV_PG_ARCHIVE="$dir\audit-backup.db"
Add-Type -AssemblyName System.Security
$keys=[Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes('D:\TechVault-Data\keys.dpapi'),$null,'CurrentUser')
$env:TECHVAULT_KEY=[Convert]::ToBase64String($keys,0,32).Replace('+','-').Replace('/','_')
$env:TV_AUDIT_KEY=[Convert]::ToBase64String($keys,32,32)
function Read-VaultLocalSecret($name){
    return ([pscredential]::new($name,(Import-Clixml "$dir\$name.xml"))).GetNetworkCredential().Password
}
$env:TECHVAULT_DATABASE="postgresql://tv_live:$(Read-VaultLocalSecret app)@127.0.0.1:55462/techvault"
$python='D:\TechVault\.local\rag-env\Scripts\python.exe'
