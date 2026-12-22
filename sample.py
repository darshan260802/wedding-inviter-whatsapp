"""Original botanical stationery for the built-in demo."""

import random

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

c = Canvas("sample.pdf", pagesize=(500, 700))
rng = random.Random(47)
gold = "#B69959"
ink = "#304D3F"
c.setFillColor(HexColor("#fffaf0"))
c.rect(0, 0, 500, 700, fill=1, stroke=0)
c.setStrokeColor(HexColor(gold))
for i in (21, 26):
    c.setLineWidth(1 if i == 21 else 0.4)
    c.roundRect(i, i, 500 - 2 * i, 700 - 2 * i, 14, stroke=1)


def leaf(x, y, a, l, w, color):
    c.saveState()
    c.translate(x, y)
    c.rotate(a)
    c.setFillColor(HexColor(color))
    p = c.beginPath()
    p.moveTo(0, 0)
    p.curveTo(w, l * 0.2, w * 0.6, l * 0.74, 0, l)
    p.curveTo(-w, l * 0.57, -w * 0.45, l * 0.14, 0, 0)
    c.drawPath(p, stroke=0, fill=1)
    c.setStrokeColor(HexColor("#fff5d5"))
    c.setLineWidth(0.45)
    c.line(0, 0, 0, l * 0.86)
    c.restoreState()


def bloom(x, y, s):
    c.saveState()
    c.translate(x, y)
    c.scale(s, s)
    for n, r, color in [
        (14, 39, "#e7a893"),
        (11, 31, "#f9c9ac"),
        (9, 22, "#d97e63"),
        (8, 14, "#ffcba2"),
    ]:
        for j in range(n):
            leaf(0, 0, j * 360 / n + r, r * rng.uniform(0.84, 1.16), r * 0.44, color)
    for j in range(24):
        c.setFillColor(HexColor(rng.choice(["#975533", "#e9ae45"])))
        c.circle(rng.uniform(-5, 5), rng.uniform(-5, 5), 1.7, stroke=0, fill=1)
    c.restoreState()


for i in range(2):
    c.saveState()
    if i:
        c.translate(500, 700)
        c.rotate(180)
    for a in [-14, 7, 27, 48, 67, 90, 102]:
        c.saveState()
        c.translate(38, 30)
        c.rotate(-a)
        length = rng.uniform(86, 145) if a in (7, 90) else rng.uniform(46, 85)
        c.setStrokeColor(HexColor("#637554"))
        c.line(0, 0, 0, length)
        for j in range(8):
            leaf(
                0,
                j * length / 8,
                (-1) ** j * rng.uniform(22, 69),
                rng.uniform(28, 54),
                rng.uniform(7, 15),
                rng.choice(["#8c9d78", "#476957", "#698567", "#b3b586", gold]),
            )
        leaf(0, length, 0, 38, 9, "#809470")
        c.restoreState()
    for x, y, s in [
        (30, 99, 0.65),
        (98, 40, 0.74),
        (49, 49, 1.19),
        (78, 85, 0.43),
        (142, 24, 0.37),
    ]:
        bloom(x, y, s)
    c.restoreState()


def label(y, t, size=12, font="Times-Roman", color=ink, space=1.6):
    ob = c.beginText()
    ob.setFont(font, size)
    ob.setFillColor(HexColor(color))
    ob.setCharSpace(space)
    ob.setTextOrigin(250 - (c.stringWidth(t, font, size) + (len(t) - 1) * space) / 2, y)
    ob.textOut(t)
    c.drawText(ob)


for j in range(-3, 4):
    leaf(250, 598, 22 * j, 42 - abs(j) * 4, 9, gold)
label(558, "TOGETHER WITH THEIR FAMILIES", 10)
label(473, "Aarav", 72, "Times-Italic", ink, 0)
label(428, "&", 37, "Times-Italic", gold)
label(355, "Diya", 72, "Times-Italic", ink, 0)
label(304, "joyfully invite", 20, "Times-Italic", ink, 0)
label(208, "to celebrate their wedding", 19, "Times-Italic", ink, 0)
for x in (173, 263):
    c.line(x, 179, x + 64, 179)
leaf(250, 173, 0, 12, 6, gold)
label(140, "14  FEBRUARY  2027", 16)
label(108, "THE ROSE GARDEN", 11)
label(86, "Ahmedabad, Gujarat", 14, "Times-Italic", ink, 0)
c.save()
