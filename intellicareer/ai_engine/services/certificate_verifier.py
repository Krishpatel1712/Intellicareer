"""Honest document-level certificate verification (no fake blockchain claims)."""

from __future__ import annotations

from typing import Any

KNOWN_ISSUERS = [
    "Coursera", "edX", "Udemy", "Google", "AWS", "Amazon Web Services",
    "Microsoft", "IBM", "Meta", "Oracle", "NPTEL", "Infosys", "TCS", "DeepLearning.AI",
]


def verify_certificate_document(
    student_full_name: str,
    extracted_text: str,
    issuer_input: str = "",
    course_input: str = "",
    cert_id_input: str = "",
) -> dict[str, Any]:
    clean = (extracted_text or "").strip()
    low = clean.lower()

    if not clean:
        return {
            "status": "unable_to_verify",
            "candidate_name_found": "",
            "course_name_found": course_input,
            "issuer_found": issuer_input,
            "reason": "No readable text could be extracted from the uploaded certificate. Upload a text-based PDF/DOCX or install Tesseract OCR for images.",
            "checks_performed": {"text_extracted": False, "external_registry_connected": False},
        }

    name_tokens = [t.lower() for t in (student_full_name or "").split() if len(t) >= 2]
    name_match = bool(name_tokens and all(t in low for t in name_tokens))
    issuer_found = next((i for i in KNOWN_ISSUERS if i.lower() in low), "")
    if not issuer_found and issuer_input and issuer_input.lower() in low:
        issuer_found = issuer_input
    course_match = bool(course_input and course_input.lower() in low)
    id_match = bool(cert_id_input and cert_id_input.lower() in low)

    checks = {
        "text_extracted": True,
        "student_name_matched": name_match,
        "issuer_recognized": bool(issuer_found),
        "course_name_matched": course_match,
        "certificate_id_matched": id_match,
        "external_registry_connected": False,
        "blockchain_verification": False,
    }

    if name_match and issuer_found and (course_match or id_match):
        status = "verified"
        reason = (
            f"Document check passed: candidate name, recognized issuer ({issuer_found}), and "
            "course/ID details match inside the uploaded document. (Note: no external issuer API or blockchain registry is connected.)"
        )
    elif not name_match and student_full_name:
        status = "unverified"
        reason = f"Student name '{student_full_name}' was not found inside the extracted certificate text."
    else:
        status = "unable_to_verify"
        reason = (
            "Text extracted successfully, but could not confirm all issuer/course/ID fields automatically. "
            "No external issuer verification API is configured."
        )

    return {
        "status": status,
        "candidate_name_found": student_full_name if name_match else "",
        "course_name_found": course_input if course_match else "",
        "issuer_found": issuer_found,
        "reason": reason,
        "checks_performed": checks,
    }
