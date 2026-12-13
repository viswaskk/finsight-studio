#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV_DIR="${FINSIGHT_VENV_DIR:-.venv}"
INSTALL_AI=0
INSTALL_DEV=0
FORCE_REINSTALL=0
FORWARD_ARGS=()

show_help() {
    cat <<'EOF'
FinSight Studio Launcher (macOS / Linux)

Usage:
  ./start.sh [launcher options] [finsight-dashboard options]

Launcher options:
  --ai          Install optional Gemini AI dependencies (.[ai]) and re-sync env
  --dev         Install development/test dependencies (.[dev]) and re-sync env
  --reinstall   Force editable re-install of FinSight Studio inside the venv
  -h, --help    Show this launcher help message and exit

Common examples:
  ./start.sh
      Creates .venv on first run, installs core dependencies, and launches
      your configured .env statements (or demo data if .env is not configured).

  ./start.sh --demo
      Always launch with the bundled demo dataset even if .env is configured.

  ./start.sh --dir ~/Statements --name "YOUR NAME" --prompt-password
      Forward statement arguments directly to finsight-dashboard.

Tip: Copy .env.example to .env to configure FINSIGHT_STATEMENTS_DIR or
     FINSIGHT_STATEMENTS_DIRS (semicolon-separated) for one-command launches.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --ai)
            INSTALL_AI=1
            FORCE_REINSTALL=1
            shift
            ;;
        --dev)
            INSTALL_DEV=1
            FORCE_REINSTALL=1
            shift
            ;;
        --reinstall)
            FORCE_REINSTALL=1
            shift
            ;;
        -h|--help)
            show_help
            exit 0
            ;;
        *)
            FORWARD_ARGS+=("$1")
            shift
            ;;
    esac
done

PYTHON_BIN=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    fi
done

if [[ -z "$PYTHON_BIN" ]]; then
    echo "Error: Python 3.10 or newer is required." >&2
    if [[ "$(uname -s)" == "Darwin" ]]; then
        echo "Install it on macOS via Homebrew ('brew install python@3.12') or https://www.python.org/downloads/." >&2
    else
        echo "Install Python 3.10+ using your system package manager or pyenv." >&2
    fi
    exit 1
fi

VENV_CREATED=0
if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating virtual environment in $VENV_DIR..."
    "$PYTHON_BIN" -m venv "$VENV_DIR"
    VENV_CREATED=1
fi

VENV_PYTHON="$VENV_DIR/bin/python"
if [[ ! -x "$VENV_PYTHON" ]]; then
    VENV_PYTHON="$VENV_DIR/bin/python3"
fi
DASHBOARD_EXE="$VENV_DIR/bin/finsight-dashboard"

if [[ "$VENV_CREATED" -eq 1 && "$INSTALL_AI" -eq 0 && -f ".env" ]]; then
    if PYTHONPATH="$SCRIPT_DIR/src${PYTHONPATH:+:$PYTHONPATH}" "$VENV_PYTHON" -c '
import os
from finsight.config import env_truthy, load_dotenv

data = load_dotenv(".env")
has_key = bool((data.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY", "")).strip())
want_ai = env_truthy(data.get("FINSIGHT_INSTALL_AI") or os.environ.get("FINSIGHT_INSTALL_AI"))
raise SystemExit(0 if (has_key or want_ai) else 1)
' >/dev/null 2>&1; then
        INSTALL_AI=1
    fi
fi

INSTALL_SPEC="."
if [[ "$INSTALL_AI" -eq 1 && "$INSTALL_DEV" -eq 1 ]]; then
    INSTALL_SPEC=".[ai,dev]"
elif [[ "$INSTALL_AI" -eq 1 ]]; then
    INSTALL_SPEC=".[ai]"
elif [[ "$INSTALL_DEV" -eq 1 ]]; then
    INSTALL_SPEC=".[dev]"
fi

if [[ "$VENV_CREATED" -eq 1 || "$FORCE_REINSTALL" -eq 1 || ! -x "$DASHBOARD_EXE" ]]; then
    echo "Installing FinSight Studio ($INSTALL_SPEC) into $VENV_DIR..."
    "$VENV_PYTHON" -m pip install -e "$INSTALL_SPEC"
fi

exec "$DASHBOARD_EXE" --demo-if-unconfigured ${FORWARD_ARGS[@]+"${FORWARD_ARGS[@]}"}
