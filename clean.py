"""PKHosting renewals CSV cleanup, deduplication, audit logging, and window summary.

Usage:
    python clean.py renewals_raw.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from parsers import (
    canonicalize_domain,
    normalize_status,
    parse_amount_pkr,
    parse_billing_cycle,
    parse_date,
    validate_email,
)

CLEAN_COLUMNS: tuple[str, ...] = (
    "record_id",
    "customer_id",
    "domain",
    "service",
    "billing_cycle_months",
    "amount_pkr",
    "registered_on",
    "renews_on",
    "status",
    "contact_email",
)

ISSUES_COLUMNS: tuple[str, ...] = (
    "record_id",
    "field",
    "raw_value",
    "problem",
    "action_taken",
)

# Statuses that represent collectible upcoming subscription renewals
BILLABLE_STATUSES: frozenset[str] = frozenset({"active", "pending_renewal"})

# Canonical display order for status summary output
STATUS_ORDER: tuple[str, ...] = (
    "active",
    "pending_renewal",
    "cancelled",
    "suspended",
    "refunded",
)

DEFAULT_WINDOW_START = "2026-08-03"
DEFAULT_WINDOW_END = "2026-09-02"


@dataclass
class IssueEntry:
    """Single row in issues.csv."""

    record_id: str
    field: str
    raw_value: str
    problem: str
    action_taken: str
    is_flag: bool = False


@dataclass
class CleanRecord:
    """Validated and normalized renewal record."""

    record_id: str
    customer_id: str
    domain: str
    service: str
    billing_cycle_months: int
    amount_pkr: Decimal
    registered_on: str
    renews_on: str
    status: str
    contact_email: str
    raw_amount: str = ""
    has_flag: bool = False

    def to_csv_row(self) -> dict[str, str]:
        return {
            "record_id": self.record_id,
            "customer_id": self.customer_id,
            "domain": self.domain,
            "service": self.service,
            "billing_cycle_months": str(self.billing_cycle_months),
            "amount_pkr": f"{self.amount_pkr:.2f}",
            "registered_on": self.registered_on,
            "renews_on": self.renews_on,
            "status": self.status,
            "contact_email": self.contact_email,
        }


@dataclass
class CleanupSummary:
    """Aggregated statistics returned by clean_renewals()."""

    rows_in: int
    kept: int
    dropped: int
    flagged: int
    issues_logged: int
    status_counts: dict[str, int] = field(default_factory=dict)
    status_sums_pkr: dict[str, Decimal] = field(default_factory=dict)
    window_start: str = DEFAULT_WINDOW_START
    window_end: str = DEFAULT_WINDOW_END
    window_count: int = 0
    window_total_pkr: Decimal = Decimal("0.00")


def _process_raw_row(
    row: dict[str, str],
    row_num: int,
) -> tuple[CleanRecord | None, list[IssueEntry]]:
    """Validate and normalize one CSV row.

    Returns (CleanRecord, issues) if kept, or (None, blocking_issues) if dropped.
    """
    raw_record_id = (row.get("record_id") or "").strip()
    record_id = raw_record_id or f"ROW-{row_num}"
    raw_customer_id = (row.get("customer_id") or "").strip()
    raw_service = row.get("service") or ""
    clean_service = re.sub(r"\s+", " ", raw_service.strip())

    blocking_issues: list[IssueEntry] = []
    non_blocking_issues: list[IssueEntry] = []

    if not raw_record_id:
        blocking_issues.append(
            IssueEntry(record_id, "record_id", "", "Missing record_id", "Dropped record", True)
        )
    if not raw_customer_id:
        blocking_issues.append(
            IssueEntry(record_id, "customer_id", "", "Missing customer_id", "Dropped record", True)
        )
    if not clean_service:
        blocking_issues.append(
            IssueEntry(record_id, "service", raw_service, "Missing service", "Dropped record", True)
        )
    elif clean_service != raw_service:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "service",
                raw_service,
                "Whitespace in service name",
                f"Normalized service to '{clean_service}'",
            )
        )

    # 1. Domain
    raw_domain = row.get("domain") or ""
    domain_res = canonicalize_domain(raw_domain)
    if not domain_res.is_valid:
        blocking_issues.append(
            IssueEntry(
                record_id,
                "domain",
                raw_domain,
                domain_res.problem or "Invalid domain",
                domain_res.action_taken or "Dropped record",
                True,
            )
        )
    elif domain_res.problem:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "domain",
                raw_domain,
                domain_res.problem,
                domain_res.action_taken or "",
                domain_res.is_flag,
            )
        )

    # 2. Billing cycle
    raw_cycle = row.get("billing_cycle") or ""
    cycle_res = parse_billing_cycle(raw_cycle)
    if not cycle_res.is_valid:
        blocking_issues.append(
            IssueEntry(
                record_id,
                "billing_cycle",
                raw_cycle,
                cycle_res.problem or "Invalid billing cycle",
                cycle_res.action_taken or "Dropped record",
                True,
            )
        )
    elif cycle_res.problem:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "billing_cycle",
                raw_cycle,
                cycle_res.problem,
                cycle_res.action_taken or "",
                cycle_res.is_flag,
            )
        )

    # 3. Amount (PKR)
    raw_amount = row.get("amount") or ""
    amount_res = parse_amount_pkr(raw_amount)
    if not amount_res.is_valid:
        blocking_issues.append(
            IssueEntry(
                record_id,
                "amount",
                raw_amount,
                amount_res.problem or "Invalid amount",
                amount_res.action_taken or "Dropped record",
                True,
            )
        )
    elif amount_res.problem:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "amount",
                raw_amount,
                amount_res.problem,
                amount_res.action_taken or "",
                amount_res.is_flag,
            )
        )

    # 4. Dates: registered_on & renews_on
    raw_registered = row.get("registered_on") or ""
    reg_res = parse_date(raw_registered, field_name="registered_on")

    raw_renews = row.get("renews_on") or ""
    ren_res = parse_date(raw_renews, field_name="renews_on")
    if not ren_res.is_valid:
        blocking_issues.append(
            IssueEntry(
                record_id,
                "renews_on",
                raw_renews,
                ren_res.problem or "Invalid renews_on date",
                "Dropped record; valid renewal date required",
                True,
            )
        )
    elif ren_res.problem:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "renews_on",
                raw_renews,
                ren_res.problem,
                ren_res.action_taken or "",
                ren_res.is_flag,
            )
        )

    # Historical registered_on: if impossible/missing while renews_on is valid, clear & flag
    clean_registered = ""
    if reg_res.is_valid:
        clean_registered = reg_res.value
        if reg_res.problem:
            non_blocking_issues.append(
                IssueEntry(
                    record_id,
                    "registered_on",
                    raw_registered,
                    reg_res.problem,
                    reg_res.action_taken or "",
                    reg_res.is_flag,
                )
            )
    else:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "registered_on",
                raw_registered,
                reg_res.problem or "Invalid registered_on date",
                "Cleared invalid registered_on to blank; kept renewal record and flagged for audit",
                True,
            )
        )

    # Logical timeline check: renews_on must not precede registered_on
    if reg_res.is_valid and ren_res.is_valid and ren_res.value < reg_res.value:
        blocking_issues.append(
            IssueEntry(
                record_id,
                "renews_on",
                f"{raw_registered} -> {raw_renews}",
                f"Logical date anomaly: renews_on ({ren_res.value}) is earlier than registered_on ({reg_res.value})",
                "Dropped record; flagged for contract timeline verification",
                True,
            )
        )

    # 5. Status
    raw_status = row.get("status") or ""
    status_res = normalize_status(raw_status)
    if not status_res.is_valid:
        blocking_issues.append(
            IssueEntry(
                record_id,
                "status",
                raw_status,
                status_res.problem or "Invalid status",
                status_res.action_taken or "Dropped record",
                True,
            )
        )
    elif status_res.problem:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "status",
                raw_status,
                status_res.problem,
                status_res.action_taken or "",
                status_res.is_flag,
            )
        )

    # 6. Contact email (non-blocking: malformed email is cleared & flagged so subscription is retained)
    raw_email = row.get("contact_email") or ""
    email_res = validate_email(raw_email)
    if not email_res.is_valid:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "contact_email",
                raw_email,
                email_res.problem or "Invalid email",
                email_res.action_taken or "Cleared invalid contact_email and flagged",
                True,
            )
        )
    elif email_res.problem:
        non_blocking_issues.append(
            IssueEntry(
                record_id,
                "contact_email",
                raw_email,
                email_res.problem,
                email_res.action_taken or "",
                email_res.is_flag,
            )
        )

    if blocking_issues:
        return None, blocking_issues

    has_flag = any(issue.is_flag for issue in non_blocking_issues)
    record = CleanRecord(
        record_id=record_id,
        customer_id=raw_customer_id,
        domain=domain_res.value,
        service=clean_service,
        billing_cycle_months=cycle_res.value,
        amount_pkr=amount_res.value,
        registered_on=clean_registered,
        renews_on=ren_res.value,
        status=status_res.value,
        contact_email=email_res.value,
        raw_amount=raw_amount,
        has_flag=has_flag,
    )
    return record, non_blocking_issues


def _deduplicate_records(
    candidates: Iterable[CleanRecord],
) -> tuple[list[CleanRecord], list[IssueEntry], int]:
    """Deduplicate on (customer_id, domain, service, renews_on).

    - Exact duplicates: keep the first (primary) record and drop subsequent duplicates.
    - Conflicting duplicates (different amounts or terms): retain the latest record in file
      order (reflecting the most recent billing revision), drop superseded earlier record(s),
      and flag the retained record in issues.csv for billing review.
    """
    grouped: dict[tuple[str, str, str, str], list[CleanRecord]] = defaultdict(list)
    order_index: dict[str, int] = {}

    for idx, rec in enumerate(candidates):
        key = (rec.customer_id.upper(), rec.domain, rec.service.lower(), rec.renews_on)
        grouped[key].append(rec)
        order_index[rec.record_id] = idx

    kept: list[CleanRecord] = []
    dedup_issues: list[IssueEntry] = []
    dropped_count = 0

    for key, group in grouped.items():
        if len(group) == 1:
            kept.append(group[0])
            continue

        distinct_amounts = {r.amount_pkr for r in group}
        distinct_attrs = {
            (r.billing_cycle_months, r.amount_pkr, r.registered_on, r.status, r.contact_email)
            for r in group
        }

        if len(distinct_attrs) == 1:
            # Exact duplicate: retain the first record, drop subsequent copies
            primary = group[0]
            kept.append(primary)
            for dup in group[1:]:
                dropped_count += 1
                dedup_issues.append(
                    IssueEntry(
                        record_id=dup.record_id,
                        field="record_id",
                        raw_value=dup.record_id,
                        problem=(
                            f"Exact duplicate of {primary.record_id} on "
                            f"({primary.customer_id}, {primary.domain}, {primary.service}, {primary.renews_on})"
                        ),
                        action_taken=f"Dropped duplicate record; retained primary record {primary.record_id}",
                        is_flag=True,
                    )
                )
        else:
            # Conflicting duplicate: retain the latest record in file order and flag for billing review
            retained = group[-1]
            retained.has_flag = True
            kept.append(retained)
            amounts_desc = " vs ".join(f"{r.record_id}={r.amount_pkr:.2f}" for r in group)

            for superseded in group[:-1]:
                dropped_count += 1
                dedup_issues.append(
                    IssueEntry(
                        record_id=superseded.record_id,
                        field="amount" if len(distinct_amounts) > 1 else "record_id",
                        raw_value=superseded.raw_amount or f"{superseded.amount_pkr:.2f}",
                        problem=(
                            f"Conflicting duplicate with {retained.record_id} on "
                            f"({retained.customer_id}, {retained.domain}, {retained.service}, "
                            f"{retained.renews_on}): {amounts_desc} PKR"
                        ),
                        action_taken=(
                            f"Dropped superseded record; retained latest record {retained.record_id} "
                            f"({retained.amount_pkr:.2f} PKR)"
                        ),
                        is_flag=True,
                    )
                )

            dedup_issues.append(
                IssueEntry(
                    record_id=retained.record_id,
                    field="amount" if len(distinct_amounts) > 1 else "record_id",
                    raw_value=retained.raw_amount or f"{retained.amount_pkr:.2f}",
                    problem=(
                        f"Conflicting duplicate group ({amounts_desc} PKR) on "
                        f"({retained.customer_id}, {retained.domain}, {retained.service}, {retained.renews_on})"
                    ),
                    action_taken=(
                        f"Retained latest/higher invoiced record {retained.record_id} "
                        f"({retained.amount_pkr:.2f} PKR) and flagged for billing review"
                    ),
                    is_flag=True,
                )
            )

    kept.sort(key=lambda r: order_index[r.record_id])
    return kept, dedup_issues, dropped_count


def clean_renewals(
    input_csv: str | Path,
    clean_csv: str | Path = "clean.csv",
    issues_csv: str | Path = "issues.csv",
    window_start: str = DEFAULT_WINDOW_START,
    window_end: str = DEFAULT_WINDOW_END,
) -> CleanupSummary:
    """Clean raw PKHosting renewals CSV, write clean.csv and issues.csv, and compute summary."""
    input_path = Path(input_csv)
    clean_path = Path(clean_csv)
    issues_path = Path(issues_csv)

    candidates: list[CleanRecord] = []
    row_issues_by_id: dict[str, list[IssueEntry]] = defaultdict(list)
    dropped_issues: list[IssueEntry] = []
    rows_in = 0
    dropped_invalid = 0

    with input_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader, start=1):
            rows_in += 1
            record, issues = _process_raw_row(row, idx)
            if record is None:
                dropped_invalid += 1
                dropped_issues.extend(issues)
            else:
                candidates.append(record)
                row_issues_by_id[record.record_id].extend(issues)

    kept_records, dedup_issues, dropped_dups = _deduplicate_records(candidates)
    kept_ids = {r.record_id for r in kept_records}

    # Combine issues in deterministic record order:
    # - For kept records: include field normalizations/flags + any conflict flags
    # - For dropped records (validation drops or superseded duplicates): include drop audit entries
    all_issues: list[IssueEntry] = []
    for rec_id, issues in row_issues_by_id.items():
        if rec_id in kept_ids:
            all_issues.extend(issues)
    all_issues.extend(dropped_issues)
    all_issues.extend(dedup_issues)
    all_issues.sort(key=lambda item: item.record_id)

    # Write clean.csv
    with clean_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CLEAN_COLUMNS)
        writer.writeheader()
        for rec in kept_records:
            writer.writerow(rec.to_csv_row())

    # Write issues.csv
    with issues_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=ISSUES_COLUMNS)
        writer.writeheader()
        for issue in all_issues:
            writer.writerow(
                {
                    "record_id": issue.record_id,
                    "field": issue.field,
                    "raw_value": issue.raw_value,
                    "problem": issue.problem,
                    "action_taken": issue.action_taken,
                }
            )

    # Compute status totals and 30-day renewal window total
    status_counts: dict[str, int] = {s: 0 for s in STATUS_ORDER}
    status_sums: dict[str, Decimal] = {s: Decimal("0.00") for s in STATUS_ORDER}
    window_count = 0
    window_total = Decimal("0.00")

    for rec in kept_records:
        status_counts[rec.status] = status_counts.get(rec.status, 0) + 1
        status_sums[rec.status] = status_sums.get(rec.status, Decimal("0.00")) + rec.amount_pkr

        if (
            window_start <= rec.renews_on <= window_end
            and rec.status in BILLABLE_STATUSES
        ):
            window_count += 1
            window_total += rec.amount_pkr

    flagged_kept_count = sum(1 for rec in kept_records if rec.has_flag)
    total_dropped = dropped_invalid + dropped_dups

    return CleanupSummary(
        rows_in=rows_in,
        kept=len(kept_records),
        dropped=total_dropped,
        flagged=flagged_kept_count,
        issues_logged=len(all_issues),
        status_counts=status_counts,
        status_sums_pkr=status_sums,
        window_start=window_start,
        window_end=window_end,
        window_count=window_count,
        window_total_pkr=window_total,
    )


def format_summary(summary: CleanupSummary) -> str:
    """Format human-readable CLI summary report."""
    lines = [
        "PKHosting Renewals Cleanup Summary",
        "=" * 46,
        f"Rows in            : {summary.rows_in}",
        f"Kept (clean.csv)   : {summary.kept}",
        f"Dropped            : {summary.dropped}",
        f"Flagged (kept)     : {summary.flagged}",
        f"Audit entries      : {summary.issues_logged} (in issues.csv)",
        "",
        "Totals by Status (clean.csv):",
        "-" * 46,
    ]
    for status in STATUS_ORDER:
        count = summary.status_counts.get(status, 0)
        total = summary.status_sums_pkr.get(status, Decimal("0.00"))
        lines.append(f"  {status:<18} : {count:>2} record(s) | PKR {total:>12,.2f}")

    lines.extend(
        [
            "",
            f"Renewal Window ({summary.window_start} to {summary.window_end} inclusive):",
            "-" * 46,
            f"  Billable statuses  : active, pending_renewal",
            f"  Included renewals  : {summary.window_count} record(s)",
            f"  Total PKR due      : PKR {summary.window_total_pkr:,.2f}",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Clean and deduplicate PKHosting renewals CSV data."
    )
    parser.add_argument("input_csv", help="Path to raw renewals CSV (e.g., renewals_raw.csv)")
    parser.add_argument("--out", default="clean.csv", help="Output path for cleaned CSV")
    parser.add_argument("--issues", default="issues.csv", help="Output path for issues audit CSV")
    args = parser.parse_args(argv)

    input_path = Path(args.input_csv)
    if not input_path.is_file():
        print(f"Error: input file not found: {input_path}", file=sys.stderr)
        return 1

    summary = clean_renewals(
        input_csv=input_path,
        clean_csv=args.out,
        issues_csv=args.issues,
    )
    print(format_summary(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
