$env:OLLAMA_HOST='127.0.0.1:11439'
$env:OLLAMA_MODELS='D:\TechVault-AI\models'
$env:OLLAMA_NO_CLOUD='1'
try{$null=Invoke-RestMethod http://127.0.0.1:11439/api/tags -TimeoutSec 2}catch{
Start-Process D:\TechVault-AI\runtime\ollama.exe -ArgumentList serve -WindowStyle Hidden
Start-Sleep -Seconds 3
}
