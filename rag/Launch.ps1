$ErrorActionPreference='Stop'
Set-Location D:\TechVault
$Host.UI.RawUI.WindowTitle='TechVault - sign-in codes'
$lock=[IO.File]::Open('D:\TechVault-Data\pilot.lock','OpenOrCreate','ReadWrite','None')
$worker=$null
try{
    $dir='D:\TechVault-Data\PG16'
    $pg='D:\TechVault\.local\pg16\pgsql\bin\pg_ctl.exe'
    & $pg -D "$dir\data" status
    if($LASTEXITCODE -eq 3){& $pg -D "$dir\data" -l "$dir\server.log" -w start}
    if($LASTEXITCODE){throw 'PostgreSQL not available'}
    . .\rag\model_live.ps1
    . .\rag\live.ps1
    $env:TV_LAPTOP_BACKUP='1'
    $api=$env:TECHVAULT_DATABASE
    $env:TECHVAULT_DATABASE="postgresql://tv_jobs:$(Read-VaultLocalSecret worker)@127.0.0.1:55462/techvault"
    & $python -B laptop_audit.py
    if($LASTEXITCODE){throw 'Audit check failed'}
    $worker=Start-Process $python -ArgumentList '-B -u -m rag.live_worker' -WindowStyle Hidden -RedirectStandardError "$dir\worker.log" -PassThru
    $env:TECHVAULT_DATABASE=$api
    Write-Host 'TechVault - http://127.0.0.1:8000/'
    Write-Host 'Sign in with your current email and password. Your one-time code appears here. Leave this window open.'
    & $python -B -u -m uvicorn rag.api:app --host 127.0.0.1 --port 8000 --no-access-log
}finally{
    try{
        if($worker){
            if(!$worker.HasExited){ & "$env:SystemRoot\System32\taskkill.exe" /PID $worker.Id /T /F | Out-Null }
            $env:TECHVAULT_DATABASE="postgresql://tv_jobs:$(Read-VaultLocalSecret worker)@127.0.0.1:55462/techvault"
            & $python -B laptop_audit.py
        }
    }finally{$lock.Dispose()}
}
