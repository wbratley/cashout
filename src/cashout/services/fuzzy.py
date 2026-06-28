from datetime import date, timedelta
from difflib import SequenceMatcher
from statistics import median as stats_median

from ..models import RecurringPayment, Transaction
from .detection import (
    _AMOUNT_VARIANCE,
    _INCOME_TYPES,
    _MIN_OCCURRENCES,
    _OUTGOING_TYPES,
    _decimal_median,
    _next_month_start,
    _next_pay_from,
)

_FUZZY_THRESHOLD = 0.6
_MIN_SPAN_DAYS = 60


class FuzzyDetectionService:
    def suggest(
        self,
        transactions: list[Transaction],
        detected: list[RecurringPayment],
        alias_map: dict[str, str],
        reference_date: date | None = None,
        pay_from: date | None = None,
    ) -> list[RecurringPayment]:
        ref = reference_date or date.today()

        detected_canonical = {p.name.lower().strip() for p in detected}
        excluded = (
            {k for k, v in alias_map.items() if v.lower().strip() in detected_canonical}
            | detected_canonical
        )

        results: list[RecurringPayment] = []

        for is_income, allowed_types in (
            (False, _OUTGOING_TYPES),
            (True, _INCOME_TYPES),
        ):
            unmatched = [
                t for t in transactions
                if t.type in allowed_types
                and alias_map.get(
                    t.name.lower().strip(), t.name.lower().strip()
                ).lower().strip() not in excluded
            ]

            raw_groups: dict[str, list[Transaction]] = {}
            for t in unmatched:
                raw_groups.setdefault(t.name.lower().strip(), []).append(t)

            clusters = _fuzzy_cluster(list(raw_groups.items()))

            for rep_name, txns, variants in clusters:
                if len(txns) < _MIN_OCCURRENCES:
                    continue
                result = _analyse_group_loose(
                    txns, ref, is_income, pay_from=pay_from, display_name=rep_name
                )
                if result is not None:
                    result.variants = variants
                    results.append(result)

        return results


def _analyse_group_loose(
    txns: list[Transaction],
    reference_date: date,
    is_income: bool,
    pay_from: date | None = None,
    display_name: str | None = None,
) -> RecurringPayment | None:
    sorted_txns = sorted(txns, key=lambda t: t.date)
    span = (sorted_txns[-1].date - sorted_txns[0].date).days
    if span < _MIN_SPAN_DAYS:
        return None

    amounts = [abs(t.amount) for t in sorted_txns]
    med = _decimal_median(amounts)
    if med == 0:
        return None
    if not all(abs(a - med) / med <= _AMOUNT_VARIANCE for a in amounts):
        return None
    report_amount = amounts[-1]

    intervals = [
        (sorted_txns[i + 1].date - sorted_txns[i].date).days
        for i in range(len(sorted_txns) - 1)
    ]
    interval_days = round(stats_median(intervals))

    window_start = pay_from if pay_from is not None else reference_date.replace(day=1)
    window_end = _next_pay_from(window_start)
    paid_this_month = any(window_start <= t.date < window_end for t in sorted_txns)
    last_date = sorted_txns[-1].date

    return RecurringPayment(
        name=display_name or sorted_txns[-1].name,
        amount=report_amount,
        interval_days=interval_days,
        last_date=last_date,
        next_due=last_date + timedelta(days=interval_days),
        paid_this_month=paid_this_month,
        is_income=is_income,
    )


def _fuzzy_cluster(
    name_groups: list[tuple[str, list[Transaction]]],
) -> list[tuple[str, list[Transaction], list[str]]]:
    """Greedy fuzzy clustering. Returns (rep_name, txns, variant_names) tuples."""
    clusters: list[list] = []  # [rep_name, txns, variant_names]

    for name, txns in name_groups:
        best_idx = None
        best_score = 0.0
        for i, cluster in enumerate(clusters):
            score = SequenceMatcher(None, name, cluster[0]).ratio()
            if score > best_score:
                best_score = score
                best_idx = i

        if best_idx is not None and best_score >= _FUZZY_THRESHOLD:
            clusters[best_idx][1].extend(txns)
            if name not in clusters[best_idx][2]:
                clusters[best_idx][2].append(name)
        else:
            clusters.append([name, list(txns), [name]])

    return [(c[0], c[1], c[2]) for c in clusters]
