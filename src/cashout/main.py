import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import cyclopts
from rich.console import Console
from rich.prompt import Confirm

from .models import RecurringPayment
from .repository import TransactionRepository
from .services.detection import (
    RecurringDetectionService,
    _build_alias_map,
    filter_bounced_dds,
)
from .services.fuzzy import FuzzyDetectionService
from .services.manual import ManualEntry, ManualPaymentStore
from .services.report import ReportService, ReportSummary

app = cyclopts.App(name="cashout", help="Monthly cash-flow summary from Halifax CSV.")
_console = Console()

_ALIASES_FILE = Path("aliases.json")
_MANUAL_FILE = Path("manual.json")


@app.default
def main(
    csv_path: Path,
    *,
    month: str | None = None,
    pay_day: int = 28,
) -> None:
    """Analyse a Halifax CSV export and print a cash-flow summary."""
    ref_date = date.fromisoformat(f"{month}-01") if month else date.today()
    pay_from = ref_date.replace(day=pay_day)

    alias_dict: dict[str, list[str]] = {}
    if _ALIASES_FILE.exists():
        alias_dict = json.loads(_ALIASES_FILE.read_text())

    manual_store = ManualPaymentStore(_MANUAL_FILE)
    manual_names = {e.name.lower() for e in manual_store.load()}
    for name in manual_names:
        alias_dict.setdefault(name, [])

    alias_map = _build_alias_map(alias_dict)

    transactions = TransactionRepository().load(csv_path)
    clean = filter_bounced_dds(transactions)

    recurring = RecurringDetectionService().detect(
        transactions, reference_date=ref_date, aliases=alias_dict, pay_from=pay_from
    )
    manual_recurring = manual_store.to_recurring(clean, ref_date, pay_from=pay_from)
    detected_names = {r.name.lower() for r in recurring}
    recurring += [r for r in manual_recurring if r.name.lower() not in detected_names]

    all_fuzzy = FuzzyDetectionService().suggest(
        clean, recurring, alias_map, reference_date=ref_date, pay_from=pay_from
    )
    confirmed_keys = {k.lower() for k in alias_dict}
    detected_lower = {r.name.lower() for r in recurring}
    for r in all_fuzzy:
        if r.name.lower() in confirmed_keys and r.name.lower() not in detected_lower:
            recurring.append(r)
            detected_lower.add(r.name.lower())
    suggestions = [s for s in all_fuzzy if s.name.lower() not in detected_lower]

    summary = ReportService().build(
        clean, recurring, reference_date=ref_date, suggestions=suggestions, pay_from=pay_from
    )
    _render(summary)

    if summary.suggestions and Confirm.ask("Save suggestions to aliases.json?"):
        _save_suggestions(_ALIASES_FILE, summary.suggestions)


def _save_suggestions(path: Path, suggestions: list[RecurringPayment]) -> None:
    existing: dict[str, list[str]] = {}
    if path.exists():
        existing = json.loads(path.read_text())

    added = []
    for p in suggestions:
        if p.name in existing:
            continue
        alts = [v for v in p.variants if v != p.name]
        existing[p.name] = alts
        added.append(p.name)

    path.write_text(json.dumps(existing, indent=2))
    if added:
        names = ", ".join(added)
        _console.print(
            f"\n[dim]Saved {len(added)} suggestion(s) to {path}: {names}[/dim]"
        )


@app.command
def add(name: str, amount: str, *, interval: int = 30) -> None:
    """Manually add a recurring payment to manual.json."""
    try:
        dec_amount = Decimal(amount)
    except InvalidOperation:
        _console.print(f"[red]Invalid amount: {amount}[/red]")
        return
    ManualPaymentStore(_MANUAL_FILE).add(ManualEntry(name, dec_amount, interval))
    _console.print(
        f"[green]Added:[/green] {name}  £{dec_amount:,.2f}  every {interval} days"
    )


def _render(summary: ReportSummary) -> None:
    month_str = summary.month.strftime("%B %Y")
    _console.rule(f"[bold cyan]CASHOUT — {month_str}[/bold cyan]")
    _console.print()

    def _row(label: str, amount: Decimal, style: str = "") -> None:
        val = f"£{amount:>10,.2f}"
        text = f"  {label:<22}  "
        if style:
            _console.print(f"{text}[{style}]{val}[/{style}]")
        else:
            _console.print(f"{text}{val}")

    _row("Committed this month", summary.committed, "bold")
    _row("Paid so far", summary.paid_so_far, "green")
    _row("Still coming", summary.still_coming, "yellow")
    _console.print()
    if summary.balance is not None:
        _row("Current balance", summary.balance, "bold")
    if summary.free_money is not None:
        _row("Free money", summary.free_money, "bold green")

    if summary.outgoings:
        _console.print()
        _console.rule("[bold]OUTGOINGS[/bold]")

        def _key(p: RecurringPayment) -> tuple:
            due = p.next_due if not p.paid_this_month else date.min
            return (not p.paid_this_month, due, p.name)

        for p in sorted(summary.outgoings, key=_key):
            if p.paid_this_month:
                status = "[green]✓ paid[/green]"
            else:
                status = f"[yellow]due {_ordinal(p.next_due.day)}[/yellow]"
            _console.print(f"  {p.name:<28} £{p.amount:>8,.2f}   {status}")

    if summary.income:
        _console.print()
        _console.rule("[bold]INCOME[/bold]")
        for p in summary.income:
            if p.paid_this_month:
                status = "[green]✓ received[/green]"
            else:
                status = f"[yellow]due {_ordinal(p.next_due.day)}[/yellow]"
            _console.print(f"  {p.name:<28} £{p.amount:>8,.2f}   {status}")

    if summary.suggestions:
        _console.print()
        _console.rule("[bold]SUGGESTIONS[/bold]")
        _console.print(
            "  [dim]Possible recurring payments — add to aliases.json to confirm[/dim]"
        )
        _console.print()
        for p in sorted(summary.suggestions, key=lambda p: p.name):
            _console.print(f"  {p.name:<28} £{p.amount:>8,.2f}")
            if len(p.variants) > 1:
                _console.print(f"  [dim]  variants: {', '.join(p.variants)}[/dim]")

    _console.print()
    _console.rule()


def _ordinal(n: int) -> str:
    if 11 <= n % 100 <= 13:
        return f"{n}th"
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


if __name__ == "__main__":
    app()
