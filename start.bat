@echo off
setlocal DisableDelayedExpansion

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%" || exit /b 1

if defined FINSIGHT_VENV_DIR (
    set "VENV_DIR=%FINSIGHT_VENV_DIR%"
) else (
    set "VENV_DIR=.venv"
)

set "INSTALL_AI=0"
set "INSTALL_DEV=0"
set "FORCE_REINSTALL=0"
set "FORWARD_ARGS="

:parse_args
if "%~1"=="" goto :args_done
if /I "%~1"=="--ai" (
    set "INSTALL_AI=1"
    set "FORCE_REINSTALL=1"
    shift
    goto :parse_args
)
if /I "%~1"=="--dev" (
    set "INSTALL_DEV=1"
    set "FORCE_REINSTALL=1"
    shift
    goto :parse_args
)
if /I "%~1"=="--reinstall" (
    set "FORCE_REINSTALL=1"
    shift
    goto :parse_args
)
if /I "%~1"=="--help" goto :show_help
if /I "%~1"=="-h" goto :show_help
set FORWARD_ARGS=%FORWARD_ARGS% %1
shift
goto :parse_args

:show_help
echo FinSight Studio Launcher (Windows CMD)
echo.
echo Usage:
echo   start.bat [launcher options] [finsight-dashboard options]
echo.
echo Launcher options:
echo   --ai          Install optional Gemini AI dependencies (.[ai]) and re-sync env
echo   --dev         Install development/test dependencies (.[dev]) and re-sync env
echo   --reinstall   Force editable re-install of FinSight Studio inside the venv
echo   -h, --help    Show this launcher help message and exit
echo.
echo Common examples:
echo   start.bat
echo       Creates .venv on first run, installs core dependencies, and launches
echo       your configured .env statements (or demo data if .env is not configured).
echo.
echo   start.bat --demo
echo       Always launch with the bundled demo dataset even if .env is configured.
echo.
echo   start.bat --dir "C:\Statements" --name "YOUR NAME" --prompt-password
echo       Forward statement arguments directly to finsight-dashboard.
echo.
echo Tip: Copy .env.example to .env to configure FINSIGHT_STATEMENTS_DIR or
echo      FINSIGHT_STATEMENTS_DIRS (semicolon-separated) for one-command launches.
exit /b 0

:args_done
set "PY_CMD="
where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if %ERRORLEVEL%==0 set "PY_CMD=py -3"
)

if not defined PY_CMD (
    where python >nul 2>nul
    if %ERRORLEVEL%==0 (
        python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
        if %ERRORLEVEL%==0 set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    echo Error: Python 3.10 or newer is required. >&2
    echo Install it from https://www.python.org/downloads/ or run "winget install Python.Python.3.12". >&2
    exit /b 1
)

set "VENV_CREATED=0"
if not exist "%VENV_DIR%" (
    echo Creating virtual environment in %VENV_DIR%...
    %PY_CMD% -m venv "%VENV_DIR%" || exit /b 1
    set "VENV_CREATED=1"
)

set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "DASHBOARD_EXE=%VENV_DIR%\Scripts\finsight-dashboard.exe"

if "%VENV_CREATED%"=="1" if "%INSTALL_AI%"=="0" if exist ".env" (
    setlocal
    if defined PYTHONPATH (
        set "PYTHONPATH=%SCRIPT_DIR%src;%PYTHONPATH%"
    ) else (
        set "PYTHONPATH=%SCRIPT_DIR%src"
    )
    "%VENV_PYTHON%" -c "import os; from finsight.config import env_truthy, load_dotenv; d = load_dotenv('.env'); k = (d.get('GEMINI_API_KEY') or os.environ.get('GEMINI_API_KEY', '')).strip(); a = env_truthy(d.get('FINSIGHT_INSTALL_AI') or os.environ.get('FINSIGHT_INSTALL_AI')); raise SystemExit(0 if (k or a) else 1)" >nul 2>nul
    if %ERRORLEVEL%==0 (
        endlocal
        set "INSTALL_AI=1"
    ) else (
        endlocal
    )
)

set "INSTALL_SPEC=."
if "%INSTALL_AI%"=="1" if "%INSTALL_DEV%"=="1" (
    set "INSTALL_SPEC=.[ai,dev]"
) else if "%INSTALL_AI%"=="1" (
    set "INSTALL_SPEC=.[ai]"
) else if "%INSTALL_DEV%"=="1" (
    set "INSTALL_SPEC=.[dev]"
)

set "NEEDS_INSTALL=0"
if "%VENV_CREATED%"=="1" set "NEEDS_INSTALL=1"
if "%FORCE_REINSTALL%"=="1" set "NEEDS_INSTALL=1"
if not exist "%DASHBOARD_EXE%" set "NEEDS_INSTALL=1"

if "%NEEDS_INSTALL%"=="1" (
    echo Installing FinSight Studio (%INSTALL_SPEC%) into %VENV_DIR%...
    "%VENV_PYTHON%" -m pip install -e "%INSTALL_SPEC%" || exit /b 1
)

"%DASHBOARD_EXE%" --demo-if-unconfigured%FORWARD_ARGS%
exit /b %ERRORLEVEL%
