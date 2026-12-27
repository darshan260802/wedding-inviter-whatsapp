import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import RLock
from typing import Literal

import pymupdf as pdf
import uharfbuzz as hb
from fontTools.pens.reportLabPen import ReportLabPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

pdf_lock = RLock()
FONTS = Path(__file__).parent / "fonts"


class Box(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    id: str
    key: str
    page: int = Field(ge=0)
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    w: float = Field(ge=5)
    h: float = Field(ge=5)
    size: int = Field(ge=6, le=200)
    weight: int = Field(default=400, ge=100, le=900, multiple_of=100)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    font: Literal["serif", "sans"]
    align: Literal["left", "center", "right"]


def dimensions(data):
    with pdf_lock, pdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not 1 <= len(doc) <= 50:
            raise ValueError("Use an unlocked PDF with 1 to 50 pages.")
        sizes = [[p.rect.width, p.rect.height] for p in doc]
        if any(not 20 <= d <= 3000 for size in sizes for d in size):
            raise ValueError("Unsupported page size.")
        return sizes


@lru_cache(maxsize=18)
def load_font(kind, weight):
    path = FONTS / f"noto{kind}gujarati.ttf"
    font = TTFont(path)
    # Use identical variable-font coordinates for shaping and outline drawing.
    location = {"wght": weight}
    shaped = hb.Font(hb.Face(path.read_bytes()))
    shaped.set_variations(location)
    return shaped, font.getGlyphSet(location=location), font.getGlyphOrder()


def place(page, b, value):
    font, glyphs, order = load_font(b.font, b.weight)
    file = BytesIO()
    canvas = Canvas(file, pagesize=(b.w, b.h))
    pen = ReportLabPen(glyphs, canvas.beginPath())
    pen.path.closePath = pen.path.close
    advance = 0
    # Segment mixed Gujarati and Latin so HarfBuzz uses the correct shaping rules.
    for run in re.findall(
        r"[\u0a80-\u0aff\u200c\u200d]+|[^\u0a80-\u0aff\u200c\u200d]+", value
    ):
        buf = hb.Buffer()
        buf.add_str(run)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            if not info.codepoint:
                raise ValueError(
                    f"Unsupported character in {b.key}. Use Gujarati or Latin text."
                )
            glyphs[order[info.codepoint]].draw(
                TransformPen(pen, (1, 0, 0, 1, advance + pos.x_offset, pos.y_offset))
            )
            advance += pos.x_advance
    em = font.face.upem
    scale = min(b.size / em, (b.w - 2) / max(1, advance), (b.h - 2) / (1.5 * em))
    if scale * em < 5.99:
        raise ValueError(f"Enlarge the {b.key} field for “{value[:35]}”.")
    canvas.translate(
        1
        + (b.w - 2 - advance * scale) * {"left": 0, "center": 0.5, "right": 1}[b.align],
        b.h / 2 - em * scale * 0.30,
    )
    canvas.scale(scale, scale)
    canvas.setFillColor(HexColor(b.color))
    canvas.drawPath(pen.path, fill=1, stroke=0, fillMode=1)
    canvas.save()
    with pdf.open(stream=file.getvalue(), filetype="pdf") as overlay:
        page.show_pdf_page(pdf.Rect(b.x, b.y, b.x + b.w, b.y + b.h), overlay, 0)


def build(data: bytes, boxes: list[Box], row: dict, preview: int | None = None):
    with pdf_lock, pdf.open(stream=data, filetype="pdf") as doc:
        for b in boxes:
            if preview is not None and b.page != preview:
                continue
            page = doc[b.page]
            if page.rotation:
                page.remove_rotation()
            if (
                b.x + b.w > page.rect.width + 0.01
                or b.y + b.h > page.rect.height + 0.01
            ):
                raise ValueError("Move fields inside the page.")
            if b.key not in row:
                raise ValueError(f"Unknown field {b.key}")
            value = row[b.key].strip()
            if value:
                place(page, b, value)
        if preview is not None:
            page = doc[preview]
            return page.get_pixmap(
                matrix=pdf.Matrix(
                    min(2, 2000 / max(page.rect)), min(2, 2000 / max(page.rect))
                )
            ).tobytes("png")

        return doc.tobytes(garbage=3, deflate=True)
