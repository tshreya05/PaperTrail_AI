# Start PaperTrail AI: checks Ollama, builds the web UI if needed, starts the API (which also serves the UI) and opens it.
#   .\scripts\start.ps1
# Stop: close the "PaperTrail API" window. The old Streamlit UI is still available: streamlit run ui\app.py

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Error "No virtual environment at .venv. Run: python -m venv .venv; .\.venv\Scripts\python -m pip install -e "".[ui]""" }

$ollama = (Get-Content (Join-Path $root ".env") -ErrorAction SilentlyContinue | Select-String "^PAPERTRAIL_OLLAMA_HOST=(.+)$").Matches.Groups[1].Value
if (-not $ollama) { $ollama = "http://localhost:11434" }
try { Invoke-RestMethod "$ollama/api/version" -TimeoutSec 5 | Out-Null }
catch { Write-Error "Ollama is not running at $ollama. Start the Ollama app, then run this again." }

$web = Join-Path $root "web"
if (-not (Test-Path (Join-Path $web "dist\index.html"))) {
    Write-Host "Building the web UI (first run)..."
    Push-Location $web
    try { npm install; npm run build; if ($LASTEXITCODE -ne 0) { Write-Error "Web UI build failed." } } finally { Pop-Location }
}

$api = "http://localhost:8000"
$running = $false
try { Invoke-RestMethod "$api/health" -TimeoutSec 2 | Out-Null; $running = $true } catch {}
if (-not $running) {
    Write-Host "Starting the API in a new window..."
    Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "papertrail.api.main:app", "--port", "8000" `
        -WorkingDirectory $root -WindowStyle Normal
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        try { Invoke-RestMethod "$api/health" -TimeoutSec 2 | Out-Null; $running = $true; break } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $running) { Write-Error "The API did not start within 90 s. Check the API window for errors." }
}
Write-Host "PaperTrail is ready at $api"
Start-Process $api
