# Run from the project root in PowerShell:  .\scripts\setup.ps1
$ErrorActionPreference = "Stop"
if (-not (Test-Path .venv)) { python -m venv .venv }
. .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[all]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env - add your FRED_API_KEY" }
git init 2>$null | Out-Null
pytest -q
Write-Host "VaultVector is ready. Activate with: .\.venv\Scripts\Activate.ps1"
