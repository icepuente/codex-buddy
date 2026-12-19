param([string]$OutputDirectory = 'dist')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'
New-Item -ItemType Directory -Force -Path build | Out-Null
& $python -c "from PySide6.QtWidgets import QApplication; from buddy.widgets import sprite; a=QApplication([]); assert sprite('idle',0).scaled(192,192).save('build/buddy.ico')"
if ($LASTEXITCODE) { throw "Icon generation failed" }
& $python -m PyInstaller --noconfirm --onefile --windowed --name CodexBuddy --icon "$PWD\build\buddy.ico" --collect-submodules bleak.backends.winrt --collect-submodules winrt.windows --specpath build --distpath $OutputDirectory --workpath build\bundle codex_buddy.py
if ($LASTEXITCODE) { throw "Packaging failed" }
