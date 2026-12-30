"""Deterministic normalization and validation for property listing records."""
from __future__ import annotations

import re
import math
from datetime import datetime
from typing import Any

NUMERIC_FIELDS = {
    "beds", "baths", "sqft", "year_built", "lot_sqft", "list_price",
    "arv_estimate", "repair_estimate", "rent_estimate_monthly", "days_listed",
}
INTEGER_FIELDS = {"beds", "sqft", "year_built", "lot_sqft", "days_listed"}
SOURCE_ALIASES = {
    "county records": "County Records", "county_records": "County Records",
    "agent listing": "Agent Listing", "agent spreadsheet": "Agent Spreadsheet",
    "partner feed": "Partner Feed", "legacy": "Legacy System",
    "legacy system": "Legacy System", "manual entry": "Manual Entry",
}
CITY_ALIASES = {"kansas cty": "Kansas City", "kc": "Kansas City"}
DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%m-%d-%Y",
    "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%y", "%d-%m-%y",
)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value != value:  # NaN
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def parse_number(value: Any) -> float | int | None:
    """Parse currency, thousands separators, and sqft suffixes without guessing."""
    raw = _text(value)
    if not raw:
        return None
    cleaned = raw.replace(",", "")
    cleaned = re.sub(r"(?i)\s*(sq\.?\s*ft|sqft|square feet)\s*$", "", cleaned)
    cleaned = cleaned.replace("$", "").replace("₹", "")
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    if not cleaned or cleaned in {".", "-", "-."}:
        return None
    try:
        number = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def parse_date(value: Any) -> str | None:
    raw = _text(value)
    if not raw:
        return None
    # If both leading components can be either month or day, do not guess.
    match = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", raw)
    if match:
        first, second = int(match.group(1)), int(match.group(2))
        if 1 <= first <= 12 and 1 <= second <= 12:
            return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_record(raw: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, str]]]:
    """Return (normalized record, automatic changes, validation issues)."""
    record = {str(k).strip(): ("" if v is None else str(v)) for k, v in raw.items()}
    changes: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []

    def change(field: str, after: Any, reason: str) -> None:
        before = record.get(field, "")
        if before != after:
            changes.append({"field": field, "before": before, "after": after, "reason": reason})
            record[field] = after

    # Human-readable casing and whitespace corrections.
    for field in ("address", "city", "property_type", "status", "source"):
        if field not in record:
            continue
        old = record[field]
        cleaned = _text(old)
        if field == "city":
            canonical = CITY_ALIASES.get(cleaned.casefold(), cleaned.title())
        elif field == "property_type":
            canonical = cleaned.title()
        elif field == "status":
            canonical = cleaned.title()
        elif field == "source":
            canonical = SOURCE_ALIASES.get(cleaned.casefold(), cleaned.title())
        else:
            canonical = cleaned
        change(field, canonical, "Trimmed whitespace and standardized display casing/known alias")

    if "state" in record:
        change("state", record["state"].upper(), "State abbreviations are stored uppercase")

    for field in NUMERIC_FIELDS:
        if field in record:
            old = record[field]
            parsed = parse_number(old)
            if parsed is not None:
                # Keep integer-only fields integral; preserve decimal baths.
                if field in INTEGER_FIELDS and float(parsed).is_integer():
                    parsed = int(parsed)
                # Plain digit strings are type conversions, not a data correction.
                # Record a change only when formatting (currency, separators, unit text, etc.) was present.
                if _text(old) == str(parsed) and old == _text(old):
                    record[field] = parsed
                else:
                    change(field, parsed, "Trimmed/parsing numeric value from currency, separators, or unit text")

    if "zip" in record:
        raw_zip = _text(record["zip"])
        digits = re.sub(r"\D", "", raw_zip)
        if digits and len(digits) == 5:
            if raw_zip == digits:
                record["zip"] = digits
            else:
                change("zip", digits, "Removed whitespace/non-digit formatting from five-digit ZIP code")
        elif raw_zip:
            change("zip", digits, "Removed non-digit characters; validity still requires review")

    if "listed_date" in record:
        old = record["listed_date"]
        parsed_date = parse_date(old)
        if parsed_date:
            change("listed_date", parsed_date, "Converted recognized date format to ISO 8601")
        elif old:
            ambiguous = bool(re.fullmatch(r"\d{1,2}[-/]\d{1,2}[-/]\d{4}", old)) and all(1 <= int(x) <= 12 for x in re.split(r"[-/]", old)[:2])
            code = "DATE_AMBIGUOUS" if ambiguous else "DATE_UNPARSEABLE"
            message = "Day/month order is ambiguous; reviewer must confirm the date." if ambiguous else "Date format could not be safely interpreted."
            issues.append({"code": code, "field": "listed_date", "severity": "review", "message": message})

    # Required fields: reject no row automatically; leave a human-visible issue.
    for field in ("address", "city", "state", "list_price"):
        if not _text(record.get(field, "")):
            issues.append({"code": "MISSING_REQUIRED", "field": field, "severity": "review", "message": f"Required field '{field}' is missing."})

    state = _text(record.get("state", ""))
    if state and not re.fullmatch(r"[A-Z]{2}", state):
        issues.append({"code": "STATE_INVALID", "field": "state", "severity": "review", "message": "State must be a two-letter abbreviation."})

    zip_code = _text(record.get("zip", ""))
    if not zip_code:
        issues.append({"code": "ZIP_MISSING", "field": "zip", "severity": "review", "message": "ZIP is missing; it is not inferred from city."})
    elif not re.fullmatch(r"\d{5}", zip_code):
        issues.append({"code": "ZIP_INVALID", "field": "zip", "severity": "review", "message": "ZIP must contain exactly five digits; it was not guessed."})

    for field, low, high, code, label in (
        ("list_price", 10_000, 3_000_000, "PRICE_OUTLIER", "List price"),
        ("sqft", 400, 10_000, "SQFT_SUSPICIOUS", "Square footage"),
        ("beds", 0, 20, "BEDS_SUSPICIOUS", "Bedroom count"),
        ("baths", 0, 20, "BATHS_SUSPICIOUS", "Bathroom count"),
        ("year_built", 1700, 2035, "YEAR_SUSPICIOUS", "Year built"),
    ):
        value = record.get(field)
        if value not in (None, ""):
            try:
                numeric = float(value)
                if not low <= numeric <= high:
                    issues.append({"code": code, "field": field, "severity": "review", "message": f"{label} ({value}) is outside the configured plausibility range ({low:,}–{high:,})."})
            except (TypeError, ValueError):
                issues.append({"code": f"{field.upper()}_NOT_NUMERIC", "field": field, "severity": "review", "message": f"{label} is not numeric."})

    # Missing optional structural fields are flagged rather than silently invented.
    for field in ("beds", "baths", "sqft"):
        if record.get(field) in (None, ""):
            issues.append({"code": "MISSING_PROPERTY_DETAIL", "field": field, "severity": "review", "message": f"{field} is missing; no default was substituted."})

    return record, changes, issues
