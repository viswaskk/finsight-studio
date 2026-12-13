"""Shared parser protocol, context, date/amount helpers, and file discovery."""

import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from re import Pattern
from typing import Any, Protocol

from finsight.models import Transaction

DATE_FORMATS: list[str] = [
    "%d/%m/%Y| %H:%M",
    "%d/%m/%Y | %H:%M",
    "%d/%m/%Y %H:%M:%S",
]


@dataclass
class ParseContext:
    """Context passed to a statement parser for a single PDF statement."""

    path: str
    cardholder_name: str
    card_details: dict[str, Any]
    cards_mapping: dict[str, str] = field(default_factory=dict)
    debug: bool = False


class StatementParser(Protocol):
    """Interface implemented by each issuer-specific PDF statement parser."""

    name: str
    account_type: str

    def can_parse(self, first_page_text: str, filename: str, card_details: dict[str, Any]) -> bool: ...

    def parse(self, reader: Any, ctx: ParseContext) -> list[Transaction]: ...


def parse_transaction_date(s: str) -> datetime | None:
    """Attempts to parse a date string into a datetime object using known statement formats."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.strptime(s, "%d/%m/%Y")
    except ValueError:
        return None


def parse_amount(s: str, is_credit: bool) -> float | None:
    """Parses amount string to float, setting negative values for debits/spends."""
    clean = s.replace("₹", "").replace("\u20b9", "").replace(",", "").strip()
    if not clean:
        return None
    if clean.startswith("+"):
        is_credit = True
        num_str = clean[1:].strip()
    else:
        num_str = clean

    try:
        amt = float(num_str)
        return amt if is_credit else -amt
    except ValueError:
        return None


def parse_points(s: str) -> int | None:
    """Extracts reward points earned or reversed in a transaction."""
    clean = s.replace("+ ", "+").replace("- ", "-").strip()
    try:
        return int(clean)
    except ValueError:
        return None


def date_format_to_regex(date_format: str) -> Pattern[str]:
    """Translates datetime string format tokens to compiled regular expressions."""
    regex_str = (
        date_format.replace("%Y", r"\d{4}")
        .replace("%m", r"\d{2}")
        .replace("%d", r"\d{2}")
        .replace("%H", r"\d{2}")
        .replace("%M", r"\d{2}")
        .replace("%S", r"\d{2}")
        .replace("%z", r"[\+\-]\d{4}")
        .replace("%Z", r"[A-Z]{3}")
    )
    return re.compile(regex_str)


def extract_date_from_filename(filename: str, format_str: str, regex: Pattern[str]) -> date:
    """Attempts to extract a sorting date from a PDF filename using regex."""
    match = regex.search(filename)
    if match:
        try:
            return datetime.strptime(match.group(0), format_str).date()
        except ValueError:
            pass
    return datetime(1970, 1, 1).date()


def sort_files_by_date(files: list[str], date_format: str) -> None:
    """Sorts in-place a list of filepaths by the dates embedded in their filenames."""
    regex = date_format_to_regex(date_format)
    files.sort(key=lambda f: extract_date_from_filename(os.path.basename(f), date_format, regex))


def discover_pdf_files(directory: str, recursive: bool = True) -> list[str]:
    """Discovers PDF files under directory in deterministic sorted order."""
    pdf_files: list[str] = []
    if recursive:
        for root, _dirs, files in os.walk(directory):
            for name in files:
                if name.lower().endswith(".pdf"):
                    pdf_files.append(os.path.join(root, name))
    else:
        for entry in os.scandir(directory):
            if entry.is_file() and entry.name.lower().endswith(".pdf"):
                pdf_files.append(entry.path)
    pdf_files.sort()
    return pdf_files


def collect_pdf_files_from_dirs(
    directories: list[str],
    *,
    recursive: bool = True,
) -> list[str]:
    """Collects sorted PDF files across multiple directories, deduplicating paths while preserving order."""
    collected: list[str] = []
    seen: set[str] = set()
    for raw_dir in directories:
        expanded = os.path.expanduser(raw_dir)
        if not os.path.isdir(expanded):
            raise FileNotFoundError(f"Directory not found: {expanded}")
        for pdf_path in discover_pdf_files(expanded, recursive=recursive):
            norm_path = os.path.abspath(pdf_path)
            if norm_path not in seen:
                seen.add(norm_path)
                collected.append(pdf_path)
    return collected
