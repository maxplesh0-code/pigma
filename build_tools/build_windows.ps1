<#
    Builds RAWImageConverter_Setup.exe on Windows.

    Usage (from the repository root, in PowerShell):
        .\build_tools\build_windows.ps1

    Requirements: Python 3.10 or newer (64 bit) and Inno Setup 6.
    Everything else is installed into a local virtual environment.
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== Creating the build environment ==" -ForegroundColor Cyan
if (-not (Test-Path ".venv")) { & $Python -m venv .venv }
$venvPython = Join-Path $root ".venv\Scripts\python.exe"
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements-dev.txt

Write-Host "== Building the application icon ==" -ForegroundColor Cyan
& $venvPython rawconverter\resources\make_icon.py

if (-not $SkipTests) {
    Write-Host "== Running the test suite ==" -ForegroundColor Cyan
    $env:QT_QPA_PLATFORM = "offscreen"
    & $venvPython -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
    Remove-Item Env:\QT_QPA_PLATFORM
}

Write-Host "== Freezing with PyInstaller ==" -ForegroundColor Cyan
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $venvPython -m PyInstaller --noconfirm --clean build_tools\RAWImageConverter.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "== Checking the frozen application ==" -ForegroundColor Cyan
# The application is a windowed build, so wait for it explicitly to get
# a real exit code.
function Invoke-App([string]$Exe, [string[]]$Arguments) {
    $p = Start-Process -FilePath $Exe -ArgumentList $Arguments -NoNewWindow -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "$Exe $Arguments exited with $($p.ExitCode)" }
}
$app = "dist\RAWImageConverter\RAWImageConverter.exe"
Invoke-App $app @("--selftest")
$env:QT_QPA_PLATFORM = "offscreen"
Invoke-App $app @("--selftest-ui")
Remove-Item Env:\QT_QPA_PLATFORM

Write-Host "== Building the installer ==" -ForegroundColor Cyan
$iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 was not found. Install it from https://jrsoftware.org/isdl.php" }

New-Item -ItemType Directory -Force -Path installer | Out-Null
& $iscc "build_tools\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

$setup = Join-Path $root "installer\RAWImageConverter_Setup.exe"
$size = [math]::Round((Get-Item $setup).Length / 1MB, 1)
Write-Host "== Done: $setup ($size MB) ==" -ForegroundColor Green
