@echo off
setlocal
cd /d "%~dp0.."
if not exist build mkdir build
python firmware\artwork.py || exit /b 1
where cl >nul 2>nul || call "%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
cl /nologo /std:c++17 /EHsc /I firmware\.pio\art /Fo:build\screen.obj /Fe:build\screen.exe tests\screen.cpp || exit /b 1
build\screen.exe %*
