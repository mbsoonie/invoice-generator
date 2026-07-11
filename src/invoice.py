"""Invoice .docx generation: filename handling, totals, and file output."""

import os
import re
from pathlib import Path

from templates.invoice_template import build_invoice

VAT_LABELS = {
    "swiss_8_1": "VAT ({rate:.1f}%)",
    "none": "VAT (none)",
    "reverse_charge": "VAT (reverse charge)",
}


def slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text).strip()
    return re.sub(r"[\s-]+", "_", text)


def format_amount(value: float, currency: str) -> str:
    if currency == "CHF":
        return f"{value:,.2f}".replace(",", "'")
    return f"{value:,.2f}"


def resolve_bank(profile: dict, currency: str) -> dict:
    """Pick the bank account a profile uses for a given invoice currency.

    Profiles with a single "bank" key use it regardless of currency (e.g. Soonie
    AG's one UBS account). Profiles with a "banks" key (currency -> bank dict)
    hold separate real-world accounts per currency (e.g. Matteo's personal UBS
    CHF account vs. Wise GBP account) — there is no safe generic fallback across
    currencies for those, so an unconfigured currency is a hard error rather than
    silently using the wrong account.
    """
    if "banks" in profile:
        if currency not in profile["banks"]:
            raise ValueError(
                f"No bank account configured for {profile['legal_name']} in {currency} "
                f"(configured: {', '.join(profile['banks'])})"
            )
        return profile["banks"][currency]
    return profile["bank"]


def suggest_invoice_number(pattern: str, year: int, counter: int) -> str:
    return pattern.replace("{YYYY}", str(year)).replace("{NNN}", f"{counter:03d}")


def compute_vat_amount(subtotal: float, vat_rate: float, vat_treatment: str) -> float:
    if vat_treatment == "swiss_8_1":
        return round(subtotal * vat_rate, 2)
    return 0.0


def build_vat_label(vat_rate: float, vat_treatment: str) -> str:
    template = VAT_LABELS.get(vat_treatment, VAT_LABELS["none"])
    return template.format(rate=vat_rate * 100)


def next_available_path(output_dir: Path, filename: str) -> Path:
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    candidate = output_dir / filename
    version = 2
    while candidate.exists():
        candidate = output_dir / f"{stem}-v{version}{suffix}"
        version += 1
    return candidate


def generate_invoice(form_data: dict, profile: dict, output_dir: Path) -> Path:
    """Assemble the invoice document from form data and write it to disk.

    form_data keys:
      counterpart: {legal_name, address_lines, attn, email}
      concerns, invoice_no, invoice_date, due_date_text, reference_text: str
      line_items: [{description, reference, amount}]  # amount is a float
      currency: str
      vat_rate: float
      vat_treatment: str ('swiss_8_1' | 'none' | 'reverse_charge')
      payment_terms_text: str
      payment_reference: str
      tranche_label: str  # used in the output filename

    profile: the billing entity issuing the invoice — one of
      config/soonie.yaml's `profiles` entries (e.g. Soonie AG or a personal
      profile), with keys {legal_name, address, register_number, vat_number,
      bank, signatory}. register_number/vat_number may be empty strings for
      an individual, in which case those lines are omitted from the document.
    """
    soonie = profile
    currency = form_data["currency"]
    bank = resolve_bank(profile, currency)

    subtotal = sum(item["amount"] for item in form_data["line_items"])
    vat_amount = compute_vat_amount(subtotal, form_data["vat_rate"], form_data["vat_treatment"])
    total_due = subtotal + vat_amount

    line_items = [
        {
            "description": item["description"],
            "reference": item["reference"],
            "amount_formatted": format_amount(item["amount"], currency),
        }
        for item in form_data["line_items"]
    ]

    data = {
        "soonie": {
            "legal_name": soonie["legal_name"],
            "address_lines": [
                line
                for line in [
                    soonie["address"]["line1"],
                    soonie["address"]["line2"],
                    f"{soonie['address']['postal_code']} {soonie['address']['city']}, {soonie['address']['country']}",
                ]
                if line
            ],
            "register_number": soonie["register_number"],
            "vat_number": soonie["vat_number"],
            "email": soonie["signatory"]["email"],
        },
        "counterpart": form_data["counterpart"],
        "concerns": form_data["concerns"],
        "invoice_no": form_data["invoice_no"],
        "invoice_date": form_data["invoice_date"],
        "due_date_text": form_data["due_date_text"],
        "reference_text": form_data["reference_text"],
        "line_items": line_items,
        "currency": currency,
        "subtotal_formatted": f"{currency} {format_amount(subtotal, currency)}",
        "vat_label": build_vat_label(form_data["vat_rate"], form_data["vat_treatment"]),
        "vat_amount_formatted": f"{currency} {format_amount(vat_amount, currency)}",
        "total_due_formatted": f"{currency} {format_amount(total_due, currency)}",
        "payment_terms_text": form_data["payment_terms_text"],
        "bank": {
            "account_holder": bank["account_holder"],
            "bank_name": bank["bank_name"],
            "iban": bank["iban"],
            "swift_bic": bank["swift_bic"],
        },
        "payment_reference": form_data["payment_reference"],
        "footer_contact_email": soonie["signatory"]["email"],
    }

    doc = build_invoice(data)

    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{form_data['invoice_no']}_{slugify(form_data['counterpart']['legal_name'])}_{slugify(form_data['tranche_label'])}.docx"
    path = next_available_path(output_dir, filename)
    doc.save(path)
    return path, subtotal, vat_amount, total_due


def open_file(path: Path) -> None:
    os.startfile(path)
