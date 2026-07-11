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
- `extract.py` — Claude structured-output extraction. Every leaf field in the response is `{"value": ..., "confidence": "high"|"medium"|"low"}`, not a bare value — unwrap it with `app._f()` and surface non-high confidence next to the widget with `app._confidence_caption()`. Keep this shape if you add fields to `EXTRACTION_SCHEMA`.
- `invoice.py` — VAT/total math, filename slug + versioning, delegates the actual document assembly to `templates/invoice_template.py`, then opens the result via `os.startfile`.
- `ledger.py` — `data/invoices.json` is the single source of truth for invoice numbering (`next_invoice_number`, scoped per calendar year) and duplicate detection (`find_duplicate`, keyed on counterpart + article reference + contract hash). It's append-only; never rewrite existing records in place.
- `registry.py` — Zefix (Swiss commercial registry) API client with a local JSON cache (`data/zefix_cache.json`), added for the M6 counterpart-verification feature. Lookup is by UID only, never by name search.

**Data flow:** contract upload → `ingest.extract_text` → `extract.extract_contract_fields` (Claude) → `app._seed_from_extraction` populates `st.session_state` → user reviews/edits in the form → `invoice.generate_invoice` assembles and writes the `.docx` → `ledger.append_record`.

**`data/invoices.json` and `contracts/` hold real production data**, not fixtures — the first live invoice was issued from a real signed contract on 2026-07-03. Never reset, wipe, or overwrite these without explicit confirmation, including in tests or scratch scripts.

**Single Soonie AG profile:** `config/soonie.yaml` holds one set of legal/bank/invoicing constants edited directly by the user (no UI for it, no multi-profile support). There is currently one counterpart on record (HeyLight AG); the extraction and review flow is designed to generalize to more without code changes.
