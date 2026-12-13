import json
from datetime import datetime, timedelta
from types import SimpleNamespace

from finsight import dashboard, gemini


class _FakeHttpError(Exception):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class _FakeModels:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict] = []

    def generate_content(self, *, model: str, contents: str, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        text = self._handler(model=model, contents=contents, config=config, call_index=len(self.calls))
        return SimpleNamespace(text=text)


class _FakeClient:
    def __init__(self, handler) -> None:
        self.models = _FakeModels(handler)


def test_pii_scrubbing_and_cache_dedup_across_reference_numbers(tmp_path):
    raw_a = "UPI-SWIGGY-swiggy@okicici-9876543210-UTR12345678-4375 1234 5678 9012-user@example.com"
    raw_b = "UPI-SWIGGY-swiggy@okicici-9123456789-UTR99998888-4375 1234 5678 9012-other@example.com"

    scrub_a = gemini.scrub_description_for_llm(raw_a, strict=False)
    scrub_b = gemini.scrub_description_for_llm(raw_b, strict=False)
    assert scrub_a == scrub_b
    assert "9876543210" not in scrub_a
    assert "UTR12345678" not in scrub_a
    assert "4375 1234 5678 9012" not in scrub_a
    assert "user@example.com" not in scrub_a
    assert "@okicici" not in scrub_a

    strict_a = gemini.scrub_description_for_llm("UPI-MR. JOHN DOE-john@okaxis-9876543210", strict=True)
    assert "john" not in strict_a.lower()
    assert "JOHN DOE" not in strict_a

    def handler(*, contents, **_kwargs):
        return json.dumps(
            [
                {
                    "description": scrub_a,
                    "category": "Food & Dining",
                    "merchant": "Swiggy",
                    "counterparty": "Swiggy",
                    "description_type": "merchant_purchase",
                }
            ]
        )

    client = _FakeClient(handler)
    cache_file = tmp_path / "gemini_cache.json"
    txs = [
        {"date": datetime(2026, 5, 1), "description": raw_a, "amount": -300.0, "is_payment": False},
        {"date": datetime(2026, 5, 2), "description": raw_b, "amount": -400.0, "is_payment": False},
    ]

    enriched = gemini.enrich_transactions_with_gemini(
        txs,
        api_key="fake-key",
        categories_config={"Food & Dining": ["SWIGGY"]},
        cache_path=str(cache_file),
        client=client,
    )
    assert len(client.models.calls) == 1
    assert enriched[0]["description"] == raw_a  # Local raw narration preserved
    assert enriched[0]["merchant"] == "Swiggy"
    assert enriched[1]["merchant"] == "Swiggy"


def test_incremental_atomic_cache_saves_batch1_when_batch2_fails(tmp_path):
    cache_file = tmp_path / "cache.json"

    def handler(*, contents, call_index, **_kwargs):
        if call_index == 2:
            raise _FakeHttpError("401 Unauthorized", status_code=401)
        # Parse input descriptions back from prompt
        marker = "Input Descriptions:\n"
        arr_text = contents.split(marker, 1)[1].strip()
        descs = json.loads(arr_text)
        return json.dumps(
            [
                {
                    "description": d,
                    "category": "Shopping",
                    "merchant": d.title(),
                    "counterparty": d.title(),
                    "description_type": "merchant_purchase",
                }
                for d in descs
            ]
        )

    client = _FakeClient(handler)
    txs = [
        {"date": datetime(2026, 5, 1), "description": f"MERCHANT_{i:03d}", "amount": -100.0, "is_payment": False}
        for i in range(60)
    ]

    gemini.enrich_transactions_with_gemini(
        txs,
        api_key="fake-key",
        categories_config={"Shopping": []},
        cache_path=str(cache_file),
        client=client,
    )
    saved = json.loads(cache_file.read_text(encoding="utf-8"))
    # Batch 1 (50 items) must be preserved on disk even though batch 2 failed
    assert len(saved) == 50


def test_retry_backoff_on_429_and_no_retry_on_401():
    delays: list[float] = []
    attempts = {"429": 0, "401": 0}

    def handler_429(**_kwargs):
        attempts["429"] += 1
        if attempts["429"] < 3:
            raise _FakeHttpError("429 Resource Exhausted", status_code=429)
        return '[{"type": "info", "message": "ok"}]'

    client_429 = _FakeClient(handler_429)
    out = gemini.call_gemini_with_retry(
        client_429,
        "prompt",
        max_retries=3,
        base_delay=0.5,
        sleep_fn=delays.append,
    )
    assert out == '[{"type": "info", "message": "ok"}]'
    assert attempts["429"] == 3
    assert delays == [0.5, 1.0]

    def handler_401(**_kwargs):
        attempts["401"] += 1
        raise _FakeHttpError("401 Invalid API Key", status_code=401)

    client_401 = _FakeClient(handler_401)
    delays_401: list[float] = []
    out_401 = gemini.call_gemini_with_retry(
        client_401,
        "prompt",
        max_retries=3,
        base_delay=0.5,
        sleep_fn=delays_401.append,
    )
    assert out_401 is None
    assert attempts["401"] == 1
    assert delays_401 == []


def test_insights_uses_most_recent_50_and_sha256_cache(tmp_path):
    cache_file = tmp_path / "insights_cache.json"
    base_dt = datetime(2026, 1, 1)
    txs = [
        {
            "date": base_dt + timedelta(days=i),
            "description": f"TX_ITEM_{i:02d}",
            "category": "Shopping",
            "merchant": f"Merchant{i:02d}",
            "amount": -100.0,
            "is_payment": False,
            "account_type": "credit",
        }
        for i in range(70)
    ]
    stats = {"net_spending": 7000.0, "total_debited": 7000.0, "total_credited": 0.0, "num_transactions": 70}

    def handler(*, contents, **_kwargs):
        assert "TX_ITEM_69" in contents
        assert "TX_ITEM_20" in contents
        assert "TX_ITEM_00" not in contents
        return json.dumps([{"type": "info", "message": "Recent 50 analyzed"}])

    client = _FakeClient(handler)
    first = gemini.generate_gemini_insights(
        stats,
        txs,
        api_key="fake-key",
        scope="credit",
        cache_path=str(cache_file),
        client=client,
    )
    assert len(first) == 1
    assert len(client.models.calls) == 1

    # Second call with identical inputs must hit SHA-256 cache (zero extra API calls)
    second = gemini.generate_gemini_insights(
        stats,
        txs,
        api_key="fake-key",
        scope="credit",
        cache_path=str(cache_file),
        client=client,
    )
    assert second == first
    assert len(client.models.calls) == 1

    # Model change invalidates SHA-256 fingerprint
    third = gemini.generate_gemini_insights(
        stats,
        txs,
        api_key="fake-key",
        model="gemini-3.8-flash",
        scope="credit",
        cache_path=str(cache_file),
        client=client,
    )
    assert len(third) == 1
    assert len(client.models.calls) == 2


def test_dashboard_pipeline_standardizes_skips_payments_and_separates_tab_insights(monkeypatch, tmp_path):
    cache_file = tmp_path / "pipeline_cache.json"
    calls: list[dict] = []

    def handler(*, model, contents, **_kwargs):
        calls.append({"model": model, "contents": contents})
        if "Input Descriptions:" in contents:
            marker = "Input Descriptions:\n"
            descs = json.loads(contents.split(marker, 1)[1].strip())
            # Credit card bill repayment must NEVER be sent to Gemini enrichment
            assert all("CREDIT CARD PAYMENT" not in d for d in descs)
            # Point suffix "+ 295" should already have been standardized off before Gemini
            assert all("+ 295" not in d for d in descs)
            return json.dumps(
                [
                    {
                        "description": d,
                        "category": "Income" if "SALARY" in d else "Food & Dining",
                        "merchant": "Employer" if "SALARY" in d else "Swiggy",
                        "counterparty": "Employer" if "SALARY" in d else "Swiggy",
                        "description_type": "salary" if "SALARY" in d else "merchant_purchase",
                    }
                    for d in descs
                ]
            )
        if "(credit)" in contents:
            # Bank salary must NOT turn credit net spending negative
            assert "Net Outflow (Debits - Credits): ₹ 1,200.00" in contents
            return json.dumps([{"type": "info", "message": "Credit spend insight"}])
        assert "(bank)" in contents
        return json.dumps([{"type": "success", "message": "Bank savings insight"}])

    monkeypatch.setattr(gemini, "create_gemini_client", lambda _key: _FakeClient(handler))

    categories = {"Food & Dining": ["SWIGGY"], "Payment": ["CREDIT CARD PAYMENT"], "Income": ["SALARY"]}
    txs = [
        {
            "date": datetime(2026, 5, 1),
            "description": "SWIGGY ORDER + 295",
            "points": 0,
            "amount": -1200.0,
            "card": "HDFC Infinia (*1234)",
            "account_type": "credit",
        },
        {
            "date": datetime(2026, 5, 2),
            "description": "CREDIT CARD PAYMENT",
            "points": 0,
            "amount": 1200.0,
            "card": "HDFC Infinia (*1234)",
            "account_type": "credit",
        },
        {
            "date": datetime(2026, 5, 5),
            "description": "SALARY CREDIT",
            "points": 0,
            "amount": 75000.0,
            "card": "SBI Savings (*9012)",
            "account_type": "bank",
        },
    ]

    result = dashboard.build_dashboard_analysis(
        txs,
        categories,
        api_key="fake-key",
        gemini_cache=str(cache_file),
    )

    assert len(calls) == 3  # 1 enrich batch + 1 credit insight + 1 bank insight
    assert result["gemini_insights_by_tab"]["credit"][0]["message"] == "Credit spend insight"
    assert result["gemini_insights_by_tab"]["bank"][0]["message"] == "Bank savings insight"
    assert result["gemini_insights"][0]["message"] == "Credit spend insight"
    assert result["transactions"][0]["points"] == 295
    assert result["transactions"][0]["description"] == "SWIGGY ORDER"
