# Compila Winos para Windows: Winos.exe (PyInstaller) -> Winos-Setup-x.y.z.exe (Inno Setup)
#   .\build.ps1                  todo
#   .\build.ps1 -SkipInstaller   solo dist\Winos\Winos.exe
#   .\build.ps1 -InstallerOnly   solo el instalador, a partir de un dist\Winos ya compilado (y firmado)
param([switch]$SkipInstaller, [switch]$InstallerOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not $InstallerOnly) {
    python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
    python -m PyInstaller --noconfirm --clean --log-level WARN Winos.spec
    if ($LASTEXITCODE) { throw "PyInstaller ha fallado" }
}

if (-not $SkipInstaller) {
    if (-not (Test-Path dist\Winos\Winos.exe)) { throw "Falta dist\Winos\Winos.exe: compila primero sin -InstallerOnly" }
    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup *\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup *\ISCC.exe",
              "$env:ProgramFiles\Inno Setup *\ISCC.exe") |
        ForEach-Object { Resolve-Path $_ -ErrorAction SilentlyContinue } | Select-Object -Last 1 -ExpandProperty Path
    if (-not $iscc) { throw "Falta Inno Setup 6: winget install JRSoftware.InnoSetup" }
    & $iscc /Q installer\Winos.iss
    if ($LASTEXITCODE) { throw "Inno Setup ha fallado" }
    Get-Item dist\Winos-Setup-*.exe | ForEach-Object { "Instalador: $($_.FullName) ($([math]::Round($_.Length/1MB,1)) MB)" }
}
