# Soonie Invoice Generator

A local tool that turns a signed consulting contract into a compliant Soonie AG
invoice with minimal manual re-entry. See `PRD_soonie_invoice_generator.md` for
the full requirements.

## Prerequisites

- Python 3.11+ on Windows.
- An Anthropic API key (for contract field extraction). Get one at
  [console.anthropic.com](https://console.anthropic.com) if you don't have one.

## Setup

1. **Install dependencies** — either run `run.bat` (see below, it does this for
   you) or manually:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. **Add your API key** — copy `.env.example` to `.env` and set
   `ANTHROPIC_API_KEY=sk-ant-...`. The app refuses to start without it.
3. **Set up `config/soonie.yaml`** — copy `config/soonie.yaml.example` to
   `config/soonie.yaml` (gitignored, since it holds real bank details) and
   fill in Soonie AG's legal name, address, register/VAT numbers, bank
   details, signatory, and invoicing defaults (number pattern, default VAT
   rate/treatment, supported currencies). Edit it directly if any of these
   change; no app restart needed, just a page refresh.
4. **Reference invoice layout** — `Soonie_AG_Invoice_HeyLight_AG_30pct.docx` in
   the project root is the approved layout `templates/invoice_template.py` was
   built to match. It's only needed if you want to re-verify the template
   against the original; the generator itself doesn't read this file at runtime.

## Run

Windows, one command:

```
run.bat
```

This creates the virtual environment on first run, installs/updates
dependencies, and launches the Streamlit app in your browser at
`http://localhost:8501`.

Manual equivalent:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Using the app

1. **Contract (optional)** — upload a signed `.pdf` or `.docx` contract and
   click **Extract fields from contract**. The file is archived into
   `contracts/` and its text is sent to Claude to extract counterpart details,
   contract metadata, fee, and tranche schedule. Fields the model is unsure
   about are flagged with a "⚠️ low/medium confidence" caption — check those
   before generating. If extraction fails (bad file, unreachable API), the
   contract is still archived and you can fill in the form manually.
2. **Tranche** — if the contract has multiple tranches, pick which one this
   invoice is for; the line-item fields re-populate for the selected tranche.
3. **Review every field** — counterpart, contract reference, line item,
   currency/VAT, invoice number/dates, payment terms. Everything is editable
   regardless of whether it came from extraction or the built-in defaults.
4. **Duplicate check** — if the same counterpart + contract article + contract
   file was already invoiced (per `data/invoices.json`), a warning appears and
   you must explicitly confirm before generating anyway.
5. **Generate invoice** — writes `{invoice_no}_{counterpart}_{tranche}.docx` to
   `output/` (never overwriting an existing file — it appends `-v2`, `-v3`,
   ...), opens it automatically, and appends a record to the ledger.

## Project structure

```
soonie_invoice_generator/
├─ app.py                  # Streamlit UI and orchestration
├─ run.bat                 # Windows one-click launcher
├─ .env                    # ANTHROPIC_API_KEY (gitignored)
├─ config/soonie.yaml      # Soonie AG constants + invoicing defaults (gitignored)
├─ src/
│  ├─ config.py            # Loads soonie.yaml + .env
│  ├─ ingest.py            # PDF/DOCX -> text, hashing, contract archival
│  ├─ extract.py           # Claude structured extraction
│  ├─ invoice.py           # Totals, filename/versioning, .docx generation, file open
│  └─ ledger.py            # invoices.json read/write, numbering, duplicate detection
├─ templates/invoice_template.py  # python-docx composition matching the approved layout
├─ data/invoices.json      # Append-only ledger of issued invoices
├─ contracts/              # Archived uploaded contracts
└─ output/                 # Generated invoices
```

## Troubleshooting

- **"ANTHROPIC_API_KEY not set"** — copy `.env.example` to `.env` and fill in
  your key; restart the app.
- **Extraction always fails** — check your internet connection and that the
  API key is valid. The tool still works fully offline for manual entry.
- **"No text could be extracted"** — the uploaded PDF is likely a scanned
  image with no text layer; fill in the fields manually.
- **Invoice file won't write** — make sure `output/` isn't open in Word or
  read-only.

## Status

All planned milestones are complete:

- **M1 — Scaffolding:** repo layout, `soonie.yaml`, `.env` handling, Streamlit shell.
- **M2 — Invoice generation:** manual form → `.docx` matching the approved
  HeyLight AG reference layout, with live subtotal/VAT/total preview and
  no-overwrite filename versioning.
- **M3 — Contract ingestion + extraction:** PDF/DOCX upload, Claude
  (`claude-sonnet-5`) structured extraction with per-field confidence, tranche
  selection, blank-form fallback on failure.
- **M4 — Ledger:** `data/invoices.json` auto-increments invoice numbers
  (yearly reset) and warns on likely duplicate invoices.
- **M5 — Polish:** confidence highlighting extended across the form, contract
  ingestion errors (corrupt files, no-text PDFs, unsupported types) surface as
  readable messages instead of crashes, form validation before generation,
  and this README.
