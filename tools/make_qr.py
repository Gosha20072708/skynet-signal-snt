# -*- coding: utf-8 -*-
"""QR-код на панель SkyNet Signal: картинка для презентации и лист для печати.

    python tools/make_qr.py [URL]

Делает два файла в presentation/:
    qr-site.png          — один QR с подписью, для слайда и для чата;
    qr-site-cards.pdf    — A4 с шестью карточками, разрезать и раздать жюри.

Уровень коррекции ошибок H: QR читается, даже если четверть кода закрыта
пальцем или смазана при печати.
"""
from __future__ import annotations

import sys
from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_H
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "presentation"

URL = sys.argv[1] if len(sys.argv) > 1 else "http://217.147.15.75/"
TITLE = "SkyNet Signal"
SUB = "Аудиоаналитика выездных консультаций"
TEAM = "52 оттенка вайбкодинга"

INK = (0x2A, 0x2F, 0x34)
GREEN = (0x36, 0x76, 0x15)
PALE = (0xD9, 0xDC, 0xD3)
WHITE = (0xFF, 0xFF, 0xFF)

FONTS = Path("C:/Windows/Fonts")


def pil_font(name: str, size: int):
    path = FONTS / name
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def qr_image(box: int, border: int = 2) -> Image.Image:
    code = qrcode.QRCode(error_correction=ERROR_CORRECT_H, box_size=box, border=border)
    code.add_data(URL)
    code.make(fit=True)
    return code.make_image(fill_color=INK, back_color=WHITE).convert("RGB")


def make_png(path: Path) -> None:
    """QR с подписью под ним — то, что вставляется в слайд или letter в чат."""
    qr = qr_image(box=20)
    pad = 60
    foot = 215
    w = qr.width + pad * 2
    img = Image.new("RGB", (w, qr.height + pad + foot), WHITE)
    img.paste(qr, (pad, pad))

    d = ImageDraw.Draw(img)
    y = qr.height + pad + 18
    d.text((pad + 8, y), TITLE, font=pil_font("arialbd.ttf", 52), fill=INK)
    d.text((pad + 8, y + 64), SUB, font=pil_font("arial.ttf", 30), fill=INK)
    d.text((pad + 8, y + 108), URL, font=pil_font("arialbd.ttf", 34), fill=GREEN)
    img.save(path, "PNG")


def register_fonts() -> str:
    try:
        pdfmetrics.registerFont(TTFont("Ru", str(FONTS / "arial.ttf")))
        pdfmetrics.registerFont(TTFont("Ru-Bold", str(FONTS / "arialbd.ttf")))
        return "Ru"
    except Exception:
        return "Helvetica"


def make_cards(path: Path) -> None:
    """Шесть одинаковых карточек на A4: разрезать и раздать."""
    base = register_fonts()
    bold = "Ru-Bold" if base == "Ru" else "Helvetica-Bold"

    tmp = OUT / "_qr-tmp.png"
    qr_image(box=10).save(tmp, "PNG")

    c = canvas.Canvas(str(path), pagesize=A4)
    pw, ph = A4
    cols, rows = 2, 3
    cw, ch = pw / cols, ph / rows

    for row in range(rows):
        for col in range(cols):
            x0 = col * cw
            y0 = ph - (row + 1) * ch

            c.setStrokeColorRGB(*[v / 255 for v in PALE])
            c.setLineWidth(0.5)
            c.setDash(2, 3)
            c.rect(x0, y0, cw, ch)
            c.setDash()

            side = 52 * mm
            c.drawImage(str(tmp), x0 + (cw - side) / 2, y0 + ch - side - 16 * mm,
                        side, side, preserveAspectRatio=True, mask=None)

            ty = y0 + ch - side - 24 * mm
            c.setFillColorRGB(*[v / 255 for v in INK])
            c.setFont(bold, 15)
            c.drawCentredString(x0 + cw / 2, ty, TITLE)
            c.setFont(base, 9.5)
            c.drawCentredString(x0 + cw / 2, ty - 13, SUB)
            c.setFillColorRGB(*[v / 255 for v in GREEN])
            c.setFont(bold, 11)
            c.drawCentredString(x0 + cw / 2, ty - 30, URL)
            c.setFillColorRGB(*[v / 255 for v in INK])
            c.setFont(base, 8.5)
            c.drawCentredString(x0 + cw / 2, ty - 45, "Команда " + TEAM)

    c.showPage()
    c.save()
    tmp.unlink(missing_ok=True)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    png = OUT / "qr-site.png"
    pdf = OUT / "qr-site-cards.pdf"
    make_png(png)
    make_cards(pdf)
    print("URL:", URL)
    for f in (png, pdf):
        print("%-28s %6.1f КБ" % (f.name, f.stat().st_size / 1024))


if __name__ == "__main__":
    main()
