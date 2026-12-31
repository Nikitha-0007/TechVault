$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot)
$src=$PSScriptRoot
if (!(Test-Path "$src\ui\node_modules\playwright-core")) {
    Push-Location "$src\ui"
    try { npm.cmd ci --ignore-scripts --no-audit --no-fund
          if ($LASTEXITCODE) {throw 'Missing browser test dependency'}
    } finally { Pop-Location }
}
$base='D:\TechVault\.local\pg16'
& "$base\pgsql\bin\pg_ctl.exe" -D "$base\data" status
if ($LASTEXITCODE -eq 3){& "$base\pgsql\bin\pg_ctl.exe" -D "$base\data" -l "$base\server.log" -w start}

$env:NODE_PATH="$src\ui\node_modules"
$env:OLLAMA_HOST='127.0.0.1:11439'
$env:OLLAMA_MODELS='D:\TechVault-AI\models'
$env:OLLAMA_NO_CLOUD='1'
$p=$null
try{
try{$null=Invoke-RestMethod http://127.0.0.1:11439/api/tags -TimeoutSec 2}catch{$p=Start-Process D:\TechVault-AI\runtime\ollama.exe -ArgumentList serve -WindowStyle Hidden -PassThru}
$env:TV_TEST_OWNER=([pscredential]::new('tv_owner',(Import-Clixml "$base\owner.xml"))).GetNetworkCredential().Password
$env:TV_TEST_APP=([pscredential]::new('tv_runtime',(Import-Clixml "$base\app.xml"))).GetNetworkCredential().Password
.\.local\rag-env\Scripts\python.exe -B -u -m rag.check_live
if($LASTEXITCODE){throw 'RAG integration failed'}
.\.local\rag-env\Scripts\python.exe -B -u -m rag.check_limits
if($LASTEXITCODE){throw 'Limit checks failed'}
}finally{
$env:TV_TEST_APP=$null
$env:TV_TEST_OWNER=$null
if($p -and !$p.HasExited){Stop-Process -Id $p.Id}}
