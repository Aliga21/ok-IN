param(
    [Parameter(Mandatory)][string]$Version,
    [string]$Compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    [string]$LanguageFile
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = if (Test-Path '.venv/Scripts/python.exe') { '.venv/Scripts/python.exe' } else { 'python' }
$stage = & $python packaging/stage.py $Version
if ($LASTEXITCODE) { throw 'Cannot prepare the application files' }
if (!$LanguageFile) {
    $LanguageFile = Join-Path $PWD 'build/ChineseSimplified.isl'
    Invoke-WebRequest 'https://raw.githubusercontent.com/jrsoftware/issrc/is-6_5_4/Files/Languages/Unofficial/ChineseSimplified.isl' -OutFile $LanguageFile
}
if ((Get-FileHash $LanguageFile).Hash -ne 'FC1DBF303559CFEFD47CF59EEC7F1AD1C5FC6266EF8FA64569C13BC754ADFEB4') {
    throw 'Unexpected installer language file'
}
& "$env:WINDIR/Microsoft.NET/Framework64/v4.0.30319/csc.exe" /nologo /target:winexe /win32icon:icons\icon.ico "/out:$stage\ok-IN.exe" packaging\Launcher.cs
if ($LASTEXITCODE) { throw 'Cannot compile launcher' }
Push-Location $stage
try {
    & ./runtime/python.exe -s -B -c 'import ok, mido, win32gui, cv2, openvino, onnxocr, qfluentwidgets; from src.config import config; from importlib import import_module; [getattr(import_module(m), c) for k in ("onetime_tasks","trigger_tasks","custom_tabs") for m,c in config[k]]'
    if ($LASTEXITCODE) { throw 'Offline runtime check failed' }
} finally { Pop-Location }
& $Compiler /Qp "/DVersion=$Version" "/DStage=$stage" "/DChineseMessages=$((Resolve-Path $LanguageFile).Path)" packaging/setup.iss
if ($LASTEXITCODE) { throw 'Cannot create installer' }
