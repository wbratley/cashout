from datetime import date, timedelta
from decimal import Decimal
from statistics import median as stats_median

from ..models import RecurringPayment, Transaction


def filter_bounced_dds(transactions: list[Transaction]) -> list[Transaction]:
    """Remove DD entries that were returned same-day for the same amount."""
    returned = {
        (t.date, t.amount)
        for t in transactions
        if "RETURNED" in t.name.upper() and t.amount > 0
    }
    return [
        t for t in transactions
        if not (t.type == "DD" and t.amount < 0 and (t.date, abs(t.amount)) in returned)
    ]

_OUTGOING_TYPES = frozenset({"DD", "DEB", "FPO"})
_INCOME_TYPES = frozenset({"FPI"})

_INTERVAL_BANDS: tuple[tuple[int, int], ...] = (
    (25, 35),  # monthly
)
_MIN_OCCURRENCES = 3
_INTERVAL_MATCH_THRESHOLD = 0.50
_CV_THRESHOLD = 0.25
_AMOUNT_VARIANCE = Decimal("0.20")
_HISTORICAL_VARIANCE = Decimal("0.05")


def _build_alias_map(aliases: dict[str, list[str]]) -> dict[str, str]:
    """Returns lower_variant -> canonical_display mapping."""
    m: dict[str, str] = {}
    for canonical, alts in aliases.items():
        m[canonical.lower().strip()] = canonical
        for alt in alts:
            m[alt.lower().strip()] = canonical
    return m


class RecurringDetectionService:
    def detect(
        self,
        transactions: list[Transaction],
        reference_date: date | None = None,
        aliases: dict[str, list[str]] | None = None,
        pay_from: date | None = None,
    ) -> list[RecurringPayment]:
        ref = reference_date or date.today()
        pf = pay_from or ref.replace(day=1)
        alias_map = _build_alias_map(aliases or {})
        results: list[RecurringPayment] = []

        for is_income, allowed_types in (
            (False, _OUTGOING_TYPES),
            (True, _INCOME_TYPES),
        ):
            filtered = [t for t in transactions if t.type in allowed_types]
            groups: dict[str, list[Transaction]] = {}
            for t in filtered:
                key = alias_map.get(t.name.lower().strip(), t.name.lower().strip())
                groups.setdefault(key, []).append(t)

            for key, txns in groups.items():
                if len(txns) < _MIN_OCCURRENCES:
                    continue
                display = alias_map.get(key.lower().strip(), None)
                result = _analyse_group(txns, ref, is_income, pay_from=pf, display_name=display)
                if result is not None:
                    results.append(result)
                else:
                    results.extend(_split_and_analyse(txns, ref, is_income, pay_from=pf, display_name=display))

        return results


def _analyse_group(
    txns: list[Transaction],
    reference_date: date,
    is_income: bool,
    pay_from: date | None = None,
    display_name: str | None = None,
) -> RecurringPayment | None:
    sorted_txns = sorted(txns, key=lambda t: t.date)

    intervals = [
        (sorted_txns[i + 1].date - sorted_txns[i].date).days
        for i in range(len(sorted_txns) - 1)
    ]

    median_interval = _classify_interval(intervals)
    if median_interval is None:
        return None

    amounts = [abs(t.amount) for t in sorted_txns]
    if not _amounts_consistent(amounts) and not _is_price_increase(amounts):
        return None
    report_amount = amounts[-1]

    window_start = pay_from if pay_from is not None else reference_date.replace(day=1)
    window_end = _next_pay_from(window_start)
    paid_this_month = any(window_start <= t.date < window_end for t in sorted_txns)

    last_date = sorted_txns[-1].date

    return RecurringPayment(
        name=display_name or sorted_txns[-1].name,
        amount=report_amount,
        interval_days=median_interval,
        last_date=last_date,
        next_due=last_date + timedelta(days=median_interval),
        paid_this_month=paid_this_month,
        is_income=is_income,
    )


def _split_and_analyse(
    txns: list[Transaction],
    reference_date: date,
    is_income: bool,
    pay_from: date | None = None,
    display_name: str | None = None,
) -> list[RecurringPayment]:
    """When a group fails analysis, try every amount-based split into two sub-groups.

    Returns results from the first split where both halves independently pass.
    Same-day entries (e.g. two foreign-fee tiers on one purchase date) are a sign
    of a single fee type with variable amounts, not two separate subscriptions.
    """
    dates = [t.date for t in txns]
    if len(dates) != len(set(dates)):
        return []

    sorted_txns = sorted(txns, key=lambda t: abs(t.amount))

    for split in range(_MIN_OCCURRENCES, len(sorted_txns) - _MIN_OCCURRENCES + 1):
        low = sorted_txns[:split]
        high = sorted_txns[split:]
        r_low = _analyse_group(low, reference_date, is_income, pay_from=pay_from, display_name=display_name)
        r_high = _analyse_group(high, reference_date, is_income, pay_from=pay_from, display_name=display_name)
        if r_low is not None and r_high is not None:
            return [r_low, r_high]

    return []


def _classify_interval(intervals: list[int]) -> int | None:
    if not intervals:
        return None
    n = len(intervals)
    for lo, hi in _INTERVAL_BANDS:
        in_band = sum(1 for g in intervals if lo <= g <= hi)
        if in_band / n >= _INTERVAL_MATCH_THRESHOLD:
            mean = sum(intervals) / n
            if mean == 0:
                return None
            variance = sum((g - mean) ** 2 for g in intervals) / n
            cv = variance**0.5 / mean
            if cv < _CV_THRESHOLD:
                return round(stats_median(intervals))
    return None


def _amounts_consistent(amounts: list[Decimal]) -> bool:
    if not amounts:
        return False
    med = _decimal_median(amounts)
    if med == 0:
        return False
    return all(abs(a - med) / med <= _AMOUNT_VARIANCE for a in amounts)


def _is_price_increase(amounts: list[Decimal]) -> bool:
    """True when all prior entries are very tightly consistent and the last one diverges.

    Handles annual-renewal price changes that push the newest payment outside the
    normal variance window while all historical payments were essentially identical.
    """
    if len(amounts) <= _MIN_OCCURRENCES:
        return False
    historical = amounts[:-1]
    hist_med = _decimal_median(historical)
    if hist_med == 0:
        return False
    return (
        all(abs(a - hist_med) / hist_med <= _HISTORICAL_VARIANCE for a in historical)
        and abs(amounts[-1] - hist_med) / hist_med > _AMOUNT_VARIANCE
    )


def _decimal_median(values: list[Decimal]) -> Decimal:
    result = stats_median(values)
    if not isinstance(result, Decimal):
        result = Decimal(str(result))
    return result.quantize(Decimal("0.01"))


def _next_month_start(d: date) -> date:
    if d.month == 12:
        return d.replace(year=d.year + 1, month=1, day=1)
    return d.replace(month=d.month + 1, day=1)


def _next_pay_from(d: date) -> date:
    if d.month == 12:
        return d.replace(year=d.year + 1, month=1)
    return d.replace(month=d.month + 1)
