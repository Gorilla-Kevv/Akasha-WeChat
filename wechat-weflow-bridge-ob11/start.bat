@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Akasha WeChat Bridge

echo.
echo  ==========================================
echo    Akasha WeChat Bridge - Launcher
echo  ==========================================
echo.

REM ---------- 1. Locate Python ----------
set "PYCMD="
where python >nul 2>nul && set "PYCMD=python"
if not defined PYCMD (
    where py >nul 2>nul && set "PYCMD=py -3"
)
if not defined PYCMD (
    echo  [ERROR] Python not found. Install Python 3.10+ and check "Add to PATH".
    echo.
    pause
    exit /b 1
)

REM ---------- 2. Version check ----------
%PYCMD% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo  [ERROR] Python 3.10+ required. If Python is already installed, disable the
    echo          Windows Store python.exe alias under Settings ^> Apps ^> App execution aliases.
    echo.
    pause
    exit /b 1
)

REM ---------- 3. config.json ----------
if not exist config.json (
    echo  [INFO] config.json not found, copied from config.example.json.
    copy /y config.example.json config.json >nul
    echo  [INFO] Edit config.json first, then run this script again.
    echo.
    start "" notepad config.json
    pause
    exit /b 1
)

REM ---------- 4. Dependencies ----------
%PYCMD% -c "import requests, websockets, uiautomation, pyperclip" >nul 2>nul
if errorlevel 1 (
    echo  [INFO] Installing dependencies...
    %PYCMD% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo  [ERROR] Dependency install failed.
        echo.
        pause
        exit /b 1
    )
)

REM ---------- 5. Preflight ----------
echo.
%PYCMD% preflight.py
if errorlevel 1 (
    echo.
    echo  [WARN] Preflight has issues; the bridge may not work correctly.
    echo.
)

REM ---------- 6. Launch ----------
echo  Starting bridge (press Ctrl+C to stop)...
echo.
%PYCMD% main.py

echo.
echo  Bridge exited.
pause
endlocal
