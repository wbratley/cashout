import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..models import RecurringPayment, Transaction
from .detection import _next_pay_from


@dataclass
class ManualEntry:
    name: str
    amount: Decimal
    interval_days: int


class ManualPaymentStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[ManualEntry]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text())
            return [
                ManualEntry(
                    name=e["name"],
                    amount=Decimal(e["amount"]),
                    interval_days=int(e["interval_days"]),
                )
                for e in data
            ]
        except (KeyError, ValueError, InvalidOperation):
            return []

    def add(self, entry: ManualEntry) -> None:
        entries = [e for e in self.load() if e.name.lower() != entry.name.lower()]
        entries.append(entry)
        data = [
            {"name": e.name, "amount": str(e.amount), "interval_days": e.interval_days}
            for e in entries
        ]
        self.path.write_text(json.dumps(data, indent=2))

    def to_recurring(
        self,
        transactions: list[Transaction],
        reference_date: date,
        pay_from: date | None = None,
    ) -> list[RecurringPayment]:
        return [
            _entry_to_recurring(e, transactions, reference_date, pay_from=pay_from)
            for e in self.load()
        ]


def _entry_to_recurring(
    entry: ManualEntry,
    transactions: list[Transaction],
    reference_date: date,
    pay_from: date | None = None,
) -> RecurringPayment:
    matches = sorted(
        [
            t for t in transactions
            if t.name.lower() == entry.name.lower() and t.amount < 0
        ],
        key=lambda t: t.date,
        reverse=True,
    )

    window_start = pay_from if pay_from is not None else reference_date.replace(day=1)
    window_end = _next_pay_from(window_start)

    if matches:
        last_date = matches[0].date
        paid_this_month = any(window_start <= t.date < window_end for t in matches)
    else:
        last_date = reference_date
        paid_this_month = False

    return RecurringPayment(
        name=entry.name,
        amount=entry.amount,
        interval_days=entry.interval_days,
        last_date=last_date,
        next_due=last_date + timedelta(days=entry.interval_days),
        paid_this_month=paid_this_month,
        is_income=False,
    )
