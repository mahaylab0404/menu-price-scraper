from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image, ImageDraw, ImageFont
D = Path(__file__).parent; T = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; pdfmetrics.registerFont(TTFont("D", T))
c = canvas.Canvas(str(D / "G.pdf"), pagesize=(841.89, 595.28), invariant=1)
def t(x, y, s, n): c.setFont("D", s); c.drawString(x, y, n)
c.setFont("D", 20); c.drawCentredString(421, 540, "Fictional Juniper & Tide — Dinner | CAD")
y = 480
for s, n in [(14, "SOUPS"), (11, "Miso Garden — $7.40"), (9, "Mushrooms and greens."), (11, "Stone Broth — $6.10"), (11, "Market Bisque — Market price"), (14, "SMALL PLATES"), (11, "Cumin Corn — $5.25"), (11, "SOLD OUT: Salted Pear — $5.80")]: t(60, y, s, n); y -= 28
y = 480; t(470, y, 14, "MAINS"); y -= 28
for r in [("Item", "Half", "Full"), ("Basil Noodles", "$10.20", "$16.40"), ("Crisp Squash", "$9.75", "—")]:
    for x, n in zip((470, 620, 710), r): t(x, y, 11, n)
    y -= 28
t(470, y, 14, "SIDES"); y -= 28; t(470, y, 11, "Lotus Chips — $4.20")
c.setFont("D", 9); c.drawCentredString(421, 40, "Event room deposit $40 · 2026"); c.save()
im = Image.new("RGB", (1500, 2000), "#fbf3df"); d = ImageDraw.Draw(im); F = lambda s: ImageFont.truetype(T, s)
d.text((750, 120), "Fictional Almond & Lark | Lunch | AUD", font=F(50), fill="black", anchor="mm"); y = 260
for a, b, s in [("LUNCH", "", 46), ("Garden Sandwich", "", 38), ("Small", "$8.40", 38), ("Large", "$12.20", 38), ("Pear Plate", "$7.60", 38), ("Today’s Soup", "Ask staff", 38), ("Herb Pie", "SOLD OUT  $10.00", 38), ("DRINKS", "", 46), ("Mint Soda", "", 38), ("250 mL", "$3.20", 38), ("500 mL", "$5.40", 38), ("Tea Tonic", "$3.90", 38)]:
    d.text((130, y), a, font=F(s), fill="black"); d.text((1370, y), b, font=F(s), fill="black", anchor="ra"); y += 112
d.text((750, 1900), "Gift voucher $35 | Not a lunch item", font=F(30), fill="black", anchor="mm"); im.save(D / "H.png")
