from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from finsight.config import load_budgets

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_load_budgets_valid_and_invalid_entries(tmp_path: Path, capsys) -> None:
    budgets_file = tmp_path / "budgets.json"
    budgets_file.write_text(
        json.dumps(
            {
                "Food & Dining": 12000,
                "Shopping": 15000.5,
                "BadBool": True,
                "Negative": -500,
                "Zero": 0,
                "BadString": "1000",
                "NullVal": None,
            }
        ),
        encoding="utf-8",
    )

    loaded = load_budgets(str(budgets_file))
    assert loaded == {"Food & Dining": 12000.0, "Shopping": 15000.5}

    stderr = capsys.readouterr().err
    assert "BadBool" in stderr
    assert "Negative" in stderr
    assert "Zero" in stderr
    assert "BadString" in stderr
    assert "NullVal" in stderr


def test_load_budgets_missing_returns_empty_dict(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert load_budgets("does_not_exist.json") == {}


def test_load_budgets_resolves_config_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "budgets.json").write_text(
        json.dumps({"Groceries": 8000}),
        encoding="utf-8",
    )

    loaded = load_budgets("budgets.json")
    assert loaded == {"Groceries": 8000.0}


def test_offline_templates_contain_no_external_urls() -> None:
    html_text = (REPO_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
    css_text = (REPO_ROOT / "templates" / "dashboard_assets" / "dashboard.css").read_text(
        encoding="utf-8"
    )
    js_text = (REPO_ROOT / "templates" / "dashboard_assets" / "dashboard.js").read_text(
        encoding="utf-8"
    )
    core_text = (REPO_ROOT / "templates" / "dashboard_assets" / "dashboard_core.js").read_text(
        encoding="utf-8"
    )

    url_pattern = re.compile(r"https?://", re.IGNORECASE)
    external_js_pattern = re.compile(r"https?://(?!(?:127\.0\.0\.1|localhost)\b)", re.IGNORECASE)
    assert not url_pattern.search(html_text), "External URL found in templates/dashboard.html"
    assert not url_pattern.search(css_text), "External URL found in dashboard.css"
    assert not external_js_pattern.search(js_text), "External URL found in dashboard.js"
    assert not url_pattern.search(core_text), "External URL found in dashboard_core.js"


def test_dashboard_cli_e2e_with_budgets_and_assets(tmp_path: Path) -> None:
    budgets_file = tmp_path / "budgets.json"
    budgets_file.write_text(
        json.dumps({"Food & Dining": 10000, "Travel": 15000}),
        encoding="utf-8",
    )
    out_html = tmp_path / "dashboard.html"
    demo_csv = REPO_ROOT / "assets" / "demo_data.csv"

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "finsight.dashboard",
            "--csv",
            str(demo_csv),
            "--budgets",
            str(budgets_file),
            "--output",
            str(out_html),
            "--no-serve",
            "--no-open",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert out_html.exists()

    data_file = tmp_path / "dashboard_data.json"
    assert data_file.exists()
    payload = json.loads(data_file.read_text(encoding="utf-8"))
    assert payload["budgets"] == {"Food & Dining": 10000.0, "Travel": 15000.0}
    assert len(payload["transactions"]) == 28

    assets_dir = tmp_path / "dashboard_assets"
    expected_assets = {
        "chart.umd.min.js",
        "dashboard_core.js",
        "dashboard.css",
        "dashboard.js",
    }
    assert expected_assets.issubset({p.name for p in assets_dir.iterdir()})
