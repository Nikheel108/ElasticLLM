$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
Write-Host "Checking for Python 3.12..."
$PythonCommand = $null
$PythonArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.12 --version
    if ($LASTEXITCODE -eq 0) { $PythonCommand = "py"; $PythonArgs = @("-3.12") }
}
if (-not $PythonCommand) {
    $LocalPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    if (Test-Path $LocalPython) {
        & $LocalPython --version
        if ($LASTEXITCODE -eq 0) { $PythonCommand = $LocalPython }
    }
}
if (-not $PythonCommand) { throw "Python 3.12 was not found. Install Python 3.12, then rerun this script." }
if (-not (Test-Path (Join-Path $ProjectRoot ".venv\Scripts\python.exe"))) {
    & $PythonCommand @PythonArgs -m venv (Join-Path $ProjectRoot ".venv")
}
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
& $Python -m pip install --upgrade pip
& $Python -m pip install -r (Join-Path $ProjectRoot "requirements.txt")
@("results", "logs", "datasets\generated", "experiments") | ForEach-Object {
    New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot $_) | Out-Null
}
if (-not (Test-Path (Join-Path $ProjectRoot ".env"))) {
    Copy-Item (Join-Path $ProjectRoot ".env.example") (Join-Path $ProjectRoot ".env")
}
try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
    Write-Host "Ollama is reachable. Model downloads are never started by setup."
} catch { Write-Host "Ollama is not reachable; start it before submitting inference requests." }
Write-Host "Setup complete. Start backend: .\.venv\Scripts\python.exe run.py"
