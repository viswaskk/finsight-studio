"""Zero-dependency CSV importer supporting FinSight CSV and bank portal exports."""

import csv
import os
import re
import sys
from datetime import datetime
from typing import Any

_CSV_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%d/%m/%y",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d-%m-%Y",
    "%d-%m-%y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%b-%y",
    "%d %b %y",
    "%d/%b/%Y",
)

_PRIMARY_DATE_ALIASES = ("transaction date", "txn date", "date", "posting date")
_SECONDARY_DATE_ALIASES = ("value date", "value dt")
_DESCRIPTION_ALIASES = (
    "description",
    "narration",
    "particulars",
    "transaction remarks",
    "remarks",
    "details",
)
_AMOUNT_ALIASES = ("amount", "txn amount", "transaction amount")
_DEBIT_ALIASES = (
    "withdrawal amt.",
    "withdrawal amt",
    "withdrawal amount",
    "withdrawal (dr)",
    "withdrawal",
    "debit amount",
    "debit",
    "dr",
)
_CREDIT_ALIASES = (
    "deposit amt.",
    "deposit amt",
    "deposit amount",
    "deposit (cr)",
    "deposit",
    "credit amount",
    "credit",
    "cr",
)
_POINTS_ALIASES = ("points", "reward points", "rewards")
_CARD_ALIASES = ("card", "account", "account name", "card name", "account no")
_TYPE_ALIASES = ("type", "cr/dr", "dr/cr", "transaction type")


def _normalize_header(col: str) -> str:
    cleaned = re.sub(r"\s+", " ", col.strip().lower())
    cleaned = cleaned.rstrip(":").strip()
    return cleaned


def _strip_currency_suffix(col: str) -> str:
    return re.sub(r"\s*\((?:inr|rs\.?|usd)\)\s*$", "", col, flags=re.IGNORECASE).strip()


def _match_column(norm_headers: list[str], aliases: tuple[str, ...]) -> int | None:
    for alias in aliases:
        for idx, hdr in enumerate(norm_headers):
            if hdr == alias or _strip_currency_suffix(hdr) == alias:
                return idx
    return None


def _parse_csv_date(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    for fmt in _CSV_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _parse_csv_number(raw: str | None) -> tuple[float | None, str | None]:
    if raw is None:
        return None, None
    text = raw.strip()
    if not text or text in ("-", "--", "NA", "N/A"):
        return None, None

    marker: str | None = None
    upper = text.upper()
    if upper.endswith(" CR"):
        marker = "CR"
        text = text[:-3].strip()
    elif upper.endswith(" DR"):
        marker = "DR"
        text = text[:-3].strip()
    elif upper.endswith("CR") and len(text) > 2 and text[-3].isdigit():
        marker = "CR"
        text = text[:-2].strip()
    elif upper.endswith("DR") and len(text) > 2 and text[-3].isdigit():
        marker = "DR"
        text = text[:-2].strip()

    text = text.replace("₹", "").replace("\u20b9", "").replace(",", "").replace(" ", "")
    try:
        return float(text), marker
    except ValueError:
        return None, None


def _infer_account_type(
    card_name: str,
    used_debit_credit_cols: bool,
    default_account_type: str | None,
) -> str:
    if default_account_type in ("credit", "bank"):
        return default_account_type
    if used_debit_credit_cols:
        return "bank"
    lower = card_name.lower()
    if any(tok in lower for tok in ("sbi", "savings", "account", "bank")):
        return "bank"
    return "credit"


def load_transactions_from_csv(
    path: str,
    default_card: str | None = None,
    default_account_type: str | None = None,
) -> list[dict[str, Any]]:
    """
    Loads transactions from a FinSight CSV or standard Indian bank/card portal CSV export.
    Skips portal preamble rows, handles UTF-8 BOM, comma amounts, and Indian date formats.
    """
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))

    header_idx: int | None = None
    col_map: dict[str, int | None] = {}

    for idx, row in enumerate(rows):
        if not any(cell.strip() for cell in row):
            continue
        norm = [_normalize_header(cell) for cell in row]
        date_col = _match_column(norm, _PRIMARY_DATE_ALIASES)
        if date_col is None:
            date_col = _match_column(norm, _SECONDARY_DATE_ALIASES)
        desc_col = _match_column(norm, _DESCRIPTION_ALIASES)
        amt_col = _match_column(norm, _AMOUNT_ALIASES)
        debit_col = _match_column(norm, _DEBIT_ALIASES)
        credit_col = _match_column(norm, _CREDIT_ALIASES)

        if date_col is not None and desc_col is not None and (
            amt_col is not None or debit_col is not None or credit_col is not None
        ):
            header_idx = idx
            col_map = {
                "date": date_col,
                "desc": desc_col,
                "amount": amt_col,
                "debit": debit_col,
                "credit": credit_col,
                "points": _match_column(norm, _POINTS_ALIASES),
                "card": _match_column(norm, _CARD_ALIASES),
                "type": _match_column(norm, _TYPE_ALIASES),
            }
            break

    if header_idx is None:
        raise ValueError(f"Could not find a recognized transaction CSV header row in {path}")

    used_debit_credit_cols = col_map["amount"] is None and (
        col_map["debit"] is not None or col_map["credit"] is not None
    )
    fallback_card = default_card or os.path.splitext(os.path.basename(path))[0]
    transactions: list[dict[str, Any]] = []

    def _cell(row: list[str], key: str) -> str:
        col_idx = col_map.get(key)
        if col_idx is None or col_idx >= len(row):
            return ""
        return row[col_idx].strip()

    for line_no, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
        if not any(cell.strip() for cell in row):
            continue

        date_str = _cell(row, "date")
        date_obj = _parse_csv_date(date_str)
        if date_obj is None:
            continue

        desc = _cell(row, "desc")
        if not desc:
            continue

        amount: float | None = None
        if col_map["amount"] is not None:
            val, marker = _parse_csv_number(_cell(row, "amount"))
            if val is not None:
                type_val = _cell(row, "type").upper()
                if marker == "CR" or type_val in ("CR", "CREDIT"):
                    amount = abs(val)
                elif marker == "DR" or type_val in ("DR", "DEBIT"):
                    amount = -abs(val)
                else:
                    amount = val
        else:
            debit_val, _ = _parse_csv_number(_cell(row, "debit"))
            credit_val, _ = _parse_csv_number(_cell(row, "credit"))
            if credit_val is not None and credit_val > 0:
                amount = abs(credit_val)
            elif debit_val is not None and abs(debit_val) > 0:
                amount = -abs(debit_val)
            elif credit_val == 0.0 or debit_val == 0.0:
                amount = 0.0

        if amount is None:
            print(f"Warning: Skipping CSV line {line_no} with unparseable amount.", file=sys.stderr)
            continue

        points_raw = _cell(row, "points")
        try:
            points = int(float(points_raw.replace(",", ""))) if points_raw else 0
        except ValueError:
            points = 0

        row_card = _cell(row, "card")
        card_name = row_card or fallback_card
        account_type = _infer_account_type(card_name, used_debit_credit_cols, default_account_type)

        transactions.append(
            {
                "date": date_obj,
                "description": desc,
                "points": points,
                "amount": amount,
                "card": card_name,
                "account_type": account_type,
            }
        )

    return transactions
