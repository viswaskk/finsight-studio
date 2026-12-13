"""Statement parser registry, PDF decryption, batch execution, and deduplication."""

import os
import re
import sys
from dataclasses import dataclass
from typing import Any

import pypdf

from finsight.models import Transaction, UnsupportedStatementError
from finsight.parsers.base import ParseContext, StatementParser
from finsight.parsers.card_detector import detect_card_details
from finsight.parsers.hdfc_bank import HdfcBankParser
from finsight.parsers.hdfc_cc import HdfcCreditParser
from finsight.parsers.icici_cc import IciciCreditParser
from finsight.parsers.sbi_bank import SbiBankParser

PARSERS: list[StatementParser] = [
    SbiBankParser(),
    IciciCreditParser(),
    HdfcBankParser(),
    HdfcCreditParser(),
]


@dataclass
class BatchParseResult:
    """Aggregated outcome of parsing a batch of PDF statements."""

    per_file_transactions: list[list[Transaction]]
    merged_transactions: list[Transaction]
    duplicates_removed: int
    skipped_files: list[tuple[str, str]]


def decrypt_pdf_reader(reader: Any, password: str, filename: str) -> None:
    """Attempts to decrypt an encrypted PDF reader with comma/semicolon password variants."""
    if not getattr(reader, "is_encrypted", False):
        return

    decrypted = False
    password_str = str(password or "")
    passwords = [p.strip() for p in re.split(r"[,;]", password_str) if p.strip()]
    if not passwords:
        passwords = [""]

    for base_pwd in passwords:
        for pwd in (base_pwd, base_pwd.lower(), base_pwd.upper()):
            try:
                if reader.decrypt(pwd):
                    decrypted = True
                    break
            except Exception:
                pass
        if decrypted:
            break

    if not decrypted:
        raise ValueError(f"Failed to decrypt PDF statement: {filename}")


def parse_pdf(
    path: str,
    cardholder_name: str,
    password: str,
    cards_mapping: dict[str, str] | None = None,
    debug: bool = False,
) -> list[Transaction]:
    """Decrypts, identifies issuer/format, and dispatches to the matching statement parser."""
    reader = pypdf.PdfReader(path)
    decrypt_pdf_reader(reader, password, os.path.basename(path))

    first_page_text = reader.pages[0].extract_text() if len(reader.pages) > 0 else ""
    card_details = detect_card_details(first_page_text, path, cards_mapping)
    ctx = ParseContext(
        path=path,
        cardholder_name=cardholder_name,
        card_details=card_details,
        cards_mapping=cards_mapping or {},
        debug=debug,
    )

    for parser_impl in PARSERS:
        if parser_impl.can_parse(first_page_text, path, card_details):
            if debug:
                print(
                    f"Matched parser '{parser_impl.name}' for {os.path.basename(path)} ({card_details['card_name']})",
                    file=sys.stderr,
                )
            txs = parser_impl.parse(reader, ctx)
            for tx in txs:
                tx.account_type = parser_impl.account_type
            return txs

    raise UnsupportedStatementError(
        f"Unsupported statement format for '{os.path.basename(path)}' "
        f"(detected issuer={card_details.get('issuer', 'Unknown')}). "
        "Supported issuers: HDFC (Credit Card & Savings Account), ICICI (Credit Card), SBI (Savings Account)."
    )


def deduplicate_transactions(
    per_file_txs: list[list[Transaction]],
) -> tuple[list[Transaction], int]:
    """
    Deduplicates transactions across overlapping statements while preserving
    legitimate identical same-day transactions within any single statement.
    """
    seen: set[tuple[str, str, float, str, int]] = set()
    merged: list[Transaction] = []
    duplicates_removed = 0

    for file_txs in per_file_txs:
        per_file_counts: dict[tuple[str, str, float, str], int] = {}
        for tx in file_txs:
            base_key = (
                tx.date.strftime("%Y-%m-%d %H:%M"),
                " ".join(tx.description.split()).upper(),
                round(float(tx.amount), 2),
                tx.card,
            )
            occ = per_file_counts.get(base_key, 0)
            per_file_counts[base_key] = occ + 1
            dedup_key = (*base_key, occ)
            if dedup_key in seen:
                duplicates_removed += 1
            else:
                seen.add(dedup_key)
                merged.append(tx)

    return merged, duplicates_removed


def parse_pdf_batch(
    pdf_files: list[str],
    cardholder_name: str,
    password: str,
    cards_mapping: dict[str, str] | None = None,
    debug: bool = False,
    strict: bool = False,
) -> BatchParseResult:
    """Parses a list of PDF statements with deduplication and optional fault tolerance."""
    per_file_transactions: list[list[Transaction]] = []
    skipped_files: list[tuple[str, str]] = []

    for file_path in pdf_files:
        try:
            txs = parse_pdf(
                file_path,
                cardholder_name,
                password,
                cards_mapping=cards_mapping,
                debug=debug,
            )
            per_file_transactions.append(txs)
        except Exception as exc:
            if strict:
                raise
            print(
                f"Warning: Skipping '{os.path.basename(file_path)}': {exc}",
                file=sys.stderr,
            )
            skipped_files.append((file_path, str(exc)))

    merged, duplicates_removed = deduplicate_transactions(per_file_transactions)
    return BatchParseResult(
        per_file_transactions=per_file_transactions,
        merged_transactions=merged,
        duplicates_removed=duplicates_removed,
        skipped_files=skipped_files,
    )
