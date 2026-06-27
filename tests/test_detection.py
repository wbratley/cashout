import io
from datetime import date
from decimal import Decimal

from cashout.models import Transaction
from cashout.repository import TransactionRepository
from cashout.services.detection import RecurringDetectionService

_SKY_CSV = """\
Transaction Date,Transaction Type,Sort Code,Account Number,Transaction Description,Debit Amount,Credit Amount,Balance
03/06/2026,DD,'12-00-34,12345678,SKY MOBILE,156.55,,522.25
01/05/2026,DD,'12-00-34,12345678,SKY MOBILE,156.55,,2759.49
01/04/2026,DD,'12-00-34,12345678,SKY MOBILE,156.55,,859.75
"""

_REF = date(2026, 6, 20)


def _txn(d: date, name: str, amount: Decimal, txn_type: str = "DD") -> Transaction:
    return Transaction(
        date=d, type=txn_type, name=name, amount=amount, balance=None
    )


def test_detects_monthly_recurring():
    txns = [
        _txn(date(2026, 3, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 4, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 5, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 6, 15), "NETFLIX", Decimal("-17.99")),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert len(result) == 1
    assert result[0].name == "NETFLIX"
    assert result[0].amount == Decimal("17.99")
    assert not result[0].is_income


def test_ignores_irregular_intervals():
    txns = [
        _txn(date(2026, 1, 1), "AMAZON", Decimal("-9.99")),
        _txn(date(2026, 1, 8), "AMAZON", Decimal("-9.99")),   # gap 7 (weekly)
        _txn(date(2026, 2, 15), "AMAZON", Decimal("-9.99")),  # gap 38 (no band)
        _txn(date(2026, 3, 1), "AMAZON", Decimal("-9.99")),   # gap 14 (fortnightly)
    ]
    # intervals [7, 38, 14]: no band reaches 70%
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert result == []


def test_ignores_varying_amounts():
    txns = [
        _txn(date(2026, 3, 1), "AMAZON", Decimal("-9.99")),
        _txn(date(2026, 4, 1), "AMAZON", Decimal("-149.99")),
        _txn(date(2026, 5, 1), "AMAZON", Decimal("-14.99")),
        _txn(date(2026, 6, 1), "AMAZON", Decimal("-199.00")),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert result == []


def test_detects_income():
    txns = [
        _txn(date(2026, 3, 25), "EMPLOYER LTD", Decimal("3200.00"), "FPI"),
        _txn(date(2026, 4, 25), "EMPLOYER LTD", Decimal("3200.00"), "FPI"),
        _txn(date(2026, 5, 25), "EMPLOYER LTD", Decimal("3200.00"), "FPI"),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert len(result) == 1
    assert result[0].is_income
    assert result[0].amount == Decimal("3200.00")


def test_paid_this_month():
    txns = [
        _txn(date(2026, 3, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 4, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 5, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 6, 15), "NETFLIX", Decimal("-17.99")),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert result[0].paid_this_month is True


def test_not_paid_this_month():
    txns = [
        _txn(date(2026, 3, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 4, 15), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 5, 15), "NETFLIX", Decimal("-17.99")),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert result[0].paid_this_month is False


def test_sky_mobile_detected():
    # Exact data from user's CSV: 01/04, 01/05, 03/06 — gaps 30 and 33 days
    txns = [
        _txn(date(2026, 4, 1), "SKY MOBILE", Decimal("-156.55")),
        _txn(date(2026, 5, 1), "SKY MOBILE", Decimal("-156.55")),
        _txn(date(2026, 6, 3), "SKY MOBILE", Decimal("-156.55")),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=date(2026, 6, 7))
    assert len(result) == 1, f"Expected 1 result, got {len(result)}"
    assert result[0].name == "SKY MOBILE"
    assert result[0].amount == Decimal("156.55")


def test_sky_mobile_detected_via_csv():
    txns = TransactionRepository()._parse(io.StringIO(_SKY_CSV))
    assert len(txns) == 3, f"Parser only returned {len(txns)} transactions: {txns}"
    result = RecurringDetectionService().detect(txns, reference_date=date(2026, 6, 7))
    assert len(result) == 1, (
        f"Expected 1 result, got {len(result)}. "
        f"Parsed txns: {[(t.date, t.type, t.name, t.amount) for t in txns]}"
    )


def test_below_minimum_occurrences_ignored():
    txns = [
        _txn(date(2026, 4, 1), "NETFLIX", Decimal("-17.99")),
        _txn(date(2026, 5, 1), "NETFLIX", Decimal("-17.99")),
    ]
    result = RecurringDetectionService().detect(txns, reference_date=_REF)
    assert result == []
