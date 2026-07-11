"""invoices.json read/write, invoice numbering, and duplicate detection."""

import json
import re
from pathlib import Path


def load_ledger(ledger_path: Path) -> list:
    if not ledger_path.exists():
        return []
    with open(ledger_path, "r", encoding="utf-8") as f:
        return json.load(f)


def append_record(ledger_path: Path, record: dict) -> None:
    records = load_ledger(ledger_path)
    records.append(record)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger_path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)


def next_invoice_number(ledger_path: Path, pattern: str, year: int) -> str:
    prefix = pattern.replace("{YYYY}", str(year)).split("{NNN}")[0]
    max_counter = 0
    for record in load_ledger(ledger_path):
        invoice_no = record.get("invoice_no", "")
        if invoice_no.startswith(prefix):
            match = re.search(r"(\d+)$", invoice_no)
            if match:
                max_counter = max(max_counter, int(match.group(1)))
    counter = max_counter + 1
    return pattern.replace("{YYYY}", str(year)).replace("{NNN}", f"{counter:03d}")


def find_prior_for_counterpart(ledger_path: Path, counterpart: str, exclude_invoice_no: str | None = None) -> list:
    """Return ledger records previously issued to this counterpart, most recent first."""
    matches = [
        record
        for record in load_ledger(ledger_path)
        if record.get("counterpart", "").strip().lower() == counterpart.strip().lower()
        and record.get("invoice_no") != exclude_invoice_no
    ]
    return list(reversed(matches))


def find_duplicate(ledger_path: Path, counterpart: str, article_reference: str, contract_hash: str | None):
    """Return the matching ledger record if this counterpart + article + contract
    hash combination was already invoiced. Returns None if contract_hash is unknown
    (manual entry, no contract uploaded) since a reliable match isn't possible."""
    if not contract_hash:
        return None
    for record in load_ledger(ledger_path):
        same_counterpart = record.get("counterpart", "").strip().lower() == counterpart.strip().lower()
        same_article = record.get("article_reference", "").strip().lower() == article_reference.strip().lower()
        same_contract = record.get("contract_hash") == contract_hash
        if same_counterpart and same_article and same_contract:
            return record
    return None
