@echo off
setlocal
cd /d "%~dp0"
python -m pip wheel --no-deps . --wheel-dir dist
if errorlevel 1 (
    echo Building failed. Check your Python and Visual C++ Build Tools installation.
    exit /b 1
)
echo Wheel built in dist.
