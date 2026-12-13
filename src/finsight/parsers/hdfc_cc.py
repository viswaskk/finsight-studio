"""HDFC Bank credit card PDF statement parser (Infinia, Diners Black, Regalia, etc.)."""

import re
import sys
from re import Pattern
from typing import Any

from finsight.models import Transaction
from finsight.parsers.base import (
    ParseContext,
    parse_amount,
    parse_points,
    parse_transaction_date,
)

SECTION_TERMINATORS: set[str] = {
    "Eligible for EMI",
    "Eligible for",
    "TRANSACTIONS",
    "Past Dues",
    "GST Summary",
    "Rewards Program Points Summary",
    "Offers on your card",
    "TOTAL AMOUNT",
    "CONVERT TO EMI",
}

FOREIGN_CURRENCY_PREFIXES = (
    "USD ",
    "JPY ",
    "MYR ",
    "EUR ",
    "GBP ",
    "SGD ",
    "AUD ",
    "THB ",
    "AED ",
    "CAD ",
    "CHF ",
    "HKD ",
    "NZD ",
    "KRW ",
    "IDR ",
    "VND ",
    "QAR ",
    "SAR ",
)

SKIPPABLE_SYMBOLS: set[str] = {"+", "C", "₹", "l", "•", "●", "Cr"}

DATE_RE: Pattern[str] = re.compile(
    r"^(?P<date>\d{2}/\d{2}/\d{4}(?:\s*\|\s*\d{2}:\d{2}|\s+\d{2}:\d{2}:\d{2})?)(?:\s+(?P<rest>.*))?$"
)
MERGED_POINTS_AMOUNT_RE: Pattern[str] = re.compile(
    r"^([-+]?\s*\d+)\s+([-+]?[\d,]+\.\d{2}(?:\s*Cr|\s*\+)?)$",
    re.IGNORECASE,
)
CREDIT_AMOUNT_TOKEN_RE: Pattern[str] = re.compile(
    r"^[+-]?[\d,]+\.\d{2}\s*(?:Cr|\+)$",
    re.IGNORECASE,
)
TRAILING_POINTS_SUFFIX_RE: Pattern[str] = re.compile(r"\s+([\+\-]\s*\d+)\s*$")


def is_section_terminator(text: str) -> bool:
    """Checks if a line of text signifies the end of the transaction ledger section."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    for term in SECTION_TERMINATORS:
        if cleaned.startswith(term):
            return True
    return text.startswith("*Transaction time")


def is_page_header(text: str) -> bool:
    """Checks if a text block is a standard page header to skip it during parsing."""
    return (
        "Credit Card Statement" in text
        or text.startswith("HSN Code:")
        or text.startswith("HDFC Bank Credit Cards GSTIN:")
        or "GSTIN:" in text
    )


def is_page_number(text: str) -> bool:
    """Detects page number strings to exclude from descriptions."""
    return text.startswith("Page ") and " of " in text


def is_foreign_currency(text: str) -> bool:
    """Detects international currencies to treat them as part of transaction descriptions."""
    return text.startswith(FOREIGN_CURRENCY_PREFIXES)


def is_skippable_symbol(text: str) -> bool:
    """Identifies standalone symbols that do not provide analytical utility."""
    return text in SKIPPABLE_SYMBOLS


def _extract_visitor_tokens(page: Any) -> list[str]:
    texts: list[str] = []

    def visitor(text: str, cm: Any, tm: Any, font_dict: Any, font_size: Any) -> None:
        t = text.strip()
        if t:
            texts.append(t)

    page.extract_text(visitor_text=visitor)
    return texts


def _next_meaningful_token(texts: list[str], start_idx: int) -> str | None:
    for j in range(start_idx + 1, len(texts)):
        cand = texts[j].strip()
        if not cand or is_skippable_symbol(cand):
            continue
        return cand
    return None


def _looks_like_amount_token(token: str | None) -> bool:
    if not token:
        return False
    stripped = token.strip()
    if CREDIT_AMOUNT_TOKEN_RE.match(stripped):
        return True
    return "." in stripped and parse_amount(stripped, False) is not None


class ParserState:
    """Manages tokenizing state-machine during custom coordinate-free PDF parsing."""

    def __init__(self, debug: bool = False) -> None:
        self.in_transactions: bool = False
        self.past_header: bool = False
        self.skip_next_non_date: bool = False
        self.in_row: bool = False
        self.has_amount: bool = False
        self.is_credit: bool = False
        self.transaction: Transaction = Transaction(account_type="credit")
        self.desc_parts: list[str] = []
        self.debug: bool = debug

    def flush_transaction(self, transactions: list[Transaction], reason: str = "") -> None:
        """Commits the currently parsed transaction into the output collector list."""
        if self.in_row and self.transaction.description and self.has_amount:
            if self.desc_parts:
                self.transaction.description = " ".join(self.desc_parts).strip()
            if self.transaction.points == 0:
                pts_match = TRAILING_POINTS_SUFFIX_RE.search(self.transaction.description)
                if pts_match:
                    try:
                        self.transaction.points = int(pts_match.group(1).replace(" ", ""))
                        self.transaction.description = self.transaction.description[: pts_match.start()].strip()
                    except ValueError:
                        pass
            self.transaction.account_type = "credit"
            transactions.append(self.transaction)
            if self.debug:
                print(f"=== EMIT ({reason}): {self.transaction} ===", file=sys.stderr)

    def reset_row(self) -> None:
        """Resets per-row state at page boundaries while preserving active ledger section."""
        self.transaction = Transaction(account_type="credit")
        self.in_row = False
        self.has_amount = False
        self.is_credit = False
        self.desc_parts.clear()

    def start_new_transaction(self, date: Any) -> None:
        """Initializes state for parsing a new transaction record."""
        self.transaction = Transaction(date=date, account_type="credit")
        self.in_row = True
        self.has_amount = False
        self.is_credit = False
        self.desc_parts.clear()

    def exit_section(self) -> None:
        """Resets all state flags when exiting the ledger section."""
        self.in_transactions = False
        self.past_header = False
        self.skip_next_non_date = False
        self.reset_row()


def parse_hdfc(
    reader: Any,
    cardholder_name: str,
    card_name: str,
    debug: bool = False,
) -> list[Transaction]:
    """Parses standard HDFC credit card statements (e.g. Infinia, Diners Black)."""
    transactions: list[Transaction] = []
    state = ParserState(debug=debug)

    for _page_idx, page in enumerate(reader.pages):
        texts = _extract_visitor_tokens(page)

        processed_texts: list[str] = []
        for text in texts:
            match = DATE_RE.match(text)
            if match:
                processed_texts.append(match.group("date"))
                rest = match.group("rest")
                if rest:
                    points_amt_match = MERGED_POINTS_AMOUNT_RE.match(rest)
                    if points_amt_match:
                        processed_texts.append(points_amt_match.group(1))
                        processed_texts.append(points_amt_match.group(2))
                    else:
                        processed_texts.append(rest)
            else:
                points_amt_match = MERGED_POINTS_AMOUNT_RE.match(text)
                if points_amt_match:
                    processed_texts.append(points_amt_match.group(1))
                    processed_texts.append(points_amt_match.group(2))
                else:
                    processed_texts.append(text)
        texts = processed_texts

        for idx, text in enumerate(texts):
            if debug:
                print(f"{idx}: {text!r}", file=sys.stderr)

            if text in ("Domestic Transactions", "International Transactions"):
                state.flush_transaction(transactions, "section switch")
                state.reset_row()
                state.in_transactions = True
                state.past_header = False
                state.skip_next_non_date = False
                continue

            if not state.in_transactions:
                continue

            if not state.past_header:
                has_holder = bool(cardholder_name.strip()) and cardholder_name.upper() in text.upper()
                if has_holder or text == "PI" or text.endswith(" PI"):
                    state.past_header = True
                    state.skip_next_non_date = True
                    if debug:
                        print(f"=== PAST HEADER (trigger: {text}) ===", file=sys.stderr)
                continue

            if state.skip_next_non_date:
                state.skip_next_non_date = False
                if parse_transaction_date(text) is None and not is_section_terminator(text):
                    if debug:
                        print(f"=== SKIP CARDHOLDER NAME: {text} ===", file=sys.stderr)
                    continue

            if is_section_terminator(text):
                state.flush_transaction(transactions, "section end")
                state.exit_section()
                continue

            dt = parse_transaction_date(text)
            if dt is not None:
                state.flush_transaction(transactions, "new date")
                state.start_new_transaction(dt)
                state.transaction.card = card_name
                continue

            if not state.in_row:
                continue

            if state.has_amount and text.lower() == "cr":
                state.transaction.amount = abs(state.transaction.amount)
                continue

            if is_skippable_symbol(text):
                if text == "+":
                    state.is_credit = True
                elif text.lower() == "cr":
                    state.is_credit = True
                    state.transaction.amount = abs(state.transaction.amount)
                continue

            if is_page_number(text) or is_page_header(text):
                continue

            if is_foreign_currency(text):
                state.desc_parts.append(text)
                continue

            if CREDIT_AMOUNT_TOKEN_RE.match(text):
                state.is_credit = True
                stripped_amt = re.sub(r"\s*(?:Cr|\+)$", "", text, flags=re.IGNORECASE).strip()
                amt = parse_amount(stripped_amt, state.is_credit)
                if amt is not None:
                    state.transaction.amount = amt
                    state.has_amount = True
                    state.is_credit = False
                    continue

            if "." in text:
                amt = parse_amount(text, state.is_credit)
                if amt is not None:
                    state.transaction.amount = amt
                    state.has_amount = True
                    state.is_credit = False
                    continue

            pts = parse_points(text)
            if pts is not None:
                if state.has_amount:
                    if state.transaction.points == 0 and text.lstrip().startswith(("+", "-")):
                        state.transaction.points = pts
                    continue

                has_desc = bool(state.desc_parts)
                has_sign = text.lstrip().startswith(("+", "-"))
                next_tok = _next_meaningful_token(texts, idx)
                next_is_amount = _looks_like_amount_token(next_tok)
                if has_desc and (
                    (has_sign and (next_is_amount or next_tok is None or parse_transaction_date(next_tok) is not None))
                    or (abs(pts) <= 100_000 and next_is_amount)
                ):
                    state.transaction.points = pts
                    continue

            if state.has_amount:
                if debug:
                    print(f"=== SKIP POST-AMOUNT TEXT: {text} ===", file=sys.stderr)
                continue

            state.desc_parts.append(text)
            if not state.transaction.description:
                state.transaction.description = text

        state.flush_transaction(transactions, "page end")
        state.reset_row()

    return transactions


class HdfcCreditParser:
    """StatementParser implementation for HDFC credit card PDF statements."""

    name = "hdfc_cc"
    account_type = "credit"

    def can_parse(self, first_page_text: str, filename: str, card_details: dict[str, Any]) -> bool:
        return card_details.get("issuer") == "HDFC" and card_details.get("product") != "Savings Account"

    def parse(self, reader: Any, ctx: ParseContext) -> list[Transaction]:
        return parse_hdfc(
            reader,
            ctx.cardholder_name,
            ctx.card_details["card_name"],
            debug=ctx.debug,
        )
