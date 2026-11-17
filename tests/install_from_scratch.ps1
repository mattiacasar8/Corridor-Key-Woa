# Test: installazione da zero con PATH ridotto (niente Python/ffmpeg di sistema).
$ErrorActionPreference = 'Stop'
$inst = Join-Path $env:LOCALAPPDATA 'Programs\CorridorKeyWoa'
$setup = Get-ChildItem (Join-Path $PSScriptRoot '..\dist\CorridorKeyWoa_Setup_*.exe') | Select -Last 1
if (Test-Path $inst) { throw "Gia' installato in ${inst}: disinstallare prima" }
$t0 = Get-Date
Start-Process -Wait $setup.FullName -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'
"installer: $([int]((Get-Date)-$t0).TotalSeconds)s"
if (-not (Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'CorridorKey Woa.lnk'))) { throw 'icona desktop mancante' }
'icona desktop: OK'
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem"
& "$inst\python\python.exe" "$inst\app\launch.pyw" --setup-cli
"setup exit: $LASTEXITCODE  totale: $([int]((Get-Date)-$t0).TotalMinutes) min"
