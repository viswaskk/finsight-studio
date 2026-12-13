$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

$VenvDir = if ($env:FINSIGHT_VENV_DIR) { $env:FINSIGHT_VENV_DIR } else { ".venv" }
$InstallAi = $false
$InstallDev = $false
$ForceReinstall = $false
$ForwardArgs = @()

function Show-Help {
    Write-Host @"
FinSight Studio Launcher (Windows PowerShell)

Usage:
  .\start.ps1 [launcher options] [finsight-dashboard options]

Launcher options:
  --ai          Install optional Gemini AI dependencies (.[ai]) and re-sync env
  --dev         Install development/test dependencies (.[dev]) and re-sync env
  --reinstall   Force editable re-install of FinSight Studio inside the venv
  -h, --help    Show this launcher help message and exit

Common examples:
  .\start.ps1
      Creates .venv on first run, installs core dependencies, and launches
      your configured .env statements (or demo data if .env is not configured).

  .\start.ps1 --demo
      Always launch with the bundled demo dataset even if .env is configured.

  .\start.ps1 --dir "C:\Statements" --name "YOUR NAME" --prompt-password
      Forward statement arguments directly to finsight-dashboard.

Tip: Copy .env.example to .env to configure FINSIGHT_STATEMENTS_DIR or
     FINSIGHT_STATEMENTS_DIRS (semicolon-separated) for one-command launches.
"@
}

foreach ($arg in $args) {
    switch -Exact ($arg) {
        "--ai" { $InstallAi = $true; $ForceReinstall = $true }
        "--dev" { $InstallDev = $true; $ForceReinstall = $true }
        "--reinstall" { $ForceReinstall = $true }
        "--help" { Show-Help; exit 0 }
        "-h" { Show-Help; exit 0 }
        default { $ForwardArgs += $arg }
    }
}

$PythonExe = $null
$PythonPrefix = @()

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" *> $null
    if ($LASTEXITCODE -eq 0) {
        $PythonExe = "py"
        $PythonPrefix = @("-3")
    }
}

if (-not $PythonExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    & python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" *> $null
    if ($LASTEXITCODE -eq 0) {
        $PythonExe = "python"
        $PythonPrefix = @()
    }
}

if (-not $PythonExe) {
    Write-Error "Python 3.10 or newer is required. Install it from https://www.python.org/downloads/ or run 'winget install Python.Python.3.12'."
    exit 1
}

$VenvCreated = $false
if (-not (Test-Path $VenvDir)) {
    Write-Host "Creating virtual environment in $VenvDir..."
    & $PythonExe @PythonPrefix -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $VenvCreated = $true
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$DashboardExe = Join-Path $VenvDir "Scripts\finsight-dashboard.exe"

if ($VenvCreated -and (-not $InstallAi) -and (Test-Path ".env")) {
    $PrevPyPath = $env:PYTHONPATH
    $SrcDir = Join-Path $ScriptDir "src"
    $env:PYTHONPATH = if ($PrevPyPath) { "$SrcDir;$PrevPyPath" } else { $SrcDir }
    try {
        $CheckCode = @'
import os
from finsight.config import env_truthy, load_dotenv

data = load_dotenv(".env")
has_key = bool((data.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY", "")).strip())
want_ai = env_truthy(data.get("FINSIGHT_INSTALL_AI") or os.environ.get("FINSIGHT_INSTALL_AI"))
raise SystemExit(0 if (has_key or want_ai) else 1)
'@
        & $VenvPython -c $CheckCode *> $null
        if ($LASTEXITCODE -eq 0) {
            $InstallAi = $true
        }
    } finally {
        $env:PYTHONPATH = $PrevPyPath
    }
}

$InstallSpec = "."
if ($InstallAi -and $InstallDev) {
    $InstallSpec = ".[ai,dev]"
} elseif ($InstallAi) {
    $InstallSpec = ".[ai]"
} elseif ($InstallDev) {
    $InstallSpec = ".[dev]"
}

if ($VenvCreated -or $ForceReinstall -or (-not (Test-Path $DashboardExe))) {
    Write-Host "Installing FinSight Studio ($InstallSpec) into $VenvDir..."
    & $VenvPython -m pip install -e $InstallSpec
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& $DashboardExe "--demo-if-unconfigured" @ForwardArgs
exit $LASTEXITCODE
