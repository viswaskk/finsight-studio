"""Shared repository path resolution helpers for FinSight Studio."""

import os
from pathlib import Path

_REPO_CANDIDATE = Path(__file__).resolve().parent.parent.parent
PROJECT_ROOT: Path = _REPO_CANDIDATE if (_REPO_CANDIDATE / "templates").is_dir() else Path.cwd()
CONFIG_DIR: Path = PROJECT_ROOT / "config"
TEMPLATES_DIR: Path = PROJECT_ROOT / "templates"


def resolve_config_path(path: str | None) -> str | None:
    """Resolves a config file path directly or via the repository config/ directory."""
    if not path:
        return None
    if os.path.exists(path):
        return path
    fallback = CONFIG_DIR / os.path.basename(path)
    if fallback.exists():
        return str(fallback)
    return None
