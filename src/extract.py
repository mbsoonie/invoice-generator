"""Claude structured-output extraction of invoicing fields from contract text."""

import json

import anthropic

MODEL = "claude-sonnet-5"

CONFIDENCE_ENUM = ["high", "medium", "low"]


def _field(value_schema, nullable=False):
    """Wrap a value schema as {value, confidence}. Reserved for the handful of fields
    the review UI actually highlights on low confidence — see app.py's _confidence_caption
    call sites. Wrapping every field previously made the compiled structured-output
    grammar too large for the API to accept (400 "compiled grammar is too large");
    fields nobody surfaces confidence for should stay plain (see _plain below)."""
    value = value_schema if not nullable else {"anyOf": [value_schema, {"type": "null"}]}
    return {
        "type": "object",
        "properties": {
            "value": value,
            "confidence": {"type": "string", "enum": CONFIDENCE_ENUM},
        },
        "required": ["value", "confidence"],
        "additionalProperties": False,
    }


def _plain(value_schema, nullable=False):
    return value_schema if not nullable else {"anyOf": [value_schema, {"type": "null"}]}


_STR = {"type": "string"}
_NUM = {"type": "number"}
_BOOL = {"type": "boolean"}

TRANCHE_SCHEMA = {
    "type": "object",
    "properties": {
        "label": _plain(_STR),
        "percent": _plain(_NUM, nullable=True),
        "amount": _field(_NUM),
        "trigger": _plain(_STR),
        "due_rule": _field(_STR),
        "article_reference": _field(_STR),
    },
    "required": ["label", "percent", "amount", "trigger", "due_rule", "article_reference"],
    "additionalProperties": False,
}

EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "counterpart": {
            "type": "object",
            "properties": {
                "legal_name": _field(_STR),
                "address": _field(_STR),
                "attention": _plain(_STR, nullable=True),
                "email": _plain(_STR, nullable=True),
                "vat_number": _plain(_STR, nullable=True),
                "uid": _plain(_STR, nullable=True),
            },
            "required": ["legal_name", "address", "attention", "email", "vat_number", "uid"],
            "additionalProperties": False,
        },
        "contract": {
            "type": "object",
            "properties": {
                "date": _plain(_STR),
                "title": _plain(_STR),
                "reference": _field(_STR),
            },
            "required": ["date", "title", "reference"],
            "additionalProperties": False,
        },
        "fee": {
            "type": "object",
            "properties": {
                "total_amount": _plain(_NUM),
                "currency": _field(_STR),
                "vat_applicable": _plain(_BOOL),
                "vat_rate": _plain(_NUM, nullable=True),
            },
            "required": ["total_amount", "currency", "vat_applicable", "vat_rate"],
            "additionalProperties": False,
        },
        "tranches": {"type": "array", "items": TRANCHE_SCHEMA},
        "governing_law": _plain(_STR, nullable=True),
        "payment_currency": _plain(_STR),
    },
    "required": ["counterpart", "contract", "fee", "tranches", "governing_law", "payment_currency"],
    "additionalProperties": False,
}

EXTRACTION_PROMPT = """You are extracting invoicing-relevant fields from a signed consulting contract for Soonie AG.

Read the contract text below and extract:
- The counterpart (the other party to the contract, not Soonie AG): legal name, address, attention contact, email, VAT number if present, and Swiss commercial-registry UID if present (format "CHE-xxx.xxx.xxx", often near the VAT number or in the signature block for Swiss counterparts).
- Contract date, title, and reference.
- The total fee, its currency, whether VAT applies, and the VAT rate if stated.
- Every payment tranche: label, percent of total (if stated), amount, the trigger event, the due-date rule, and the contract article reference for that tranche.
- Governing law, and the currency payments are made in.

For every field, set "confidence" to "high" if the contract states it unambiguously, "medium" if you inferred it with reasonable certainty, or "low" if you are guessing or the contract is silent (in which case use your best-effort value, or null/empty where nullable, and mark it "low").

Contract text:
---
{contract_text}
---
"""


def extract_contract_fields(contract_text: str, api_key: str) -> dict | None:
    """Extract structured invoicing fields from contract text via Claude.

    Returns None on API failure/timeout so the caller can fall back to a blank form.
    """
    client = anthropic.Anthropic(api_key=api_key)
    try:
        response = client.with_options(timeout=45.0).messages.create(
            model=MODEL,
            max_tokens=4096,
            thinking={"type": "disabled"},
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": EXTRACTION_SCHEMA},
            },
            messages=[
                {
                    "role": "user",
                    "content": EXTRACTION_PROMPT.format(contract_text=contract_text[:100000]),
                }
            ],
        )
    except (anthropic.APIConnectionError, anthropic.APIStatusError, anthropic.APITimeoutError):
        return None

    if response.stop_reason not in ("end_turn", "max_tokens"):
        return None

    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None
