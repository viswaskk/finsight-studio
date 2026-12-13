"""Shared repository path resolution helpers for FinSight Studio."""

import os
from pathlib import Path

_REPO_CANDIDATE = Path(__file__).resolve().parent.parent.parent
PROJECT_ROOT: Path = _REPO_CANDIDATE if (_REPO_CANDIDATE / "templates").is_dir() else Path.cwd()
CONFIG_DIR: Path = PROJECT_ROOT / "config"
TEMPLATES_DIR: Path = PROJECT_ROOT / "templates"


def resolve_config_path(path: str | None) -> str | None:
    """Resolves a config file path directly, via CWD config/, or via repo config/."""
    if not path:
        return None
    if os.path.exists(path):
        return path
    cwd_fallback = Path.cwd() / "config" / os.path.basename(path)
    if cwd_fallback.exists():
        return str(cwd_fallback)
    fallback = CONFIG_DIR / os.path.basename(path)
    if fallback.exists():
        return str(fallback)
    return None
