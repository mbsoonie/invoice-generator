# PRD — Soonie Invoice Generator

**Owner:** Matteo Bozzo (Soonie AG)
**Status:** v1 shipped (M1–M5 complete, in real use); M6 in progress; M7 done; M8 done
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
- Support billing either through Soonie AG or personally by Matteo, without re-entering constants each time (see §13, M8)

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
- The 7 fields the review UI actually highlights on low confidence (counterpart legal name/address, contract reference, fee currency, and the tranche's amount/due-rule/article-reference) carry a `confidence` flag; other fields are returned as plain values. Wrapping *every* field in `{value, confidence}` was the original design but was found on 2026-07-11 to make the compiled structured-output grammar too large — the API started rejecting the request outright with a 400 error, breaking extraction entirely (for every contract, not just one). Do not revert to wrapping every field.
- If extraction fails or times out, fall back to a blank form.

### 6.3 Billing profile constants (config file)
Stored in `config/soonie.yaml` under a `profiles` map (one entry per billing entity — see §13, M8), editable outside the app. Each profile holds:
- Legal name, address, register number, VAT number (register/VAT number may be blank for an individual — those lines are omitted from the generated document)
- Bank details: either a single `bank` account used regardless of currency, or `banks` keyed by currency when different currencies pay into different real-world accounts
- Invoice-number pattern (e.g. `S-{YYYY}-{NNN}` for Soonie AG), reset schedule, allowed VAT treatments, allowed currencies
- Signatory name/email

### 6.4 Review UI
- A **"Billing as"** selector at the top of the form picks the active profile; switching profiles resets the invoice number (to that profile's own numbering sequence), VAT treatment/rate, and currency to valid defaults for the newly selected profile.
- Every extracted field is editable.
- Tranche selector shows all tranches from the contract with a radio button.
- VAT toggle: options are restricted to the active profile's allowed VAT treatments (e.g. Soonie AG offers {none, 8.1% Swiss, reverse charge}; a personal profile can be restricted to `none` only). Auto-suggested from contract where applicable.
- Currency selector is restricted to the active profile's allowed currencies (only currencies with a configured bank account).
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
- **Cross-Invoice Consistency Agent** (`src/agents/history_check.py`) — two modes:
  - **Pre-generation, automatic field-matching** (`suggest_consistent_fields`): as soon as a counterpart with a prior invoice is identified — via contract extraction, tranche switch, or typing the counterpart's name manually — this runs automatically (no button) and rewrites the draft's free-text fields (concerns, reference, line-item description, due-date/payment-terms wording) to match the wording/structure of the most recent prior invoice for that counterpart, while preserving every fact already in the draft (amount, dates, article references). A summary of what changed (or a "already consistent" note) is shown above the affected fields. Silently does nothing if there's no prior invoice, its file is missing, or the API call fails.
  - **Post-generation, advisory comparison** (`check_consistency_with_history`): after generation, re-extracts text from the newly written `.docx` and the most recent prior invoice, and asks Claude to flag any remaining wording/format/structural drift. Skipped gracefully if no prior invoice exists for that counterpart.
- The Contract↔Invoice check and the post-generation history check both run after **Generate** and surface as a "Consistency check" panel in the review UI, alongside the existing Zefix registry panel (§11) — ✅ / ⚠️ per item, with the contract or prior-invoice value shown side-by-side with the current draft value.
- **Advisory only, non-blocking:** same fail-soft pattern as extraction — a timeout or API error skips the check silently (or shows "check unavailable"); the invoice is still generated either way, and the pre-generation field-matching only ever proposes edits (all fields stay directly editable).

### 6.8 Manual review subagent (M7, Layer 2)
- A Claude Code subagent (`.claude/agents/invoice-reviewer.md`) invoked manually from a Claude Code session, independent of the running Streamlit app, for a deeper ad-hoc review of a generated invoice against its contract and the counterpart's invoicing history.
- Not latency- or schema-constrained like the Layer 1 agents — free to reason over the full contract, invoice, and all prior invoices for the counterpart.
- Lives in the repo (`.claude/agents/`) as dev/operator tooling, not part of the app's runtime dependency surface — no `anthropic` SDK call from Streamlit for this layer.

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
│  ├─ soonie.yaml          # billing profile constants (gitignored — real bank details)
│  └─ soonie.yaml.example  # template with placeholder values, incl. a personal-profile example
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
│  └─ agents/
│     └─ invoice-reviewer.md  # manual deep-review subagent (M7, Layer 2)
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
7. **M7 — Agent & skills quality framework:** contract↔invoice and cross-invoice consistency checks (including automatic pre-generation field-matching), plus a manual Claude Code review subagent. See §12 for full scope. ✅ Done
8. **M8 — Multi-profile billing:** bill as Soonie AG or personally, with per-profile VAT/currency/bank rules. See §13 for full scope. ✅ Done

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

Open questions on scope and credentials are tracked in §16.

## 12. M7 — Agent & skills quality framework

**What:** Divide invoice-quality assurance into a small framework of narrow, single-purpose Claude "agents," extending the pattern already used by `extract.py` (one focused structured-output call per concern, with per-field confidence and fail-soft error handling), plus a separate manual-review layer built on a Claude Code subagent.

**Why:** As counterparts and invoice volume grow, mistakes that are individually rare (a tranche amount typed wrong, a stale reference format copied from an old invoice) become more likely to slip through unnoticed. Automating the parts of manual proofreading that are mechanical — "does this match the contract," "does this match how we've always billed this counterpart" — catches those before send, without gating the workflow.

**Layer 1 — in-app, automatic (see §6.7):**
- Contract↔Invoice Consistency Agent (`src/agents/contract_check.py`)
- Cross-Invoice Consistency Agent (`src/agents/history_check.py`)
- Both are advisory-only: they run automatically after **Generate**, surface a ✅/⚠️ panel, and never block invoice output — consistent with the existing offline-fallback philosophy (§7).

**Layer 2 — Claude Code, manual (see §6.8):**
- The `.claude/agents/invoice-reviewer.md` subagent for deeper, on-demand review from within a Claude Code session, unconstrained by the latency/schema limits of Layer 1.

Open questions on scope are tracked in §16.

## 13. M8 — Multi-profile billing

**What:** Bill either through Soonie AG or personally by Matteo, selected via a "Billing as" dropdown at the top of the form (§6.4), each with its own legal identity, invoice-number sequence, allowed VAT treatments, and allowed currencies/bank accounts (§6.3).

**Why:** Matteo needs to invoice some engagements personally rather than through Soonie AG (e.g. director fees), with correspondingly different VAT status (0%, not VAT-registered as an individual) and different real-world bank accounts per currency. This also resolves the original draft's "multiple Soonie profiles" open question (§15 #6) — though as a personal profile rather than a second Soonie entity.

**How (shipped 2026-07-11):**
- `config/soonie.yaml` restructured around a `profiles` map (`soonie_ag`, `matteo_personal`), each independently configuring legal identity, bank account(s), invoice numbering, and allowed VAT treatments/currencies.
- The personal profile has no register number or VAT number (both blank — omitted from the generated document), VAT forced to `none` (0%), and its own `MB-{YYYY}-{NNN}` invoice-number sequence.
- Personal bank details vary by currency (CHF → UBS Switzerland, GBP → Wise UK) via a `banks` map keyed by currency, rather than the single `bank` account Soonie AG uses regardless of currency; only currencies with a configured account are selectable (currently CHF/GBP for the personal profile — no EUR account exists).
- Switching profiles mid-session resets invoice number, VAT treatment/rate, and currency to valid defaults for the newly selected profile.

## 14. Other backlog ideas (post-M6)

- **VAT number validation:** cross-check the counterpart's VAT number against the Swiss UID/VAT registry (same Zefix lookup) rather than trusting the contract text as-is.
- **Signatory check:** use the same registry lookup to confirm the person who signed the contract actually held signatory rights at the contract date — useful for an audit trail.
- **Multi-format export:** optionally generate a PDF alongside the `.docx` for counterparts who require PDF-only submissions.
- **Batch generation:** generate invoices for all outstanding tranches across counterparts in one run, instead of one at a time.

## 15. Decisions made during the v1 build

These were open questions in the original draft; they were settled during the M1–M5 build and are recorded here for reference rather than left open:

1. **UI choice:** Streamlit — confirmed over a plain CLI.
2. **VAT default:** defaults to 8.1% Swiss VAT applicable unless told otherwise.
3. **Invoice numbering:** `S-{YYYY}-{NNN}` (not the originally proposed `SOONIE-{YYYY}-{NNN}`), resets yearly.
4. **Multi-currency:** built in from the start — v1 supports CHF/EUR/GBP, not CHF-only as originally scoped.
5. **Contract storage:** contracts are archived into `contracts/` (not hash-and-forget).
6. **"Multiple profiles" open question (§15 #1 in the original draft), resolved 2026-07-11:** not a second Soonie entity — instead, a personal billing profile for Matteo (§13, M8).
7. **M7 severity/threshold:** consistency-agent warnings stay advisory-only for v1 — no hard-stop threshold, regardless of mismatch severity.
8. **M7 history-check source:** re-reading text back out of the prior invoice's own `.docx` (via `ingest.py`) is the source for the Cross-Invoice Consistency Agent — it does not also reference that prior invoice's original contract.

## 16. Open questions for review

1. **M6 credentials:** does the Zefix registry check reuse the API credentials/access from the `zefix-registry` demo project, or does it need its own registration?
2. **M6 scope:** for a first pass, is a Zefix-only name/address check (no cantonal-registry scraping) sufficient, or do you want the fuller legal-representative cross-check from day one?
3. **M8 EUR for the personal profile:** no EUR account exists yet for personal billing, so EUR is excluded from that profile's allowed currencies. Add one if/when a personal EUR account exists, or is CHF/GBP sufficient for now?
