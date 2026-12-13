#!/usr/bin/env python3
"""
Statement Parser Engine CLI for FinSight Studio
Thin CLI and backward-compatible facade over finsight.parsers.
"""

import argparse
import csv
import os
import sys

import pypdf

from finsight.config import (
    categorize_transaction,
    is_bill_payment,
    load_card_mappings,
    resolve_password,
)
from finsight.config import load_categories as _load_categories
from finsight.models import Transaction, UnsupportedStatementError
from finsight.parsers import (
    deduplicate_transactions,
    detect_card_details,
    discover_pdf_files,
    parse_amount,
    parse_hdfc,
    parse_hdfc_bank,
    parse_icici,
    parse_pdf,
    parse_pdf_batch,
    parse_points,
    parse_sbi,
    parse_sbi_custom_statements,
    parse_sbi_monthly_statements,
    parse_transaction_date,
    sort_files_by_date,
)

__all__ = [
    "Transaction",
    "UnsupportedStatementError",
    "categorize",
    "deduplicate_transactions",
    "detect_card_details",
    "discover_pdf_files",
    "is_bill_payment",
    "load_card_mappings",
    "load_categories",
    "main",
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
    "print_summary",
    "pypdf",
    "resolve_password",
    "sort_files_by_date",
    "write_csv",
]


def load_categories(path: str) -> dict[str, list[str]]:
    """Loads expense category definitions from a JSON configuration."""
    return _load_categories(path, raise_if_missing=True)


def categorize(description: str, categories: dict[str, list[str]]) -> str | None:
    """Resolves transaction category case-insensitively using keyword mappings."""
    category = categorize_transaction(description, categories)
    return None if category == "Uncategorized" else category


def print_summary(transactions: list[Transaction], categories: dict[str, list[str]] | None = None) -> None:
    """Prints structured transaction summary and category distribution in the CLI."""
    total_spent = 0.0
    bill_payment = 0.0
    total_points = 0
    category_totals: dict[str, float] = {}
    uncategorized = 0.0
    transaction_count = 0

    payment_patterns = None
    if categories:
        payment_patterns = categories.get("Payment") or categories.get("__payments__")

    for tx in transactions:
        transaction_count += 1
        total_points += tx.points

        if getattr(tx, "account_type", "credit") == "credit" and is_bill_payment(tx.description, payment_patterns):
            bill_payment += tx.amount
        elif tx.amount < 0.0:
            spent = abs(tx.amount)
            total_spent += spent

            if categories:
                cat = categorize(tx.description, categories)
                if cat:
                    category_totals[cat] = category_totals.get(cat, 0.0) + spent
                else:
                    uncategorized += spent

    print()
    print("═══════════════════════════════════════════")
    print("              SUMMARY")
    print("═══════════════════════════════════════════")
    print(f"Total Spent:          ₹ {total_spent:>12.2f}")
    print(f"Bill Payment:         ₹ {bill_payment:>12.2f}")
    print(f"Points Earned:        {total_points:>15d}")
    print(f"Transactions:         {transaction_count:>15d}")

    if categories and (category_totals or uncategorized > 0):
        print()
        print("───────────────────────────────────────────")
        print("         CATEGORY BREAKDOWN")
        print("───────────────────────────────────────────")

        sorted_categories = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
        for category, amount in sorted_categories:
            percentage = (amount / total_spent * 100.0) if total_spent > 0.0 else 0.0
            print(f"{category:<20}  ₹ {amount:>10.2f}  ({percentage:>5.1f}%)")

        if uncategorized > 0.0:
            percentage = (uncategorized / total_spent * 100.0) if total_spent > 0.0 else 0.0
            print(f"{'Uncategorized':<20}  ₹ {uncategorized:>10.2f}  ({percentage:>5.1f}%)")

        print("───────────────────────────────────────────")
    print()


def write_csv(transactions: list[Transaction], add_headers: bool = False) -> None:
    """Writes standardized transactions list in CSV format to stdout."""
    writer = csv.writer(sys.stdout)
    if add_headers:
        writer.writerow(["Date", "Description", "Points", "Amount", "Card"])
    for tx in transactions:
        dt_str = tx.date.strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([dt_str, tx.description, str(tx.points), str(tx.amount), tx.card])


def main() -> None:
    """CLI Entry point for raw parsing exports."""
    parser = argparse.ArgumentParser(description="Financial Statement PDF parser engine")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dir", help="Path to directory containing PDF statements")
    group.add_argument("--file", help="Path to a single PDF statement")

    parser.add_argument("--name", required=True, help="Cardholder name as it appears on the statement")
    parser.add_argument(
        "--password",
        default="",
        help="PDF password (prefer FINSIGHT_PDF_PASSWORD env var or --prompt-password to avoid shell history)",
    )
    parser.add_argument(
        "--prompt-password",
        action="store_true",
        help="Prompt interactively for the PDF password without echoing input",
    )
    parser.add_argument("--sortformat", help="Date format in filenames for sorting (e.g., %%d-%%m-%%Y)")
    parser.add_argument("--addheaders", action="store_true", help="Add CSV header row to output")
    parser.add_argument("--summary", action="store_true", help="Show summary only (no CSV output)")
    parser.add_argument("--categories", help="JSON file for category breakdown (requires --summary)")
    parser.add_argument("--cards", help="JSON file for custom card mappings")
    parser.add_argument("--no-recursive", action="store_true", help="Do not scan subdirectories when using --dir")
    parser.add_argument("--strict", action="store_true", help="Fail immediately on any corrupt/unsupported PDF")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging to stderr")

    args = parser.parse_args()
    password = resolve_password(args.password, prompt_password=args.prompt_password)

    pdf_files: list[str] = []
    if args.dir:
        if not os.path.isdir(args.dir):
            print(f"Error opening statements directory: {args.dir}", file=sys.stderr)
            sys.exit(1)
        pdf_files = discover_pdf_files(args.dir, recursive=not args.no_recursive)
        if not pdf_files:
            print(f"Error: No PDF files found in directory {args.dir}", file=sys.stderr)
            sys.exit(1)
    elif args.file:
        if not os.path.exists(args.file):
            print(f"Error opening statement file: {args.file}", file=sys.stderr)
            sys.exit(1)
        pdf_files.append(args.file)

    if args.sortformat and pdf_files:
        sort_files_by_date(pdf_files, args.sortformat)

    categories = None
    if args.categories:
        try:
            categories = load_categories(args.categories)
        except Exception as e:
            print(f"Error loading categories: {e}", file=sys.stderr)
            sys.exit(1)

    cards_mapping = None
    if args.cards:
        try:
            cards_mapping = load_card_mappings(args.cards)
        except Exception as e:
            print(f"Error loading card mappings: {e}", file=sys.stderr)
            sys.exit(1)

    try:
        result = parse_pdf_batch(
            pdf_files,
            args.name,
            password,
            cards_mapping=cards_mapping,
            debug=args.debug,
            strict=args.strict,
        )
    except Exception as e:
        print(f"Failed to parse statements: {e}", file=sys.stderr)
        sys.exit(1)

    if result.duplicates_removed:
        print(
            f"Note: Removed {result.duplicates_removed} duplicate transaction(s) across overlapping statements.",
            file=sys.stderr,
        )

    if result.skipped_files:
        print(f"Skipped {len(result.skipped_files)} statement(s):", file=sys.stderr)
        for skipped_path, err in result.skipped_files:
            print(f"  - {os.path.basename(skipped_path)}: {err}", file=sys.stderr)
        if not result.merged_transactions:
            sys.exit(1)

    if args.summary:
        print_summary(result.merged_transactions, categories)
    else:
        write_csv(result.merged_transactions, args.addheaders)


if __name__ == "__main__":
    main()
