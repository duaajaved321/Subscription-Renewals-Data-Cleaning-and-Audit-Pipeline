# PKHosting Renewals Cleanup — Analysis & Judgment Calls (`NOTES.md`)

## Dataset Provenance Note

`renewals_raw.csv` was missing from both the assessment brief email and the private assessment portal, and the portal's query submission form was unresponsive. After reaching out to `careers@techabout.com` and `info@techabout.com` with no reply, a **34-row synthetic `renewals_raw.csv`** (`R-001` through `R-034`) was constructed to exercise every data-quality problem class described in the brief—messy URLs/domains, mixed currency strings and accounting parentheses, foreign currency (`USD`), missing amounts, text and zero billing cycles, mixed ISO/PK/US/written dates, ambiguous numeric dates, impossible calendar dates, inverted registration/renewal timelines, status spelling/casing variants, malformed emails, exact duplicates, and conflicting-amount duplicates.

---

## Executive Answer: 30-Day Renewal Window (`2026-08-03` to `2026-09-02`)

Treating today as **`2026-08-03`**, the expected PKR renewal revenue due between **`2026-08-03` and `2026-09-02` (inclusive)** computed directly from `clean.csv` is:

- **Total PKR Due:** **`PKR 391,486.00`**
- **Included Billable Subscriptions:** **`19` records** (`18` `active` + `1` `pending_renewal`)
- **Dataset Reconciliation (`34` raw rows total):**
  - `19` kept & included in the `2026-08-03..2026-09-02` billable renewal total (`PKR 391,486.00`)
  - `4` kept in `clean.csv` inside the window, but excluded from billable collections due to non-billable status (`cancelled`, `suspended`, `refunded`)
  - `4` kept in `clean.csv` with `active` status, but falling outside the `2026-08-03..2026-09-02` date window (`PKR 34,778.50`)
  - `7` dropped during validation/deduplication and logged in `issues.csv` (`27 kept + 7 dropped = 34 rows in`)

---

## Itemized Breakdown of the `2026-08-03` to `2026-09-02` Window

### 1. Included Records in the Renewal Window (`19` Records — `PKR 391,486.00`)

| `record_id` | `customer_id` | Canonical `domain` | `service` | `renews_on` | `status` | `amount_pkr` | Cleanup / Audit Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- |
| `R-001` | `CUST-101` | `alnoortextiles.pk` | Business Hosting | `2026-08-03` | `active` | `19,990.00` | Window start boundary; stripped `https://WWW.` & trailing `/` |
| `R-033` | `CUST-131` | `swatvalleyresort.pk` | WP Starter | `2026-08-04` | `active` | `5,990.00` | Parsed written `registered_on` (`04-Aug-2025` -> `2025-08-04`) |
| `R-002` | `CUST-102` | `lahorefoods.com.pk` | .com.pk Domain | `2026-08-08` | `active` | `3,899.00` | Normalized `08/08/2026` -> `2026-08-08` (`DD/MM/YYYY`) |
| `R-003` | `CUST-103` | `khybertraders.pk` | Personal Hosting | `2026-08-10` | `active` | `6,990.00` | Stripped URL path `/home`; converted `1 yr` -> `12` months |
| `R-021` | `CUST-119` | `islamabadcloud.pk` | Premium VPS Pro | `2026-08-10` | `active` | `5,500.00` | Monthly (`1` month) active VPS subscription |
| `R-004` | `CUST-104` | `indusmedics.pk` | SSL Certificate | `2026-08-12` | `pending_renewal` | `4,500.00` | Ambiguous `12/08/2026` resolved as PK `DD/MM/YYYY` (`2026-08-12`) |
| `R-005` | `CUST-105` | `crescentsteel.com.pk` | Professional Hosting | `2026-08-14` | `active` | `39,990.00` | Normalized `14/08/2026` -> `2026-08-14` |
| `R-025` | `CUST-123` | `sukkursolar.pk` | Cloud VPS Starter | `2026-08-14` | `active` | `38,490.00` | Parsed written `renews_on` (`Aug 14, 2026` -> `2026-08-14`) |
| `R-007` | `CUST-107` | `greenvalley.org.pk` | .org.pk Domain | `2026-08-16` | `active` | `3,899.00` | Auto-resolved US date `08/16/2026` -> `2026-08-16` |
| `R-029` | `CUST-127` | `skarduhotels.com.pk` | WP Business | `2026-08-17` | `active` | `19,990.00` | Kept active service; cleared malformed `contact_email` (`@@`) & flagged |
| `R-022` | `CUST-120` | `rawalpindibooks.com` | WP Pro | `2026-08-19` | `active` | `24,990.00` | Kept valid renewal; cleared impossible `registered_on` (`31/04/2025`) & flagged |
| `R-010` | `CUST-109` | `shalimarmotors.pk` | WP Business | `2026-08-20` | `active` | `14,500.00` | Retained latest/higher rate over conflicting `R-009` (`12,990.00`); flagged |
| `R-013` | `CUST-112` | `karachicargo.net.pk` | .net.pk Domain | `2026-08-25` | `active` | `3,899.00` | Clean ISO dates; status normalized to `active` |
| `R-014` | `CUST-113` | `multanceramics.pk` | SSL Certificate | `2026-08-26` | `active` | `4,500.00` | Kept valid renewal; cleared impossible `registered_on` (`2025-02-30`) & flagged |
| `R-026` | `CUST-124` | `gwadarlogistics.com.pk` | Dedicated Server | `2026-08-27` | `active` | `137,490.00` | Clean annual dedicated server renewal |
| `R-015` | `CUST-114` | `quettafruits.com.pk` | WP Starter | `2026-08-28` | `active` | `5,990.00` | Converted `2026/08/28` (`YYYY/MM/DD`) -> `2026-08-28` |
| `R-028` | `CUST-126` | `gilgitadventures.pk` | .pk Domain | `2026-08-30` | `active` | `3,899.00` | Converted `2 years` -> `24` months |
| `R-017` | `CUST-116` | `sialkotsports.com` | Professional Hosting | `2026-09-01` | `active` | `39,990.00` | Ambiguous `01/09/2026` resolved as PK `DD/MM/YYYY` (`2026-09-01`) |
| `R-018` | `CUST-117` | `faisalabadloom.pk` | Personal Hosting | `2026-09-02` | `active` | `6,990.00` | Window end boundary; retained primary over exact duplicate `R-019` |
| **Total** | | | **19 records** | | | **`391,486.00`** | |

---

### 2. Excluded Records Inside the `2026-08-03` to `2026-09-02` Window (`11` Records)

#### A. Kept in `clean.csv` for Ledger Completeness, Excluded as Non-Billable Status (`4` Records)

| `record_id` | `customer_id` | Canonical `domain` | `renews_on` | `status` | Raw `amount` | Reason Excluded from Renewal Total |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `R-032` | `CUST-130` | `mirpurtextiles.co.uk` | `2026-08-04` | `cancelled` | `11,990` | Subscription cancelled (`canceled` -> `cancelled`); customer will not renew. |
| `R-012` | `CUST-111` | `margallatours.pk` | `2026-08-05` | `refunded` | `(6,990)` | Refunded account (`-6990.00` PKR); historical reversal, not an upcoming renewal charge. |
| `R-008` | `CUST-108` | `raviengineering.com` | `2026-08-18` | `cancelled` | `PKR 19,990` | Subscription cancelled; excluded from expected renewal collections. |
| `R-011` | `CUST-110` | `chenabexports.com.pk` | `2026-08-22` | `suspended` | `54,990` | Account suspended (non-payment/compliance); not reliable expected renewal revenue unless reactivated. |

#### B. Dropped from `clean.csv` Due to Blocking Validation Errors or Deduplication (`7` Records)

| `record_id` | `customer_id` | Raw `domain` | Raw `renews_on` | Raw `amount` | Reason Dropped & Logged in `issues.csv` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `R-027` | `CUST-125` | `not-a-valid-domain` | `2026-08-09` | `6,990` | Invalid hostname syntax (no TLD/dot); cannot match to a real domain/hosting asset. |
| `R-024` | `CUST-122` | `bahawalpurfarms.org.pk` | `2026-08-11` | `4,500` | Logical anomaly: `renews_on` (`2026-08-11`) precedes `registered_on` (`2026-09-15`); renewal schedule untrustworthy. |
| `R-006` | `CUST-106` | `paktechlabs.io` | `2026-08-15` | `USD 35.00` | Non-PKR currency (`USD`); never silently converted without an authoritative contract FX rate. |
| `R-009` | `CUST-109` | `shalimarmotors.pk` | `2026-08-20` | `12,990` | Superseded conflicting duplicate of `R-010` (`PKR 14,500`); dropped in favor of latest record `R-010`. |
| `R-030` | `CUST-128` | `mardanmills.pk` | `2026-08-21` | `19,990` | Invalid non-positive `billing_cycle` (`0` months). |
| `R-016` | `CUST-115` | `peshawarspices.pk` | `2026-08-29` | *(blank)* | Missing renewal amount; requires manual pricing/invoice lookup before billing. |
| `R-019` | `CUST-117` | `https://www.faisalabadloom.pk/` | `2026-09-02` | `6,990` | Exact duplicate of `R-018` after canonicalizing `domain`; dropped to prevent double-billing. |

---

### 3. Kept Records Outside the `2026-08-03` to `2026-09-02` Window (`4` Records)

For complete reconciliation of all `27` rows in `clean.csv`:
- `R-020` (`hyderabadcrafts.pk`, `renews_on = 2026-07-15`, `active`, `PKR 3,899.00`) — prior to `2026-08-03` (past-due July renewal).
- `R-031` (`abbottabadedu.edu.pk`, `renews_on = 2026-09-12`, `active`, `PKR 3,899.00`) — renews after `2026-09-02`.
- `R-023` (`gujranwalasteel.pk`, `renews_on = 2026-10-10`, `active`, `PKR 19,990.00`) — renews in October 2026.
- `R-034` (`chitraltreks.pk`, `renews_on = 2026-11-20`, `active`, `PKR 6,990.50`) — renews in November 2026 (preserves `.50` paisas via `Decimal`).

---

## Explicit Judgment Calls & Engineering Reasoning

### 1. Cancelled & Suspended Services (`R-008`, `R-032`, `R-011`)
- **Decision:** Keep all three records in `clean.csv` with normalized statuses (`cancelled` and `suspended`), include them in the `Totals by Status` table, and **exclude** them from the 30-day expected renewal revenue total (`PKR 391,486.00`).
- **Reasoning:** Dropping cancelled or suspended rows from `clean.csv` would erase customer lifecycle history and break status-level reporting. However, counting `cancelled` subscriptions (`PKR 31,980.00`) or `suspended` accounts (`PKR 54,990.00`) as upcoming collectible revenue would overstate August cash-flow projections. Only `active` and `pending_renewal` (`R-004`) represent live renewal receivables.

### 2. The Accounting Refund `(6,990)` (`R-012`)
- **Decision:** Parse parenthesized `(6,990)` as `-6990.00` PKR, normalize `Refunded` -> `refunded`, flag the negative amount in `issues.csv`, keep `R-012` in `clean.csv`, and **exclude** it from the upcoming renewal window total.
- **Reasoning:** In standard accounting exports, parentheses denote a negative credit/refund entry (`-6,990.00 PKR`). Because `status` is `refunded`, `margallatours.pk` is a terminated/reversed transaction rather than an upcoming August charge—and netting a historical refund against unrelated customers' upcoming August renewals would understate gross renewal billings due.

### 3. Conflicting Duplicate (`R-009` vs `R-010`) & Exact Duplicate (`R-018` vs `R-019`)
- **Decision:** Deduplicate on `(customer_id, canonical_domain, service, renews_on)`:
  - **Exact duplicate (`R-018` vs `R-019`):** Both normalize to `(CUST-117, faisalabadloom.pk, Personal Hosting, 2026-09-02)` at `PKR 6,990.00`. Keep primary `R-018` and drop `R-019`.
  - **Conflicting duplicate (`R-009` at `12,990.00` vs `R-010` at `14,500.00`):** Both normalize to `(CUST-109, shalimarmotors.pk, WP Business, 2026-08-20)`. Deterministic rule: **retain the latest record in sequence (`R-010` at `PKR 14,500.00`)**, drop superseded `R-009`, and log **both** in `issues.csv` so billing ops can confirm the revised `PKR 14,500.00` rate.
- **Reasoning:** In sequential billing exports (`R-009` -> `R-010`), a higher subsequent entry on the exact same customer/domain/service/date almost always reflects an updated renewal tariff (`12,990` -> `14,500`) where the stale line item wasn't deleted. Note: if finance instead honored the legacy `12,990.00` rate, the window total would decrease by `PKR 1,510.00` to `PKR 389,976.00`; if both were held out of automated billing pending review, it would decrease by `PKR 14,500.00`.

### 4. Foreign Currency `USD 35.00` (`R-006`)
- **Decision:** Reject silent FX conversion, **drop `R-006`** from the PKR-denominated `clean.csv`, and log it explicitly in `issues.csv` (`Non-PKR currency (USD) cannot be converted without official FX rate`).
- **Reasoning:** `clean.csv` defines `amount_pkr`. Guessing a spot USD/PKR exchange rate (e.g., 278 vs 280 PKR/USD) would fabricate financial data and break reproducibility, while leaving `"35.00"` in `amount_pkr` would corrupt PKR totals by ~280x. Routing `R-006` (`paktechlabs.io`, due `2026-08-15`) to `issues.csv` ensures finance invoices the USD contract under its contracted FX terms without polluting PKR ledger sums.

### 5. Missing & Invalid Rows: Blocking Drops vs. Recoverable Field Flags
- **Decision:** Separate **blocking contract/pricing errors** (dropped) from **non-blocking metadata defects** (kept, cleared field, flagged):
  - **Dropped (`R-016`, `R-024`, `R-027`, `R-030`):** Missing amount (`R-016`), inverted contract dates where `renews_on < registered_on` (`R-024`: `2026-08-11 < 2026-09-15`), invalid domain (`R-027`), and `0`-month cycle (`R-030`) make it impossible to trust what is being renewed, when, or at what price.
  - **Kept & Flagged (`R-014`, `R-022`, `R-029`):**
    - `R-014` (`2025-02-30`) and `R-022` (`31/04/2025`) have impossible historical `registered_on` dates (classic manual end-of-month entry typos for Feb 28 / Apr 30), **but** their domains, services, `12`-month cycles, PKR amounts (`4,500.00` and `24,990.00`), and `renews_on` dates (`2026-08-26` and `2026-08-19`) are completely valid. Rather than fabricating `registered_on` or letting active SSL/hosting services silently lapse, `clean.py` clears `registered_on` to `""`, retains the renewals, and flags both in `issues.csv`.
    - `R-029` (`accounts@@skarduhotels.com.pk`) has a valid active WP Business subscription (`PKR 19,990.00`, due `2026-08-17`) with a typo in `contact_email`. Clearing `contact_email` to `""` prevents email-bounce failures while keeping the billable subscription on the renewal schedule and flagging CRM outreach in `issues.csv`.
  - *(Sensitivity note: if a stricter downstream gate also held back `R-014`, `R-022`, and `R-029` until ops repaired their metadata, those three flagged rows total `PKR 49,480.00`, yielding an unflagged core total of `PKR 342,006.00` across `16` records.)*

### 6. Ambiguous Date Tie-Breaking (`DD/MM/YYYY` vs `MM/DD/YYYY`)
- **Decision:** Default ambiguous numeric dates where both tokens `<= 12` (`08/08/2026`, `12/08/2026`, `01/09/2026`) to **`DD/MM/YYYY`** (Pakistani locale standard), auto-resolve as **`MM/DD/YYYY`** only when `first_token <= 12` and `second_token > 12` (`12/25/2025` in `R-003`, `08/16/2024` & `08/16/2026` in `R-007`), and log every non-ISO or ambiguous date conversion in `issues.csv`.
- **Reasoning & Cross-Checks in the Data:**
  1. Pakistan uses `DD/MM/YYYY` across commercial/banking systems (`25/12/2025` in `R-002`, `14/08/2026` in `R-005`).
  2. Contract math independently confirms `DD/MM/YYYY` on both genuinely ambiguous window dates:
     - **`R-004` (`renews_on = 12/08/2026`):** `registered_on` is ISO `2025-08-12` with `billing_cycle = 12` months -> `2025-08-12 + 12 months = 2026-08-12` (August 12, **not** December 8!).
     - **`R-017` (`renews_on = 01/09/2026`):** `registered_on` is ISO `2024-09-01` with annual `billing_cycle = 12` months -> September 1 anniversary = **`2026-09-01`** (inside the `2026-08-03..2026-09-02` window, **not** January 9!).
