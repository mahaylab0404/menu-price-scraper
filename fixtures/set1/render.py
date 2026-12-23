"""Renders the briefs for C and D. Only what the brief says is styled: plain text, descriptions slightly smaller."""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image, ImageDraw, ImageFont
D = Path(__file__).parent; T = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; pdfmetrics.registerFont(TTFont("D", T))
L = ["STARTERS", "Herb Flatbread — $6.25", "-Olive oil and rosemary.", "Tomato Soup — Cup $5.50 / Bowl $8.75", "Citrus Salad — Ask for price", "-Pear and greens.", "MAINS", "Cedar Rice — $14.00", "-Roasted vegetables."]
R = ["MAINS (continued)", "Crisp Tofu — $15.50 (Sold out)", "-Ginger glaze.", "SIDES", "Rosemary Potatoes — $4.50", "DESSERTS", "Lemon Cake — Slice $5.75 / Whole $24.00", "Drinks are listed separately; not a menu item."]
c = canvas.Canvas(str(D / "C.pdf"), pagesize=(595.28, 841.89), invariant=1); c.setFont("D", 13); c.drawCentredString(297.6, 780, "Fictional Fern & Finch | Lunch menu | USD")
for x, col in ((45, L), (315, R)):
    y = 730
    for t in col: c.setFont("D", 8.5 if t[0] == "-" else 10); c.drawString(x, y, t.lstrip("-")); y -= 22
c.setFont("D", 9); c.drawCentredString(297.6, 60, "12–3 PM | Reservations 555-0100 | No delivery"); c.save()
P = ["SPECIALS", "Maple Waffle ........ $9.50", "Mini / Regular", "Berry Parfait ........ Mini $4.25 | Regular $7.75", "Ginger Skillet ........ SOLD OUT $12.00", "", "DRINKS", "Citrus Spritz ........ $5.50", "Tea of the day ........ [price not shown]"]
im = Image.new("RGB", (1080, 1440), "#f8f1de"); d = ImageDraw.Draw(im); F = lambda s: ImageFont.truetype(T, s)
d.text((540, 110), "Fictional Pebble & Willow | Weekend specials", font=F(38), fill="#2a2320", anchor="mm"); d.text((540, 175), "Saturday–Sunday • 10am–2pm", font=F(24), fill="#2a2320", anchor="mm")
for i, t in enumerate(P): d.text((90, 280 + i * 92), t, font=F(32), fill="#2a2320")
d.text((540, 1330), "Gift voucher $20 • 2026", font=F(24), fill="#2a2320", anchor="mm"); im.save(D / "D.png")
