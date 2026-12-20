# Serve this laptop's models to the app wherever it runs (e.g. Render), through a key-checked
# gateway (scripts/model_gateway.py) and a free Cloudflare quick tunnel.
# Needs Ollama running with the models created (python scripts/setup_local_models.py) and
# cloudflared installed (winget install Cloudflare.cloudflared).
#
#   powershell -ExecutionPolicy Bypass -File scripts\serve_models.ps1
#
# It prints the two values to set where the app runs: LLM_BASE_URL and LLM_API_KEY.
# The tunnel address changes every time this script starts. Close the window to stop serving.
# The laptop must stay on and awake while the app is in use.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$envFile = Join-Path $root ".env"
$port = 11500

$cloudflared = @(
    "C:\Program Files (x86)\cloudflared\cloudflared.exe",
    "C:\Program Files\cloudflared\cloudflared.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $cloudflared) { $cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source }
if (-not $cloudflared) { throw "cloudflared is not installed: winget install Cloudflare.cloudflared" }

try {
    Invoke-RestMethod "http://127.0.0.1:11434/api/version" -TimeoutSec 5 | Out-Null
} catch {
    throw "Ollama is not running. Start the Ollama app first."
}

# The key the gateway checks: made once and kept in .env (which git ignores)
$key = $null
if (Test-Path $envFile) {
    $line = Get-Content $envFile | Where-Object { $_ -match "^\s*MODEL_GATEWAY_KEY\s*=\s*(\S+)" } | Select-Object -First 1
    if ($line -and $line -match "=\s*(\S+)") { $key = $Matches[1] }
}
if (-not $key) {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $key = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
    Add-Content -Path $envFile -Value "`nMODEL_GATEWAY_KEY=$key" -Encoding utf8
    Write-Host "Created a new gateway key in .env"
}

$env:GATEWAY_PORT = "$port"
$gateway = Start-Process -FilePath $python -ArgumentList "scripts\model_gateway.py" -WorkingDirectory $root -PassThru -WindowStyle Minimized
$ready = $false
foreach ($i in 1..20) {
    Start-Sleep -Milliseconds 500
    try { Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 2 | Out-Null; $ready = $true; break } catch {}
}
if (-not $ready) {
    Stop-Process -Id $gateway.Id -ErrorAction SilentlyContinue
    throw "The gateway did not start. Run: .venv\Scripts\python.exe scripts\model_gateway.py"
}
Write-Host "Gateway running (process $($gateway.Id)) on http://127.0.0.1:$port"

try {
    & $cloudflared tunnel --no-autoupdate --protocol http2 --url "http://127.0.0.1:$port" 2>&1 | ForEach-Object {
        $line = "$_"
        if ($line -match "https://[a-z0-9-]+\.trycloudflare\.com") {
            Write-Host ""
            Write-Host "  Set these where the app runs (e.g. Render > Environment):" -ForegroundColor Green
            Write-Host "    LLM_BASE_URL = $($Matches[0])/v1" -ForegroundColor Green
            Write-Host "    LLM_API_KEY  = $key" -ForegroundColor Green
            Write-Host "  (keep this window open; the address changes on every restart)"
            Write-Host ""
        } elseif ($line -match " ERR ") {
            Write-Host $line -ForegroundColor Yellow
        }
    }
} finally {
    Stop-Process -Id $gateway.Id -ErrorAction SilentlyContinue
    Write-Host "Stopped the gateway."
}
