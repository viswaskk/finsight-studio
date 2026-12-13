"""Issuer, card/account identifier, and product detection for PDF statements."""

import os
import re
from typing import Any

HDFC_PRODUCTS: dict[str, str] = {
    "infinia": "Infinia",
    "diners black": "Diners Black",
    "diners club": "Diners Club",
    "tata neu": "Tata Neu",
    "regalia gold": "Regalia Gold",
    "regalia": "Regalia",
    "millennia": "Millennia",
    "moneyback": "MoneyBack",
    "freedom": "Freedom",
    "swiggy": "Swiggy",
}

ICICI_PRODUCTS: dict[str, str] = {
    "amazon pay": "Amazon Pay ICICI",
    "amazon": "Amazon Pay ICICI",
    "coral": "Coral",
    "rubyx": "Rubyx",
    "sapphiro": "Sapphiro",
    "emeralde": "Emeralde",
    "platinum": "Platinum",
    "makemytrip": "MakeMyTrip",
}

CARD_NUMBER_PATTERN = re.compile(
    r"(?:card\s*no(?:\.|\s+)?|card\s*number|credit\s*card\s*number|account\s*number|"
    r"account\s*no(?:\.|\s+)?|saving\s*account\s*number|a/c\s*no(?:\.|\s+)?|statement\s*for\s*card)"
    r"\s*(?::|is|-|\s)?\s*([0-9X\* -]{10,22})",
    re.IGNORECASE,
)

GENERAL_CARD_PATTERN = re.compile(
    r"\b(?:[34560]\d{3}[ -]?[\dX\*]{4,10}[ -]?[\dX\*]{2,4}|[34560][\dX\*]{13,15})\b"
)


def detect_card_details(
    first_page_text: str,
    filename: str,
    cards_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Analyzes statement text and filename to identify issuer, account number, and card product.
    Returns a unified metadata dictionary.
    """
    if cards_mapping is None:
        cards_mapping = {}

    text_lower = first_page_text.lower()

    # 1. Detect Issuer Bank
    issuer = "Unknown"
    if "hdfc bank" in text_lower or "hdfcbank" in text_lower:
        issuer = "HDFC"
    elif "icici bank" in text_lower or "icicibank" in text_lower:
        issuer = "ICICI"
    elif "state bank of india" in text_lower or "sbi.co.in" in text_lower or "cif number" in text_lower:
        issuer = "SBI"
    else:
        fn_lower = os.path.basename(filename).lower()
        if "hdfc" in fn_lower:
            issuer = "HDFC"
        elif "icici" in fn_lower:
            issuer = "ICICI"
        elif "sbi" in fn_lower:
            issuer = "SBI"

    # 2. Extract Account / Card Identifier
    card_id_from_fn = os.path.basename(filename).split("_")[0]
    last_4: str | None = None
    card_number: str | None = None

    matches = CARD_NUMBER_PATTERN.findall(first_page_text)
    if matches:
        for match in matches:
            cleaned_num = re.sub(r"[^0-9X\*]", "", match)
            if len(cleaned_num) >= 10:
                card_number = cleaned_num
                last_4 = cleaned_num[-4:]
                break

    if not last_4:
        gen_matches = GENERAL_CARD_PATTERN.findall(first_page_text)
        if gen_matches:
            for m in gen_matches:
                cleaned = re.sub(r"[^0-9X\*]", "", m)
                if len(cleaned) >= 14:
                    card_number = cleaned
                    last_4 = cleaned[-4:]
                    break

    if not last_4 and card_id_from_fn and any(ch.isdigit() for ch in card_id_from_fn):
        card_number = card_id_from_fn
        last_4 = card_id_from_fn[-4:] if len(card_id_from_fn) > 4 else card_id_from_fn

    if not last_4:
        last_4 = "Unknown"

    # 3. Detect Bank Product Type
    product = "Card"
    if issuer == "HDFC":
        if "account type :" in text_lower or "statement of account" in text_lower or "cust id :" in text_lower:
            product = "Savings Account"
        else:
            for key, val in HDFC_PRODUCTS.items():
                if key in text_lower:
                    product = val
                    break
            if product == "Card" and "diners" in text_lower:
                product = "Diners Black"
    elif issuer == "ICICI":
        for key, val in ICICI_PRODUCTS.items():
            if key in text_lower:
                product = val
                break
        if product == "Card" and "amazon" in text_lower:
            product = "Amazon Pay ICICI"
    elif issuer == "SBI":
        product = "Savings Account"

    # 4. Resolve Card custom naming overrides
    card_name: str | None = None
    if cards_mapping:
        if card_number and card_number in cards_mapping:
            card_name = cards_mapping[card_number]
        elif card_id_from_fn and card_id_from_fn in cards_mapping:
            card_name = cards_mapping[card_id_from_fn]
        elif last_4 in cards_mapping:
            card_name = cards_mapping[last_4]

    if not card_name:
        if issuer == "ICICI" and product == "Amazon Pay ICICI":
            card_name = f"Amazon Pay ICICI (*{last_4})"
        elif product == "Savings Account":
            card_name = f"{issuer} Savings A/C (*{last_4})"
        elif last_4 != "Unknown":
            card_name = f"{issuer} {product} (*{last_4})"
        else:
            card_name = f"{issuer} {product}"

    return {
        "issuer": issuer,
        "card_number": card_number,
        "last_4": last_4,
        "product": product,
        "card_name": card_name,
    }
