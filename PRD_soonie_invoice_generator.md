# PRD — Soonie Invoice Generator

**Owner:** Matteo Bozzo (Soonie AG)
**Status:** v1 shipped (M1–M5 complete, in real use); M6 in progress; M7 planned
**Last updated:** 11 July 2026

---

## 1. Summary

A local tool that turns a signed consulting contract into a compliant Soonie AG invoice with minimal manual re-entry. The user uploads a contract (PDF or DOCX), the tool extracts the invoicing-relevant fields, asks the user to verify and fill any gaps, and produces a Word invoice ready to send.

## 2. Problem

Soonie AG bills multiple counterparts (currently HeyLight AG; more expected) under contracts that vary in fee structure, tranche schedule, VAT treatment, and payment references. Producing each invoice today means:

- Re-reading the contract to find the tranche amount, payment article, and due-date rule
- Copy-pasting counterpart details, contract dates, and legal references
- Re-typing Soonie AG's own header, VAT status, and bank details each time
- Manually computing VAT and total due

This is slow, error-prone (wrong article reference, wrong VAT base), and doesn't scale as counterparts grow.

## 3. Goals & non-goals

**Goals**
- Reduce time to produce one invoice from ~20 min to under 3 min
- Eliminate re-typing of Soonie AG constants (address, VAT number, bank details)
- Ensure every invoice cites the correct contract article for the tranche being billed
- Produce a Word (.docx) file matching the approved Soonie invoice template
- Run entirely locally — no counterpart contract data leaves the machine except when Matteo explicitly sends the API request
- Catch contract/invoice mismatches and cross-invoice formatting drift automatically, before the invoice is sent (see §12, M7)

**Non-goals (v1)**
- No accounting-system integration (QuickBooks, Bexio, etc.)
- No payment tracking / reconciliation
- No PDF signing or automatic emailing to the counterpart
- No multi-user support or shared state
- No template management UI — the invoice template is fixed in code for v1
- Not a general-purpose invoicing product — Soonie AG only

## 4. Users

Single user: Matteo, running on Windows, from the folder
`C:\Users\matte\OneDrive - Soonie Ltd\5. Claude_projects\soonie_invoice_generator`.

## 5. User flow

1. User launches the app locally (`python app.py` or `streamlit run app.py` — see §8).
2. User uploads a contract file (`.docx` or `.pdf`).
3. App extracts candidate fields and displays them in a review form:
   - Counterpart legal name, address, attention contact, email
   - Counterpart Swiss UID (e.g. `CHE-123.456.789`), if the counterpart is Swiss-based — extracted from the contract when present
   - Contract date and reference/title
   - Total fee, currency, VAT treatment
   - Tranche schedule (list of tranches with % / amount / trigger / due-date rule / contract article)
4. User picks which tranche this invoice is for.
5. User verifies/edits every field. Fields the extractor was unsure about are highlighted. If the counterpart is Swiss-based and no UID was found in the contract, the user is prompted to enter it manually — the UID is required input for the M6 commercial-registry check (see §11).
6. User fills invoice-specific fields not in the contract:
   - Invoice number (auto-suggested from a running counter, editable)
   - Issue date (defaults to today)
   - Any override on due date
7. User clicks **Generate**. App writes `<InvoiceNo>_<Counterpart>_<Tranche>.docx` to an `output/` folder and opens it.
8. App appends a record of the invoice to a local `invoices.json` ledger (invoice no., counterpart, amount, date, contract file hash).

## 6. Functional requirements

### 6.1 Contract ingestion
- Accept `.docx` and `.pdf`.
- Convert to plain text via pandoc (docx) or pdfplumber / pypdf (pdf).
- Store the original contract path and a SHA-256 hash for the ledger.

### 6.2 Field extraction
- Use Claude (Anthropic API) with a structured-output prompt to extract:
  - `counterpart`: `{legal_name, address, attention, email, vat_number?, uid?}` — `uid` is the Swiss commercial-registry UID (`CHE-xxx.xxx.xxx`), extracted only when the counterpart is Swiss-based and the contract states it
  - `contract`: `{date, title, reference}`
  - `fee`: `{total_amount, currency, vat_applicable, vat_rate?}`
  - `tranches`: list of `{label, percent, amount, trigger, due_rule, article_reference}`
  - `governing_law`, `payment_currency`
- Every extracted field carries a `confidence` flag; low-confidence fields are highlighted in the review UI.
- If extraction fails or times out, fall back to a blank form.

### 6.3 Soonie AG constants (config file)
Stored in `config/soonie.yaml`, editable outside the app:
- Legal name, address, register number, VAT number
- Bank details (IBAN, bank name, SWIFT/BIC)
- Default invoice-number pattern: `S-{YYYY}-{NNN}`, resets yearly
- Signatory name/email

### 6.4 Review UI
- Every extracted field is editable.
- Tranche selector shows all tranches from the contract with a radio button.
- VAT toggle: {none, 8.1% Swiss, reverse charge (with note)}. Auto-suggested from contract.
- Live preview of computed subtotal / VAT / total due.
- For Swiss-based counterparts: a required UID field (`CHE-xxx.xxx.xxx`), pre-filled if extracted from the contract, editable/required otherwise. This is the input the M6 Zefix registry check (§11) uses to look up the company — not a free-text company-name search.

### 6.5 Invoice generation
- Produces `.docx` matching the model already approved (see reference file
  `Soonie_AG_Invoice_HeyLight_AG_30pct.docx`).
- Filename pattern: `{invoice_no}_{counterpart_slug}_{tranche_label}.docx`.
- Output folder: `./output/` (created if missing).
- Opens the file in the OS default handler after generation.

### 6.6 Ledger
- `data/invoices.json` — append-only list of issued invoices.
- Used to (a) auto-increment the next invoice number, (b) warn if a duplicate invoice appears to be issued (same counterpart + tranche article + contract hash already logged).

### 6.7 Verification agents (M7, Layer 1 — automatic)
- **Contract↔Invoice Consistency Agent** (`src/agents/contract_check.py`): after `generate_invoice` produces the `.docx`, compares the invoiced amount, tranche label, article reference, dates, and VAT rate/treatment against the source contract text already loaded by `ingest.py`. Uses the same structured-output shape as `extract.py` (`{value, confidence}` per field), plus a `match` flag and a short note per compared field.
- **Cross-Invoice Consistency Agent** (`src/agents/history_check.py`): looks up prior invoices for the same counterpart via `ledger.py`, re-extracts text from the referenced `.docx` file(s) in `output/`, and asks Claude to flag wording/format/structural drift (line-item phrasing, salutation, reference format, due-date phrasing) versus the most recent prior invoice to that counterpart. Skipped gracefully if no prior invoice exists for that counterpart.
- Both run after **Generate** and surface as a "Consistency check" panel in the review UI, alongside the existing Zefix registry panel (§11) — ✅ / ⚠️ per item, with the contract or prior-invoice value shown side-by-side with the current draft value.
- **Advisory only, non-blocking:** same fail-soft pattern as extraction — a timeout or API error skips the check silently (or shows "check unavailable"); the invoice is still generated either way.

### 6.8 Manual review skill/subagent (M7, Layer 2)
- A Claude Code skill (and/or a `.claude/agents/invoice-reviewer.md` subagent) invoked manually from a Claude Code session, independent of the running Streamlit app, for a deeper ad-hoc review of a generated invoice against its contract and the counterpart's invoicing history.
- Not latency- or schema-constrained like the Layer 1 agents — free to reason over the full contract, invoice, and all prior invoices for the counterpart.
- Lives in the repo (`.claude/skills/`, `.claude/agents/`) as dev/operator tooling, not part of the app's runtime dependency surface — no `anthropic` SDK call from Streamlit for this layer.

## 7. Non-functional requirements

- **Local-only:** the only outbound network call is to `api.anthropic.com` for extraction. No telemetry, no cloud storage. Contract files stay on disk.
- **Secrets:** Anthropic API key read from a `.env` file (never committed); the tool refuses to start without it.
- **Cross-file safety:** the tool never overwrites an existing invoice file — it appends `-v2`, `-v3`, etc.
- **Offline fallback:** if the API is unreachable, the review form opens blank and the user can fill it manually; generation still works.

## 8. Tech stack (confirmed, v1)

- **Language:** Python 3.11+
- **UI:** Streamlit (simplest local web UI, runs with one command, opens in browser)
- **Contract parsing:** `pypdf` + `pdfplumber` for PDFs, `python-docx` or `pandoc` for DOCX
- **Invoice generation:** `python-docx` (mirrors the layout already prototyped)
- **API:** `anthropic` Python SDK, model `claude-sonnet-5` for extraction (the PRD originally specified `claude-sonnet-4-6`, which was already stale/deprecated by build time)
- **Storage:** JSON files on disk (`config/`, `data/`)
- **Packaging:** `uv` or `pip` + a `run.bat` on Windows for one-click launch

**Alternative considered:** Claude Code skill + CLI. Rejected for v1 because the review-and-edit step is much cleaner in a browser form than in a terminal.

## 9. Project structure

```
soonie_invoice_generator/
├─ app.py                  # Streamlit entry point
├─ run.bat                 # Windows launcher
├─ .env                    # ANTHROPIC_API_KEY (gitignored)
├─ config/
│  └─ soonie.yaml          # Soonie AG constants
├─ src/
│  ├─ config.py            # config/.env loading
│  ├─ ingest.py            # PDF/DOCX → text
│  ├─ extract.py           # Claude structured extraction
│  ├─ invoice.py           # docx generation
│  ├─ ledger.py            # invoices.json read/write
│  ├─ registry.py          # Zefix commercial-registry client (M6)
│  └─ agents/
│     ├─ contract_check.py # contract↔invoice consistency agent (M7)
│     └─ history_check.py  # cross-invoice consistency agent (M7)
├─ templates/
│  └─ invoice_template.py  # python-docx composition module
├─ .claude/
│  ├─ skills/               # manual review skill(s) (M7)
│  └─ agents/               # invoice-reviewer subagent (M7)
├─ data/
│  └─ invoices.json
├─ output/                 # generated invoices
└─ README.md
```

## 10. Milestones

1. **M1 — Scaffolding:** repo layout, `soonie.yaml` populated, Streamlit hello-world, `.env` handling. ✅ Done
2. **M2 — Invoice generation (no extraction yet):** manual form → correct `.docx` output matching the HeyLight prototype. ✅ Done
3. **M3 — Contract ingestion + extraction:** upload contract, Claude returns structured JSON, populates form. ✅ Done
4. **M4 — Ledger + duplicate warnings + invoice numbering.** ✅ Done
5. **M5 — Polish:** field-confidence highlighting, error handling, README with setup steps. ✅ Done
6. **M6 — Swiss commercial registry verification (Zefix):** see §11 for full scope. 🚧 In progress
7. **M7 — Agent & skills quality framework:** contract↔invoice and cross-invoice consistency checks, plus a manual Claude Code review skill/subagent. See §12 for full scope. 📋 Planned

## 11. M6 — Swiss commercial registry verification (Zefix)

**What:** For counterparts with a Swiss address, look up the company via the [Zefix API](https://www.zefix.ch) (Swiss Central Business Names Index) before generating the invoice, and flag any mismatch between the contract-extracted legal name / address and the registry's official record.

**Why:** Reduces the risk of invoicing under an outdated legal name, a wrong address, or the wrong entity (e.g. after a merger or rename), which can cause payment delays, bounced invoices, or compliance issues.

**How (sketch — inspired by the `zefix-registry` prototype in `2_maven_projects/claude-code-starter/demos/zefix-registry`):**
- Trigger only when the counterpart's country/address is Switzerland.
- Lookup key is the counterpart's **UID**, entered by the user in the review form (§6.4) — auto-filled when the contract states it, otherwise typed in manually. The app does not do a fuzzy name search against Zefix; the UID is the reliable, unambiguous key.
- Call the Zefix API with that UID to resolve the canonical legal name and registered canton.
- Optionally cross-reference the cantonal commercial registry (same scraping approach as the demo, covering all 26 cantons via chregister.ch reconstruction or headless Playwright for GE/FR/VD/NE) to pull the registered address and current legal representatives.
- Surface a "registry check" panel in the review UI: ✅ match or ⚠️ mismatch (name, address), showing the registry's values side-by-side with the contract-extracted values so the user can accept or override.
- Cache lookups locally (keyed by UID) to avoid repeat API/scrape calls for repeat counterparts.

Open questions on scope and credentials are tracked in §15.

## 12. M7 — Agent & skills quality framework

**What:** Divide invoice-quality assurance into a small framework of narrow, single-purpose Claude "agents," extending the pattern already used by `extract.py` (one focused structured-output call per concern, with per-field confidence and fail-soft error handling), plus a separate manual-review layer built on Claude Code's own skills/subagents.

**Why:** As counterparts and invoice volume grow, mistakes that are individually rare (a tranche amount typed wrong, a stale reference format copied from an old invoice) become more likely to slip through unnoticed. Automating the parts of manual proofreading that are mechanical — "does this match the contract," "does this match how we've always billed this counterpart" — catches those before send, without gating the workflow.

**Layer 1 — in-app, automatic (see §6.7):**
- Contract↔Invoice Consistency Agent (`src/agents/contract_check.py`)
- Cross-Invoice Consistency Agent (`src/agents/history_check.py`)
- Both are advisory-only: they run automatically after **Generate**, surface a ✅/⚠️ panel, and never block invoice output — consistent with the existing offline-fallback philosophy (§7).

**Layer 2 — Claude Code, manual (see §6.8):**
- A skill and/or `.claude/agents/invoice-reviewer.md` subagent for deeper, on-demand review from within a Claude Code session, unconstrained by the latency/schema limits of Layer 1.

Open questions on scope are tracked in §15.

## 13. Other backlog ideas (post-M6)

- **VAT number validation:** cross-check the counterpart's VAT number against the Swiss UID/VAT registry (same Zefix lookup) rather than trusting the contract text as-is.
- **Signatory check:** use the same registry lookup to confirm the person who signed the contract actually held signatory rights at the contract date — useful for an audit trail.
- **Multi-format export:** optionally generate a PDF alongside the `.docx` for counterparts who require PDF-only submissions.
- **Batch generation:** generate invoices for all outstanding tranches across counterparts in one run, instead of one at a time.

## 14. Decisions made during the v1 build

These were open questions in the original draft; they were settled during the M1–M5 build and are recorded here for reference rather than left open:

1. **UI choice:** Streamlit — confirmed over a plain CLI.
2. **VAT default:** defaults to 8.1% Swiss VAT applicable unless told otherwise.
3. **Invoice numbering:** `S-{YYYY}-{NNN}` (not the originally proposed `SOONIE-{YYYY}-{NNN}`), resets yearly.
4. **Multi-currency:** built in from the start — v1 supports CHF/EUR/GBP, not CHF-only as originally scoped.
5. **Contract storage:** contracts are archived into `contracts/` (not hash-and-forget).

## 15. Open questions for review

1. **Multiple Soonie profiles:** you mentioned Soonie AG specifically — is there any chance you'll invoice under a different Soonie entity (e.g. Soonie Ltd) that would need its own config profile?
2. **M6 credentials:** does the Zefix registry check reuse the API credentials/access from the `zefix-registry` demo project, or does it need its own registration?
3. **M6 scope:** for a first pass, is a Zefix-only name/address check (no cantonal-registry scraping) sufficient, or do you want the fuller legal-representative cross-check from day one?
4. **M7 severity/threshold:** should a ⚠️ from the consistency agents ever be a hard stop (e.g. amount mismatch above some tolerance), or should v1 always stay advisory-only regardless of severity?
5. **M7 history-check source:** re-reading text back out of generated `.docx` files (via `ingest.py`) is the simplest source for the Cross-Invoice Consistency Agent — is that sufficient, or should it also reference the original contract for each prior invoice, not just the prior invoice document itself?
