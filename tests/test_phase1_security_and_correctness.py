import json
import re
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from finsight import dashboard, parser  # noqa: E402


def _http_get(url: str):
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def test_server_binds_localhost_and_allowlists_files(tmp_path):
    # Prepare an isolated output directory containing both allowed and sensitive files
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    html_path = out_dir / "dashboard.html"
    data_path = out_dir / "dashboard_data.json"

    dashboard.copy_dashboard_assets(str(PROJECT_ROOT / "templates"), str(html_path))
    data_path.write_text(json.dumps({"transactions": []}), encoding="utf-8")

    # Sensitive files colocated in the output directory must NEVER be served
    (out_dir / "cards.json").write_text('{"1234": "secret"}', encoding="utf-8")
    (out_dir / "gemini_cache.json").write_text('{"secret": "pii"}', encoding="utf-8")
    config_dir = out_dir / "config"
    config_dir.mkdir()
    (config_dir / "categories.json").write_text("{}", encoding="utf-8")

    httpd, port = dashboard.create_dashboard_server(str(html_path), host="127.0.0.1", port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        assert httpd.server_address[0] == "127.0.0.1"
        base = f"http://127.0.0.1:{port}"

        for allowed_path, expected_ct in [
            ("/", "text/html"),
            ("/dashboard.html", "text/html"),
            ("/dashboard_data.json", "application/json"),
            ("/dashboard_assets/chart.umd.min.js", "application/javascript"),
            ("/dashboard_assets/dashboard.css", "text/css"),
            ("/dashboard_assets/dashboard_core.js", "application/javascript"),
            ("/dashboard_assets/dashboard.js", "application/javascript"),
        ]:
            status, headers, body = _http_get(base + allowed_path)
            assert status == 200, f"Expected 200 for {allowed_path}, got {status}"
            assert expected_ct in headers.get("Content-Type", "")
            assert headers.get("Access-Control-Allow-Origin") is None
            assert headers.get("X-Content-Type-Options") == "nosniff"
            assert headers.get("Cache-Control") == "no-store"
            assert len(body) > 0

        for blocked_path in [
            "/cards.json",
            "/gemini_cache.json",
            "/config/categories.json",
            "/dashboard_assets/../cards.json",
            "/dashboard_assets/%2e%2e/cards.json",
            "/dashboard_assets/unknown.js",
            "/README.md",
        ]:
            status, headers, _ = _http_get(base + blocked_path)
            assert status == 404, f"Expected 404 for {blocked_path}, got {status}"
            assert headers.get("Access-Control-Allow-Origin") is None
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_offline_dashboard_has_no_external_urls_and_vendored_chartjs():
    html_text = (PROJECT_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
    css_text = (PROJECT_ROOT / "templates" / "dashboard_assets" / "dashboard.css").read_text(encoding="utf-8")
    assert not re.search(r'<script[^>]+src=["\']https?://', html_text, re.IGNORECASE)
    assert not re.search(r'<link[^>]+href=["\']https?://', html_text, re.IGNORECASE)
    assert not re.search(r'https?://', css_text, re.IGNORECASE)
    assert "./dashboard_assets/dashboard.css" in html_text
    assert "./dashboard_assets/chart.umd.min.js" in html_text
    assert "./dashboard_assets/dashboard_core.js" in html_text
    assert "./dashboard_assets/dashboard.js" in html_text

    chart_js = PROJECT_ROOT / "templates" / "dashboard_assets" / "chart.umd.min.js"
    assert chart_js.is_file()
    assert chart_js.stat().st_size > 100_000


def test_accounting_bank_payment_and_credit_only_months_and_income_category():
    categories = dashboard.load_categories("categories.json")
    txs = [
        # Bank account outflow that matches payment keywords must remain a real outflow, not is_payment
        {
            "date": datetime(2026, 5, 10, 9, 0),
            "description": "AUTOPAY CREDIT CARD PAYMENT - 123",
            "points": 0,
            "amount": -15000.0,
            "card": "HDFC Savings (*1111)",
            "account_type": "bank",
        },
        # Bank account credit-only month (no outflows in 2026-06)
        {
            "date": datetime(2026, 6, 5, 15, 30),
            "description": "INTEREST CREDIT",
            "points": 0,
            "amount": 1250.0,
            "card": "HDFC Savings (*1111)",
            "account_type": "bank",
        },
        # Credit card bill repayment should be flagged is_payment=True
        {
            "date": datetime(2026, 5, 12, 12, 0),
            "description": "CREDIT CARD PAYMENT",
            "points": 0,
            "amount": 5000.0,
            "card": "HDFC Infinia (*2222)",
            "account_type": "credit",
        },
        # Credit card spend
        {
            "date": datetime(2026, 5, 15, 20, 0),
            "description": "SWIGGY ORDER + 295",
            "points": 0,
            "amount": -1000.0,
            "card": "HDFC Infinia (*2222)",
            "account_type": "credit",
        },
    ]

    analysis = dashboard.calculate_analysis(txs, categories)
    formatted = analysis["transactions"]

    bank_autopay = formatted[0]
    assert bank_autopay["is_payment"] is False
    # Bank narration suffix "- 123" must not be stripped
    assert bank_autopay["description"].endswith("- 123")

    cc_payment = formatted[2]
    assert cc_payment["is_payment"] is True

    cc_spend = formatted[3]
    assert cc_spend["points"] == 295
    assert cc_spend["description"] == "SWIGGY ORDER"

    # Negative bank payment debits must not be treated as positive credits
    assert analysis["total_credited"] == pytest.approx(5000.0 + 1250.0)
    assert analysis["total_debited"] == pytest.approx(15000.0 + 1000.0)

    # Credit-only month 2026-06 and Income category must appear in lists
    assert "2026-06" in analysis["unique_months"]
    assert "Income" in analysis["categories_list"]


def test_get_clean_merchant_strips_multidigit_points():
    assert dashboard.get_clean_merchant("UNKNOWN STORE + 295", {}) == "Unknown Store"
    assert dashboard.get_clean_merchant("UNKNOWN STORE + 1,295", {}) == "Unknown Store"


def test_parser_load_categories_resolves_config_fallback(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    loaded = parser.load_categories("categories.json")
    assert "Food & Dining" in loaded
    assert "Payment" in loaded


def test_resolve_password_precedence(monkeypatch):
    monkeypatch.setenv("FINSIGHT_PDF_PASSWORD", "from-env")
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": "from-prompt")

    assert parser.resolve_password("from-cli", prompt_password=True) == "from-cli"
    assert parser.resolve_password("", prompt_password=True) == "from-prompt"
    assert parser.resolve_password("", prompt_password=False) == "from-env"

    monkeypatch.delenv("FINSIGHT_PDF_PASSWORD")
    assert parser.resolve_password("", prompt_password=False) == ""
