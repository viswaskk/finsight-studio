#!/usr/bin/env python3
"""
FinSight Studio - Statement Parser Engine Runner
Thin wrapper that redirects execution to the modular finsight.parser module.
"""

import os
import sys

# Add the src directory to path so finsight package resolves without requiring install
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from finsight.parser import is_bill_payment, load_card_mappings, main, parse_pdf, sort_files_by_date  # noqa: E402

__all__ = ["parse_pdf", "sort_files_by_date", "is_bill_payment", "load_card_mappings", "main"]

if __name__ == "__main__":
    main()
