from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass
class Transaction:
    date: date
    type: str  # DD, DEB, FPO, FPI
    name: str
    amount: Decimal  # negative = outgoing, positive = incoming
    balance: Decimal | None


@dataclass
class RecurringPayment:
    name: str
    amount: Decimal  # absolute value, always positive
    interval_days: int
    last_date: date
    next_due: date
    paid_this_month: bool
    is_income: bool
    variants: list[str] = field(default_factory=list)
