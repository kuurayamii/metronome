# Compila el ejecutable con PyInstaller y genera el instalador con Inno Setup.
#
# Uso, desde la raíz del repositorio, en PowerShell de Windows (no en WSL) y con el entorno virtual
# activado y las dependencias de desarrollo instaladas (pip install -e ".[dev]"):
#
#     powershell -ExecutionPolicy Bypass -File packaging\windows\construir.ps1
#
# Resultado: dist\MetronomoBPM\ (la app) y dist\MetronomoBPM-Setup-<versión>.exe (el instalador).
# Necesita Inno Setup 6.3 o superior (winget install JRSoftware.InnoSetup).

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path "$PSScriptRoot\..\..")

$version = python -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])"
if ($LASTEXITCODE -ne 0) { throw "No se pudo leer la versión de pyproject.toml" }
Write-Host "Versión $version"

python -m PyInstaller --noconfirm packaging\MetronomoBPM.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló" }

$iscc = Get-Command iscc.exe -ErrorAction SilentlyContinue
if ($iscc) {
    $iscc = $iscc.Source
} else {
    $iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $iscc) { throw "No se encontró Inno Setup 6. Instálalo con: winget install JRSoftware.InnoSetup" }

& $iscc "/DAppVersion=$version" packaging\windows\MetronomoBPM.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falló" }

Write-Host "Instalador generado: dist\MetronomoBPM-Setup-$version.exe"
