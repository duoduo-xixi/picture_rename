@echo off
setlocal
title Picture Rename Tool

set "SCRIPT_DIR=%~dp0"
set "WORK_DIR=%CD%"

set "PYTHON_DIR=%SCRIPT_DIR%python-embed"
set "PYTHON_EXE=%PYTHON_DIR%\python.exe"

if exist "%PYTHON_EXE%" goto :run_script

where python >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_EXE=python"
    goto :run_script
)
where python3 >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_EXE=python3"
    goto :run_script
)

echo.
echo ================================================
echo   First run - Setting up Python...
echo ================================================
echo.

set "ARCH=amd64"
if "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH=arm64"
if "%PROCESSOR_ARCHITECTURE%"=="x86" if "%PROCESSOR_ARCHITEW6432%"=="" set "ARCH=win32"

set "PYTHON_VERSION=3.12.8"
set "PYTHON_ZIP=%TEMP%\python-embed.zip"
set "PYTHON_URL=https://www.python.org/ftp/python/%PYTHON_VERSION%/python-%PYTHON_VERSION%-embed-%ARCH%.zip"

echo [1/2] Downloading Python (%ARCH%, ~8MB)...
curl -L -o "%PYTHON_ZIP%" "%PYTHON_URL%" 2>nul
if %errorlevel% neq 0 (
    powershell -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%PYTHON_URL%' -OutFile '%PYTHON_ZIP%'" 2>nul
)
if %errorlevel% neq 0 (
    echo [ERROR] Failed to download Python. Check your network.
    pause
    exit /b 1
)

echo [2/2] Extracting...
mkdir "%PYTHON_DIR%" 2>nul
tar -xf "%PYTHON_ZIP%" -C "%PYTHON_DIR%" 2>nul
if %errorlevel% neq 0 (
    powershell -Command "Expand-Archive -Path '%PYTHON_ZIP%' -DestinationPath '%PYTHON_DIR%' -Force" 2>nul
)
del "%PYTHON_ZIP%" 2>nul

if not exist "%PYTHON_EXE%" (
    echo [ERROR] Python installation failed.
    pause
    exit /b 1
)
echo Done.
echo.

:run_script
echo.
echo Working directory: %WORK_DIR%
echo.

if not exist "%SCRIPT_DIR%\rename_by_date.py" (
    echo [ERROR] rename_by_date.py not found.
    echo Please place the .py file in the same folder as this .bat file.
    pause
    exit /b 1
)

"%PYTHON_EXE%" "%SCRIPT_DIR%\rename_by_date.py" "%WORK_DIR%"
set ERR=%errorlevel%
if %ERR% neq 0 (
    echo.
    echo [ERROR] Script exited with code %ERR%.
)
pause
