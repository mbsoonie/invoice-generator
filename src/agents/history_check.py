"""Claude agent: checks a new invoice's wording/formatting stays consistent with
the most recent prior invoice issued to the same counterpart."""

import json

import anthropic

MODEL = "claude-sonnet-5"

HISTORY_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "consistent": {"type": "boolean"},
        "deviations": {
            "type": "array",
            "items": {"type": "string"},
        },
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["consistent", "deviations", "confidence"],
    "additionalProperties": False,
}

HISTORY_CHECK_PROMPT = """You are proofreading a new Soonie AG invoice for formatting and wording consistency against the most recent prior invoice issued to the same counterpart.

Compare line-item phrasing, salutation/address block style, reference format, and due-date phrasing. Flag only meaningful drift (e.g. a different phrasing convention, a missing reference format, inconsistent tone) — do not flag differences that are simply due to a different amount, date, or tranche number, since those are expected to differ invoice to invoice.

Most recent prior invoice to this counterpart:
---
{prior_invoice_text}
---

New invoice being checked:
---
{new_invoice_text}
---
"""


FIELD_SUGGESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "concerns": {"type": "string"},
        "reference_text": {"type": "string"},
        "item_description": {"type": "string"},
        "due_date_text": {"type": "string"},
        "payment_terms_text": {"type": "string"},
        "changed": {"type": "boolean"},
        "changes_summary": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "concerns",
        "reference_text",
        "item_description",
        "due_date_text",
        "payment_terms_text",
        "changed",
        "changes_summary",
    ],
    "additionalProperties": False,
}

FIELD_SUGGESTION_PROMPT = """You are pre-filling a draft Soonie AG invoice so its wording and structure match the most recent prior invoice issued to the same counterpart, before the user reviews and submits it.

Rewrite ONLY the phrasing, structure, and formatting conventions of the draft's text fields below to match the prior invoice's style (e.g. how it introduces the concerns line, how it phrases the line-item description, how it words the due-date rule and payment terms, how it formats the reference). Do NOT change any fact: keep the draft's own amount, dates, counterpart, article/reference numbers, and tranche-specific details exactly as they are — only reword to match the prior invoice's conventions. If a draft field already matches the prior invoice's style, return it unchanged. Set "changed" to false and leave "changes_summary" empty if nothing needed adjusting.

Most recent prior invoice to this counterpart:
---
{prior_invoice_text}
---

Draft invoice fields to adjust (facts to preserve: amount {currency} {item_amount}, article/reference "{item_reference}", tranche "{tranche_label}", invoice date {invoice_date}):
- concerns: {concerns}
- reference_text: {reference_text}
- item_description: {item_description}
- due_date_text: {due_date_text}
- payment_terms_text: {payment_terms_text}
"""


def suggest_consistent_fields(prior_invoice_text: str, draft_fields: dict, api_key: str) -> dict | None:
    """Rewrite a draft invoice's free-text fields to match the wording/structure of the
    most recent prior invoice for the same counterpart, preserving all facts already in
    the draft (amount, dates, references — only phrasing/structure is adjusted).

    draft_fields keys: concerns, reference_text, item_description, due_date_text,
    payment_terms_text, item_amount, currency, item_reference, tranche_label, invoice_date.

    Returns None on API failure/timeout/parse error so the caller can leave the draft
    fields untouched — this only ever proposes edits, it must never block the form.
    """
    client = anthropic.Anthropic(api_key=api_key)
    prompt = FIELD_SUGGESTION_PROMPT.format(
        prior_invoice_text=prior_invoice_text[:20000],
        currency=draft_fields["currency"],
        item_amount=draft_fields["item_amount"],
        item_reference=draft_fields["item_reference"],
        tranche_label=draft_fields["tranche_label"],
        invoice_date=draft_fields["invoice_date"],
        concerns=draft_fields["concerns"],
        reference_text=draft_fields["reference_text"],
        item_description=draft_fields["item_description"],
        due_date_text=draft_fields["due_date_text"],
        payment_terms_text=draft_fields["payment_terms_text"],
    )
    try:
        response = client.with_options(timeout=45.0).messages.create(
            model=MODEL,
            max_tokens=2048,
            thinking={"type": "disabled"},
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": FIELD_SUGGESTION_SCHEMA},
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


def check_consistency_with_history(prior_invoice_text: str, new_invoice_text: str, api_key: str) -> dict | None:
    """Compare a new invoice's wording/format against the prior invoice for the same counterpart.

    Returns None on API failure/timeout/parse error so the caller can skip the check
    silently — this is an advisory check and must never block invoice generation.
    """
    client = anthropic.Anthropic(api_key=api_key)
    try:
        response = client.with_options(timeout=45.0).messages.create(
            model=MODEL,
            max_tokens=1024,
            thinking={"type": "disabled"},
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": HISTORY_CHECK_SCHEMA},
            },
            messages=[
                {
                    "role": "user",
                    "content": HISTORY_CHECK_PROMPT.format(
                        prior_invoice_text=prior_invoice_text[:20000],
                        new_invoice_text=new_invoice_text[:20000],
                    ),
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
