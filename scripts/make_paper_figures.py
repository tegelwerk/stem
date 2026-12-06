"""Figures for the sample paper (toys/pdf-annotate/paper/figures): a vector bar
chart (PDF, embedded by pdflatex as a form XObject) and a raster schematic
(PNG, embedded as an image XObject). Needs reportlab and Pillow."""

import math
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.graphics import renderPDF
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String

OUT = Path(__file__).parents[1] / "toys" / "pdf-annotate" / "paper" / "figures"


def vessels() -> None:
    d = Drawing(320, 190)
    c = VerticalBarChart()
    c.x, c.y, c.width, c.height = 45, 35, 255, 135
    c.data = [[3, 9, 17, 22, 14, 8, 4, 2]]
    c.categoryAxis.categoryNames = ["10", "15", "20", "25", "30", "35", "40", "45"]
    c.valueAxis.valueMin, c.valueAxis.valueMax = 0, 25
    c.bars[0].fillColor = None
    d.add(c)
    d.add(String(150, 8, "vessel diameter (um)", fontSize=9, textAnchor="middle"))
    renderPDF.drawToFile(d, str(OUT / "vessels.pdf"))


def section() -> None:
    s, c = 600, 300
    im = Image.new("RGB", (s, s), (244, 241, 234))
    g = ImageDraw.Draw(im)
    for r, fill in [
        (270, (155, 191, 133)),
        (258, (201, 219, 176)),
        (225, (236, 228, 207)),
        (105, (246, 241, 227)),
    ]:
        g.ellipse([c - r, c - r, c + r, c + r], fill=fill, outline=(91, 107, 74))
    for k in range(7):
        a = 2 * math.pi * k / 7 - math.pi / 2
        x, y = c + 158 * math.cos(a), c + 158 * math.sin(a)
        g.ellipse([x - 26, y - 26, x + 26, y + 26], fill=(122, 160, 196))
        ox, oy = c + 188 * math.cos(a), c + 188 * math.sin(a)
        g.ellipse([ox - 22, oy - 13, ox + 22, oy + 13], fill=(215, 154, 106))
    im.save(OUT / "section.png")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    vessels()
    section()
    print(sorted(p.name for p in OUT.iterdir()))
