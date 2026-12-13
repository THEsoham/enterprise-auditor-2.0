# Start the app on this machine and share it through a free Cloudflare quick tunnel.
# Needs Ollama running (with scripts/setup_local_models.py done) and cloudflared installed.
#
#   powershell -ExecutionPolicy Bypass -File scripts\start_public.ps1
#
# The public address (https://<random-words>.trycloudflare.com) is printed below. It changes
# every time this script starts. Close this window (or press Ctrl+C) to take the site offline.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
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

# Only this machine can reach the app directly; the public gets it through the tunnel
$env:HOST = "127.0.0.1"
$env:PORT = "8000"
$app = Start-Process -FilePath $python -ArgumentList "run.py" -WorkingDirectory $root -PassThru -WindowStyle Minimized
Write-Host "Started the app (process $($app.Id)) on http://127.0.0.1:8000"

try {
    # HTTP/2, because some networks block the UDP (QUIC) connection cloudflared tries first.
    # Watch for the address line and print it plainly.
    & $cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8000 2>&1 | ForEach-Object {
        $line = "$_"
        if ($line -match "https://[a-z0-9-]+\.trycloudflare\.com") {
            Write-Host ""
            Write-Host "  PUBLIC ADDRESS: $($Matches[0])" -ForegroundColor Green
            Write-Host "  (keep this window open; it changes on every restart)"
            Write-Host ""
        } elseif ($line -match " ERR ") {
            Write-Host $line -ForegroundColor Yellow
        }
    }
} finally {
    Stop-Process -Id $app.Id -ErrorAction SilentlyContinue
    Write-Host "Stopped the app."
}
