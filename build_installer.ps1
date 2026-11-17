# Costruisce dist\CorridorKeyWoa_Setup_<versione>.exe
# Scarica da solo Python (python-build-standalone) e Inno Setup se mancano.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$build = Join-Path $root 'build'
$dl = Join-Path $build 'dl'
New-Item -ItemType Directory -Force $dl | Out-Null

$pyUrl = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261110/cpython-3.12.16%2B20261110-x86_64-pc-windows-msvc-install_only.tar.gz'
$innoUrl = 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe'

$pyTar = Join-Path $dl 'python.tar.gz'
if (-not (Test-Path $pyTar)) { Write-Host 'Scarico Python...'; curl.exe -sSL -o $pyTar $pyUrl }
$pyx = Join-Path $build 'pyx'
if (-not (Test-Path (Join-Path $pyx 'python\pythonw.exe'))) {
    New-Item -ItemType Directory -Force $pyx | Out-Null
    tar.exe -xzf $pyTar -C $pyx
}

$iscc = Join-Path $build 'innosetup\ISCC.exe'
if (-not (Test-Path $iscc)) {
    $innoExe = Join-Path $dl 'innosetup.exe'
    if (-not (Test-Path $innoExe)) { Write-Host 'Scarico Inno Setup...'; curl.exe -sSL -o $innoExe $innoUrl }
    $sig = Get-AuthenticodeSignature $innoExe
    if ($sig.Status -ne 'Valid') { throw "Firma Inno Setup non valida: $($sig.Status)" }
    Start-Process -Wait $innoExe -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/CURRENTUSER','/NORESTART',"/DIR=$build\innosetup"
}

$ico = Join-Path $root 'app\assets\icon.ico'
if (-not (Test-Path $ico)) { & (Join-Path $pyx 'python\python.exe') -m pip install -q pillow; & (Join-Path $pyx 'python\python.exe') (Join-Path $root 'tools\make_icon.py') $ico }

$ver = (Select-String -Path (Join-Path $root 'app\ckwoa\config.py') -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
& $iscc "/DAppVersion=$ver" (Join-Path $root 'installer\CorridorKeyWoa.iss')
if ($LASTEXITCODE -ne 0) { throw 'Compilazione installer fallita' }
Get-ChildItem (Join-Path $root 'dist')
