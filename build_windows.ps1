$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv-build\Scripts\python.exe"
if (-not (Test-Path $python)) {
    py -3 -m venv .venv-build
}

& $python -m pip install -r requirements.txt nuitka
& $python -m nuitka `
    --onefile `
    --assume-yes-for-downloads `
    --windows-console-mode=force `
    --include-package=textual `
    --include-package-data=textual `
    --output-dir=dist `
    --output-filename=release-tui.exe `
    release_tui.py

Write-Host "Built: $PSScriptRoot\dist\release-tui.exe"
