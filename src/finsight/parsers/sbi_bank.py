"""State Bank of India (SBI) savings account PDF statement parser (Formats A and B)."""

import re
import sys
from datetime import datetime
from typing import Any

from finsight.models import Transaction
from finsight.parsers.base import ParseContext

_DATE_RE_SBI_A = re.compile(r"^\d{2}-\d{2}-\d{2}$")
_DOUBLE_DATE_RE = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})(?:\s+(.*))?$")
_AMOUNT_LINE_RE = re.compile(r"^(\S+)\s+(\S+)\s+(\S+)\s+([\d,]+\.\d{2})$")
_ACCOUNT_INLINE_RE = re.compile(
    r"(?:Account\s*Number|A/c\s*No\.?)\s*:?\s*([0-9X\*]{8,20})",
    re.IGNORECASE,
)
_ACCOUNT_TOKEN_RE = re.compile(r"[0-9X\*]{8,20}")


def resolve_sbi_card_name(acc_num: str, cards_mapping: dict[str, str] | None = None) -> str:
    """Resolves a custom name override for an SBI account number."""
    last_4 = acc_num[-4:] if len(acc_num) >= 4 else acc_num
    card_name = None
    if cards_mapping:
        if acc_num in cards_mapping:
            card_name = cards_mapping[acc_num]
        elif last_4 in cards_mapping:
            card_name = cards_mapping[last_4]
    if not card_name:
        card_name = f"SBI Savings A/C (*{last_4})"
    return card_name


def parse_sbi_monthly_statements(
    reader: Any,
    cards_mapping: dict[str, str] | None = None,
    debug: bool = False,
) -> list[Transaction]:
    """Parses SBI Format A statements (standard monthly statements)."""
    transactions: list[Transaction] = []
    current_account = "SBI Account"

    for page_idx, page in enumerate(reader.pages):
        text = page.extract_text()
        lines = text.split("\n")

        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue

            if line == "TRANSACTION DETAILS":
                if i + 2 < len(lines) and lines[i + 1].strip() == "SAVING ACCOUNT":
                    acc_num = lines[i + 2].strip()
                    current_account = resolve_sbi_card_name(acc_num, cards_mapping)
                    if debug:
                        print(f"Found SBI account section: {current_account} on Page {page_idx + 1}", file=sys.stderr)
                    i += 3
                    continue

            parts = line.split(None, 1)
            if parts and len(parts) == 2:
                date_part, rest = parts
                if _DATE_RE_SBI_A.match(date_part):
                    sub_parts = rest.rsplit(None, 3)
                    if len(sub_parts) == 4:
                        desc_part, credit_str, debit_str, _balance_str = sub_parts
                        try:
                            credit_val = float(credit_str.replace(",", "")) if credit_str != "0" else 0.0
                            debit_val = float(debit_str.replace(",", "")) if debit_str != "0" else 0.0
                            amount = credit_val if credit_val > 0 else -debit_val
                            dt = datetime.strptime(date_part, "%d-%m-%y")
                            tx = Transaction(
                                date=dt,
                                description=desc_part,
                                points=0,
                                amount=amount,
                                card=current_account,
                                account_type="bank",
                            )
                            transactions.append(tx)
                            if debug:
                                print(f"SBI Parsed: {tx}", file=sys.stderr)
                        except ValueError as ve:
                            if debug:
                                print(
                                    f"Failed to parse SBI amounts/date on line: {line}. Err: {ve}",
                                    file=sys.stderr,
                                )
            i += 1
    return transactions


def _detect_format_b_account(reader: Any, cards_mapping: dict[str, str] | None, debug: bool) -> str:
    for page in reader.pages:
        lines = page.extract_text().split("\n")
        for idx, raw_line in enumerate(lines):
            line = raw_line.strip()
            inline_match = _ACCOUNT_INLINE_RE.search(line)
            if inline_match:
                acc_num = inline_match.group(1)
                resolved = resolve_sbi_card_name(acc_num, cards_mapping)
                if debug:
                    print(f"Found SBI account (inline): {resolved}", file=sys.stderr)
                return resolved

            if ":Account Number" in line or "Account Number" in line:
                for offset in range(1, 16):
                    if idx + offset >= len(lines):
                        break
                    candidate = lines[idx + offset].strip()
                    if _ACCOUNT_TOKEN_RE.fullmatch(candidate) and any(ch.isdigit() for ch in candidate):
                        resolved = resolve_sbi_card_name(candidate, cards_mapping)
                        if debug:
                            print(f"Found SBI account (block): {resolved}", file=sys.stderr)
                        return resolved
    return "SBI Account"


def _is_format_b_header_or_footer(line: str) -> bool:
    return (
        "STATEMENT OF ACCOUNT" in line
        or "State Bank of India" in line
        or "Page no." in line
        or "Statement Summary" in line
    )


def parse_sbi_custom_statements(
    reader: Any,
    cards_mapping: dict[str, str] | None = None,
    debug: bool = False,
) -> list[Transaction]:
    """Parses SBI Format B statements (custom date-range statement downloads)."""
    transactions: list[Transaction] = []
    current_account = _detect_format_b_account(reader, cards_mapping, debug)

    active_tx: Transaction | None = None
    active_has_amount = False
    desc_parts: list[str] = []

    def _flush_active() -> None:
        nonlocal active_tx, active_has_amount
        if active_tx is None:
            return
        if active_has_amount:
            active_tx.description = " ".join(desc_parts).strip()
            active_tx.account_type = "bank"
            transactions.append(active_tx)
        elif debug:
            print(
                f"Warning: Dropping incomplete SBI Format B row without amount: {desc_parts}",
                file=sys.stderr,
            )
        active_tx = None
        active_has_amount = False
        desc_parts.clear()

    for page in reader.pages:
        lines = page.extract_text().split("\n")
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue

            if _is_format_b_header_or_footer(line):
                i += 1
                continue

            double_date_match = _DOUBLE_DATE_RE.match(line)
            if double_date_match:
                _flush_active()

                date_str = double_date_match.group(1)
                dt = datetime.strptime(date_str, "%d/%m/%Y")
                rest = double_date_match.group(3)

                active_tx = Transaction(date=dt, card=current_account, points=0, account_type="bank")
                active_has_amount = False
                desc_parts.clear()

                if rest:
                    sub_parts = rest.rsplit(None, 4)
                    if len(sub_parts) == 5 and _AMOUNT_LINE_RE.match(" ".join(sub_parts[1:])):
                        desc_part = sub_parts[0]
                        _cheque, debit_str, credit_str, _balance_str = sub_parts[1:]
                        try:
                            credit_val = float(credit_str.replace(",", "")) if credit_str != "-" else 0.0
                            debit_val = float(debit_str.replace(",", "")) if debit_str != "-" else 0.0
                            active_tx.amount = credit_val if credit_val > 0 else -debit_val
                            active_has_amount = True
                            desc_parts.append(desc_part)
                            if debug:
                                print(f"SBI Parsed (Single Line): {active_tx}", file=sys.stderr)
                        except ValueError:
                            desc_parts.append(rest)
                    else:
                        desc_parts.append(rest)
                i += 1
                continue

            if active_tx:
                amount_match = _AMOUNT_LINE_RE.match(line)
                if amount_match and not active_has_amount:
                    _cheque, debit_str, credit_str, _balance_str = amount_match.groups()
                    if (debit_str == "-" or "." in debit_str) and (credit_str == "-" or "." in credit_str):
                        try:
                            credit_val = float(credit_str.replace(",", "")) if credit_str != "-" else 0.0
                            debit_val = float(debit_str.replace(",", "")) if debit_str != "-" else 0.0
                            active_tx.amount = credit_val if credit_val > 0 else -debit_val
                            active_has_amount = True
                            if debug:
                                print(f"SBI Parsed (Multi Line): {active_tx}", file=sys.stderr)
                        except ValueError:
                            desc_parts.append(line)
                    else:
                        desc_parts.append(line)
                elif not active_has_amount:
                    desc_parts.append(line)
            i += 1

    _flush_active()
    return transactions


def parse_sbi(
    reader: Any,
    cards_mapping: dict[str, str] | None = None,
    debug: bool = False,
) -> list[Transaction]:
    """Orchestrates and auto-detects which SBI parser to run on the statement."""
    first_page_text = reader.pages[0].extract_text() if len(reader.pages) > 0 else ""
    is_format_b = "relationship summary" in first_page_text.lower() or "cif number" in first_page_text.lower()

    if is_format_b:
        if debug:
            print("Detected SBI Custom Statement format (Format B)", file=sys.stderr)
        return parse_sbi_custom_statements(reader, cards_mapping=cards_mapping, debug=debug)
    if debug:
        print("Detected SBI Monthly Statement format (Format A)", file=sys.stderr)
    return parse_sbi_monthly_statements(reader, cards_mapping=cards_mapping, debug=debug)


class SbiBankParser:
    """StatementParser implementation for SBI savings account PDF statements."""

    name = "sbi_bank"
    account_type = "bank"

    def can_parse(self, first_page_text: str, filename: str, card_details: dict[str, Any]) -> bool:
        return card_details.get("issuer") == "SBI"

    def parse(self, reader: Any, ctx: ParseContext) -> list[Transaction]:
        return parse_sbi(reader, cards_mapping=ctx.cards_mapping, debug=ctx.debug)
