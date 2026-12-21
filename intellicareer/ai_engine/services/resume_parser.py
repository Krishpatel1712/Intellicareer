"""Centralized Resume Parsing Service (PDF, DOCX, TXT, and optional OCR)."""

from __future__ import annotations

import io
from pathlib import Path
import re
from typing import Any

from pypdf import PdfReader

from .common import extract_skills_from_text

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".webp"}


def _try_ocr(raw_bytes: bytes) -> tuple[str, str]:
    try:
        import pytesseract
        from PIL import Image

        img = Image.open(io.BytesIO(raw_bytes))
        text = pytesseract.image_to_string(img).strip()
        return text, "Tesseract OCR"
    except Exception:
        return "", "OCR Unavailable (install pytesseract + Tesseract binary for image/scanned PDFs)"


def extract_document_text(filename: str, raw_bytes: bytes) -> tuple[str, str]:
    """Extract readable text from PDF (pdfplumber -> pypdf -> OCR), DOCX, TXT, or image."""
    if not raw_bytes:
        return "", "Empty file"

    ext = Path(filename or "").suffix.lower()

    if ext == ".pdf":
        # Prefer pdfplumber when installed for superior multi-column extraction
        try:
            import pdfplumber

            with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
                text = "\n".join((p.extract_text() or "") for p in pdf.pages).strip()
                if text:
                    return text, "pdfplumber PDF Extractor"
        except Exception:
            pass

        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            text = "\n".join((p.extract_text() or "") for p in reader.pages).strip()
            if text:
                return text, "pypdf PDF Extractor"
        except Exception as exc:
            return "", f"Corrupted or unreadable PDF ({exc})"

        ocr_text, ocr_method = _try_ocr(raw_bytes)
        if ocr_text:
            return ocr_text, ocr_method
        return "", "No embedded text found (scanned PDF — install pytesseract/Tesseract for OCR)"

    if ext == ".docx":
        try:
            from docx import Document

            doc = Document(io.BytesIO(raw_bytes))
            parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                    if row_txt:
                        parts.append(row_txt)
            return "\n".join(parts).strip(), "python-docx Extractor"
        except Exception as exc:
            return "", f"Corrupted or invalid DOCX ({exc})"

    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        return _try_ocr(raw_bytes)

    return raw_bytes.decode("utf-8", errors="ignore").strip(), "UTF-8 Text Reader"


def estimate_total_experience_years(text: str) -> float | None:
    """Detect explicit years of experience mentions (returns None if not stated)."""
    low = (text or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience", low)
    if m:
        try:
            return round(float(m.group(1)), 1)
        except ValueError:
            return None
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", text or "") if 2000 <= int(y) <= 2030]
    if len(years) >= 2:
        span = max(years) - min(years)
        if 0 < span <= 25:
            return float(span)
    return None


def parse_resume_text(text: str, filename: str = "resume.pdf") -> dict[str, Any]:
    """Parse raw extracted resume text into structured, editable JSON."""
    clean = (text or "").strip()
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]

    email_m = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", clean)
    phone_m = re.search(r"(?:\+?\d{1,3}[\s-]?)?\b\d{10}\b", clean)

    name = ""
    for line in lines[:5]:
        if "@" in line or "http" in line.lower() or "resume" in line.lower() or "curriculum" in line.lower():
            continue
        words = line.split()
        if 2 <= len(words) <= 4 and all(re.match(r"^[A-Za-z.\-']+$", w) for w in words):
            name = " ".join(words).title()
            break
    if not name:
        name = Path(filename).stem.replace("_", " ").replace("-", " ").title()

    tech_skills, soft_skills = extract_skills_from_text(clean)

    education = [
        ln.lstrip("-•* ")
        for ln in lines
        if any(k in ln.lower() for k in ("b.tech", "b.e", "b.sc", "m.tech", "m.sc", "bca", "mca", "bachelor", "master", "university", "college", "institute", "cgpa", "gpa"))
    ][:6]
    experience = [
        ln.lstrip("-•* ")
        for ln in lines
        if any(k in ln.lower() for k in ("intern", "engineer", "developer", "analyst", "worked", "experience", "manager", "associate", "202"))
        and len(ln) >= 18
    ][:8]
    projects = [
        ln.lstrip("-•* ")
        for ln in lines
        if any(ln.lower().lstrip("-•* ").startswith(t) for t in ("built", "developed", "designed", "implemented", "created", "launched", "project", "engineered"))
    ][:6]
    certifications = [
        ln.lstrip("-•* ")
        for ln in lines
        if any(k in ln.lower() for k in ("certified", "certificate", "certification", "coursera", "udemy", "aws ", "google ", "microsoft ", "nptel"))
    ][:6]
    achievements = [
        ln.lstrip("-•* ")
        for ln in lines
        if any(k in ln.lower() for k in ("award", "winner", "hackathon", "rank", "achieved", "scholarship", "finalist", "top ", "medal"))
    ][:5]

    return {
        "name": name,
        "email": email_m.group(0).lower() if email_m else "",
        "phone": phone_m.group(0) if phone_m else "",
        "education": education,
        "technical_skills": tech_skills,
        "soft_skills": soft_skills,
        "experience": experience,
        "projects": projects,
        "certifications": certifications,
        "achievements": achievements,
        "total_experience_years": estimate_total_experience_years(clean),
        "word_count": len(clean.split()),
    }
