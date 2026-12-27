"""Safe CSV parsing, validation, preview, and atomic import helpers for AdminApp Companies Management.

- Never assigns random passwords (uses unusable passwords on imported company owner accounts).
- Never auto-verifies imported companies (always creates CompanyVerificationRecord with status='Pending').
- Never executes uploaded content or fetches remote logo URLs.
- Sanitizes exported error CSV cells against formula injection (=, +, -, @, tab, CR).
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction
from django.utils.text import slugify

from accountapp.models import UserProfile
from companyapp.models import CompanyProfile, CompanySettings

from .models import CompanyVerificationRecord

MAX_CSV_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

SAMPLE_CSV_HEADERS = [
    "company_name",
    "email",
    "website",
    "industry",
    "company_type",
    "description",
    "location",
    "city",
    "state",
    "country",
    "company_size",
    "phone",
    "logo",
]

SAMPLE_CSV_ROWS = [
    [
        "Tech Solutions",
        "hr@techsolutions-example.com",
        "https://techsolutions-example.com",
        "IT Services",
        "Private",
        "Software development and cloud solutions.",
        "Mumbai",
        "Mumbai",
        "Maharashtra",
        "India",
        "51-200",
        "9876543210",
        "",
    ],
    [
        "Digital Systems",
        "careers@digitalsystems-example.org",
        "https://digitalsystems-example.org",
        "Software Development",
        "Private",
        "Enterprise IT services and consulting.",
        "Bangalore",
        "Bangalore",
        "Karnataka",
        "India",
        "201-500",
        "9876543211",
        "",
    ],
]

VALID_COMPANY_SIZES = {choice[0] for choice in CompanyProfile.SIZE_CHOICES if choice[0]}


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection (=, +, -, @, tab, CR) on exported CSV cells."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def build_sample_csv() -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(SAMPLE_CSV_HEADERS)
    for row in SAMPLE_CSV_ROWS:
        writer.writerow(row)
    return buf.getvalue()


def build_error_report_csv(failed_rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["row_number", "company_name", "email", "status", "error_reason"])
    for item in failed_rows:
        writer.writerow([
            sanitize_csv_cell(item.get("row_num", "")),
            sanitize_csv_cell(item.get("company_name", "")),
            sanitize_csv_cell(item.get("email", "")),
            sanitize_csv_cell(item.get("status", "")),
            sanitize_csv_cell(item.get("reason", "")),
        ])
    return buf.getvalue()


def _normalize_size(raw: str) -> tuple[str, str]:
    """Map common size strings to CompanyProfile.SIZE_CHOICES safely."""
    val = (raw or "").strip().replace("–", "-").replace(" ", "")
    if not val:
        return "", ""
    if val in VALID_COMPANY_SIZES:
        return val, ""
    alias_map = {
        "1-10": "1-10",
        "11-50": "11-50",
        "10-50": "11-50",
        "50-100": "51-200",
        "51-200": "51-200",
        "100-500": "201-500",
        "200-500": "201-500",
        "201-500": "201-500",
        "500+": "500+",
        "500-1000": "500+",
        "1000+": "500+",
    }
    if val in alias_map:
        return alias_map[val], ""
    return "", f"Unrecognized company_size '{raw}' (left blank)"


def _generate_unique_username(seed: str) -> str:
    base = slugify((seed or "company").split("@")[0]).replace("-", "_")[:24] or "company"
    candidate = base
    idx = 1
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = f"_{idx}"
        candidate = f"{base[:30 - len(suffix)]}{suffix}"
        idx += 1
    return candidate


def _get_cell(raw_row: dict[str, Any], *keys: str) -> str:
    for k in keys:
        val = raw_row.get(k)
        if val is not None:
            return str(val).strip()
    return ""


def parse_and_validate_companies_csv(uploaded_file) -> tuple[str, dict[str, int], list[dict[str, Any]]]:
    """Validate uploaded CSV file and return (fatal_error, summary_dict, preview_rows)."""
    if not uploaded_file:
        return "Please choose a CSV file to upload.", {}, []
    if not uploaded_file.name.lower().endswith(".csv"):
        return "Invalid file format. Only .csv files are accepted.", {}, []
    if uploaded_file.size > MAX_CSV_SIZE_BYTES:
        return "CSV file is too large. Maximum allowed size is 5 MB.", {}, []
    if uploaded_file.size == 0:
        return "The uploaded CSV file is empty.", {}, []

    try:
        raw_bytes = uploaded_file.read()
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "Could not decode CSV file as UTF-8 text. Please save your CSV in UTF-8 encoding.", {}, []

    if "\x00" in text:
        return "Invalid binary content detected. Please upload a valid text CSV file.", {}, []

    try:
        reader = csv.DictReader(io.StringIO(text))
        raw_headers = reader.fieldnames
    except csv.Error:
        return "Invalid CSV formatting. Could not parse headers.", {}, []

    if not raw_headers:
        return "CSV file is empty or missing header columns.", {}, []

    headers = [h.strip().lower() for h in raw_headers if h is not None]
    reader.fieldnames = headers

    has_name = "company_name" in headers
    has_email = ("email" in headers) or ("company_email" in headers)
    if not has_name or not has_email:
        missing = []
        if not has_name:
            missing.append("company_name")
        if not has_email:
            missing.append("email")
        return f"Missing required CSV column(s): {', '.join(missing)}.", {}, []

    existing_names = {
        n.strip().lower()
        for n in CompanyProfile.objects.values_list("company_name", flat=True)
        if n and n.strip()
    }
    existing_emails = {
        e.strip().lower()
        for e in CompanyProfile.objects.exclude(company_email="").values_list("company_email", flat=True)
        if e and e.strip()
    }
    existing_user_emails = {
        e.strip().lower()
        for e in User.objects.exclude(email="").values_list("email", flat=True)
        if e and e.strip()
    }
    seen_names: set[str] = set()
    seen_emails: set[str] = set()

    url_validator = URLValidator(schemes=["http", "https"])
    rows: list[dict[str, Any]] = []
    valid_count = 0
    dup_count = 0
    invalid_count = 0

    try:
        for row_num, raw_row in enumerate(reader, start=2):
            # Normalize keys safely and ignore completely empty rows
            clean_row = {(k or "").strip().lower(): (v or "").strip() for k, v in (raw_row or {}).items()}
            if not any(clean_row.values()):
                continue

            company_name = _get_cell(clean_row, "company_name")[:180]
            email = _get_cell(clean_row, "email", "company_email").lower()[:254]
            website = _get_cell(clean_row, "website", "website_url")
            industry = _get_cell(clean_row, "industry")[:120]
            company_type = _get_cell(clean_row, "company_type")[:60]
            description = _get_cell(clean_row, "description")
            location_raw = _get_cell(clean_row, "location")[:140]
            city = _get_cell(clean_row, "city")[:100]
            state = _get_cell(clean_row, "state")[:100]
            country = _get_cell(clean_row, "country")[:80]
            size_raw = _get_cell(clean_row, "company_size")
            phone = _get_cell(clean_row, "phone", "contact_number")[:24]

            # Build unified location string incorporating country when provided
            loc_parts = []
            for p in (location_raw or city, state, country):
                p_clean = (p or "").strip()
                if p_clean and p_clean.lower() not in {x.lower() for x in loc_parts}:
                    loc_parts.append(p_clean)
            combined_location = ", ".join(loc_parts)[:140]

            status = "valid"
            reasons: list[str] = []

            if not company_name:
                status = "invalid"
                reasons.append("Missing required company_name")
            if not email:
                status = "invalid"
                reasons.append("Missing required email")
            else:
                try:
                    validate_email(email)
                except ValidationError:
                    status = "invalid"
                    reasons.append("Invalid Email")

            if website:
                if not website.startswith(("http://", "https://")):
                    website = f"https://{website}"
                try:
                    url_validator(website)
                except ValidationError:
                    status = "invalid"
                    reasons.append("Invalid Website URL")

            if phone and not re.match(r"^[0-9+\-() ]{5,24}$", phone):
                status = "invalid"
                reasons.append("Invalid Phone Number")

            normalized_size, size_note = _normalize_size(size_raw)
            if size_note:
                reasons.append(size_note)

            if status == "valid":
                name_key = company_name.lower()
                if name_key in existing_names or name_key in seen_names:
                    status = "duplicate"
                    reasons.append("Duplicate company name")
                elif email in existing_emails or email in existing_user_emails or email in seen_emails:
                    status = "duplicate"
                    reasons.append("Duplicate email address")
                else:
                    seen_names.add(name_key)
                    seen_emails.add(email)

            if status == "valid":
                valid_count += 1
            elif status == "duplicate":
                dup_count += 1
            else:
                invalid_count += 1

            rows.append({
                "row_num": row_num,
                "company_name": company_name,
                "email": email,
                "website": website,
                "industry": industry,
                "company_type": company_type,
                "description": description,
                "location": combined_location,
                "city": city,
                "state": state,
                "country": country,
                "company_size": normalized_size,
                "phone": phone,
                "status": status,
                "reason": "; ".join(reasons) if reasons else "Valid",
            })
    except csv.Error:
        return "CSV formatting error while reading rows. Please verify quotes and delimiters.", {}, []

    if not rows:
        return "The CSV file contained headers only and no company records.", {}, []

    summary = {
        "total_rows": len(rows),
        "valid_count": valid_count,
        "duplicate_count": dup_count,
        "invalid_count": invalid_count,
        "ready_count": valid_count,
    }
    return "", summary, rows


def execute_companies_import(rows: list[dict[str, Any]], admin_user) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Import validated rows safely inside per-row transactions (no random passwords, Pending approval)."""
    imported = 0
    skipped_duplicates = 0
    failed = 0
    error_rows: list[dict[str, Any]] = []

    for row in rows:
        status = row.get("status")
        if status == "duplicate":
            skipped_duplicates += 1
            error_rows.append({
                "row_num": row.get("row_num"),
                "company_name": row.get("company_name"),
                "email": row.get("email"),
                "status": "Duplicate",
                "reason": row.get("reason") or "Duplicate record",
            })
            continue
        if status != "valid":
            failed += 1
            error_rows.append({
                "row_num": row.get("row_num"),
                "company_name": row.get("company_name"),
                "email": row.get("email"),
                "status": "Invalid",
                "reason": row.get("reason") or "Validation failed",
            })
            continue

        company_name = row["company_name"]
        email = row["email"]
        try:
            with transaction.atomic():
                if (
                    CompanyProfile.objects.filter(company_name__iexact=company_name).exists()
                    or CompanyProfile.objects.filter(company_email__iexact=email).exists()
                    or User.objects.filter(email__iexact=email).exists()
                ):
                    skipped_duplicates += 1
                    error_rows.append({
                        "row_num": row.get("row_num"),
                        "company_name": company_name,
                        "email": email,
                        "status": "Duplicate",
                        "reason": "Already exists in database",
                    })
                    continue

                username = _generate_unique_username(email or company_name)
                user = User.objects.create(
                    username=username,
                    email=email,
                    first_name=company_name[:150],
                    is_active=True,
                    is_staff=False,
                    is_superuser=False,
                )
                user.set_unusable_password()
                user.save(update_fields=["password"])

                UserProfile.objects.create(
                    user=user,
                    role=UserProfile.ROLE_RECRUITER,
                    full_name=company_name,
                    company_name=company_name,
                    phone=row.get("phone", ""),
                    location=row.get("location", "")[:120],
                    registration_method=UserProfile.METHOD_EMAIL,
                    email_verified=False,
                    profile_completed=True,
                    accepted_terms=True,
                )
                cp = CompanyProfile.objects.create(
                    user=user,
                    company_name=company_name,
                    company_email=email,
                    contact_number=row.get("phone", ""),
                    website_url=row.get("website", ""),
                    industry=row.get("industry", ""),
                    company_type=row.get("company_type", ""),
                    company_size=row.get("company_size", ""),
                    location=row.get("location", "")[:140],
                    city=row.get("city", ""),
                    state=row.get("state", ""),
                    country=row.get("country", ""),
                    description=row.get("description", ""),
                    profile_completed=True,
                    is_active=True,
                )
                CompanySettings.objects.get_or_create(user=user)
                CompanyVerificationRecord.objects.create(
                    company_profile=cp,
                    status=CompanyVerificationRecord.STATUS_PENDING,
                    notes=f"Imported via CSV by {admin_user.username} — awaiting verification.",
                )
                imported += 1
        except Exception as exc:
            failed += 1
            error_rows.append({
                "row_num": row.get("row_num"),
                "company_name": company_name,
                "email": email,
                "status": "Failed",
                "reason": f"Database error: {exc.__class__.__name__}",
            })

    summary = {
        "total_rows": len(rows),
        "imported_count": imported,
        "skipped_duplicates": skipped_duplicates,
        "failed_count": failed,
    }
    return summary, error_rows
