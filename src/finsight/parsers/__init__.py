"""Modular statement parser and importer package for FinSight Studio."""

from finsight.parsers.base import (
    ParseContext,
    StatementParser,
    collect_pdf_files_from_dirs,
    discover_pdf_files,
    parse_amount,
    parse_points,
    parse_transaction_date,
    sort_files_by_date,
)
from finsight.parsers.card_detector import detect_card_details
from finsight.parsers.csv_importer import load_transactions_from_csv
from finsight.parsers.hdfc_bank import HdfcBankParser, parse_hdfc_bank
from finsight.parsers.hdfc_cc import HdfcCreditParser, parse_hdfc
from finsight.parsers.icici_cc import IciciCreditParser, parse_icici
from finsight.parsers.registry import (
    PARSERS,
    BatchParseResult,
    deduplicate_transactions,
    parse_pdf,
    parse_pdf_batch,
)
from finsight.parsers.sbi_bank import (
    SbiBankParser,
    parse_sbi,
    parse_sbi_custom_statements,
    parse_sbi_monthly_statements,
)

__all__ = [
    "PARSERS",
    "BatchParseResult",
    "HdfcBankParser",
    "HdfcCreditParser",
    "IciciCreditParser",
    "ParseContext",
    "SbiBankParser",
    "StatementParser",
    "collect_pdf_files_from_dirs",
    "deduplicate_transactions",
    "detect_card_details",
    "discover_pdf_files",
    "load_transactions_from_csv",
    "parse_amount",
    "parse_hdfc",
    "parse_hdfc_bank",
    "parse_icici",
    "parse_pdf",
    "parse_pdf_batch",
    "parse_points",
    "parse_sbi",
    "parse_sbi_custom_statements",
    "parse_sbi_monthly_statements",
    "parse_transaction_date",
    "sort_files_by_date",
]
