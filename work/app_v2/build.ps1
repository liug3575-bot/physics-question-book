param([string]$Python='python',[string]$OutputDirectory=(Join-Path $PSScriptRoot 'dist'),[string]$Name='物理题集_框选识别版')
$ErrorActionPreference='Stop'
$taskPython=(& $Python -c 'import sys; print(sys.executable)').Trim()
if($LASTEXITCODE -ne 0){throw 'Python cannot be started'}
$taskPython=(Resolve-Path -LiteralPath $taskPython).Path
$taskPath=$env:PATH
$taskLocation=Get-Location
try {
 Set-Location -LiteralPath $PSScriptRoot
 $env:PATH=@((Split-Path -Parent $taskPython),(Join-Path $env:SystemRoot 'System32'),$env:SystemRoot) -join ';'
 & $taskPython -m PyInstaller --noconfirm --onefile --windowed --name $Name --icon 'assets/icon.ico' --add-data 'assets;assets' --collect-data rapidocr --collect-data rapid_layout --collect-data rapid_latex_ocr --collect-data latex2mathml --collect-data mathml2omml --distpath $OutputDirectory --workpath 'build' --specpath '.' --exclude-module tkinter --exclude-module matplotlib --exclude-module pytest --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtWebEngineCore main.py
 if($LASTEXITCODE -ne 0){throw "Build failed: $LASTEXITCODE"}
}
finally{$env:PATH=$taskPath;Set-Location -LiteralPath $taskLocation}
