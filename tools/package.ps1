param([string]$OutputDirectory = 'dist')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'
New-Item -ItemType Directory -Force -Path build | Out-Null
& $python -m tools.prepare_installer
if ($LASTEXITCODE) { throw "Installer verification failed" }
& $python -c "from PySide6.QtWidgets import QApplication; from buddy.widgets import sprite; a=QApplication([]); assert sprite('idle',0).scaled(192,192).save('build/buddy.ico')"
if ($LASTEXITCODE) { throw "Icon generation failed" }
& $python -m PyInstaller --noconfirm --onefile --windowed --name CodexBuddy --icon "$PWD\build\buddy.ico" --collect-submodules bleak.backends.winrt --collect-submodules winrt.windows --specpath build --distpath $OutputDirectory --workpath build\bundle `
    --add-data "$PWD\build\installer\esptool.exe:installer" `
    --add-data "$PWD\build\installer\esptool-LICENSE.txt:installer" `
    --add-data "$PWD\build\installer\CodexBuddy-C6-2.16-factory.bin:installer" codex_buddy.py
if ($LASTEXITCODE) { throw "Packaging failed" }
$exe = (Resolve-Path (Join-Path $OutputDirectory 'CodexBuddy.exe')).Path
$smoke = Start-Process -FilePath $exe -ArgumentList '--check-installer' -Wait -WindowStyle Hidden -PassThru
if ($smoke.ExitCode) { throw "Bundled installer self-test failed" }
