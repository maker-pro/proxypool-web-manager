@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

echo.
echo ========================================
echo  ProxyPool Web Manager - Windows Runner
echo ========================================
echo.

set "PYTHON_CMD="
set "PYTHON_ARGS="
set "PIP_CMD="

where python >nul 2>nul
if %errorlevel%==0 (
    call python --version >nul 2>nul
    if !errorlevel!==0 (
        for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_CMD=%%P"
        if not defined PYTHON_CMD set "PYTHON_CMD=python"
    )
)

if not defined PYTHON_CMD (
    where py >nul 2>nul
    if !errorlevel!==0 (
        call py -3 --version >nul 2>nul
        if !errorlevel!==0 (
            for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_CMD=%%P"
            if not defined PYTHON_CMD (
                set "PYTHON_CMD=py"
                set "PYTHON_ARGS=-3"
            )
        )
    )
)

if not defined PYTHON_CMD (
    echo [ERROR] Python was not found in PATH.
    echo Please install Python 3.10+ and make sure python is available globally.
    echo.
    pause
    exit /b 1
)

where pip >nul 2>nul
if %errorlevel%==0 (
    call pip --version >nul 2>nul
    if !errorlevel!==0 set "PIP_CMD=pip"
)

echo [1/5] Python detected:
call "%PYTHON_CMD%" %PYTHON_ARGS% --version
echo.

echo [2/5] pip detected:
if defined PIP_CMD (
    call %PIP_CMD% --version
) else (
    echo Global pip command was not found. Will use: python -m pip
    call "%PYTHON_CMD%" %PYTHON_ARGS% -m pip --version >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] pip was not found for this Python installation.
        echo Please install or repair pip, then run this file again.
        echo.
        pause
        exit /b 1
    )
)
echo.

if not exist requirements.txt (
    echo [ERROR] requirements.txt was not found.
    echo Please run this file from the project root directory.
    echo.
    pause
    exit /b 1
)

echo [3/5] Installing dependencies with global Python/pip...
call "%PYTHON_CMD%" %PYTHON_ARGS% -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [WARN] Dependency installation failed with python -m pip.
    if defined PIP_CMD (
        echo Retrying with global pip command...
        call %PIP_CMD% install -r requirements.txt
    )
)
if errorlevel 1 (
    echo.
    echo [WARN] Dependency installation failed with default PyPI. Retrying with Tsinghua mirror...
    call "%PYTHON_CMD%" %PYTHON_ARGS% -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
)
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to install dependencies.
    echo If you are behind a proxy, configure proxy first, for example:
    echo   set HTTPS_PROXY=http://127.0.0.1:7890
    echo   set HTTP_PROXY=http://127.0.0.1:7890
    echo Then run this bat file again.
    echo.
    pause
    exit /b 1
)
echo.

echo [4/5] Preparing data directory...
if not exist data mkdir data
set "PROXYPOOL_DB=%CD%\data\proxypool.sqlite3"
echo Database: %PROXYPOOL_DB%
echo.

echo [5/5] Starting server...
echo.
echo Web UI:       http://127.0.0.1:8080
echo Clash Sub:    http://127.0.0.1:8080/sub/clash
echo Proxy API:    http://127.0.0.1:8080/api/proxies
echo.
echo Press Ctrl+C to stop the server.
echo.

call "%PYTHON_CMD%" %PYTHON_ARGS% -m uvicorn app.main:app --host 0.0.0.0 --port 8080

echo.
echo Server stopped.
pause
