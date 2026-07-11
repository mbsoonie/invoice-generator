# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

A local, single-user Streamlit tool that turns a signed consulting contract (PDF/DOCX) into a compliant Soonie AG invoice (.docx), using Claude for structured field extraction. Full requirements and milestone status live in `PRD_soonie_invoice_generator.md` — check it before making scope decisions or re-litigating settled questions (its own "Decisions made during the v1 build" section lists what's already been decided vs. still open).

## Commands

Setup and run (Windows):
```
run.bat
```
This creates `.venv` on first run, installs/updates `requirements.txt`, and launches the app at `http://localhost:8501`. Manual equivalent: `python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt && streamlit run app.py`.

There is no automated test suite. Verify changes by actually running the app and exercising the affected flow end-to-end (upload a contract and extract, or fill the form manually, through to a generated `.docx` and a new ledger entry) — this codebase's established practice is to functionally test before calling a change done, not just eyeball the diff. For a fast syntax/import sanity check on a single file: `.venv\Scripts\python.exe -m py_compile <file>`.

## Architecture

**`app.py` is the whole UI and orchestrator** — a single top-to-bottom Streamlit script, no page routing. All form state lives directly in `st.session_state`; widgets bind to it via `key=...`, so a widget's value *is* the state (no separate form-data object). State is seeded once per session by `_seed_defaults()`, then overwritten field-by-field when a contract extraction completes (`_seed_from_extraction` → `_seed_from_tranche`). Switching the selected tranche re-seeds only the line-item fields, not the counterpart.

**`src/` modules are stateless function libraries** (no classes), each owning one concern:
- `config.py` — loads `config/soonie.yaml` and `.env` secrets. `load_api_key()` raises `ConfigError` if missing, which `app.py` surfaces via `st.error` + `st.stop()` (hard requirement — the app won't boot without it). `load_zefix_credentials()` instead returns `None` if unset — that integration is optional and the caller must handle the absence gracefully. Follow whichever pattern matches when adding a new external dependency.
- `ingest.py` — PDF/DOCX → plain text, SHA-256 hashing, and contract archival. Archival never overwrites: it appends `-v2`, `-v3`, ... on a filename collision (same pattern reused in `invoice.py` for output files).
- `extract.py` — Claude structured-output extraction. **Only the fields the review UI actually highlights on low confidence** are wrapped as `{"value": ..., "confidence": "high"|"medium"|"low"}` (`_field()`) — everything else is a plain value (`_plain()`). This split exists because wrapping every leaf field (the original v1 design) made the compiled structured-output grammar too large and the Anthropic API started rejecting the whole request with a 400 `"compiled grammar is too large"` error (hit in production 2026-07-11, affecting every extraction, not just one document) — the fix was un-wrapping the ~10 fields nobody ever reads confidence for and keeping the wrapper only on the 7 that feed an `app._confidence_caption()` call. **Do not go back to wrapping every field.** If a new field needs confidence surfaced in the UI, use `_field()`; otherwise use `_plain()`. `app._f()` transparently unwraps either shape (dict → `(value, confidence)`, bare value → `(value, "high")`), so call sites don't need to know which a given field uses.
- `invoice.py` — VAT/total math, filename slug + versioning, delegates the actual document assembly to `templates/invoice_template.py`, then opens the result via `os.startfile`. `generate_invoice(form_data, profile, output_dir)` takes a *profile* dict directly (one entry from `config/soonie.yaml`'s `profiles` map — see below), not the whole config.
- `ledger.py` — `data/invoices.json` is the single source of truth for invoice numbering (`next_invoice_number`, scoped per calendar year and per profile's number pattern) and duplicate detection (`find_duplicate`, keyed on counterpart + article reference + contract hash). `find_prior_for_counterpart` looks up a counterpart's invoice history (used by the M7 history-check agent). It's append-only; never rewrite existing records in place.
- `registry.py` — Zefix (Swiss commercial registry) API client with a local JSON cache (`data/zefix_cache.json`), added for the M6 counterpart-verification feature. Lookup is by UID only, never by name search.
- `agents/contract_check.py`, `agents/history_check.py` — M7 in-app verification agents. Each is one narrow Claude call (same defensive pattern as `extract.py`: hard timeout, fail-soft on any API error → `None`), run automatically in `app.py` right after a `.docx` is generated. Advisory only — a failed/skipped check must never block invoice generation. `.claude/agents/invoice-reviewer.md` is the separate, manual-only Layer 2 (a Claude Code subagent for deeper on-demand review), not part of the app's runtime.

**Data flow:** contract upload → `ingest.extract_text` → `extract.extract_contract_fields` (Claude) → `app._seed_from_extraction` populates `st.session_state` → user reviews/edits in the form → `invoice.generate_invoice` assembles and writes the `.docx` → `ledger.append_record` → `agents/contract_check.py` + `agents/history_check.py` run and surface an advisory consistency panel.

**`data/invoices.json` and `contracts/` hold real production data**, not fixtures — the first live invoice was issued from a real signed contract on 2026-07-03. Never reset, wipe, or overwrite these without explicit confirmation, including in tests or scratch scripts.

**Multi-profile billing:** `config/soonie.yaml` has a `profiles` map (currently `soonie_ag` and `matteo_personal`), not a single flat `soonie:` key — added 2026-07-11 so invoices can be issued either as Soonie AG or personally by Matteo Bozzo (0% VAT, no register/VAT number lines on the document, its own `MB-{YYYY}-{NNN}` invoice-number sequence). `app.py` picks the active profile via a "Billing as" selectbox at the top of the form (`st.session_state["billing_profile_id"]`); switching profiles resets invoice number, payment reference, and VAT treatment/rate to that profile's defaults. Each profile's `invoicing.allowed_vat_treatments` constrains which VAT options the form's radio shows — Soonie AG allows all three, the personal profile allows only `none`. There is currently one counterpart on record (HeyLight AG); the extraction and review flow is designed to generalize to more without code changes.
