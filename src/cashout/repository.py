import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TextIO

from .models import Transaction


class TransactionRepository:
    def load(self, path: Path) -> list[Transaction]:
        with open(path, newline="", encoding="utf-8-sig") as f:
            return self._parse(f)

    def _parse(self, f: TextIO) -> list[Transaction]:
        reader = csv.DictReader(f)
        transactions: list[Transaction] = []
        for row in reader:
            txn = self._parse_row(row)
            if txn is not None:
                transactions.append(txn)
        return transactions

    def _parse_row(self, row: dict[str, str]) -> Transaction | None:
        try:
            txn_date = datetime.strptime(
                row["Transaction Date"].strip(), "%d/%m/%Y"
            ).date()
            txn_type = row["Transaction Type"].strip()
            name = row["Transaction Description"].strip()

            debit_str = row["Debit Amount"].strip()
            credit_str = row["Credit Amount"].strip()
            balance_str = row.get("Balance", "").strip()

            if debit_str:
                amount = -Decimal(debit_str)
            elif credit_str:
                amount = Decimal(credit_str)
            else:
                return None

            balance = Decimal(balance_str) if balance_str else None

            return Transaction(
                date=txn_date,
                type=txn_type,
                name=name,
                amount=amount,
                balance=balance,
            )
        except (ValueError, KeyError, InvalidOperation):
            return None
