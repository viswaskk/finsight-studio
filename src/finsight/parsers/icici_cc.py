"""ICICI Bank credit card PDF statement parser (Amazon Pay ICICI, Coral, etc.)."""

import re
import sys
from datetime import datetime
from typing import Any

from finsight.models import Transaction
from finsight.parsers.base import ParseContext

_START_RE = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+(\d{8,14})\s*(.*)$")
_END_RE = re.compile(r"^(.*?)(?:\s+(-?\d+|-))?\s+([\d,]+\.\d{2})(?:\s+(CR))?$")


def _parse_optional_points(points_str: str | None) -> int:
    if not points_str or points_str == "-":
        return 0
    return int(points_str)


def parse_icici(reader: Any, card_name: str, debug: bool = False) -> list[Transaction]:
    """Parses standard ICICI credit card statements (e.g. Amazon Pay ICICI)."""
    transactions: list[Transaction] = []
    current_tx: dict[str, Any] | None = None

    for _page_idx, page in enumerate(reader.pages):
        text = page.extract_text()
        lines = text.split("\n")
        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue

            start_match = _START_RE.match(line)
            if start_match:
                if current_tx:
                    if current_tx["has_amount"]:
                        desc = " ".join(current_tx["desc_parts"]).strip()
                        transactions.append(
                            Transaction(
                                date=current_tx["date"],
                                description=desc,
                                points=current_tx["points"],
                                amount=current_tx["amount"],
                                card=current_tx["card"],
                                account_type="credit",
                            )
                        )
                    elif debug:
                        print(
                            f"Warning: Dropping incomplete ICICI row without amount: {current_tx['desc_parts']}",
                            file=sys.stderr,
                        )
                    current_tx = None

                date_str = start_match.group(1)
                rest = start_match.group(3).strip()
                date_obj = datetime.strptime(date_str, "%d/%m/%Y")

                end_match = _END_RE.match(rest)
                if end_match:
                    desc = end_match.group(1).strip()
                    points = _parse_optional_points(end_match.group(2))
                    amt_str = end_match.group(3).replace(",", "")
                    is_credit = end_match.group(4) == "CR"
                    amount = float(amt_str)
                    if not is_credit:
                        amount = -amount

                    transactions.append(
                        Transaction(
                            date=date_obj,
                            description=desc,
                            points=points,
                            amount=amount,
                            card=card_name,
                            account_type="credit",
                        )
                    )
                else:
                    current_tx = {
                        "date": date_obj,
                        "desc_parts": [rest] if rest else [],
                        "points": 0,
                        "amount": 0.0,
                        "card": card_name,
                        "has_amount": False,
                    }
            elif current_tx:
                end_match = _END_RE.match(line)
                if end_match:
                    desc_part = end_match.group(1).strip()
                    if desc_part:
                        current_tx["desc_parts"].append(desc_part)
                    points = _parse_optional_points(end_match.group(2))
                    amt_str = end_match.group(3).replace(",", "")
                    is_credit = end_match.group(4) == "CR"
                    amount = float(amt_str)
                    if not is_credit:
                        amount = -amount

                    desc = " ".join(current_tx["desc_parts"]).strip()
                    transactions.append(
                        Transaction(
                            date=current_tx["date"],
                            description=desc,
                            points=points,
                            amount=amount,
                            card=current_tx["card"],
                            account_type="credit",
                        )
                    )
                    current_tx = None
                else:
                    current_tx["desc_parts"].append(line)

    if current_tx:
        if current_tx["has_amount"]:
            desc = " ".join(current_tx["desc_parts"]).strip()
            transactions.append(
                Transaction(
                    date=current_tx["date"],
                    description=desc,
                    points=current_tx["points"],
                    amount=current_tx["amount"],
                    card=current_tx["card"],
                    account_type="credit",
                )
            )
        elif debug:
            print(
                f"Warning: Dropping trailing incomplete ICICI row without amount: {current_tx['desc_parts']}",
                file=sys.stderr,
            )

    return transactions


class IciciCreditParser:
    """StatementParser implementation for ICICI credit card statements."""

    name = "icici_cc"
    account_type = "credit"

    def can_parse(self, first_page_text: str, filename: str, card_details: dict[str, Any]) -> bool:
        return card_details.get("issuer") == "ICICI"

    def parse(self, reader: Any, ctx: ParseContext) -> list[Transaction]:
        return parse_icici(reader, ctx.card_details["card_name"], debug=ctx.debug)
