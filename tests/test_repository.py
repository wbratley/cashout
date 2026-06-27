import io
from datetime import date
from decimal import Decimal

from cashout.repository import TransactionRepository

_CSV = """\
Transaction Date,Transaction Type,Sort Code,Account Number,Transaction Description,Debit Amount,Credit Amount,Balance
03/06/2026,DD,'12-00-34,12345678,SKY MOBILE,156.55,,522.25
03/06/2026,DD,'12-00-34,12345678,O2,54.51,,678.80
17/04/2026,FPI,'12-34-56,12345678,JAMES MAY,,25.00,25.76
"""


def _parse(text: str):
    return TransactionRepository()._parse(io.StringIO(text))


def test_parses_debit_dd():
    txns = _parse(_CSV)
    sky = next(t for t in txns if t.name == "SKY MOBILE")
    assert sky.date == date(2026, 6, 3)
    assert sky.type == "DD"
    assert sky.amount == Decimal("-156.55")
    assert sky.balance == Decimal("522.25")


def test_parses_credit_fpi():
    txns = _parse(_CSV)
    fpi = next(t for t in txns if t.name == "JAMES MAY")
    assert fpi.date == date(2026, 4, 17)
    assert fpi.type == "FPI"
    assert fpi.amount == Decimal("25.00")
    assert fpi.balance == Decimal("25.76")


def test_all_rows_parsed():
    txns = _parse(_CSV)
    assert len(txns) == 3


def test_empty_csv_returns_empty_list():
    header = "Transaction Date,Transaction Type,Sort Code,Account Number,Transaction Description,Debit Amount,Credit Amount,Balance\n"
    assert _parse(header) == []
