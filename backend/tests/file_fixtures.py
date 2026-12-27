"""Helpers that build small real files (PDF, DOCX, PNG) for upload tests."""
from __future__ import annotations

import io


def make_pdf(pages: list[str]) -> bytes:
    """Build a minimal valid PDF with a Helvetica text layer (one text line per paragraph)."""
    # 1: Catalog, 2: Pages, 3: Font
    page_ids: list[int] = []
    next_id = 4
    page_objs: list[tuple[int, bytes]] = []
    content_objs: list[tuple[int, bytes]] = []
    for text in pages:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)
        lines = [ln for ln in text.split("\n") if ln.strip()]
        stream_parts = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
        for i, line in enumerate(lines):
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if i == 0:
                stream_parts.append(f"({escaped}) Tj")
            else:
                stream_parts.append(f"T* ({escaped}) Tj")
        stream_parts.append("ET")
        stream = "\n".join(stream_parts).encode("latin-1", "replace")
        content_objs.append((content_id, b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"))
        page_objs.append((page_id, (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode()))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    raw: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode(),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    raw.update(dict(page_objs))
    raw.update(dict(content_objs))

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    max_id = max(raw)
    for obj_id in range(1, max_id + 1):
        offsets[obj_id] = len(out)
        out += f"{obj_id} 0 obj\n".encode() + raw[obj_id] + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {max_id + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for obj_id in range(1, max_id + 1):
        out += f"{offsets[obj_id]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    return bytes(out)


def make_docx(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    import docx

    document = docx.Document()
    for p in paragraphs:
        document.add_paragraph(p)
    if table_rows:
        table = document.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r, row in enumerate(table_rows):
            for c, value in enumerate(row):
                table.cell(r, c).text = value
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def make_png(width: int = 320, height: int = 120) -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, width - 10, height - 10], outline="black")
    draw.text((24, 40), "Wireframe: Home page", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_transcript() -> str:
    return (
        "Priya (Client): Hi, we need a booking website for our salon with online appointment booking.\n"
        "Priya (Client): Customers should be able to choose a stylist when they book.\n"
        "Rahul (Developer): Do you need online payments too?\n"
        "Priya (Client): Yes, payment via UPI. Budget is around Rs 40,000 and launch by 15 March 2026.\n"
    )
