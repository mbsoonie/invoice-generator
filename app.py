"""Soonie Invoice Generator - Streamlit entry point."""

from datetime import date
from pathlib import Path

import streamlit as st

from src.config import ConfigError, load_api_key, load_soonie_config, load_zefix_credentials
from src.extract import extract_contract_fields
from src.ingest import IngestError, archive_contract, compute_sha256, extract_text
from src.invoice import (
    build_vat_label,
    compute_vat_amount,
    format_amount,
    generate_invoice,
    open_file,
)
from src.ledger import append_record, find_duplicate, next_invoice_number
from src.registry import RegistryError, compare_to_contract, is_valid_uid, lookup_company, normalize_uid

PROJECT_ROOT = Path(__file__).resolve().parent
CONTRACTS_DIR = PROJECT_ROOT / "contracts"
OUTPUT_DIR = PROJECT_ROOT / "output"
LEDGER_PATH = PROJECT_ROOT / "data" / "invoices.json"
ZEFIX_CACHE_PATH = PROJECT_ROOT / "data" / "zefix_cache.json"

st.set_page_config(page_title="Soonie Invoice Generator", page_icon="🧾")
st.title("Soonie Invoice Generator")

try:
    soonie_config = load_soonie_config()
    api_key = load_api_key()
except ConfigError as e:
    st.error(str(e))
    st.stop()

invoicing_cfg = soonie_config["invoicing"]
vat_treatment_options = ["swiss_8_1", "none", "reverse_charge"]
vat_treatment_labels = {"swiss_8_1": "8.1% Swiss", "none": "None", "reverse_charge": "Reverse charge"}

with st.expander("Soonie AG constants (from config/soonie.yaml)"):
    st.json(soonie_config)


def _f(field):
    """Read a {value, confidence} extraction field, tolerating missing data."""
    if not field:
        return None, "low"
    return field.get("value"), field.get("confidence", "low")


def _confidence_caption(confidence):
    if confidence and confidence != "high":
        st.caption(f"⚠️ {confidence} confidence — verify this field")


def _seed_defaults():
    defaults = {
        "counterpart_name": "HeyLight AG",
        "counterpart_attn": "",
        "counterpart_email": "",
        "counterpart_address": "c/o Berney Associés SA\nRue du Nant 8\n1207 Geneva, Switzerland",
        "counterpart_is_swiss": True,
        "counterpart_uid": "",
        "concerns": "Concerns: Consulting Agreement between HeyLight AG and Soonie AG dated 2 July 2026",
        "reference_text": "Consulting Agreement dated 2 July 2026",
        "tranche_label": "30pct",
        "item_description": (
            "Advisory and consulting services under the Consulting Agreement — "
            "tranche payable upon execution of the Agreement."
        ),
        "item_reference": "Art. 5.4(i)",
        "item_amount": 31500.0,
        "currency": invoicing_cfg["default_currency"],
        "vat_treatment": invoicing_cfg["default_vat_treatment"],
        "vat_rate": float(invoicing_cfg["default_vat_rate"]),
        "due_date_text": "Within 15 days of the execution of the Agreement (Art. 5.4(i))",
        "payment_terms_text": (
            "Payable by bank transfer within 15 days of the execution of the Agreement, "
            "per Art. 5.4(i) of the Consulting Agreement."
        ),
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    st.session_state.setdefault(
        "invoice_no", next_invoice_number(LEDGER_PATH, invoicing_cfg["number_pattern"], date.today().year)
    )
    st.session_state.setdefault("payment_reference", st.session_state["invoice_no"])


_seed_defaults()

if "extraction" not in st.session_state:
    st.session_state.extraction = None
if "contract_meta" not in st.session_state:
    st.session_state.contract_meta = None


def _seed_from_tranche(extraction, tranche_idx):
    contract = extraction["contract"]
    fee = extraction["fee"]
    tranches = extraction["tranches"]
    if not tranches:
        return
    tranche = tranches[tranche_idx]

    title, _ = _f(contract["title"])
    contract_date, _ = _f(contract["date"])
    label, _ = _f(tranche["label"])
    percent, _ = _f(tranche["percent"])
    trigger, _ = _f(tranche["trigger"])
    due_rule, _ = _f(tranche["due_rule"])
    article_ref, _ = _f(tranche["article_reference"])
    amount, _ = _f(tranche["amount"])
    total_amount, _ = _f(fee["total_amount"])
    currency, _ = _f(fee["currency"])

    percent_txt = f" ({percent:.0f}%)" if percent is not None else ""
    st.session_state["item_description"] = (
        f'Advisory and consulting services under the {title or "Consulting Agreement"} '
        f'(the "Agreement") — {label or "tranche"}{percent_txt} of the all-inclusive project '
        f'Fee of {currency or ""} {total_amount if total_amount is not None else ""}, '
        f"payable upon {trigger or 'execution of the Agreement'}."
    )
    st.session_state["item_reference"] = article_ref or ""
    if amount is not None:
        st.session_state["item_amount"] = float(amount)
    st.session_state["due_date_text"] = due_rule or ""
    st.session_state["payment_terms_text"] = (
        f"Payable by bank transfer {due_rule or 'per the agreed schedule'}, "
        f"per {article_ref or 'the applicable article'} of the {title or 'Agreement'}."
    )
    tranche_slug = (label or f"tranche{tranche_idx + 1}").replace(" ", "")
    st.session_state["tranche_label"] = tranche_slug
    st.session_state["reference_text"] = (
        f"{title or 'Consulting Agreement'} dated {contract_date}" if contract_date else (title or "")
    )
    st.session_state["concerns"] = f"Concerns: {title or 'Consulting Agreement'} dated {contract_date or ''}".strip()

    if currency in invoicing_cfg["supported_currencies"]:
        st.session_state["currency"] = currency

    vat_applicable, _ = _f(fee["vat_applicable"])
    vat_rate, _ = _f(fee["vat_rate"])
    st.session_state["vat_treatment"] = "swiss_8_1" if vat_applicable else "none"
    if vat_rate:
        st.session_state["vat_rate"] = float(vat_rate)


def _seed_from_extraction(extraction):
    counterpart = extraction["counterpart"]
    legal_name, _ = _f(counterpart["legal_name"])
    address, _ = _f(counterpart["address"])
    attn, _ = _f(counterpart["attention"])
    email, _ = _f(counterpart["email"])
    uid, _ = _f(counterpart["uid"])
    vat_number, _ = _f(counterpart["vat_number"])

    if legal_name:
        st.session_state["counterpart_name"] = legal_name
    if address:
        st.session_state["counterpart_address"] = address
    st.session_state["counterpart_attn"] = attn or ""
    st.session_state["counterpart_email"] = email or ""
    st.session_state["counterpart_uid"] = uid or ""
    if uid or (vat_number and "CHE" in vat_number.upper()):
        st.session_state["counterpart_is_swiss"] = True
    st.session_state["registry_check"] = None

    _seed_from_tranche(extraction, 0)


st.header("1. Contract (optional)")
uploaded = st.file_uploader("Upload signed contract", type=["pdf", "docx"])
if st.button("Extract fields from contract", disabled=uploaded is None):
    try:
        data = uploaded.getvalue()
        contract_hash = compute_sha256(data)
        archived_path = archive_contract(data, uploaded.name, CONTRACTS_DIR)
        st.session_state.contract_meta = {
            "hash": contract_hash,
            "path": str(archived_path),
            "filename": uploaded.name,
        }
        with st.spinner("Extracting fields with Claude..."):
            text = extract_text(archived_path)
            result = extract_contract_fields(text, api_key)
    except IngestError as e:
        st.session_state.extraction = None
        st.error(str(e))
    else:
        if result is None:
            st.session_state.extraction = None
            st.warning(
                "Extraction failed or the API is unreachable — the contract was archived, "
                "but you'll need to fill in the fields manually below."
            )
        else:
            st.session_state.extraction = result
            st.session_state.selected_tranche_idx = 0
            _seed_from_extraction(result)
            st.rerun()

extraction = st.session_state.extraction

if extraction and extraction["tranches"]:
    st.subheader("Tranche")
    tranche_options = list(range(len(extraction["tranches"])))

    def _tranche_option_label(i):
        t = extraction["tranches"][i]
        label, _ = _f(t["label"])
        percent, _ = _f(t["percent"])
        amount, _ = _f(t["amount"])
        percent_txt = f" ({percent:.0f}%)" if percent is not None else ""
        return f"{label or f'Tranche {i + 1}'}{percent_txt} — {amount if amount is not None else '?'}"

    def _on_tranche_change():
        _seed_from_tranche(extraction, st.session_state["selected_tranche_idx"])

    st.radio(
        "Which tranche is this invoice for?",
        tranche_options,
        format_func=_tranche_option_label,
        key="selected_tranche_idx",
        on_change=_on_tranche_change,
    )

current_tranche = (
    extraction["tranches"][st.session_state.selected_tranche_idx]
    if extraction and extraction["tranches"]
    else None
)

st.header("2. Counterpart")
col1, col2 = st.columns(2)
with col1:
    counterpart_name = st.text_input("Legal name", key="counterpart_name")
    if extraction:
        _confidence_caption(_f(extraction["counterpart"]["legal_name"])[1])
    counterpart_attn = st.text_input("Attention contact", key="counterpart_attn")
with col2:
    counterpart_email = st.text_input("Email", key="counterpart_email")
counterpart_address = st.text_area("Address (one line per row)", key="counterpart_address")
if extraction:
    _confidence_caption(_f(extraction["counterpart"]["address"])[1])

counterpart_is_swiss = st.checkbox("Counterpart is Swiss-based", key="counterpart_is_swiss")
registry_check = None
counterpart_uid = st.session_state["counterpart_uid"]
if counterpart_is_swiss:
    counterpart_uid = st.text_input("Counterpart UID (e.g. CHE-123.456.789)", key="counterpart_uid")
    if counterpart_uid.strip() and not is_valid_uid(counterpart_uid):
        st.caption("⚠️ Doesn't look like a valid Swiss UID (expected format CHE-xxx.xxx.xxx).")

    if st.button("Check Zefix registry", disabled=not counterpart_uid.strip()):
        zefix_creds = load_zefix_credentials()
        if not zefix_creds:
            st.warning("Zefix check unavailable — set ZEFIX_USERNAME and ZEFIX_PASSWORD in .env.")
        else:
            try:
                with st.spinner("Looking up company in the Zefix registry..."):
                    company = lookup_company(counterpart_uid, *zefix_creds, ZEFIX_CACHE_PATH)
            except RegistryError as e:
                st.session_state.registry_check = None
                st.error(str(e))
            else:
                if company is None:
                    st.session_state.registry_check = None
                    st.warning("No company found in Zefix for this UID — please check it's correct.")
                else:
                    result = compare_to_contract(company, counterpart_name, counterpart_address)
                    result["checked_uid"] = normalize_uid(counterpart_uid)
                    st.session_state.registry_check = result

    stored_check = st.session_state.get("registry_check")
    if stored_check and stored_check.get("checked_uid") == normalize_uid(counterpart_uid):
        registry_check = stored_check
        if registry_check["name_match"]:
            st.success(f"✅ Legal name matches Zefix: {registry_check['registry_name']}")
        else:
            st.warning(
                f"⚠️ Legal name differs from Zefix: **{registry_check['registry_name']}** "
                f"(contract/form says **{counterpart_name}**)"
            )
        if registry_check["address_match"]:
            st.success(f"✅ Address matches Zefix: {registry_check['registry_address']}")
        else:
            st.warning(f"⚠️ Address may not match Zefix: **{registry_check['registry_address']}**")
        st.caption(
            f"Registry status: {registry_check.get('registry_status') or 'unknown'} · "
            f"Canton: {registry_check.get('registry_canton') or 'unknown'}"
        )

st.header("3. Contract & billing period")
concerns = st.text_area("Concerns line", key="concerns")
reference_text = st.text_input("Reference (short)", key="reference_text")
if extraction:
    _confidence_caption(_f(extraction["contract"]["reference"])[1])

st.header("4. Tranche / line item")
tranche_label = st.text_input("Tranche label (used in filename, e.g. '30pct')", key="tranche_label")
item_description = st.text_area("Line item description", key="item_description")
item_reference = st.text_input("Contract article reference", key="item_reference")
if current_tranche:
    _confidence_caption(_f(current_tranche["article_reference"])[1])
item_amount = st.number_input("Line item amount", min_value=0.0, step=100.0, key="item_amount")
if current_tranche:
    _confidence_caption(_f(current_tranche["amount"])[1])

st.header("5. Currency & VAT")
currency = st.selectbox(
    "Currency",
    invoicing_cfg["supported_currencies"],
    key="currency",
)
if extraction:
    _confidence_caption(_f(extraction["fee"]["currency"])[1])
vat_treatment = st.radio(
    "VAT treatment",
    vat_treatment_options,
    format_func=lambda v: vat_treatment_labels[v],
    key="vat_treatment",
    horizontal=True,
)
vat_rate = (
    st.number_input("VAT rate", min_value=0.0, max_value=1.0, step=0.001, format="%.3f", key="vat_rate")
    if vat_treatment == "swiss_8_1"
    else 0.0
)

st.header("6. Invoice details")
invoice_no = st.text_input("Invoice number", key="invoice_no")
invoice_date = st.date_input("Issue date", date.today())
due_date_text = st.text_input("Due date rule", key="due_date_text")
if current_tranche:
    _confidence_caption(_f(current_tranche["due_rule"])[1])
payment_terms_text = st.text_area("Payment terms", key="payment_terms_text")
payment_reference = st.text_input("Payment reference", key="payment_reference")

subtotal = item_amount
vat_amount = compute_vat_amount(subtotal, vat_rate, vat_treatment)
total_due = subtotal + vat_amount

st.header("Preview")
st.write(f"**Subtotal:** {currency} {format_amount(subtotal, currency)}")
st.write(f"**{build_vat_label(vat_rate, vat_treatment)}:** {currency} {format_amount(vat_amount, currency)}")
st.write(f"**Total Due:** {currency} {format_amount(total_due, currency)}")

contract_hash = st.session_state.contract_meta["hash"] if st.session_state.contract_meta else None
duplicate = find_duplicate(LEDGER_PATH, counterpart_name, item_reference, contract_hash)
confirm_duplicate = True
if duplicate:
    st.warning(
        f"⚠️ Possible duplicate: invoice **{duplicate['invoice_no']}** was already issued to "
        f"**{duplicate['counterpart']}** for article **{duplicate['article_reference']}** from this "
        f"same contract, on {duplicate['date_issued']}."
    )
    confirm_duplicate = st.checkbox("I understand — generate this invoice anyway")

registry_mismatch = bool(registry_check) and not (registry_check["name_match"] and registry_check["address_match"])
confirm_registry_mismatch = True
if registry_mismatch:
    confirm_registry_mismatch = st.checkbox(
        "I've reviewed the Zefix mismatch above and confirm the counterpart details are correct"
    )

validation_errors = []
if not counterpart_name.strip():
    validation_errors.append("Counterpart legal name is required.")
if not invoice_no.strip():
    validation_errors.append("Invoice number is required.")
if item_amount <= 0:
    validation_errors.append("Line item amount must be greater than zero.")
for msg in validation_errors:
    st.error(msg)

if st.button(
    "Generate invoice",
    type="primary",
    disabled=(
        (bool(duplicate) and not confirm_duplicate)
        or bool(validation_errors)
        or (registry_mismatch and not confirm_registry_mismatch)
    ),
):
    form_data = {
        "counterpart": {
            "legal_name": counterpart_name,
            "address_lines": [line for line in counterpart_address.splitlines() if line.strip()],
            "attn": counterpart_attn,
            "email": counterpart_email,
        },
        "concerns": concerns,
        "invoice_no": invoice_no,
        "invoice_date": invoice_date.strftime("%d %B %Y"),
        "due_date_text": due_date_text,
        "reference_text": reference_text,
        "line_items": [
            {
                "description": item_description,
                "reference": item_reference,
                "amount": item_amount,
            }
        ],
        "currency": currency,
        "vat_rate": vat_rate,
        "vat_treatment": vat_treatment,
        "payment_terms_text": payment_terms_text,
        "payment_reference": payment_reference,
        "tranche_label": tranche_label,
    }

    try:
        path, subtotal, vat_amount, total_due = generate_invoice(form_data, soonie_config, OUTPUT_DIR)
        append_record(
            LEDGER_PATH,
            {
                "invoice_no": invoice_no,
                "counterpart": counterpart_name,
                "tranche_label": tranche_label,
                "article_reference": item_reference,
                "amount": item_amount,
                "currency": currency,
                "date_issued": invoice_date.strftime("%Y-%m-%d"),
                "contract_hash": contract_hash,
                "contract_filename": (
                    st.session_state.contract_meta["filename"] if st.session_state.contract_meta else None
                ),
                "file_path": str(path),
                "registry_check": (
                    {
                        "uid": counterpart_uid,
                        "name_match": registry_check["name_match"],
                        "address_match": registry_check["address_match"],
                    }
                    if counterpart_is_swiss and registry_check
                    else None
                ),
            },
        )
    except OSError as e:
        st.error(f"Couldn't write the invoice file — check that {OUTPUT_DIR} is writable and not open elsewhere: {e}")
    else:
        st.success(f"Invoice written to {path}")
        try:
            open_file(path)
        except OSError:
            st.info("Couldn't open the file automatically — find it in the output/ folder.")
