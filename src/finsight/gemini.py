"""
Pluggable Gemini Enrichment and Insights Generator for FinSight Studio.
Leverages Gemini SDK with PII scrubbing, structured output schemas, retries, and atomic caching.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

DEFAULT_ENRICH_MODEL: str = "gemini-3.5-flash-lite"
DEFAULT_INSIGHTS_MODEL: str = "gemini-3.6-flash"
DEFAULT_MODEL: str = DEFAULT_ENRICH_MODEL

_VALID_INSIGHT_TYPES = {"info", "warning", "success", "danger"}

_ENRICH_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "description": {"type": "STRING"},
            "category": {"type": "STRING"},
            "merchant": {"type": "STRING"},
            "counterparty": {"type": "STRING"},
            "description_type": {
                "type": "STRING",
                "enum": [
                    "merchant_purchase",
                    "peer_to_peer",
                    "salary",
                    "bank_charge",
                    "tax",
                    "refund",
                    "investment",
                    "transfer",
                    "unknown",
                ],
            },
        },
        "required": ["description", "category", "merchant", "counterparty", "description_type"],
    },
}

_INSIGHTS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "type": {"type": "STRING", "enum": ["info", "warning", "success", "danger"]},
            "message": {"type": "STRING"},
        },
        "required": ["type", "message"],
    },
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_CARD_NUMBER_RE = re.compile(r"\b(?:[0-9X\*]{4}[-\s]?){3,4}[0-9X\*]{2,4}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+91[\s-]?)?[6-9]\d{9}\b")
_UPI_HANDLE_RE = re.compile(r"\b([A-Za-z0-9._-]+)@[A-Za-z]{2,}\b")
_REF_PREFIX_RE = re.compile(r"\b(?:UTR|REF|TXN|RRN)[:/\-\s]*[A-Z0-9]{6,}\b", re.IGNORECASE)
_LONG_DIGITS_RE = re.compile(r"\b\d{6,}\b")
_HONORIFIC_NAME_RE = re.compile(r"\b(?:MR|MRS|MS|DR)\.?\s+[A-Z]+(?:\s+[A-Z]+)?\b", re.IGNORECASE)


def scrub_description_for_llm(description: str, strict: bool = False) -> str:
    """
    Redacts personal identifiers (emails, card/account numbers, phone numbers, UTRs/refs,
    and optionally personal UPI handles/names) before sending transaction text to an LLM.
    """
    text = str(description or "")
    text = _EMAIL_RE.sub("[EMAIL]", text)
    text = _CARD_NUMBER_RE.sub("[CARD]", text)
    text = _PHONE_RE.sub("[PHONE]", text)
    text = _REF_PREFIX_RE.sub("[REF]", text)
    if strict:
        text = _UPI_HANDLE_RE.sub("[UPI]", text)
        text = _HONORIFIC_NAME_RE.sub("[PERSON]", text)
    else:
        text = _UPI_HANDLE_RE.sub(r"\1", text)
    text = _LONG_DIGITS_RE.sub("[REF]", text)
    return re.sub(r"\s+", " ", text).strip()


def create_gemini_client(api_key: str) -> Any | None:
    """Creates a single reusable Gemini SDK client instance for a run."""
    if genai is None:
        print(
            "Warning: google-genai SDK is not installed. "
            "Please install it via `pip install -e '.[ai]'` to use AI features.",
            file=sys.stderr,
        )
        return None
    try:
        return genai.Client(api_key=api_key)
    except Exception as e:
        print(f"Warning: Failed to initialize Gemini client: {e}", file=sys.stderr)
        return None


def _build_generate_config(response_mime_type: str, response_schema: Any | None = None) -> Any:
    kwargs: dict[str, Any] = {"response_mime_type": response_mime_type}
    if response_schema is not None:
        kwargs["response_schema"] = response_schema
    if types is not None and hasattr(types, "GenerateContentConfig"):
        return types.GenerateContentConfig(**kwargs)
    return kwargs


def _classify_error_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int):
        if status in (400, 401, 403, 404):
            return False
        if status == 429 or 500 <= status < 600:
            return True

    msg = str(exc).lower()
    non_retryable_tokens = ("400", "401", "403", "unauthenticated", "permission", "invalid argument", "api key not valid")
    if any(tok in msg for tok in non_retryable_tokens):
        return False

    retryable_tokens = ("429", "500", "502", "503", "504", "rate", "exhausted", "unavailable", "timeout", "temporarily")
    return any(tok in msg for tok in retryable_tokens)


def call_gemini_with_retry(
    client: Any,
    prompt: str,
    model: str = DEFAULT_ENRICH_MODEL,
    response_mime_type: str = "application/json",
    response_schema: Any | None = None,
    max_retries: int = 3,
    base_delay: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str | None:
    """Invokes client.models.generate_content with exponential backoff for transient 429/5xx errors."""
    if client is None:
        return None

    config = _build_generate_config(response_mime_type=response_mime_type, response_schema=response_schema)
    for attempt in range(max_retries + 1):
        try:
            response = client.models.generate_content(model=model, contents=prompt, config=config)
            return response.text
        except Exception as exc:
            if attempt < max_retries and _classify_error_retryable(exc):
                delay = base_delay * (2**attempt)
                print(
                    f"Warning: Transient Gemini error ({exc}); retrying in {delay:.1f}s...",
                    file=sys.stderr,
                )
                sleep_fn(delay)
                continue
            print(f"Warning: Error calling Gemini API via SDK: {exc}", file=sys.stderr)
            return None
    return None


def call_gemini_api(
    api_key: str,
    prompt: str,
    model: str = DEFAULT_MODEL,
    response_mime_type: str = "application/json",
    response_schema: Any | None = None,
) -> str | None:
    """Convenience wrapper creating a client and calling Gemini with retry support."""
    client = create_gemini_client(api_key)
    if client is None:
        return None
    return call_gemini_with_retry(
        client,
        prompt,
        model=model,
        response_mime_type=response_mime_type,
        response_schema=response_schema,
    )


def clean_json_response(raw_text: str | None) -> str | None:
    """Cleans markdown code blocks around JSON responses if present."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def load_cache(cache_path: str | None) -> dict[str, Any]:
    """Loads the transaction mapping and insights cache from a file."""
    if not cache_path or not os.path.exists(cache_path):
        return {}
    try:
        with open(cache_path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"Warning: Could not load cache from {cache_path}: {e}", file=sys.stderr)
        return {}


def save_cache(cache: dict[str, Any], cache_path: str | None) -> None:
    """Atomically saves the transaction mapping and insights cache to disk."""
    if not cache_path:
        return
    abs_path = os.path.abspath(cache_path)
    parent_dir = os.path.dirname(abs_path) or "."
    tmp_path: str | None = None
    try:
        os.makedirs(parent_dir, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent_dir,
            prefix=".gemini_cache_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(cache, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, abs_path)
    except Exception as e:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        print(f"Warning: Could not save cache to {cache_path}: {e}", file=sys.stderr)


def _parse_enrichment_payload(cleaned_response: str) -> dict[str, dict[str, str]]:
    parsed = json.loads(cleaned_response)
    mappings: dict[str, dict[str, str]] = {}

    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            desc = item.get("description")
            if isinstance(desc, str) and "category" in item and "merchant" in item:
                mappings[desc] = {
                    "category": str(item.get("category", "Uncategorized")),
                    "merchant": str(item.get("merchant", desc)),
                    "counterparty": str(item.get("counterparty") or item.get("merchant") or desc),
                    "description_type": str(item.get("description_type", "unknown")),
                }
    elif isinstance(parsed, dict):
        for raw_desc, details in parsed.items():
            if isinstance(details, dict) and "category" in details and "merchant" in details:
                mappings[raw_desc] = {
                    "category": str(details.get("category", "Uncategorized")),
                    "merchant": str(details.get("merchant", raw_desc)),
                    "counterparty": str(details.get("counterparty") or details.get("merchant") or raw_desc),
                    "description_type": str(details.get("description_type", "unknown")),
                }
    return mappings


def enrich_transactions_with_gemini(
    transactions: list[dict[str, Any]],
    api_key: str,
    categories_config: dict[str, list[str]],
    cache_path: str = "gemini_cache.json",
    model: str = DEFAULT_ENRICH_MODEL,
    strict_scrub: bool = False,
    client: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    """
    Enriches raw transaction records by scrubbing PII, deduplicating scrubbed descriptions,
    querying Gemini in batches with structured output, and atomically saving cache after each batch.
    """
    cache = load_cache(cache_path)

    tx_scrubbed: list[str] = []
    uncached_set: set[str] = set()
    unique_scrubbed: set[str] = set()

    for tx in transactions:
        scrubbed = scrub_description_for_llm(tx.get("description", ""), strict=strict_scrub)
        tx_scrubbed.append(scrubbed)
        if tx.get("is_payment", False):
            continue
        unique_scrubbed.add(scrubbed)
        if scrubbed and scrubbed not in cache and tx.get("description", "") not in cache:
            uncached_set.add(scrubbed)

    uncached_descriptions = sorted(uncached_set)

    if uncached_descriptions:
        active_client = client or create_gemini_client(api_key)
        if active_client is not None:
            print(
                f"🤖 Found {len(uncached_descriptions)} uncached scrubbed description(s) "
                f"(out of {len(unique_scrubbed)} unique)."
            )
            batch_size = 50
            categories_list = list(categories_config.keys())

            for start_idx in range(0, len(uncached_descriptions), batch_size):
                batch = uncached_descriptions[start_idx : start_idx + batch_size]
                end_idx = min(start_idx + batch_size, len(uncached_descriptions))
                print(
                    f"   ➜ Processing batch of {len(batch)} descriptions ({start_idx + 1} to {end_idx})..."
                )

                prompt = f"""
You are a precise financial data intelligence assistant. Analyze the following scrubbed credit card or bank transaction descriptions.
For each input description, return an item with:
- "description": Exact input string from Input Descriptions.
- "category": Best matching category from the Category List below, or a standard category ('Income', 'Investment', 'Transfer', 'Uncategorized').
- "merchant": Clean, reader-friendly merchant/business name (e.g. 'Zomato', 'Amazon', 'Uber', 'Airtel'). Strip reference tokens, cities, and payment gateways.
- "counterparty": For UPI/P2P transfers, the receiver/sender name; for merchant purchases, same as merchant.
- "description_type": One of 'merchant_purchase', 'peer_to_peer', 'salary', 'bank_charge', 'tax', 'refund', 'investment', 'transfer', 'unknown'.

Category List:
{json.dumps(categories_list, indent=2)}

Input Descriptions:
{json.dumps(batch, indent=2)}
"""
                raw_response = call_gemini_with_retry(
                    active_client,
                    prompt,
                    model=model,
                    response_mime_type="application/json",
                    response_schema=_ENRICH_RESPONSE_SCHEMA,
                    sleep_fn=sleep_fn,
                )
                cleaned_response = clean_json_response(raw_response)

                if cleaned_response:
                    try:
                        batch_mappings = _parse_enrichment_payload(cleaned_response)
                        for key, details in batch_mappings.items():
                            cache[key] = details
                        save_cache(cache, cache_path)
                    except Exception as e:
                        print(f"Warning: Failed to parse JSON batch response: {e}", file=sys.stderr)
                else:
                    print("Warning: Skipping batch due to empty/failed response.", file=sys.stderr)
    else:
        print("✓ All transaction descriptions resolved from local cache. Zero API calls made!")

    enriched_transactions: list[dict[str, Any]] = []
    for tx, scrubbed in zip(transactions, tx_scrubbed, strict=True):
        raw_desc = str(tx.get("description", ""))
        enriched_tx = tx.copy()

        if tx.get("is_payment", False):
            enriched_transactions.append(enriched_tx)
            continue

        details = cache.get(scrubbed) or cache.get(raw_desc)
        if isinstance(details, dict):
            enriched_tx["category"] = details.get("category", "Uncategorized")
            enriched_tx["merchant"] = details.get("merchant", raw_desc)
            enriched_tx["counterparty"] = details.get("counterparty", details.get("merchant", raw_desc))
            enriched_tx["description_type"] = details.get("description_type", "unknown")
        else:
            enriched_tx.setdefault("merchant", raw_desc)
            enriched_tx.setdefault("counterparty", raw_desc)
            enriched_tx.setdefault("description_type", "unknown")

        enriched_transactions.append(enriched_tx)

    return enriched_transactions


def _insights_fingerprint(
    scope: str,
    model: str,
    stats: dict[str, Any],
    context_sample: list[dict[str, Any]],
) -> str:
    payload = {
        "scope": scope,
        "model": model,
        "net_spending": round(float(stats.get("net_spending", 0.0)), 2),
        "total_debited": round(float(stats.get("total_debited", 0.0)), 2),
        "total_credited": round(float(stats.get("total_credited", 0.0)), 2),
        "num_transactions": int(stats.get("num_transactions", 0)),
        "categories": stats.get("categories", [])[:6],
        "category_spending": [round(float(x), 2) for x in stats.get("category_spending", [])[:6]],
        "sample": context_sample,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def generate_gemini_insights(
    stats: dict[str, Any],
    transactions: list[dict[str, Any]],
    api_key: str,
    model: str = DEFAULT_INSIGHTS_MODEL,
    scope: str = "credit",
    cache_path: str | None = None,
    strict_scrub: bool = False,
    client: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    """
    Generates personalized spending/cash-flow coaching insights for a specific account scope
    ('credit' or 'bank') using the most recent 50 transactions and SHA-256 fingerprint caching.
    """
    scoped_txs = [tx for tx in transactions if tx.get("account_type", "credit") == scope]
    if not scoped_txs:
        scoped_txs = list(transactions)

    context_txs = [
        {
            "date": tx["date"].strftime("%Y-%m-%d") if isinstance(tx["date"], datetime) else str(tx["date"]),
            "description": scrub_description_for_llm(tx.get("description", ""), strict=strict_scrub),
            "category": tx.get("category", "Uncategorized"),
            "merchant": tx.get("merchant", "Unknown"),
            "amount": tx["amount"],
        }
        for tx in scoped_txs
        if not (scope == "credit" and tx.get("is_payment", False))
    ]

    context_sample = context_txs[-50:]
    fingerprint = _insights_fingerprint(scope, model, stats, context_sample)

    cache = load_cache(cache_path) if cache_path else {}
    insights_cache = cache.get("__insights_cache__")
    if isinstance(insights_cache, dict) and fingerprint in insights_cache:
        cached_list = insights_cache[fingerprint]
        if isinstance(cached_list, list):
            print(f"✓ Reusing cached Gemini insights for scope '{scope}' (zero API calls).")
            return cached_list

    active_client = client or create_gemini_client(api_key)
    if active_client is None:
        return []

    scope_label = "bank savings/current account cash flow" if scope == "bank" else "credit card spending"
    prompt = f"""
You are an elite personal wealth advisor and credit coach. Review the following {scope_label} analysis.
Generate 4 to 6 deep, highly personalized, smart, and actionable financial insights, budget warnings, or savings recommendations.

For each insight:
- Highlight specific transaction values, percentage spikes, or merchant names grounded in the evidence below.
- Provide a clear, friendly, actionable suggestion.
- Format cleanly using ONLY plain text and <strong> or <em> tags for emphasis.

Aggregated Statistics ({scope}):
- Net Outflow (Debits - Credits): ₹ {stats.get('net_spending', 0.0):,.2f}
- Gross Outflows (Debits): ₹ {stats.get('total_debited', 0.0):,.2f}
- Gross Inflows (Credits/Refunds): ₹ {stats.get('total_credited', 0.0):,.2f}
- Transactions Analyzed: {stats.get('num_transactions', 0)}
- Average Monthly Net: ₹ {stats.get('avg_monthly_spend', 0.0):,.2f}
- Top Categories: {json.dumps(stats.get('categories', [])[:5])}
- Top 5 Merchants/Channels: {json.dumps(stats.get('merchants', [])[:5])}

Most Recent Transactions (up to 50):
{json.dumps(context_sample, indent=2)}
"""
    raw_response = call_gemini_with_retry(
        active_client,
        prompt,
        model=model,
        response_mime_type="application/json",
        response_schema=_INSIGHTS_RESPONSE_SCHEMA,
        sleep_fn=sleep_fn,
    )
    cleaned_response = clean_json_response(raw_response)

    if cleaned_response:
        try:
            insights = json.loads(cleaned_response)
            if isinstance(insights, list):
                valid_insights: list[dict[str, Any]] = []
                for item in insights:
                    if isinstance(item, dict) and "type" in item and "message" in item:
                        item_type = str(item.get("type", "info")).lower()
                        if item_type not in _VALID_INSIGHT_TYPES:
                            item_type = "info"
                        valid_insights.append(
                            {
                                "type": item_type,
                                "message": str(item.get("message", "")),
                            }
                        )
                if cache_path and valid_insights:
                    cache.setdefault("__insights_cache__", {})[fingerprint] = valid_insights
                    save_cache(cache, cache_path)
                return valid_insights
        except Exception as e:
            print(f"Warning: Failed to parse JSON insights response: {e}", file=sys.stderr)

    return []
