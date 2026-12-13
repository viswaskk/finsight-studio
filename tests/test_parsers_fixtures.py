import pytest
from conftest import FakePdfPage, FakePdfReader

from finsight import parser


def test_parse_hdfc_credit_card_fixture(monkeypatch):
    page0 = FakePdfPage(
        text="HDFC Bank\nInfinia Credit Card Statement\nCard No: 4375 XXXX XXXX 1234",
        visitor_tokens=[
            "Domestic Transactions",
            "JOHN DOE",
            "SKIP HEADER",
            "19/10/2025| 00:57",
            "SWIGGY ORDER",
            "+ 295",
            "1,250.00",
            "20/10/2025| 11:00",
            "MERCHANT REFUND",
            "500.00 Cr",
            "International Transactions",
            "JOHN DOE",
            "SKIP HEADER",
            "26/09/2025 | 13:33",
            "AGODA BOOKING",
            "USD 50.00",
            "+ 100",
            "4,250.50",
            "TOTAL AMOUNT",
        ],
    )
    reader = FakePdfReader([page0])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("statement.pdf", "JOHN DOE", "")
    assert len(txs) == 3

    assert txs[0].card == "HDFC Infinia (*1234)"
    assert txs[0].account_type == "credit"
    assert txs[0].amount == pytest.approx(-1250.0)
    assert txs[0].points == 295
    assert txs[0].description == "SWIGGY ORDER"

    assert txs[1].amount == pytest.approx(500.0)
    assert txs[1].description == "MERCHANT REFUND"

    assert txs[2].amount == pytest.approx(-4250.50)
    assert txs[2].points == 100
    assert "USD 50.00" in txs[2].description


def test_parse_hdfc_bank_running_balance_fixture(monkeypatch):
    text = "\n".join(
        [
            "HDFC Bank",
            "Statement of account",
            "Account No : 00010100009012",
            "Opening Balance",
            "10,000.00",
            "Date Narration Chq./Ref.No. Value Dt",
            "01/05/26 UPI-SWIGGY REF123 01/05/26 500.00 9,500.00",
            "02/05/26 SALARY CREDIT",
            "EMP001 02/05/26 50,000.00 59,500.00",
            "STATEMENT SUMMARY :-",
        ]
    )
    reader = FakePdfReader([FakePdfPage(text=text)])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("hdfc_bank.pdf", "JOHN DOE", "")
    assert len(txs) == 2
    assert txs[0].account_type == "bank"
    assert txs[0].card == "HDFC Savings A/C (*9012)"
    assert txs[0].amount == pytest.approx(-500.0)
    assert txs[1].amount == pytest.approx(50000.0)
    assert "SALARY CREDIT" in txs[1].description


def test_parse_icici_credit_card_fixture(monkeypatch):
    text = "\n".join(
        [
            "ICICI Bank",
            "Amazon Pay ICICI Credit Card",
            "Card Number: 4315 XXXX XXXX 3456",
            "05/05/2026 12345678901 AMAZON PAY INDIA 25 1,250.00",
            "06/05/2026 12345678902 AMAZON REFUND",
            "ORDER 999 0 500.00 CR",
        ]
    )
    reader = FakePdfReader([FakePdfPage(text=text)])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("icici.pdf", "JOHN DOE", "")
    assert len(txs) == 2
    assert txs[0].card == "Amazon Pay ICICI (*3456)"
    assert txs[0].account_type == "credit"
    assert txs[0].points == 25
    assert txs[0].amount == pytest.approx(-1250.0)

    assert txs[1].amount == pytest.approx(500.0)
    assert "ORDER 999" in txs[1].description


def test_parse_sbi_format_a_monthly_fixture(monkeypatch):
    text = "\n".join(
        [
            "State Bank of India",
            "TRANSACTION DETAILS",
            "SAVING ACCOUNT",
            "0000001234569012",
            "01-05-26 UPI/SWIGGY 0 450.00 9,550.00",
            "02-05-26 INTEREST CREDIT 120.00 0 9,670.00",
        ]
    )
    reader = FakePdfReader([FakePdfPage(text=text)])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("sbi_a.pdf", "JOHN DOE", "")
    assert len(txs) == 2
    assert txs[0].account_type == "bank"
    assert txs[0].card == "SBI Savings A/C (*9012)"
    assert txs[0].amount == pytest.approx(-450.0)
    assert txs[1].amount == pytest.approx(120.0)


def test_parse_sbi_format_b_custom_fixture(monkeypatch):
    page0 = FakePdfPage(text="State Bank of India\nRelationship Summary\nCIF Number: 123456789")
    page1 = FakePdfPage(
        text="\n".join(
            [
                ":Account Number",
                "Name",
                "Branch",
                "IFSC",
                "MICR",
                "Currency",
                "Status",
                "0000009988774321",
                "01/05/2026 01/05/2026 UPI-ZOMATO - 300.00 - 9,700.00",
                "02/05/2026 02/05/2026 NEFT SALARY",
                "COMPANY LTD",
                "- - 25,000.00 34,700.00",
            ]
        )
    )
    reader = FakePdfReader([page0, page1])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("sbi_b.pdf", "JOHN DOE", "")
    assert len(txs) == 2
    assert txs[0].account_type == "bank"
    assert txs[0].card == "SBI Savings A/C (*4321)"
    assert txs[0].amount == pytest.approx(-300.0)
    assert txs[1].amount == pytest.approx(25000.0)
    assert "NEFT SALARY" in txs[1].description


def test_pdf_password_permutations_and_failure(monkeypatch):
    page0 = FakePdfPage(
        text="ICICI Bank\nCard Number: 4315 XXXX XXXX 3456\n05/05/2026 12345678901 AMAZON 5 100.00"
    )
    reader = FakePdfReader([page0], encrypted=True, valid_passwords=["SECRET99"])
    monkeypatch.setattr(parser.pypdf, "PdfReader", lambda _path: reader)

    txs = parser.parse_pdf("locked.pdf", "JOHN DOE", "wrong;secret99")
    assert len(txs) == 1

    with pytest.raises(ValueError, match="Failed to decrypt"):
        parser.parse_pdf("locked.pdf", "JOHN DOE", "wrong1;wrong2")
