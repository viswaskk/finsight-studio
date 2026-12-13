import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_demo_csv_end_to_end_pipeline(tmp_path):
    out_html = tmp_path / "dashboard.html"
    cmd = [
        sys.executable,
        str(PROJECT_ROOT / "generate_dashboard.py"),
        "--csv",
        str(PROJECT_ROOT / "assets" / "demo_data.csv"),
        "--output",
        str(out_html),
        "--no-serve",
        "--no-open",
    ]
    res = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"stderr:\n{res.stderr}\nstdout:\n{res.stdout}"

    out_json = tmp_path / "dashboard_data.json"
    assert out_html.is_file()
    assert out_json.is_file()
    assert (tmp_path / "dashboard_assets" / "chart.umd.min.js").is_file()
    assert (tmp_path / "dashboard_assets" / "dashboard_core.js").is_file()

    payload = json.loads(out_json.read_text(encoding="utf-8"))
    for key in ("generated_at", "transactions", "categories_list", "months_options", "unique_months"):
        assert key in payload

    txs = payload["transactions"]
    assert len(txs) == 28
    assert all(tx["category"] != "Uncategorized" for tx in txs), [
        tx for tx in txs if tx["category"] == "Uncategorized"
    ]
    assert "Income" in payload["categories_list"]
    assert any(tx["description"] == "CREDIT CARD PAYMENT" and tx["is_payment"] is True for tx in txs)


def test_parse_statement_wrapper_help():
    res = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "parse_statement.py"), "--help"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "--prompt-password" in res.stdout
