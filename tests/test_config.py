import json
from pathlib import Path

from finsight import config, paths


def test_word_boundary_categorization_prevents_substring_false_positives():
    categories = config.load_categories("categories.json")

    assert config.categorize_transaction("CHOCOLATE BOUTIQUE", categories) == "Uncategorized"
    assert config.categorize_transaction("BALTIMORE BAKERY", categories) == "Food & Dining"
    assert config.categorize_transaction("BALTIMORE STORE", categories) == "Uncategorized"
    assert config.categorize_transaction("SPARK LABS", categories) == "Uncategorized"
    assert config.categorize_transaction("ZEPTO INSTANT", categories) == "Groceries"
    assert config.categorize_transaction("SALARY CREDIT", categories) == "Income"
    assert config.categorize_transaction("CAFE NILOUFER CHAI", categories) == "Food & Dining"


def test_local_categories_override_deep_merges_without_duplicates(tmp_path):
    base_path = tmp_path / "categories.json"
    local_path = tmp_path / "categories.local.json"

    base_path.write_text(
        json.dumps({"Food & Dining": ["SWIGGY", "ZOMATO"], "Travel": ["UBER"]}),
        encoding="utf-8",
    )
    local_path.write_text(
        json.dumps({"Food & Dining": ["swiggy", "CAFE NILOUFER"], "Pets": ["HEADS UP FOR TAILS"]}),
        encoding="utf-8",
    )

    merged = config.load_categories(str(base_path))
    assert merged["Food & Dining"] == ["SWIGGY", "ZOMATO", "CAFE NILOUFER"]
    assert merged["Travel"] == ["UBER"]
    assert merged["Pets"] == ["HEADS UP FOR TAILS"]


def test_get_clean_merchant_and_bill_payment_and_resolve_path(monkeypatch, tmp_path):
    categories = config.load_categories("categories.json")

    assert config.get_clean_merchant("SWIGGY SUPERBITE BANGALORE", categories) == "Swiggy"
    assert config.get_clean_merchant("ACME PVT LTD MUMBAI + 295", {}) == "Acme"
    assert config.is_bill_payment("AUTOPAY CREDIT CARD PAYMENT") is True
    assert config.is_bill_payment("SWIGGY ORDER") is False

    monkeypatch.chdir(tmp_path)
    resolved = paths.resolve_config_path("categories.json")
    assert resolved is not None
    assert Path(resolved).name == "categories.json"
    assert Path(resolved).is_file()
    assert paths.resolve_config_path("does_not_exist_xyz.json") is None
