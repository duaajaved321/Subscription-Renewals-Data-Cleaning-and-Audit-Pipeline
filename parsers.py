"""Field parsers and normalizers for PKHosting subscription renewals."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional


@dataclass(frozen=True)
class ParseResult:
    """Outcome of parsing/normalizing a single raw field value."""

    value: Any
    is_valid: bool
    problem: Optional[str] = None
    action_taken: Optional[str] = None
    is_flag: bool = False


# Allowed normalized renewal statuses
STATUS_MAP: dict[str, str] = {
    "active": "active",
    "pending renewal": "pending_renewal",
    "pending_renewal": "pending_renewal",
    "pending-renewal": "pending_renewal",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "suspended": "suspended",
    "refunded": "refunded",
}

# Hostname label validation: 1-63 alphanumeric/hyphen chars, not starting/ending with '-'
_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD_RE = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9]{2,59})$")

# Local part of an email address (basic syntax validation)
_EMAIL_LOCAL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+$")

# Non-PKR currency markers we must never silently convert
_FOREIGN_CURRENCY_RE = re.compile(
    r"\b(USD|EUR|GBP|AED|SAR|CAD|AUD|INR|CNY|JPY)\b|[$€£¥]",
    re.IGNORECASE,
)
_PKR_PREFIX_RE = re.compile(r"\b(?:PKR|Rs\.?)\s*", re.IGNORECASE)

_WRITTEN_DATE_FORMATS: tuple[str, ...] = (
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y-%b-%d",
)


def is_valid_hostname(host: str) -> bool:
    """Return True if *host* is a syntactically valid domain name with a TLD."""
    if not host or len(host) > 253 or "." not in host:
        return False
    labels = host.split(".")
    if len(labels) < 2:
        return False
    for label in labels:
        if not _LABEL_RE.match(label):
            return False
    return bool(_TLD_RE.match(labels[-1]))


def canonicalize_domain(raw: Optional[str]) -> ParseResult:
    """Normalize a raw domain/URL string into a canonical lowercase registrable host."""
    original = "" if raw is None else raw
    cleaned = original.strip()
    if not cleaned:
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Missing domain",
            action_taken="Dropped record",
            is_flag=True,
        )

    # Lowercase and remove HTTP(S) scheme if present
    candidate = re.sub(r"^https?://", "", cleaned, flags=re.IGNORECASE).lower()

    # Strip any path, query string, or fragment
    candidate = re.split(r"[/?#]", candidate, maxsplit=1)[0]

    # Strip leading 'www.' prefix and trailing dots
    if candidate.startswith("www."):
        candidate = candidate[4:]
    candidate = candidate.rstrip(".")

    if not is_valid_hostname(candidate):
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Invalid domain syntax (missing valid TLD or illegal characters)",
            action_taken="Dropped record",
            is_flag=True,
        )

    if candidate != original:
        return ParseResult(
            value=candidate,
            is_valid=True,
            problem="Non-canonical domain representation",
            action_taken=f"Normalized domain to '{candidate}'",
            is_flag=False,
        )

    return ParseResult(value=candidate, is_valid=True)


def parse_billing_cycle(raw: Optional[str]) -> ParseResult:
    """Parse billing cycle into positive integer months (e.g., '1 yr' -> 12)."""
    original = "" if raw is None else raw
    cleaned = original.strip()
    if not cleaned:
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Missing billing cycle",
            action_taken="Dropped record",
            is_flag=True,
        )

    # Plain integer (including 0 or negative)
    if re.fullmatch(r"[+-]?\d+", cleaned):
        months = int(cleaned)
        if months <= 0:
            return ParseResult(
                value=None,
                is_valid=False,
                problem=f"Non-positive billing cycle ({months} months)",
                action_taken="Dropped record",
                is_flag=True,
            )
        if cleaned != original or cleaned.startswith("+"):
            return ParseResult(
                value=months,
                is_valid=True,
                problem="Billing cycle formatting",
                action_taken=f"Normalized billing cycle to {months} months",
            )
        return ParseResult(value=months, is_valid=True)

    # Year text variants: '1 yr', '2 years', etc.
    yr_match = re.fullmatch(r"([+-]?\d+)\s*(?:yr|yrs|year|years)\.?", cleaned, flags=re.IGNORECASE)
    if yr_match:
        years = int(yr_match.group(1))
        months = years * 12
        if months <= 0:
            return ParseResult(
                value=None,
                is_valid=False,
                problem=f"Non-positive billing cycle ({cleaned})",
                action_taken="Dropped record",
                is_flag=True,
            )
        return ParseResult(
            value=months,
            is_valid=True,
            problem="Text billing cycle unit",
            action_taken=f"Converted '{cleaned}' to {months} months",
            is_flag=False,
        )

    # Month text variants: '6 mos', '12 months', etc.
    mo_match = re.fullmatch(r"([+-]?\d+)\s*(?:mo|mos|month|months)\.?", cleaned, flags=re.IGNORECASE)
    if mo_match:
        months = int(mo_match.group(1))
        if months <= 0:
            return ParseResult(
                value=None,
                is_valid=False,
                problem=f"Non-positive billing cycle ({cleaned})",
                action_taken="Dropped record",
                is_flag=True,
            )
        return ParseResult(
            value=months,
            is_valid=True,
            problem="Text billing cycle unit",
            action_taken=f"Converted '{cleaned}' to {months} months",
            is_flag=False,
        )

    return ParseResult(
        value=None,
        is_valid=False,
        problem="Unrecognized billing cycle format",
        action_taken="Dropped record",
        is_flag=True,
    )


def parse_amount_pkr(raw: Optional[str]) -> ParseResult:
    """Parse a PKR amount string into a quantized Decimal('0.00').

    Explicitly rejects blank amounts and foreign currencies (e.g. USD) without silent conversion.
    Supports accounting negatives in parentheses such as '(6,990)' -> Decimal('-6990.00').
    """
    original = "" if raw is None else raw
    cleaned = original.strip()
    if not cleaned:
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Missing renewal amount",
            action_taken="Dropped record; requires manual invoice lookup",
            is_flag=True,
        )

    foreign_match = _FOREIGN_CURRENCY_RE.search(cleaned)
    if foreign_match:
        currency_token = foreign_match.group(0).upper()
        return ParseResult(
            value=None,
            is_valid=False,
            problem=f"Non-PKR currency ({currency_token}) cannot be converted without official FX rate",
            action_taken="Dropped from PKR dataset; flagged for FX billing review",
            is_flag=True,
        )

    # Detect accounting parentheses: '(6,990)' or 'PKR (6,990.00)'
    work = cleaned
    is_parenthesized_negative = False
    if work.startswith("(") and work.endswith(")"):
        is_parenthesized_negative = True
        work = work[1:-1].strip()

    had_currency_label = bool(_PKR_PREFIX_RE.search(work))
    work = _PKR_PREFIX_RE.sub("", work).strip()

    if work.startswith("(") and work.endswith(")"):
        is_parenthesized_negative = True
        work = work[1:-1].strip()

    had_commas = "," in work
    numeric_str = work.replace(",", "").strip()

    if not re.fullmatch(r"[+-]?\d+(?:\.\d{1,2})?", numeric_str):
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Malformed monetary amount",
            action_taken="Dropped record",
            is_flag=True,
        )

    try:
        amount = Decimal(numeric_str).quantize(Decimal("0.01"))
    except InvalidOperation:
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Invalid decimal amount",
            action_taken="Dropped record",
            is_flag=True,
        )

    if is_parenthesized_negative and amount > 0:
        amount = -amount

    formatted = f"{amount:.2f}"
    if is_parenthesized_negative:
        return ParseResult(
            value=amount,
            is_valid=True,
            problem="Accounting negative in parentheses",
            action_taken=f"Parsed as negative PKR amount ({formatted})",
            is_flag=True,
        )

    if had_currency_label or had_commas or cleaned != original:
        return ParseResult(
            value=amount,
            is_valid=True,
            problem="Currency prefix or thousand separators in amount",
            action_taken=f"Normalized amount to {formatted} PKR",
            is_flag=False,
        )

    return ParseResult(value=amount, is_valid=True)


def parse_date(raw: Optional[str], field_name: str = "date") -> ParseResult:
    """Parse raw date strings into strict ISO YYYY-MM-DD format.

    Ambiguous numeric dates (both first and second tokens <= 12) default to Pakistani
    locale convention DD/MM/YYYY. When the first token <= 12 and second token > 12
    (e.g., 12/25/2025), auto-resolves as MM/DD/YYYY.
    """
    original = "" if raw is None else raw
    cleaned = original.strip()
    if not cleaned:
        return ParseResult(
            value=None,
            is_valid=False,
            problem=f"Missing {field_name}",
            action_taken="Flagged missing date",
            is_flag=True,
        )

    # 1. Strict ISO YYYY-MM-DD
    iso_match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", cleaned)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        try:
            parsed = date(year, month, day).isoformat()
        except ValueError:
            return ParseResult(
                value=None,
                is_valid=False,
                problem=f"Impossible calendar date '{cleaned}'",
                action_taken=f"Invalid {field_name} rejected",
                is_flag=True,
            )
        if cleaned != original:
            return ParseResult(
                value=parsed,
                is_valid=True,
                problem="Leading/trailing whitespace in ISO date",
                action_taken=f"Trimmed to {parsed}",
            )
        return ParseResult(value=parsed, is_valid=True)

    # 2. Year-first slash date: YYYY/MM/DD
    ymd_slash = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", cleaned)
    if ymd_slash:
        year, month, day = map(int, ymd_slash.groups())
        try:
            parsed = date(year, month, day).isoformat()
        except ValueError:
            return ParseResult(
                value=None,
                is_valid=False,
                problem=f"Impossible calendar date '{cleaned}'",
                action_taken=f"Invalid {field_name} rejected",
                is_flag=True,
            )
        return ParseResult(
            value=parsed,
            is_valid=True,
            problem="Non-ISO slash date (YYYY/MM/DD)",
            action_taken=f"Converted to ISO {parsed}",
            is_flag=False,
        )

    # 3. Numeric day/month or month/day with slashes or dashes: A/B/YYYY or A-B-YYYY
    dmy_or_mdy = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", cleaned)
    if dmy_or_mdy:
        first, second, year = map(int, dmy_or_mdy.groups())

        if first > 12 and second <= 12:
            # Unambiguously DD/MM/YYYY (e.g. 25/12/2025, 14/08/2026, or invalid 31/04/2025)
            day, month = first, second
            try:
                parsed = date(year, month, day).isoformat()
            except ValueError:
                return ParseResult(
                    value=None,
                    is_valid=False,
                    problem=f"Impossible calendar date '{cleaned}' (DD/MM/YYYY)",
                    action_taken=f"Invalid {field_name} rejected",
                    is_flag=True,
                )
            return ParseResult(
                value=parsed,
                is_valid=True,
                problem="Non-ISO numeric date (DD/MM/YYYY)",
                action_taken=f"Converted DD/MM/YYYY to ISO {parsed}",
                is_flag=False,
            )

        if first <= 12 and second > 12:
            # Auto-resolves as US MM/DD/YYYY (e.g. 12/25/2025, 08/16/2024)
            month, day = first, second
            try:
                parsed = date(year, month, day).isoformat()
            except ValueError:
                return ParseResult(
                    value=None,
                    is_valid=False,
                    problem=f"Impossible calendar date '{cleaned}' (MM/DD/YYYY)",
                    action_taken=f"Invalid {field_name} rejected",
                    is_flag=True,
                )
            return ParseResult(
                value=parsed,
                is_valid=True,
                problem="Non-ISO US numeric date (MM/DD/YYYY)",
                action_taken=f"Auto-resolved MM/DD/YYYY to ISO {parsed}",
                is_flag=True,
            )

        if first <= 12 and second <= 12:
            # Ambiguous numeric date: default to Pakistani locale DD/MM/YYYY
            day, month = first, second
            try:
                parsed = date(year, month, day).isoformat()
            except ValueError:
                return ParseResult(
                    value=None,
                    is_valid=False,
                    problem=f"Impossible calendar date '{cleaned}'",
                    action_taken=f"Invalid {field_name} rejected",
                    is_flag=True,
                )
            if first == second:
                return ParseResult(
                    value=parsed,
                    is_valid=True,
                    problem="Ambiguous/non-ISO numeric date (symmetric day and month <= 12)",
                    action_taken=f"Normalized DD/MM/YYYY to ISO {parsed}",
                    is_flag=True,
                )
            return ParseResult(
                value=parsed,
                is_valid=True,
                problem="Ambiguous numeric date (both day and month <= 12)",
                action_taken=f"Applied PK locale default (DD/MM/YYYY) -> {parsed}",
                is_flag=True,
            )

        return ParseResult(
            value=None,
            is_valid=False,
            problem=f"Impossible calendar date '{cleaned}' (both day/month > 12)",
            action_taken=f"Invalid {field_name} rejected",
            is_flag=True,
        )

    # 4. Written month formats (e.g. 'Aug 14, 2026', '04-Aug-2025')
    # Normalize multiple internal spaces first
    collapsed = re.sub(r"\s+", " ", cleaned)
    for fmt in _WRITTEN_DATE_FORMATS:
        try:
            parsed = datetime.strptime(collapsed, fmt).date().isoformat()
            return ParseResult(
                value=parsed,
                is_valid=True,
                problem="Written month date format",
                action_taken=f"Converted written date to ISO {parsed}",
                is_flag=False,
            )
        except ValueError:
            continue

    return ParseResult(
        value=None,
        is_valid=False,
        problem=f"Unparseable or impossible calendar date '{cleaned}'",
        action_taken=f"Invalid {field_name} rejected",
        is_flag=True,
    )


def normalize_status(raw: Optional[str]) -> ParseResult:
    """Normalize raw status text into the fixed five-status vocabulary."""
    original = "" if raw is None else raw
    cleaned = re.sub(r"\s+", " ", original.strip()).lower()
    if not cleaned:
        return ParseResult(
            value=None,
            is_valid=False,
            problem="Missing status",
            action_taken="Dropped record",
            is_flag=True,
        )

    canonical = STATUS_MAP.get(cleaned)
    if canonical is None:
        return ParseResult(
            value=None,
            is_valid=False,
            problem=f"Unrecognized status '{original}'",
            action_taken="Dropped record",
            is_flag=True,
        )

    if original != canonical:
        return ParseResult(
            value=canonical,
            is_valid=True,
            problem="Non-canonical status value",
            action_taken=f"Normalized status '{original}' to '{canonical}'",
            is_flag=False,
        )

    return ParseResult(value=canonical, is_valid=True)


def validate_email(raw: Optional[str]) -> ParseResult:
    """Validate basic contact email syntax and normalize to lowercase."""
    original = "" if raw is None else raw
    cleaned = original.strip()
    if not cleaned:
        return ParseResult(
            value="",
            is_valid=False,
            problem="Missing contact email",
            action_taken="Cleared contact_email and flagged for CRM follow-up",
            is_flag=True,
        )

    if " " in cleaned or cleaned.count("@") != 1:
        return ParseResult(
            value="",
            is_valid=False,
            problem="Invalid email syntax (must contain exactly one '@' and no spaces)",
            action_taken="Cleared invalid contact_email; flagged record for CRM update",
            is_flag=True,
        )

    local_part, domain_part = cleaned.split("@")
    local_valid = (
        bool(local_part)
        and len(local_part) <= 64
        and not local_part.startswith(".")
        and not local_part.endswith(".")
        and ".." not in local_part
        and bool(_EMAIL_LOCAL_RE.match(local_part))
    )
    domain_lower = domain_part.lower()
    if not local_valid or not is_valid_hostname(domain_lower):
        return ParseResult(
            value="",
            is_valid=False,
            problem="Invalid email syntax (malformed local part or domain)",
            action_taken="Cleared invalid contact_email; flagged record for CRM update",
            is_flag=True,
        )

    normalized = f"{local_part.lower()}@{domain_lower}"
    if normalized != original:
        return ParseResult(
            value=normalized,
            is_valid=True,
            problem="Non-canonical email casing/whitespace",
            action_taken=f"Normalized email to '{normalized}'",
            is_flag=False,
        )

    return ParseResult(value=normalized, is_valid=True)
