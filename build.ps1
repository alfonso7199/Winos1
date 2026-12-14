# Compila Winos para Windows: Winos.exe (PyInstaller) -> Winos-Setup-x.y.z.exe (Inno Setup)
param([switch]$SkipInstaller)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean --log-level WARN Winos.spec
if ($LASTEXITCODE) { throw "PyInstaller ha fallado" }

if (-not $SkipInstaller) {
    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup *\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup *\ISCC.exe",
              "$env:ProgramFiles\Inno Setup *\ISCC.exe") |
        ForEach-Object { Resolve-Path $_ -ErrorAction SilentlyContinue } | Select-Object -Last 1 -ExpandProperty Path
    if (-not $iscc) { throw "Falta Inno Setup 6: winget install JRSoftware.InnoSetup" }
    & $iscc /Q installer\Winos.iss
    if ($LASTEXITCODE) { throw "Inno Setup ha fallado" }
    Get-Item dist\Winos-Setup-*.exe | ForEach-Object { "Instalador: $($_.FullName) ($([math]::Round($_.Length/1MB,1)) MB)" }
}
