"""Shared configuration loading, categorization, password, and date helpers."""

import getpass
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from re import Pattern
from typing import Any

from finsight.paths import CONFIG_DIR, PROJECT_ROOT, resolve_config_path

DEFAULT_PAYMENT_PATTERNS: list[str] = [
    "CREDIT CARD PAYMENT",
    "NETBANKING TRANSFER",
    "AUTOPAY",
    "BBPS PAYMENT",
    "TELE TRANSFER CREDIT",
    "CC PAYMENT",
]

_ISO_DATE_FORMATS: list[str] = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
]

_GENERIC_MERCHANT_SUFFIX_RE: Pattern[str] = re.compile(
    r"\s+(?:VIA\s+SMARTBUY|SMARTBUY|PVT|LTD|PRIVATE|LIMITED|INDIA|COM|CO|GROUP|"
    r"GURGAON|GURUGRAM|HYDERABAD|NEW\s+DELHI|DELHI|MUMBAI|BANGALORE|BENGALURU|"
    r"CHENNAI|PUNE|KOLKATA|THANE|NOIDA)\b.*$",
    flags=re.IGNORECASE,
)


def parse_iso_date(value: Any) -> datetime:
    """Parses ISO date strings or returns datetime instances unchanged."""
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    for fmt in _ISO_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"Unsupported ISO date format: {value!r}")


def _deep_merge_categories(
    base: dict[str, list[str]],
    overrides: dict[str, list[str]],
) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    for category, patterns in base.items():
        if isinstance(patterns, list):
            seen = set()
            deduped: list[str] = []
            for p in patterns:
                key = str(p).upper()
                if key not in seen:
                    seen.add(key)
                    deduped.append(str(p))
            merged[category] = deduped

    for category, patterns in overrides.items():
        if not isinstance(patterns, list):
            continue
        existing = merged.setdefault(category, [])
        seen = {p.upper() for p in existing}
        for p in patterns:
            p_str = str(p)
            if p_str.upper() not in seen:
                seen.add(p_str.upper())
                existing.append(p_str)
    return merged


def load_categories(
    categories_path: str | None,
    local_override_path: str | None = None,
    raise_if_missing: bool = False,
) -> dict[str, list[str]]:
    """Loads category-to-keyword mappings and optionally deep-merges local overrides."""
    resolved = resolve_config_path(categories_path)
    base_data: dict[str, list[str]] = {}

    if resolved is None:
        if raise_if_missing:
            raise FileNotFoundError(f"Categories file not found: {categories_path}")
    else:
        try:
            with open(resolved, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                base_data = loaded
        except Exception as e:
            if raise_if_missing:
                raise
            print(f"Warning: Could not load categories from {resolved}: {e}", file=sys.stderr)

    override_file: str | None = None
    if local_override_path:
        if os.path.exists(local_override_path):
            override_file = local_override_path
    elif resolved:
        sibling = os.path.join(os.path.dirname(os.path.abspath(resolved)), "categories.local.json")
        if os.path.exists(sibling):
            override_file = sibling
        elif os.path.basename(resolved) == "categories.json":
            default_local = CONFIG_DIR / "categories.local.json"
            if default_local.exists():
                override_file = str(default_local)

    if override_file:
        try:
            with open(override_file, encoding="utf-8") as f:
                override_data = json.load(f)
            if isinstance(override_data, dict):
                return _deep_merge_categories(base_data, override_data)
        except Exception as e:
            print(f"Warning: Could not load local categories override from {override_file}: {e}", file=sys.stderr)

    return _deep_merge_categories(base_data, {})


def load_card_mappings(path: str | None) -> dict[str, str]:
    """Loads card/account custom names mappings from JSON."""
    resolved = resolve_config_path(path)
    if not resolved:
        return {}
    try:
        with open(resolved, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"Warning: Could not load cards mapping from {resolved}: {e}", file=sys.stderr)
        return {}


def load_budgets(path: str | None) -> dict[str, float]:
    """Loads monthly category budget limits from JSON, ignoring malformed or non-positive entries."""
    resolved = resolve_config_path(path)
    if not resolved:
        return {}
    try:
        with open(resolved, encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as e:
        print(f"Warning: Could not load budgets from {resolved}: {e}", file=sys.stderr)
        return {}

    if not isinstance(raw, dict):
        print(f"Warning: Budgets file {resolved} must be a JSON object mapping categories to amounts.", file=sys.stderr)
        return {}

    budgets: dict[str, float] = {}
    for category, limit in raw.items():
        if isinstance(limit, bool) or not isinstance(limit, (int, float)):
            print(f"Warning: Skipping non-numeric budget for '{category}': {limit!r}", file=sys.stderr)
            continue
        val = float(limit)
        if not math.isfinite(val) or val <= 0:
            print(f"Warning: Skipping non-positive budget for '{category}': {limit!r}", file=sys.stderr)
            continue
        budgets[str(category)] = val
    return budgets


def _pattern_matches(description: str, pattern: str) -> bool:
    clean_pat = pattern.strip()
    if not clean_pat:
        return False
    regex = re.compile(r"(?<!\w)" + re.escape(clean_pat) + r"(?!\w)", re.IGNORECASE)
    return regex.search(description) is not None


def is_bill_payment(description: str, payment_patterns: list[str] | None = None) -> bool:
    """Flags if a transaction description corresponds to a credit card bill repayment."""
    patterns = payment_patterns if payment_patterns is not None else DEFAULT_PAYMENT_PATTERNS
    return any(_pattern_matches(description, pattern) for pattern in patterns)


def categorize_transaction(description: str, categories: dict[str, list[str]]) -> str:
    """Assigns transaction category case-insensitively using word-boundary keyword definitions."""
    for category, patterns in categories.items():
        for pattern in patterns:
            if _pattern_matches(description, pattern):
                return category
    return "Uncategorized"


def get_clean_merchant(description: str, categories: dict[str, list[str]]) -> str:
    """Extracts a clean, human-friendly merchant name from raw transaction description."""
    for _category, patterns in categories.items():
        for pattern in patterns:
            if _pattern_matches(description, pattern):
                return pattern.title()

    clean = description
    clean = _GENERIC_MERCHANT_SUFFIX_RE.sub("", clean)
    clean = re.sub(r"\s+[\+\-]\s*\d+\s*$", "", clean)
    clean = re.sub(r"\s+[\+\-]\s*\d[\d,]*\s*$", "", clean)
    clean = re.sub(r"\d{5,}.*$", "", clean)
    clean = clean.strip()

    if len(clean) > 3:
        clean = clean.title()
    return clean if clean else description


def resolve_password(cli_password: str | None = "", prompt_password: bool = False) -> str:
    """Resolves PDF password safely: CLI arg > interactive getpass prompt > FINSIGHT_PDF_PASSWORD env var."""
    if cli_password:
        return cli_password
    if prompt_password:
        return getpass.getpass("Enter PDF statement password: ")
    return os.environ.get("FINSIGHT_PDF_PASSWORD", "")


_TRUTHY_VALUES = {"1", "true", "yes", "on"}
_ENV_KEY_RE: Pattern[str] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DOUBLE_QUOTE_UNESCAPES: dict[str, str] = {
    '"': '"',
    "\\": "\\",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def env_truthy(value: str | None) -> bool:
    """Returns True when an environment string represents an enabled boolean value."""
    return str(value or "").strip().lower() in _TRUTHY_VALUES


def parse_env_paths(value: str | None) -> list[str]:
    """Splits semicolon/newline separated directory entries, expands ~ and env vars, and deduplicates."""
    if not value:
        return []
    paths: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[;\r\n]+", str(value)):
        item = part.strip()
        if len(item) >= 2 and item[0] == item[-1] and item[0] in {"'", '"'}:
            item = item[1:-1].strip()
        if not item:
            continue
        expanded = os.path.expanduser(os.path.expandvars(item)).strip()
        if not expanded:
            continue
        if expanded not in seen:
            seen.add(expanded)
            paths.append(expanded)
    return paths


def resolve_dotenv_path(explicit_path: str | None = None) -> Path | None:
    """Resolves the .env file to load from an explicit path, CWD/.env, or repo root .env."""
    if explicit_path:
        return Path(os.path.expanduser(explicit_path))
    if env_truthy(os.environ.get("FINSIGHT_DISABLE_DOTENV")):
        return None
    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file():
        return cwd_env
    root_env = PROJECT_ROOT / ".env"
    if root_env.is_file():
        return root_env
    return None


def _parse_dotenv_value(raw_val: str) -> str:
    if raw_val.startswith('"'):
        chars: list[str] = []
        i = 1
        found_end = False
        while i < len(raw_val):
            ch = raw_val[i]
            if ch == "\\" and i + 1 < len(raw_val):
                nxt = raw_val[i + 1]
                if nxt in _DOUBLE_QUOTE_UNESCAPES:
                    chars.append(_DOUBLE_QUOTE_UNESCAPES[nxt])
                else:
                    chars.append(ch)
                    chars.append(nxt)
                i += 2
                continue
            if ch == '"':
                trailing = raw_val[i + 1 :].strip()
                if not trailing or trailing.startswith("#"):
                    found_end = True
                break
            chars.append(ch)
            i += 1
        if found_end:
            return "".join(chars)
        return raw_val

    if raw_val.startswith("'"):
        match = re.match(r"^'([^']*)'(?:\s*#.*)?$", raw_val)
        return match.group(1) if match else raw_val

    return re.sub(r"(?:^|\s+)#.*$", "", raw_val).strip()


def parse_dotenv_text(text: str) -> dict[str, str]:
    """Parses .env file content into a key/value dictionary."""
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^export\s+", "", line)
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not _ENV_KEY_RE.match(key):
            continue
        parsed[key] = _parse_dotenv_value(raw_val.strip())
    return parsed


def load_dotenv(path: str | Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Loads environment variables from a .env file without overriding existing non-empty vars."""
    explicit = str(path) if path is not None else None
    resolved = resolve_dotenv_path(explicit)
    if explicit is not None and (resolved is None or not resolved.is_file()):
        raise FileNotFoundError(f"Env file not found: {resolved}")
    if resolved is None or not resolved.is_file():
        return {}

    content = resolved.read_text(encoding="utf-8-sig")
    parsed = parse_dotenv_text(content)
    for key, val in parsed.items():
        if override or not os.environ.get(key):
            os.environ[key] = val
    return parsed
