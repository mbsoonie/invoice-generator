"""Claude agent: checks a generated invoice's key facts against the source contract."""

import json

import anthropic

MODEL = "claude-sonnet-5"

_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "match": {"type": "boolean"},
        "note": {"type": "string"},
    },
    "required": ["match", "note"],
    "additionalProperties": False,
}

CONTRACT_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "amount": _ITEM_SCHEMA,
        "article_reference": _ITEM_SCHEMA,
        "due_date": _ITEM_SCHEMA,
        "vat": _ITEM_SCHEMA,
        "overall_confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["amount", "article_reference", "due_date", "vat", "overall_confidence"],
    "additionalProperties": False,
}

CONTRACT_CHECK_PROMPT = """You are proofreading a generated invoice against the signed contract it was billed from, for Soonie AG.

Check whether the invoice's amount, contract article reference, due-date rule, and VAT treatment are consistent with what the contract states for this tranche. Set "match" to false and explain in "note" if you find any discrepancy (wrong amount, wrong article, wrong due-date rule, wrong VAT). If the contract doesn't clearly state something to compare against, set "match" to true and note in "note" that nothing to compare against was found, but lower "overall_confidence".

Contract text:
---
{contract_text}
---

Invoice being checked:
- Amount: {currency} {amount}
- Article reference cited: {article_reference}
- Due-date rule stated on the invoice: {due_date_text}
- VAT treatment: {vat_treatment} at rate {vat_rate}
"""


def check_invoice_against_contract(contract_text: str, invoice_data: dict, api_key: str) -> dict | None:
    """Compare a generated invoice's key facts against the source contract via Claude.

    invoice_data keys: currency, amount, article_reference, due_date_text, vat_treatment, vat_rate.

    Returns None on API failure/timeout/parse error so the caller can skip the check
    silently — this is an advisory check and must never block invoice generation.
    """
    client = anthropic.Anthropic(api_key=api_key)
    prompt = CONTRACT_CHECK_PROMPT.format(
        contract_text=contract_text[:100000],
        currency=invoice_data["currency"],
        amount=invoice_data["amount"],
        article_reference=invoice_data["article_reference"],
        due_date_text=invoice_data["due_date_text"],
        vat_treatment=invoice_data["vat_treatment"],
        vat_rate=invoice_data["vat_rate"],
    )
    try:
        response = client.with_options(timeout=45.0).messages.create(
            model=MODEL,
            max_tokens=1024,
            thinking={"type": "disabled"},
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": CONTRACT_CHECK_SCHEMA},
            },
            messages=[{"role": "user", "content": prompt}],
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
