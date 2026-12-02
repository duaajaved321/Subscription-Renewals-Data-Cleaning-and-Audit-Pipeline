"""Offline unit and end-to-end tests for PKHosting subscription renewals cleanup."""

from __future__ import annotations

import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

# Ensure project root is importable regardless of pytest invocation directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from clean import clean_renewals
from parsers import (
    canonicalize_domain,
    normalize_status,
    parse_amount_pkr,
    parse_billing_cycle,
    parse_date,
    validate_email,
)


# ---------------------------------------------------------------------------
# 1. Date Parser Tests (PKHosting renewal dates)
# ---------------------------------------------------------------------------


class TestDateParser:
    def test_iso_date_valid(self) -> None:
        res = parse_date("2026-08-03")
        assert res.is_valid is True
        assert res.value == "2026-08-03"
        assert res.problem is None

    def test_dd_mm_yyyy_unambiguous(self) -> None:
        res = parse_date("25/12/2025")
        assert res.is_valid is True
        assert res.value == "2025-12-25"
        assert res.problem is not None

    def test_mm_dd_yyyy_auto_resolved(self) -> None:
        res = parse_date("12/25/2025")
        assert res.is_valid is True
        assert res.value == "2025-12-25"
        assert res.is_flag is True
        assert "MM/DD/YYYY" in (res.problem or "")

    def test_ambiguous_numeric_defaults_to_pk_dd_mm_yyyy(self) -> None:
        res = parse_date("12/08/2026")
        assert res.is_valid is True
        assert res.value == "2026-08-12"
        assert res.is_flag is True

        res_sep = parse_date("01/09/2026")
        assert res_sep.is_valid is True
        assert res_sep.value == "2026-09-01"
        assert res_sep.is_flag is True

        res_sym = parse_date("08/08/2026")
        assert res_sym.is_valid is True
        assert res_sym.value == "2026-08-08"

    def test_year_first_slash_and_written_dates(self) -> None:
        assert parse_date("2026/08/28").value == "2026-08-28"
        assert parse_date("Aug 14, 2026").value == "2026-08-14"
        assert parse_date("04-Aug-2025").value == "2025-08-04"

    @pytest.mark.parametrize("bad_date", ["2025-02-30", "31/04/2025", "02/30/2025", "", "not-a-date"])
    def test_impossible_and_malformed_dates(self, bad_date: str) -> None:
        res = parse_date(bad_date)
        assert res.is_valid is False
        assert res.value is None
        assert res.is_flag is True


# ---------------------------------------------------------------------------
# 2. Money Parser Tests
# ---------------------------------------------------------------------------


class TestMoneyParser:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Rs. 19,990", Decimal("19990.00")),
            ("PKR 6,990.00", Decimal("6990.00")),
            ("Rs. 6,990.50", Decimal("6990.50")),
            ("Rs 3,899", Decimal("3899.00")),
            ("3899", Decimal("3899.00")),
            ("(6,990)", Decimal("-6990.00")),
        ],
    )
    def test_valid_pkr_amounts(self, raw: str, expected: Decimal) -> None:
        res = parse_amount_pkr(raw)
        assert res.is_valid is True
        assert res.value == expected

    def test_parentheses_negative_sets_flag(self) -> None:
        res = parse_amount_pkr("(6,990)")
        assert res.is_valid is True
        assert res.value == Decimal("-6990.00")
        assert res.is_flag is True

    def test_blank_amount_rejected(self) -> None:
        res = parse_amount_pkr("   ")
        assert res.is_valid is False
        assert res.value is None
        assert res.is_flag is True
        assert "Missing" in (res.problem or "")

    def test_foreign_currency_rejected_without_silent_conversion(self) -> None:
        res = parse_amount_pkr("USD 35.00")
        assert res.is_valid is False
        assert res.value is None
        assert res.is_flag is True
        assert "USD" in (res.problem or "")


# ---------------------------------------------------------------------------
# 3. Domain Canonicalizer & Auxiliary Field Tests
# ---------------------------------------------------------------------------


class TestDomainAndAuxiliaryParsers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("https://WWW.AlNoorTextiles.pk/", "alnoortextiles.pk"),
            ("http://www.khybertraders.pk/home?ref=1", "khybertraders.pk"),
            ("  indusmedics.pk  ", "indusmedics.pk"),
            ("www.crescentsteel.com.pk", "crescentsteel.com.pk"),
            ("mirpurtextiles.co.uk", "mirpurtextiles.co.uk"),
        ],
    )
    def test_valid_domains(self, raw: str, expected: str) -> None:
        res = canonicalize_domain(raw)
        assert res.is_valid is True
        assert res.value == expected

    @pytest.mark.parametrize(
        "bad_domain",
        ["not-a-valid-domain", "", "http://-bad.pk", "spaces in host.pk", "missingtld.123"],
    )
    def test_invalid_domains(self, bad_domain: str) -> None:
        res = canonicalize_domain(bad_domain)
        assert res.is_valid is False
        assert res.value is None
        assert res.is_flag is True

    def test_billing_cycle_variants(self) -> None:
        assert parse_billing_cycle("12").value == 12
        assert parse_billing_cycle("1 yr").value == 12
        assert parse_billing_cycle("2 years").value == 24
        assert parse_billing_cycle("0").is_valid is False
        assert parse_billing_cycle("-6").is_valid is False

    def test_status_and_email_validation(self) -> None:
        assert normalize_status("Pending Renewal").value == "pending_renewal"
        assert normalize_status("canceled").value == "cancelled"
        assert validate_email("accounts@@skarduhotels.com.pk").is_valid is False
        assert validate_email("Billing@AlNoorTextiles.pk").value == "billing@alnoortextiles.pk"


# ---------------------------------------------------------------------------
# 4. End-to-End Cleanup, Deduplication & Window Calculation Test
# ---------------------------------------------------------------------------


def test_clean_renewals_end_to_end(tmp_path: Path) -> None:
    sample_rows = [
        # Valid active in window
        "record_id,customer_id,domain,service,billing_cycle,amount,registered_on,renews_on,status,contact_email",
        'R-001,CUST-1,https://WWW.Alpha.pk/,Business Hosting,1 yr,"Rs. 10,000",2025-08-03,2026-08-03,Active,ops@alpha.pk',
        # Exact duplicate of R-001 -> dropped
        'R-002,CUST-1,alpha.pk,Business Hosting,12,"10,000",2025-08-03,2026-08-03,active,ops@alpha.pk',
        # Conflicting duplicate pair -> keep latest R-004 (14,500), drop R-003 (12,990), flag R-004
        'R-003,CUST-2,beta.pk,WP Business,12,"12,990",2024-08-20,2026-08-20,Active,it@beta.pk',
        'R-004,CUST-2,www.beta.pk,WP Business,12,"PKR 14,500",2024-08-20,2026-08-20,Active,it@beta.pk',
        # Cancelled in window -> kept in clean.csv, excluded from billable window total
        'R-005,CUST-3,gamma.pk,SSL,12,"4,500",2025-08-18,2026-08-18,Cancelled,it@gamma.pk',
        # Foreign currency -> dropped and logged
        "R-006,CUST-4,delta.io,Cloud VPS,12,USD 35.00,2025-08-15,2026-08-15,Active,fin@delta.io",
        # Outside window -> kept in clean.csv, excluded from window total
        'R-007,CUST-5,epsilon.pk,Domain,24,"3,899",2024-10-10,2026-10-10,Active,hi@epsilon.pk',
    ]

    raw_csv = tmp_path / "sample_raw.csv"
    clean_csv = tmp_path / "clean.csv"
    issues_csv = tmp_path / "issues.csv"
    raw_csv.write_text("\n".join(sample_rows) + "\n", encoding="utf-8")

    summary = clean_renewals(
        input_csv=raw_csv,
        clean_csv=clean_csv,
        issues_csv=issues_csv,
        window_start="2026-08-03",
        window_end="2026-09-02",
    )

    assert summary.rows_in == 7
    assert summary.kept == 4  # R-001, R-004, R-005, R-007
    assert summary.dropped == 3  # R-002 (exact dup), R-003 (superseded dup), R-006 (USD)
    assert summary.window_count == 2  # R-001 (10,000) + R-004 (14,500)
    assert summary.window_total_pkr == Decimal("24500.00")

    with clean_csv.open("r", encoding="utf-8") as f:
        cleaned = list(csv.DictReader(f))
    assert [r["record_id"] for r in cleaned] == ["R-001", "R-004", "R-005", "R-007"]

    with issues_csv.open("r", encoding="utf-8") as f:
        issues = list(csv.DictReader(f))
    issue_ids = {i["record_id"] for i in issues}
    assert {"R-002", "R-003", "R-004", "R-006"}.issubset(issue_ids)
