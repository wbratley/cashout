from datetime import date
from decimal import Decimal

from cashout.models import RecurringPayment, Transaction
from cashout.services.report import ReportService

_REF = date(2026, 6, 15)


def _txn(d: date, balance: Decimal | None = None) -> Transaction:
    return Transaction(
        date=d, type="DD", name="test", amount=Decimal("-1"), balance=balance
    )


def _outgoing(
    name: str, amount: Decimal, next_due: date, paid: bool
) -> RecurringPayment:
    return RecurringPayment(
        name=name,
        amount=amount,
        interval_days=30,
        last_date=date(2026, 5, 1),
        next_due=next_due,
        paid_this_month=paid,
        is_income=False,
    )


def _income(name: str, amount: Decimal, paid: bool) -> RecurringPayment:
    return RecurringPayment(
        name=name,
        amount=amount,
        interval_days=30,
        last_date=date(2026, 5, 25),
        next_due=date(2026, 6, 25),
        paid_this_month=paid,
        is_income=True,
    )


def test_committed_equals_paid_plus_still_coming():
    txns = [_txn(date(2026, 6, 15), Decimal("2000"))]
    recurring = [
        _outgoing("Netflix", Decimal("17.99"), date(2026, 6, 5), paid=True),
        _outgoing("Council Tax", Decimal("180.00"), date(2026, 6, 20), paid=False),
    ]
    summary = ReportService().build(txns, recurring, reference_date=_REF)
    assert summary.committed == summary.paid_so_far + summary.still_coming


def test_paid_so_far_only_counts_paid():
    txns = [_txn(date(2026, 6, 15), Decimal("2000"))]
    recurring = [
        _outgoing("Netflix", Decimal("17.99"), date(2026, 6, 5), paid=True),
        _outgoing("Council Tax", Decimal("180.00"), date(2026, 6, 20), paid=False),
    ]
    summary = ReportService().build(txns, recurring, reference_date=_REF)
    assert summary.paid_so_far == Decimal("17.99")
    assert summary.still_coming == Decimal("180.00")


def test_free_money_equals_balance_minus_still_coming():
    txns = [_txn(date(2026, 6, 15), Decimal("2100"))]
    recurring = [
        _outgoing("Council Tax", Decimal("180.00"), date(2026, 6, 20), paid=False)
    ]
    summary = ReportService().build(txns, recurring, reference_date=_REF)
    assert summary.free_money == Decimal("2100") - Decimal("180.00")


def test_payment_due_next_month_not_included():
    txns = [_txn(date(2026, 6, 15), Decimal("1000"))]
    recurring = [
        _outgoing("Quarterly", Decimal("100.00"), date(2026, 7, 1), paid=False)
    ]
    summary = ReportService().build(txns, recurring, reference_date=_REF)
    assert summary.committed == Decimal("0")
    assert summary.still_coming == Decimal("0")


def test_income_not_included_in_outgoing_totals():
    txns = [_txn(date(2026, 6, 15), Decimal("3000"))]
    recurring = [_income("EMPLOYER", Decimal("3200.00"), paid=True)]
    summary = ReportService().build(txns, recurring, reference_date=_REF)
    assert summary.committed == Decimal("0")
    assert len(summary.income) == 1


def test_balance_from_most_recent_transaction():
    txns = [
        _txn(date(2026, 6, 1), Decimal("500")),
        _txn(date(2026, 6, 15), Decimal("2000")),
        _txn(date(2026, 6, 10), Decimal("1000")),
    ]
    summary = ReportService().build(txns, [], reference_date=_REF)
    assert summary.balance == Decimal("2000")
