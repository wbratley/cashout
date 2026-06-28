from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..models import RecurringPayment, Transaction


@dataclass
class ReportSummary:
    month: date
    committed: Decimal
    paid_so_far: Decimal
    still_coming: Decimal
    balance: Decimal | None
    free_money: Decimal | None
    outgoings: list[RecurringPayment]
    income: list[RecurringPayment]
    suggestions: list[RecurringPayment] = field(default_factory=list)


class ReportService:
    def build(
        self,
        transactions: list[Transaction],
        recurring: list[RecurringPayment],
        reference_date: date | None = None,
        suggestions: list[RecurringPayment] | None = None,
        pay_from: date | None = None,
    ) -> ReportSummary:
        ref = reference_date or date.today()
        window_start = pay_from if pay_from is not None else ref.replace(day=1)
        window_end = _next_pay_from(window_start)

        outgoings = [r for r in recurring if not r.is_income]
        income_recurring = [r for r in recurring if r.is_income]

        this_month = []
        for r in outgoings:
            if r.paid_this_month:
                this_month.append(r)
            else:
                due = _project_due(r, window_start)
                if due < window_end:
                    r.next_due = due
                    this_month.append(r)

        paid_so_far = sum(
            (r.amount for r in this_month if r.paid_this_month),
            Decimal(0),
        )
        still_coming = sum(
            (r.amount for r in this_month if not r.paid_this_month),
            Decimal(0),
        )

        sorted_txns = sorted(transactions, key=lambda t: t.date, reverse=True)
        balance = next(
            (t.balance for t in sorted_txns if t.balance is not None), None
        )
        free_money = balance - still_coming if balance is not None else None

        return ReportSummary(
            month=window_start.replace(day=1),
            committed=paid_so_far + still_coming,
            paid_so_far=paid_so_far,
            still_coming=still_coming,
            balance=balance,
            free_money=free_money,
            outgoings=this_month,
            income=income_recurring,
            suggestions=suggestions or [],
        )


def _project_due(payment: RecurringPayment, from_date: date) -> date:
    due = payment.next_due
    while due < from_date:
        due += timedelta(days=payment.interval_days)
    return due


def _next_month_start(d: date) -> date:
    if d.month == 12:
        return d.replace(year=d.year + 1, month=1, day=1)
    return d.replace(month=d.month + 1, day=1)


def _next_pay_from(d: date) -> date:
    if d.month == 12:
        return d.replace(year=d.year + 1, month=1)
    return d.replace(month=d.month + 1)
