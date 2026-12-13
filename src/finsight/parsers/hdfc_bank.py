"""HDFC Bank savings/current account PDF statement parser."""

import re
import sys
from datetime import datetime
from typing import Any

from finsight.models import Transaction
from finsight.parsers.base import ParseContext

_DATE_RE = re.compile(r"^(?P<date>\d{2}/\d{2}/\d{2})(?:\s+(?P<rest>.*))?$")
_FULL_ROW_RE = re.compile(
    r"^(?P<desc>.*?)\s+(?P<ref>\S+)\s+(?P<val_date>\d{2}/\d{2}/\d{2})\s+"
    r"(?P<amount>[-+]?[\d,]+\.\d{2})\s+(?P<balance>[-+]?[\d,]+\.\d{2})$"
)
_AMOUNT_ROW_RE = re.compile(
    r"^(?P<ref>\S+)\s+(?P<val_date>\d{2}/\d{2}/\d{2})\s+"
    r"(?P<amount>[-+]?[\d,]+\.\d{2})\s+(?P<balance>[-+]?[\d,]+\.\d{2})$"
)
_CREDIT_NARRATION_RE = re.compile(
    r"\b(?:CR|CREDIT|INTEREST|SALARY|REFUND|DEPOSIT|NEFT\s+CR|IMPS\s+CR)\b",
    re.IGNORECASE,
)

_TERMINATORS = (
    "Page No .:",
    "STATEMENT SUMMARY :-",
    "Statement of account",
    "Opening Balance",
)


def parse_hdfc_bank(
    reader: Any,
    password: str,
    cardholder_name: str,
    card_name: str,
    debug: bool = False,
) -> list[Transaction]:
    """Parses HDFC Savings/Current Account statements, reconstructing credit/debit directions."""
    opening_balance: float | None = None

    for page in reader.pages:
        text = page.extract_text()
        if "Opening Balance" in text:
            lines = text.split("\n")
            for idx, line in enumerate(lines):
                if "Opening Balance" in line and idx + 1 < len(lines):
                    next_line = lines[idx + 1].strip()
                    parts = next_line.split()
                    if parts:
                        try:
                            opening_balance = float(parts[0].replace(",", "").strip())
                            break
                        except ValueError:
                            pass
            if opening_balance is not None:
                break

    if opening_balance is None:
        print(
            "Warning: Could not find HDFC bank opening balance; inferring initial transaction sign.",
            file=sys.stderr,
        )
    elif debug:
        print(f"Found HDFC bank Opening Balance: {opening_balance}", file=sys.stderr)

    raw_txs: list[Transaction] = []

    for page_idx, page in enumerate(reader.pages):
        text = page.extract_text()
        lines = text.split("\n")

        in_transactions = False
        active_tx: Transaction | None = None
        active_has_amounts = False
        desc_parts: list[str] = []

        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue

            if "Date Narration Chq./Ref.No. Value Dt" in line:
                if active_tx:
                    active_tx.description = " ".join(desc_parts).strip()
                    if active_has_amounts or active_tx.balance is not None:
                        raw_txs.append(active_tx)
                    active_tx = None
                    active_has_amounts = False
                    desc_parts.clear()
                in_transactions = True
                continue

            if not in_transactions:
                if page_idx > 0 and _DATE_RE.match(line):
                    in_transactions = True
                else:
                    continue

            if any(term in line or line.startswith(term) for term in _TERMINATORS):
                if active_tx:
                    active_tx.description = " ".join(desc_parts).strip()
                    if active_has_amounts or active_tx.balance is not None:
                        raw_txs.append(active_tx)
                    active_tx = None
                    active_has_amounts = False
                    desc_parts.clear()
                in_transactions = False
                continue

            date_match = _DATE_RE.match(line)
            if date_match:
                if active_tx:
                    active_tx.description = " ".join(desc_parts).strip()
                    if active_has_amounts or active_tx.balance is not None:
                        raw_txs.append(active_tx)
                    active_tx = None
                    active_has_amounts = False
                    desc_parts.clear()

                dt_str = date_match.group("date")
                try:
                    dt = datetime.strptime(dt_str, "%d/%m/%y")
                except ValueError:
                    continue

                active_tx = Transaction(date=dt, card=card_name, account_type="bank")
                active_has_amounts = False

                rest = date_match.group("rest")
                if rest:
                    rest = rest.strip()
                    full_row_match = _FULL_ROW_RE.match(rest)
                    if full_row_match:
                        try:
                            active_tx.amount = float(full_row_match.group("amount").replace(",", "").strip())
                            active_tx.balance = float(full_row_match.group("balance").replace(",", "").strip())
                            active_has_amounts = True
                            desc_parts = [full_row_match.group("desc")]
                        except ValueError:
                            desc_parts = [rest]
                    else:
                        desc_parts = [rest]
            elif active_tx:
                amt_match = _AMOUNT_ROW_RE.match(line)
                if amt_match:
                    try:
                        active_tx.amount = float(amt_match.group("amount").replace(",", "").strip())
                        active_tx.balance = float(amt_match.group("balance").replace(",", "").strip())
                        active_has_amounts = True
                    except ValueError:
                        desc_parts.append(line)
                else:
                    desc_parts.append(line)

        if active_tx:
            active_tx.description = " ".join(desc_parts).strip()
            if active_has_amounts or active_tx.balance is not None:
                raw_txs.append(active_tx)
            active_tx = None
            active_has_amounts = False
            desc_parts.clear()

    prev_balance: float | None = opening_balance
    final_txs: list[Transaction] = []
    for tx in raw_txs:
        tx.account_type = "bank"
        if tx.balance is None:
            print(
                f"Warning: Transaction missing running balance, skipping sign resolution: {tx.description}",
                file=sys.stderr,
            )
            final_txs.append(tx)
            continue

        if prev_balance is None:
            is_credit = _CREDIT_NARRATION_RE.search(tx.description) is not None
            tx.amount = abs(tx.amount) if is_credit else -abs(tx.amount)
        else:
            diff = tx.balance - prev_balance
            tx.amount = -abs(tx.amount) if diff < 0 else abs(tx.amount)

        prev_balance = tx.balance
        final_txs.append(tx)

    return final_txs


class HdfcBankParser:
    """StatementParser implementation for HDFC savings/current account statements."""

    name = "hdfc_bank"
    account_type = "bank"

    def can_parse(self, first_page_text: str, filename: str, card_details: dict[str, Any]) -> bool:
        return card_details.get("issuer") == "HDFC" and card_details.get("product") == "Savings Account"

    def parse(self, reader: Any, ctx: ParseContext) -> list[Transaction]:
        return parse_hdfc_bank(
            reader,
            "",
            ctx.cardholder_name,
            ctx.card_details["card_name"],
            debug=ctx.debug,
        )
