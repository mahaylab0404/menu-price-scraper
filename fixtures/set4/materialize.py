"""Neutral: draws the briefs for O and P. Knows nothing about the scraper."""
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image, ImageDraw, ImageFont
P = "/usr/share/fonts/truetype/dejavu/DejaVuSans"; pdfmetrics.registerFont(TTFont("R", P + ".ttf")); pdfmetrics.registerFont(TTFont("B", P + "-Bold.ttf"))
c = canvas.Canvas("O.pdf", pagesize=(792, 612), invariant=1); c.setFont("B", 15); c.drawCentredString(396, 560, "KITE HARBOR KITCHEN • LUNCH • GBP (£)")
c.setStrokeGray(.6); c.setLineWidth(.7); c.line(400, 90, 400, 530)
L = ["TOASTED SANDWICHES", ("Item", "Half", "Whole"), ("Sprout Melt", "£5.45", "£8.95"), ("Red Pepper Roll", "£6.30", "£10.40"), ("Mushroom Press", "—", "£11.25"), "TODAY'S SOUP", ("Item", "Cup", "Bowl"), ("Caraway Broth", "£4.15", "£6.65"), ("Ginger Cream", "£4.75", "£7.20"), ("Ginger Cream — SOLD OUT",)]
R = ["SWEETS", ("Item", "Slice", "Whole"), ("Lime Cake", "£4.20", "£22.00"), ("Cherry Cake", "£4.60", "£24.50"), "BAKED BITES", ("Fennel Biscuit", "£2.40"), ("Spice Cookie", "£2.85"), ("Seasonal Pastry", "Ask staff for price")]
for xs, rows in (((45, 235, 320), L), ((420, 610, 695), R)):
    y = 510
    for r in rows:
        if isinstance(r, str): c.setFont("B", 15); c.drawString(xs[0], y, r)
        else:
            c.setFont("R", 12)
            for x, t in zip(xs, r): c.drawString(x, y, t)
        y -= 27
c.setFont("R", 12); c.drawCentredString(396, 50, "Private catering deposit £50 (not a menu item)."); c.save()
im = Image.new("RGB", (1500, 2100), "#fffaf0"); d = ImageDraw.Draw(im); y = 80
def t(x, s, b, q): d.text((x, y), q, font=ImageFont.truetype(P + ("-Bold" if b else "") + ".ttf", s), fill="#151515")
S = "sep"
for r in [("T", "OPAL MIST — SMOOTHIES"), ("All prices AUD",), S, ("H", "SMOOTHIES"), ("", "350 mL", "600 mL"), ("Papaya Twist", "6.95", "9.90"), ("Coconut Plum", "7.20", "10.50"), ("Guava Frost", "7.60", "—"), ("Daily Blend", "Ask staff"), S, ("H", "SNACKS"), ("Orange Muffin", "4.30"), ("Apricot Bite", "3.20"), ("Sesame Crunch", "5.10 (SOLD OUT)"), S, ("H", "EXTRAS — optional add-ons"), ("Protein scoop", "+2.15"), ("Oat milk", "+0.70"), S, ("Gift vouchers from 25.00 (not a menu item)",)]:
    if r == S: y += 24; d.line((65, y, 1435, y), fill="#2a9d8f", width=3); y += 32; continue
    if r[0] in "TH" and len(r[0]) == 1: t(65, 50 if r[0] == "T" else 44, 1, r[1]); y += 84; continue
    for x, q in zip((65, 950, 1230), r): t(x, 34, 0, q)
    y += 68
im.save("P.png")
