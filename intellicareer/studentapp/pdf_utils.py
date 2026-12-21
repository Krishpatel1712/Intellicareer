"""Lightweight pure-Python PDF 1.4 generator for IntelliCareer resumes.

Produces a valid, standards-compliant multi-section PDF with zero external deps.
"""

from __future__ import annotations

import textwrap


def _pdf_escape(text: str) -> str:
    # Restrict to WinAnsi/ASCII-safe bytes and escape PDF string delimiters
    safe = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    safe = safe.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_resume_pdf_bytes(resume_data: dict) -> bytes:
    """Generate a clean single/multi-page PDF resume as raw bytes."""
    page_w, page_h = 612, 792  # US Letter points
    margin_x = 48
    y = page_h - 56
    pages_cmds: list[list[str]] = [[]]

    def ensure_space(needed: int = 22) -> None:
        nonlocal y
        if y - needed < 54:
            pages_cmds.append([])
            y = page_h - 54

    def add_text(line: str, font: str = "F1", size: int = 10, color: tuple[float, float, float] = (0.12, 0.16, 0.23), gap: int = 14) -> None:
        nonlocal y
        ensure_space(gap)
        r, g, b = color
        pages_cmds[-1].append(
            f"BT {r:.2f} {g:.2f} {b:.2f} rg /{font} {size} Tf {margin_x} {y} Td ({_pdf_escape(line)}) Tj ET"
        )
        y -= gap

    def add_rule() -> None:
        nonlocal y
        ensure_space(12)
        pages_cmds[-1].append(
            f"0.15 0.39 0.92 RG 1 w {margin_x} {y} m {page_w - margin_x} {y} l S"
        )
        y -= 14

    def add_section(heading: str, body: str) -> None:
        nonlocal y
        clean = (body or "").strip()
        if not clean:
            return
        y -= 6
        add_text(heading.upper(), font="F2", size=10, color=(0.15, 0.39, 0.92), gap=12)
        add_rule()
        for raw_line in clean.splitlines():
            wrapped = textwrap.wrap(raw_line.strip(), width=88) or [""]
            for wl in wrapped:
                add_text(wl, font="F1", size=10, gap=13)
        y -= 4

    # Header
    name = (resume_data.get("full_name") or "Student Resume").strip()
    headline = (resume_data.get("headline") or "").strip()
    contact = (resume_data.get("contact_info") or "").strip()
    links = " | ".join(
        x for x in [resume_data.get("linkedin_url", "").strip(), resume_data.get("github_url", "").strip()] if x
    )

    add_text(name, font="F2", size=20, color=(0.06, 0.09, 0.16), gap=24)
    if headline:
        add_text(headline, font="F2", size=11, color=(0.15, 0.39, 0.92), gap=16)
    if contact:
        add_text(contact, font="F1", size=9, color=(0.35, 0.42, 0.51), gap=13)
    if links:
        add_text(links, font="F1", size=9, color=(0.35, 0.42, 0.51), gap=13)

    add_section("Career Objective / Summary", resume_data.get("summary", ""))
    add_section("Education", resume_data.get("education", ""))
    add_section("Technical Skills", resume_data.get("skills", ""))
    add_section("Soft Skills", resume_data.get("soft_skills", ""))
    add_section("Projects", resume_data.get("projects", ""))
    add_section("Work Experience", resume_data.get("experience", ""))
    add_section("Certifications", resume_data.get("certifications", ""))
    add_section("Achievements", resume_data.get("achievements", ""))

    # Assemble PDF objects
    objects: list[bytes] = []
    def add_obj(data: str | bytes) -> int:
        raw = data.encode("latin-1") if isinstance(data, str) else data
        objects.append(raw)
        return len(objects)

    catalog_id = add_obj("")  # placeholder 1
    pages_id = add_obj("")    # placeholder 2
    font_reg_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: list[int] = []
    for cmds in pages_cmds:
        stream_str = "\n".join(cmds).encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream_str)} >>\nstream\n".encode("latin-1") + stream_str + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        )
        page_ids.append(page_id)

    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("latin-1")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("latin-1"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)
