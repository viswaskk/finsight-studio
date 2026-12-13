import pytest
from conftest import FakePdfPage, FakePdfReader

from finsight import parser
from finsight.models import UnsupportedStatementError
from finsight.parsers import discover_pdf_files, parse_pdf_batch


def test_unsupported_issuer_raises_explicit_error(monkeypatch):
    reader = FakePdfReader([FakePdfPage(text="Random Bank Monthly Summary\nNo known issuer")])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    with pytest.raises(UnsupportedStatementError, match="Unsupported statement format"):
        parser.parse_pdf("unknown_bank.pdf", "JOHN DOE", "")


def test_hdfc_cc_continuation_page_upi_header_pin_code_and_cr_merchant(monkeypatch):
    page0 = FakePdfPage(
        text="HDFC Bank\nInfinia Credit Card Statement\nCard No: 4375 XXXX XXXX 1234",
        visitor_tokens=[
            "Domestic Transactions",
            "UPI",  # Must NOT false-trigger past_header via endswith('PI')
            "JOHN DOE",
            "HEADER ROW",
            "19/10/2025| 00:57",
            "ACME CR",  # Merchant ending in CR must stay debit & keep full name
            "560001",  # 6-digit PIN inside description must NOT become points
            "BANGALORE",
            "42",  # Store ID before plain text must NOT become points
            "MAIN ROAD",
            "+ 150",
            "1,500.00",
        ],
    )
    page1 = FakePdfPage(
        text="Infinia Credit Card Statement\nPage 2 of 2",
        visitor_tokens=[
            "Page 2 of 2",
            "20/10/2025| 14:20",
            "ZOMATO ORDER",
            "+ 50",
            "500.00",
            "TOTAL AMOUNT",
        ],
    )
    reader = FakePdfReader([page0, page1])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("multi.pdf", "JOHN DOE", "")
    assert len(txs) == 2

    assert txs[0].amount == pytest.approx(-1500.0)
    assert txs[0].points == 150
    assert "ACME CR" in txs[0].description
    assert "560001" in txs[0].description
    assert "42" in txs[0].description

    assert txs[1].amount == pytest.approx(-500.0)
    assert txs[1].points == 50
    assert txs[1].description == "ZOMATO ORDER"


def test_hdfc_bank_mr_narration_wrapped_desc_and_missing_opening_balance(monkeypatch, capsys):
    page0 = FakePdfPage(
        text="\n".join(
            [
                "HDFC Bank",
                "Statement of account",
                "Account No : 00010100009012",
                "Date Narration Chq./Ref.No. Value Dt",
                "01/05/26 NEFT TO MR. SHARMA REF001 01/05/26 500.00 9,500.00",
                "RENT MAY 2026",
                "02/05/26 SALARY CREDIT REF002 02/05/26 50,000.00 59,500.00",
                "Page No .: 1",
            ]
        )
    )
    page1 = FakePdfPage(
        text="\n".join(
            [
                "MR. JOHN DOE",
                "Account No : 00010100009012",
                "03/05/26 UPI-GROCERY REF003 03/05/26 1,200.00 58,300.00",
                "STATEMENT SUMMARY :-",
            ]
        )
    )
    reader = FakePdfReader([page0, page1])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("hdfc_no_open.pdf", "JOHN DOE", "")
    captured = capsys.readouterr()
    assert "opening balance" in captured.err.lower()
    assert len(txs) == 3

    # Missing opening balance: first debit must NOT become positive, and wrapped lines must stay attached
    assert txs[0].amount == pytest.approx(-500.0)
    assert "MR. SHARMA" in txs[0].description
    assert "RENT MAY 2026" in txs[0].description

    # Second transaction inferred via running balance 59500 - 9500 = +50000
    assert txs[1].amount == pytest.approx(50000.0)
    # Continuation page resumed cleanly on date line after MR. JOHN DOE header
    assert txs[2].amount == pytest.approx(-1200.0)


def test_icici_optional_points_variable_serial_and_no_zero_footer(monkeypatch):
    text = "\n".join(
        [
            "ICICI Bank",
            "Coral Credit Card",
            "Card Number: 4315 XXXX XXXX 8888",
            "05/05/2026 123456789 CAFE MOCHA 450.00",
            "06/05/2026 123456789012 REFUND ITEM - 200.00 CR",
            "07/05/2026 12345678901 INCOMPLETE TRAILING ROW",
        ]
    )
    reader = FakePdfReader([FakePdfPage(text=text)])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("icici_edge.pdf", "JOHN DOE", "")
    assert len(txs) == 2
    assert txs[0].points == 0
    assert txs[0].amount == pytest.approx(-450.0)
    assert txs[1].points == 0
    assert txs[1].amount == pytest.approx(200.0)


def test_sbi_format_b_one_page_account_non_numeric_dot_and_trailing_flush(monkeypatch):
    text = "\n".join(
        [
            "State Bank of India",
            "Relationship Summary",
            "Account Number: 0000007766551122",
            "01/05/2026 01/05/2026 TRANSFER TO",
            "WWW.AMAZON.IN REF 1.2.3 10.00",  # dot in narration must not crash float()
            "- 750.00 - 10,000.00",
            "02/05/2026 02/05/2026 CASHBACK - - 250.00 10,250.00",
        ]
    )
    reader = FakePdfReader([FakePdfPage(text=text)])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("sbi_1page.pdf", "JOHN DOE", "")
    assert len(txs) == 2
    assert txs[0].card == "SBI Savings A/C (*1122)"
    assert txs[0].amount == pytest.approx(-750.0)
    assert "WWW.AMAZON.IN" in txs[0].description
    assert txs[1].amount == pytest.approx(250.0)


def test_deduplication_across_overlapping_files_preserves_intra_file_duplicates(monkeypatch, tmp_path):
    same_page = FakePdfPage(
        text="\n".join(
            [
                "ICICI Bank",
                "Card Number: 4315 XXXX XXXX 3456",
                "05/05/2026 12345678901 SWIGGY ORDER 5 350.00",
                "05/05/2026 12345678902 SWIGGY ORDER 5 350.00",
            ]
        )
    )
    f1 = tmp_path / "stmt_may.pdf"
    f2 = tmp_path / "stmt_may_june.pdf"
    f3 = tmp_path / "stmt_unknown.pdf"
    for f in (f1, f2, f3):
        f.write_bytes(b"%PDF-1.4")

    def fake_reader(path):
        if str(path).endswith("stmt_unknown.pdf"):
            return FakePdfReader([FakePdfPage(text="Unknown Bank Statement")])
        return FakePdfReader([same_page])

    monkeypatch.setattr(parser.pypdf, "PdfReader", fake_reader)

    # Non-strict mode skips bad file and deduplicates overlapping statements while keeping intra-file duplicate pair
    res = parse_pdf_batch([str(f1), str(f2), str(f3)], "JOHN DOE", "", strict=False)
    assert len(res.merged_transactions) == 2
    assert res.duplicates_removed == 2
    assert len(res.skipped_files) == 1
    assert res.skipped_files[0][0].endswith("stmt_unknown.pdf")

    with pytest.raises(UnsupportedStatementError):
        parse_pdf_batch([str(f1), str(f3)], "JOHN DOE", "", strict=True)


def test_discover_pdf_files_recursive_vs_non_recursive(tmp_path):
    sub = tmp_path / "nested"
    sub.mkdir()
    top_pdf = tmp_path / "a.pdf"
    nested_pdf = sub / "b.PDF"
    other = tmp_path / "notes.txt"
    top_pdf.write_text("x", encoding="utf-8")
    nested_pdf.write_text("x", encoding="utf-8")
    other.write_text("x", encoding="utf-8")

    assert discover_pdf_files(str(tmp_path), recursive=True) == sorted([str(top_pdf), str(nested_pdf)])
    assert discover_pdf_files(str(tmp_path), recursive=False) == [str(top_pdf)]
