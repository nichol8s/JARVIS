"""Publication-grade artifact generation (PDF, DOCX, XLSX, PPTX, TXT, MD, CSV) with verification."""

from __future__ import annotations

import csv
from datetime import datetime
import json
from pathlib import Path
import re
from xml.sax.saxutils import escape

from tools.filesystem import standard_folders
from tools.registry import Refused


def _safe_stem(title: str, default: str = "Jarvis Artifact") -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip(" .")
    clean = re.sub(r"\s+", " ", clean)
    return (clean or default)[:80]


def _parse_markdown_blocks(text: str) -> list[dict]:
    """Parse markdown into structured blocks (h1, h2, h3, bullet, code, table, para)."""
    blocks: list[dict] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            blocks.append({"type": "code", "text": "\n".join(code_lines)})
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:|-]+\|", lines[i + 1]):
            rows = []
            while i < len(lines) and "|" in lines[i]:
                row_txt = lines[i].strip().strip("|")
                if not re.fullmatch(r"[\s:|-]+", row_txt):
                    rows.append([c.strip() for c in row_txt.split("|")])
                i += 1
            if rows:
                blocks.append({"type": "table", "rows": rows})
            continue
        if m := re.match(r"^(#{1,3})\s+(.+)$", stripped):
            blocks.append({"type": f"h{len(m[1])}", "text": m[2].strip()})
            i += 1
            continue
        if m := re.match(r"^(?:[-*+•]|\d+[.)])\s+(.+)$", stripped):
            blocks.append({"type": "bullet", "text": m[1].strip()})
            i += 1
            continue
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "```", "|")) or re.match(r"^(?:[-*+•]|\d+[.)])\s+", nxt):
                break
            para_lines.append(nxt)
            i += 1
        blocks.append({"type": "para", "text": " ".join(para_lines)})
    return blocks


def _inline_markup(text: str) -> str:
    escaped = escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<font name='Courier'>\1</font>", escaped)
    return escaped


def _parse_table_data(content: str) -> list[list[str]]:
    """Extract tabular rows from JSON, markdown table, CSV, or line-delimited content."""
    stripped = content.strip()
    if stripped.startswith("["):
        try:
            data = json.loads(stripped)
            if isinstance(data, list) and data:
                if isinstance(data[0], list):
                    return [[str(c) for c in row] for row in data]
                if isinstance(data[0], dict):
                    headers = list(data[0].keys())
                    return [headers] + [[str(row.get(h, "")) for h in headers] for row in data]
        except ValueError:
            pass
    for b in _parse_markdown_blocks(content):
        if b["type"] == "table":
            return b["rows"]
    lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    if any("," in ln for ln in lines):
        return [next(csv.reader([ln])) for ln in lines]
    return [["Item", "Notes"]] + [[ln, ""] for ln in lines]


def _parse_slides(title: str, content: str) -> list[dict]:
    """Extract structured slides from markdown sections."""
    blocks = _parse_markdown_blocks(content)
    slides: list[dict] = []
    current: dict | None = None
    for b in blocks:
        if b["type"] in ("h1", "h2"):
            if current and (current["bullets"] or current["title"] != title):
                slides.append(current)
            current = {"title": re.sub(r"^Slide\s*\d+\s*[:.-]\s*", "", b["text"], flags=re.IGNORECASE), "bullets": []}
        elif b["type"] in ("bullet", "para", "h3"):
            if current is None:
                current = {"title": title, "bullets": []}
            clean = re.sub(r"\*\*(.+?)\*\*", r"\1", b["text"])
            current["bullets"].append(clean[:180])
    if current and (current["bullets"] or not slides):
        slides.append(current)
    if not slides:
        slides.append({"title": title, "bullets": [line[:180] for line in content.splitlines() if line.strip()][:6]})
    return slides


class ArtifactEngine:
    SUPPORTED = {"pdf", "docx", "xlsx", "pptx", "txt", "md", "csv"}

    def resolve_destination(self, fmt: str, title: str, folder: str = "Desktop", fs=None) -> Path:
        fmt_low = fmt.lower().lstrip(".")
        if fmt_low not in self.SUPPORTED:
            raise Refused(f"Unsupported artifact format: {fmt}")
        std = standard_folders()
        if folder:
            if fs is not None:
                dest_dir = fs.resolve_folder(folder)
            else:
                key = folder.strip().lower()
                dest_dir = std.get(key) or Path(folder).expanduser()
        else:
            dest_dir = std["desktop"]
        if not dest_dir.is_dir():
            raise Refused(f"Destination folder not found: {dest_dir}")
        stem = _safe_stem(title)
        return (dest_dir / f"{stem}.{fmt_low}").resolve()

    def generate_content(self, topic: str, fmt: str, provider, source_text: str = "", slides: int = 5) -> str:
        fmt_low = fmt.lower()
        if source_text and not provider:
            return source_text
        if not provider:
            return f"# {topic}\n\n{source_text or topic}"
        if fmt_low == "xlsx":
            system = (
                "Return ONLY a JSON array of arrays representing a clean spreadsheet table. "
                "Row 0 must be column headers. Use numbers (not strings) for numeric cells. No markdown fences."
            )
            user = f"Create a well-structured spreadsheet for: {topic}"
            if source_text:
                user += f"\n\nSource data:\n{source_text[:6000]}"
        elif fmt_low == "pptx":
            system = (
                f"Create a clean {slides}-slide presentation outline in Markdown. "
                "Use '## Slide Title' for each slide and 3 to 5 concise '- Bullet point' lines per slide. "
                "No long paragraphs."
            )
            user = f"Topic: {topic}"
            if source_text:
                user += f"\n\nBase content:\n{source_text[:6000]}"
        else:
            system = (
                "Write clean, well-structured Markdown suitable for a formal document. "
                "Include a '# Title', clear '## Section' headings, concise paragraphs, bullet lists, "
                "and a Markdown table if comparative data helps."
            )
            user = f"Create {topic}."
            if source_text:
                user = f"Turn the following source material into clean structured revision notes / document for '{topic}':\n\n{source_text[:6500]}"
        raw = "".join(provider.stream([{"role": "system", "content": system}, {"role": "user", "content": user}])).strip()
        if fmt_low == "xlsx":
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
        return raw or f"# {topic}\n\n{source_text}"

    def create(
        self,
        fmt: str,
        title: str,
        content: str,
        folder: str = "Desktop",
        ask=None,
        fs=None,
    ) -> dict:
        fmt_low = fmt.lower().lstrip(".")
        dest = self.resolve_destination(fmt_low, title, folder, fs=fs)
        overwrite = dest.exists()
        if overwrite:
            if not ask or ask(f"Overwrite existing {dest.name} in {dest.parent.name}?") != "once":
                raise Refused(f"{dest.name} already exists and overwrite was not approved.")

        from tempfile import NamedTemporaryFile
        from time import perf_counter
        import os
        started = perf_counter()
        with NamedTemporaryFile(dir=dest.parent, prefix=".jarvis-", suffix=dest.suffix, delete=False) as tmp:
            staged = Path(tmp.name)
        try:
            meta = self._render(staged, fmt_low, title, content)
            from core.metrics import elapsed, mark
            mark(artifact_creation_ms=elapsed(started))
            started = perf_counter()
            self.verify(staged, fmt_low)
            if overwrite:
                staged.replace(dest)
            elif os.name == "nt":
                staged.rename(dest)  # Windows refuses to overwrite a raced creation.
            else:
                os.link(staged, dest)
            mark(artifact_verification_ms=elapsed(started))
        finally:
            staged.unlink(missing_ok=True)
        return {
            "path": str(dest), "name": dest.name, "format": fmt_low,
            "folder": str(dest.parent), "size": dest.stat().st_size, "meta": meta,
        }

    def _render(self, dest, fmt_low, title, content):
        if fmt_low == "pdf":
            meta = self._write_pdf(dest, title, content)
        elif fmt_low == "docx":
            meta = self._write_docx(dest, title, content)
        elif fmt_low == "xlsx":
            meta = self._write_xlsx(dest, title, content)
        elif fmt_low == "pptx":
            meta = self._write_pptx(dest, title, content)
        elif fmt_low == "csv":
            rows = _parse_table_data(content)
            with dest.open("w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerows(rows)
            meta = f"{dest.parent.name} · {len(rows)} rows"
        else:
            dest.write_text(content, encoding="utf-8")
            meta = f"{dest.parent.name} · {dest.stat().st_size:,} bytes"

        return meta

    def _write_pdf(self, dest: Path, title: str, content: str) -> str:
        from pypdf import PdfReader
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

        navy = colors.HexColor("#1B365D")
        slate = colors.HexColor("#4A5568")
        tint = colors.HexColor("#F4F7FA")
        border = colors.HexColor("#CBD5E1")

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("JTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=navy, alignment=0, spaceAfter=4)
        sub_style = ParagraphStyle("JSub", parent=styles["Normal"], fontName="Helvetica", fontSize=10, textColor=slate, spaceAfter=14)
        h1_style = ParagraphStyle("JH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=14.5, leading=19, textColor=navy, spaceBefore=12, spaceAfter=6)
        h2_style = ParagraphStyle("JH2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=colors.HexColor("#2B4C7E"), spaceBefore=9, spaceAfter=4)
        body_style = ParagraphStyle("JBody", parent=styles["Normal"], fontName="Helvetica", fontSize=10.5, leading=15, textColor=colors.HexColor("#1A202C"), spaceAfter=6)
        bullet_style = ParagraphStyle("JBullet", parent=body_style, leftIndent=16, bulletIndent=6, spaceAfter=4)
        code_style = ParagraphStyle("JCode", parent=styles["Code"], fontName="Courier", fontSize=9, leading=12.5, backColor=tint, leftIndent=8, rightIndent=8, spaceBefore=4, spaceAfter=8)

        def on_page(canvas, doc):
            canvas.saveState()
            canvas.setFont("Helvetica", 8.5)
            canvas.setFillColor(slate)
            canvas.drawString(0.8 * inch, 0.52 * inch, title[:65])
            canvas.drawRightString(LETTER[0] - 0.8 * inch, 0.52 * inch, f"Page {doc.page}")
            canvas.restoreState()

        doc = SimpleDocTemplate(
            str(dest),
            pagesize=LETTER,
            leftMargin=0.8 * inch,
            rightMargin=0.8 * inch,
            topMargin=0.75 * inch,
            bottomMargin=0.8 * inch,
            title=title,
        )
        story = [
            Paragraph(escape(title), title_style),
            Paragraph(f"Generated by JARVIS · {datetime.now().strftime('%B %d, %Y')}", sub_style),
        ]
        blocks = _parse_markdown_blocks(content)
        first_h1_skipped = False
        for b in blocks:
            kind = b["type"]
            if kind == "h1":
                if not first_h1_skipped and b["text"].strip().lower() == title.strip().lower():
                    first_h1_skipped = True
                    continue
                story.append(Paragraph(_inline_markup(b["text"]), h1_style))
            elif kind in ("h2", "h3"):
                story.append(Paragraph(_inline_markup(b["text"]), h2_style))
            elif kind == "bullet":
                story.append(Paragraph(f"•  {_inline_markup(b['text'])}", bullet_style))
            elif kind == "code":
                story.append(Preformatted(b["text"], code_style))
            elif kind == "table":
                t = Table(b["rows"], repeatRows=1)
                t.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), navy),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                            ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, tint]),
                            ("GRID", (0, 0), (-1, -1), 0.5, border),
                            ("LEFTPADDING", (0, 0), (-1, -1), 7),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                            ("TOPPADDING", (0, 0), (-1, -1), 5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ]
                    )
                )
                story.extend([Spacer(1, 4), t, Spacer(1, 8)])
            else:
                story.append(Paragraph(_inline_markup(b["text"]), body_style))

        doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
        reader = PdfReader(str(dest))
        pages = len(reader.pages)
        # Compare body tokens after stripping Markdown and PDF line wrapping.
        words = re.findall(r"[a-zA-Z0-9]{3,}", content.casefold())
        if words:
            rendered = " ".join(page.extract_text() or "" for page in reader.pages).casefold()
            if sum(word in rendered for word in words) < len(words) * 0.85:
                raise Refused("The rendered PDF could not be matched to the answer.")
        return f"{dest.parent.name} · {pages} page{'s' if pages != 1 else ''}"

    def _write_docx(self, dest: Path, title: str, content: str) -> str:
        from docx import Document
        from docx.shared import Pt, RGBColor

        doc = Document()
        heading = doc.add_heading(title, level=0)
        for run in heading.runs:
            run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
        sub = doc.add_paragraph(f"Generated by JARVIS · {datetime.now().strftime('%B %d, %Y')}")
        if sub.runs:
            sub.runs[0].font.size = Pt(9.5)
            sub.runs[0].font.color.rgb = RGBColor(0x55, 0x62, 0x75)

        first_h1_skipped = False
        for b in _parse_markdown_blocks(content):
            kind = b["type"]
            if kind == "h1":
                if not first_h1_skipped and b["text"].strip().lower() == title.strip().lower():
                    first_h1_skipped = True
                    continue
                h = doc.add_heading(b["text"], level=1)
                if h.runs:
                    h.runs[0].font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
            elif kind == "h2":
                doc.add_heading(b["text"], level=2)
            elif kind == "h3":
                doc.add_heading(b["text"], level=3)
            elif kind == "bullet":
                doc.add_paragraph(re.sub(r"[*_`]+", "", b["text"]), style="List Bullet")
            elif kind == "code":
                p = doc.add_paragraph(b["text"])
                if p.runs:
                    p.runs[0].font.name = "Consolas"
                    p.runs[0].font.size = Pt(9.5)
            elif kind == "table":
                rows = b["rows"]
                table = doc.add_table(rows=len(rows), cols=len(rows[0]))
                table.style = "Table Grid"
                for r_idx, row in enumerate(rows):
                    for c_idx, val in enumerate(row):
                        cell = table.cell(r_idx, c_idx)
                        cell.text = val
                        if r_idx == 0 and cell.paragraphs and cell.paragraphs[0].runs:
                            cell.paragraphs[0].runs[0].bold = True
            else:
                p = doc.add_paragraph(re.sub(r"[*_`]+", "", b["text"]))
                p.paragraph_format.space_after = Pt(6)
        doc.save(str(dest))
        return f"{dest.parent.name} · Word document"

    def _write_xlsx(self, dest: Path, title: str, content: str) -> str:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = Workbook()
        ws = wb.active
        ws.title = _safe_stem(title, "Sheet1")[:31]
        rows = _parse_table_data(content)
        header_fill = PatternFill("solid", fgColor="1B365D")
        header_font = Font(bold=True, color="FFFFFF")

        for r_idx, row in enumerate(rows, start=1):
            for c_idx, raw_val in enumerate(row, start=1):
                val: str | int | float = raw_val
                if r_idx > 1 and isinstance(raw_val, str) and not raw_val.startswith("="):
                    clean_num = raw_val.replace(",", "").strip()
                    if re.fullmatch(r"-?\d+", clean_num):
                        val = int(clean_num)
                    elif re.fullmatch(r"-?\d+\.\d+", clean_num):
                        val = float(clean_num)
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                if r_idx == 1:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif isinstance(val, float):
                    cell.number_format = "#,##0.00"
                elif isinstance(val, int):
                    cell.number_format = "#,##0"
        ws.freeze_panes = "A2"
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(44, max(12, max_len + 4))
        wb.save(str(dest))
        return f"{dest.parent.name} · {len(rows)} rows"

    def _write_pptx(self, dest: Path, title: str, content: str) -> str:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        navy = RGBColor(0x14, 0x24, 0x3D)
        accent = RGBColor(0x2B, 0x6C, 0xB0)
        ink = RGBColor(0x1E, 0x29, 0x3B)

        # Slide 1: Title Slide
        title_slide = prs.slides.add_slide(prs.slide_layouts[0])
        title_slide.shapes.title.text = title
        if title_slide.shapes.title.text_frame.paragraphs:
            p0 = title_slide.shapes.title.text_frame.paragraphs[0]
            p0.font.size = Pt(40)
            p0.font.bold = True
            p0.font.color.rgb = navy
        if len(title_slide.placeholders) > 1:
            sub = title_slide.placeholders[1]
            sub.text = f"Prepared by JARVIS · {datetime.now().strftime('%B %d, %Y')}"

        slides_data = _parse_slides(title, content)
        for idx, sdata in enumerate(slides_data, start=2):
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            slide.shapes.title.text = sdata["title"][:90]
            if slide.shapes.title.text_frame.paragraphs:
                tp = slide.shapes.title.text_frame.paragraphs[0]
                tp.font.size = Pt(28)
                tp.font.bold = True
                tp.font.color.rgb = navy
            tf = slide.placeholders[1].text_frame
            tf.clear()
            for b_idx, bullet in enumerate(sdata["bullets"][:6]):
                p = tf.paragraphs[0] if b_idx == 0 else tf.add_paragraph()
                p.text = bullet
                p.level = 0
                p.font.size = Pt(18)
                p.font.color.rgb = ink
                p.space_after = Pt(10)
            # Subtle slide number footer
            box = slide.shapes.add_textbox(Inches(11.9), Inches(6.95), Inches(1.0), Inches(0.35))
            fp = box.text_frame.paragraphs[0]
            fp.text = str(idx)
            fp.font.size = Pt(11)
            fp.font.color.rgb = accent

        prs.save(str(dest))
        total = len(prs.slides)
        return f"{dest.parent.name} · {total} slides"

    def verify(self, dest: Path, fmt: str) -> None:
        if not dest.exists() or dest.stat().st_size <= 0:
            raise Refused(f"Artifact verification failed: {dest.name} is missing or empty.")
        if dest.suffix.lstrip(".").lower() != fmt:
            raise Refused(f"Artifact extension mismatch: {dest.name}")
        if fmt == "pdf":
            from pypdf import PdfReader

            if len(PdfReader(str(dest)).pages) < 1:
                raise Refused("Generated PDF contains no readable pages.")
        elif fmt == "docx":
            from docx import Document

            Document(str(dest))
        elif fmt == "xlsx":
            from openpyxl import load_workbook

            load_workbook(str(dest), read_only=True).close()
        elif fmt == "pptx":
            from pptx import Presentation

            if len(Presentation(str(dest)).slides) < 1:
                raise Refused("Generated presentation has no slides.")
