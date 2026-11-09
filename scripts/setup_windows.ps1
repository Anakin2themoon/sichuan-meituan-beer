param([string]$PythonExecutable = $env:BEER_PYTHON)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not $PythonExecutable) { $PythonExecutable = 'python' }
& $PythonExecutable -c "import sys; assert sys.version_info >= (3,11), 'Python >=3.11 required; use -PythonExecutable with Python 3.12'"
if ($LASTEXITCODE -ne 0) { throw 'Unsupported Python. Select Python 3.12 explicitly.' }
if (Test-Path '.venv/Scripts/python.exe') {
    & ./.venv/Scripts/python.exe -c "import sys; assert sys.version_info >= (3,11)"
    if ($LASTEXITCODE -ne 0) { throw 'Existing .venv uses old Python. Rename it, then rerun setup.' }
} else {
    & $PythonExecutable -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Failed creating virtual environment. Use a short project path.' }
}
& ./.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& ./.venv/Scripts/python.exe -m beer_system.cli init
if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed' }
Write-Host 'Windows setup complete. Run ./scripts/run_demo.ps1' -ForegroundColor Green

