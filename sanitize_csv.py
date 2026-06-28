"""Strip non-essential columns from a Halifax CSV and optionally scrub keywords."""

import csv
import re
import sys
from pathlib import Path

_KEEP = [
    "Transaction Date",
    "Transaction Type",
    "Transaction Description",
    "Debit Amount",
    "Credit Amount",
    "Balance",
]

_DROP = {"Sort Code", "Account Number"}


def sanitize(src: Path, keywords: list[str]) -> None:
    pattern = re.compile(
        "|".join(re.escape(k) for k in keywords), re.IGNORECASE
    ) if keywords else None

    with open(src, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        writer = csv.DictWriter(sys.stdout, fieldnames=_KEEP, lineterminator="\n")
        writer.writeheader()
        for row in reader:
            desc = row.get("Transaction Description", "")
            if pattern:
                desc = pattern.sub("***", desc)
            writer.writerow({
                "Transaction Date": row.get("Transaction Date", ""),
                "Transaction Type": row.get("Transaction Type", ""),
                "Transaction Description": desc,
                "Debit Amount": row.get("Debit Amount", ""),
                "Credit Amount": row.get("Credit Amount", ""),
            })


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        print("Usage: sanitize_csv.py <file.csv> [keyword ...]", file=sys.stderr)
        sys.exit(1)
    sanitize(Path(args[0]), args[1:])
