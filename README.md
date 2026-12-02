# PKHosting Subscription Renewals Cleanup & Audit Pipeline

### Demo Link: https://subscription-renewals-data-cleaning-and-audit-pipeline-cn8ehvx.streamlit.app/

Clean, modular Python 3.10+ data-cleaning, normalization, deduplication, and audit logging pipeline for **PKHosting subscription renewals** (`clean.py` & `parsers.py`), complete with an offline `pytest` test suite and itemized financial reconciliation (`NOTES.md`).

---

## Project Structure

```text
.
├── clean.py                # CLI entry point: cleans renewals_raw.csv -> clean.csv + issues.csv
├── parsers.py              # Field parsers (domains, PKR money, dates, billing cycles, emails, statuses)
├── renewals_raw.csv        # 34-row input dataset covering renewal data-quality edge cases
├── clean.csv               # Cleaned, normalized, deduplicated PKHosting renewals output (27 rows)
├── issues.csv              # Complete audit log of all normalized, flagged, merged, and dropped records
├── NOTES.md                # 30-day window calculation (PKR 391,486.00), row breakdown & judgment calls
├── README.md               # Setup, usage, validation rules, and design decisions
├── requirements.txt        # Test dependency (pytest; core pipeline uses Python stdlib only)
├── .gitignore              # Excludes __pycache__/, .pytest_cache/, and virtual environments
└── tests/
    └── test_parsers.py     # Offline unit & end-to-end tests for parsers, deduplication & window totals
```

---

## Setup & Installation

Requires **Python 3.10+**. The core cleanup pipeline (`clean.py` and `parsers.py`) uses only the Python standard library; `pytest` is used to run the automated test suite.

```bash
# Optional: create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# Install test dependency
pip install -r requirements.txt
```

---

## Usage

### 1. Run the Renewals Cleanup Pipeline
```bash
python clean.py renewals_raw.csv
```
Produces:
- **`clean.csv`** — 27 validated, canonicalized records (`record_id,customer_id,domain,service,billing_cycle_months,amount_pkr,registered_on,renews_on,status,contact_email`).
- **`issues.csv`** — 80 audit entries documenting every normalized value, ambiguous date resolution, metadata flag, duplicate merge, and dropped record.
- **CLI summary** — prints `rows in` (`34`), `kept` (`27`), `dropped` (`7`), `flagged` (`10`), `totals by status`, and the `2026-08-03` to `2026-09-02` billable renewal window total (**`PKR 391,486.00`** across **`19`** subscriptions).

### 2. Run Offline Unit & Integration Tests
```bash
pytest -v
# or: python -m pytest -v
```

---

## Key Design Decisions

1. **Exact Decimal Arithmetic (`decimal.Decimal`):**
   Monetary parsing and aggregation use `Decimal("0.01")` rather than binary `float`, eliminating IEEE-754 rounding drift on fractional paisas (e.g., `Rs. 6,990.50` in `R-034`).
2. **Explicit Auditability Over Silent Coercion:**
   Every parser returns a structured `ParseResult(value, is_valid, problem, action_taken, is_flag)`. Foreign currencies (`USD 35.00` in `R-006`) and blank prices (`R-016`) are never silently converted or defaulted to zero—they are explicitly rejected from the PKR dataset and logged in `issues.csv`.
3. **Blocking Contract Errors vs. Non-Blocking Metadata Defects:**
   Records with broken core billing attributes (invalid domain `R-027`, zero cycle `R-030`, missing/foreign price `R-016`/`R-006`, or `renews_on < registered_on` in `R-024`) are dropped. Conversely, active subscriptions with valid renewal dates and prices whose *historical* `registered_on` (`2025-02-30`, `31/04/2025`) or `contact_email` (`accounts@@...`) is malformed have only the defective field cleared to `""` and are flagged in `issues.csv`.
4. **Pakistani Locale Date Tie-Breaking (`DD/MM/YYYY`):**
   Ambiguous numeric dates (`both tokens <= 12`, such as `12/08/2026` and `01/09/2026`) resolve as `DD/MM/YYYY` per Pakistani commercial convention—matching each record's `registered_on` + `billing_cycle` anniversary—while dates where `second_token > 12` (`12/25/2025`, `08/16/2026`) auto-resolve as `MM/DD/YYYY` and are flagged.
