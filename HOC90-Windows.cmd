@echo off
setlocal
cd /d "%~dp0"
set "ENV_DIR=%LOCALAPPDATA%\HOC90\desktop-python-v1"
if not exist "%ENV_DIR%\Scripts\python.exe" (
    py -3.11 -m venv "%ENV_DIR%"
    if errorlevel 1 (
        echo Requires Python 3.11 for Windows. Download: https://www.python.org/downloads/windows/
        goto failed
    )
)
if not exist "%ENV_DIR%\hoc90-installed" (
    echo Installing HOC90 dependencies. This step needs internet access once.
    "%ENV_DIR%\Scripts\python.exe" -m pip install ".[pdf-native,google-drive]"
    if errorlevel 1 goto failed
    type nul > "%ENV_DIR%\hoc90-installed"
)
set "PYTHONPATH=%~dp0src"
"%ENV_DIR%\Scripts\python.exe" -m medical_learning_system.desktop.server
if errorlevel 1 goto failed
exit /b 0

:failed
echo HOC90 did not start. Read BAT-DAU.md or keep the error above.
pause
exit /b 1
