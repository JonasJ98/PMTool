# Veröffentlicht die aktuelle Version zum Testen auf einem Netzlaufwerk.
#
# Aufruf in PowerShell im Projektordner:
#   .\deploy\publish.ps1 -Target "K:\Kunden\J.A. Project Engineering\Erstellen MASTER-timeline Kundenplan Tool"
#   ohne neuen Build (vorhandenes dist\mpptool-gui verwenden):  ... -NoBuild
#
# Ergebnis:  <Target>\MPP-Tool_Test_<Datum>_<Commit>\
#              mpptool-gui\              Anwendung (inkl. portabler JRE)
#              MPP-Tool starten.cmd      kopiert beim Start lokal und startet
#              README.txt                Start, Bedienung, Probleme, Rückmeldung
param(
    [Parameter(Mandatory = $true)][string]$Target,
    [switch]$NoBuild,
    [switch]$SkipJre
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent

if (-not (Test-Path $Target)) { throw "Zielordner nicht gefunden: $Target" }
if (-not $NoBuild) {
    if ($SkipJre) { & (Join-Path $root "build.ps1") -SkipJre } else { & (Join-Path $root "build.ps1") }
}
$app = Join-Path $root "dist\mpptool-gui"
if (-not (Test-Path (Join-Path $app "mpptool-gui.exe"))) { throw "Kein Build gefunden: $app\mpptool-gui.exe" }

$commit = (git -C $root rev-parse --short HEAD 2>$null)
if (-not $commit) { $commit = "lokal" }
$name = "MPP-Tool_Test_{0}_{1}" -f (Get-Date -Format "yyyy-MM-dd"), $commit
$dest = Join-Path $Target $name
if (Test-Path $dest) { throw "Ordner existiert bereits: $dest" }

Write-Host "== Kopiere nach $dest" -ForegroundColor Cyan
New-Item -ItemType Directory -Path $dest | Out-Null
robocopy $app (Join-Path $dest "mpptool-gui") /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Kopieren fehlgeschlagen (robocopy $LASTEXITCODE)" }
Copy-Item (Join-Path $PSScriptRoot "MPP-Tool starten.cmd") $dest
$readme = Get-Content (Join-Path $PSScriptRoot "README_Test.txt") -Raw -Encoding UTF8
$readme = $readme.Replace("{VERSION}", $name)
Set-Content -Path (Join-Path $dest "README.txt") -Value $readme -Encoding UTF8

Write-Host ""
Write-Host "Fertig: $dest" -ForegroundColor Green
Write-Host "Kollegen starten 'MPP-Tool starten.cmd' in diesem Ordner (Anleitung: README.txt)."
