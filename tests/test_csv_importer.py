from pathlib import Path

import pytest

from finsight.parsers.csv_importer import load_transactions_from_csv


def test_load_demo_csv_preserves_credit_and_bank_types():
    demo = Path(__file__).resolve().parent.parent / "assets" / "demo_data.csv"
    txs = load_transactions_from_csv(str(demo))
    assert len(txs) == 28
    assert any(tx["account_type"] == "bank" and "Savings Account" in tx["card"] for tx in txs)
    assert any(tx["account_type"] == "credit" and "Infinia" in tx["card"] for tx in txs)


def test_load_hdfc_portal_csv_with_bom_preamble_and_withdrawal_deposit(tmp_path):
    csv_file = tmp_path / "hdfc_portal.csv"
    content = (
        "\ufeffAccount Summary Export\n"
        "Account Number:,00010100009012\n"
        "\n"
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        '01/05/26,UPI-SWIGGY ORDER,REF123,01/05/26,"1,250.50",,98749.50\n'
        '02-May-2026,NEFT SALARY CREDIT,REF124,02-May-2026,-,"75,000.00",173749.50\n'
        ",Closing Balance,,,,,\n"
    )
    csv_file.write_text(content, encoding="utf-8")

    txs = load_transactions_from_csv(str(csv_file), default_card="HDFC Savings (*9012)")
    assert len(txs) == 2

    assert txs[0]["amount"] == pytest.approx(-1250.50)
    assert txs[0]["card"] == "HDFC Savings (*9012)"
    assert txs[0]["account_type"] == "bank"
    assert txs[0]["date"].strftime("%Y-%m-%d") == "2026-05-01"

    assert txs[1]["amount"] == pytest.approx(75000.0)
    assert txs[1]["date"].strftime("%Y-%m-%d") == "2026-05-02"


def test_load_icici_and_amount_cr_dr_variants(tmp_path):
    csv_file = tmp_path / "icici_portal.csv"
    content = (
        "S No.,Value Date,Transaction Date,Transaction Remarks,Withdrawal Amount (INR),Deposit Amount (INR)\n"
        '1,05-05-2026,04-05-2026,AMAZON INDIA,"2,100.00",\n'
        '2,06-05-2026,06-05-2026,REFUND AMAZON,,"500.00"\n'
    )
    csv_file.write_text(content, encoding="utf-8")

    txs = load_transactions_from_csv(
        str(csv_file),
        default_card="ICICI Coral (*1111)",
        default_account_type="credit",
    )
    assert len(txs) == 2
    assert txs[0]["date"].strftime("%Y-%m-%d") == "2026-05-04"
    assert txs[0]["amount"] == pytest.approx(-2100.0)
    assert txs[0]["account_type"] == "credit"
    assert txs[1]["amount"] == pytest.approx(500.0)

    cr_dr_file = tmp_path / "crdr.csv"
    cr_dr_file.write_text(
        "Txn Date,Description,Amount,Type\n"
        '01/05/2026,ZOMATO,"450.00",Dr\n'
        '02/05/2026,CASHBACK,"100.00 Cr",\n',
        encoding="utf-8",
    )
    crdr_txs = load_transactions_from_csv(str(cr_dr_file), default_card="Test Card")
    assert len(crdr_txs) == 2
    assert crdr_txs[0]["amount"] == pytest.approx(-450.0)
    assert crdr_txs[1]["amount"] == pytest.approx(100.0)


def test_csv_without_recognizable_headers_raises(tmp_path):
    bad_file = tmp_path / "bad.csv"
    bad_file.write_text("foo,bar,baz\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header row"):
        load_transactions_from_csv(str(bad_file))
