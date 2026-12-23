"""Made-up menus (development set). The independent sets live in fixtures/set1."""
from pathlib import Path
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw, ImageFont
D = Path(__file__).parent / "dev"; D.mkdir(exist_ok=True)
W = lambda n, t: (D / n).write_text(t)
W("cards.html", """<!doctype html><html><head><title>Blue Fern</title></head><body><header><h1>Blue Fern Cafe</h1><p>Call 555-0100</p></header>
<section><h2>Starters</h2>
<div class="item"><h3>Tomato Soup</h3><p class="desc">Slow roasted, with <em>basil</em> oil</p><div class="sizes"><span>Cup</span> <span class="price">$4</span> <span>Bowl</span> <span class="price">$6.50</span></div></div>
<div class="item"><h3>Bread Board</h3><p class="desc">Three breads, whipped butter</p></div>
<div class="item"><h3>Fig Toast</h3><p class="desc">Ricotta, honey. Add ham +$3</p><span class="price">$9</span><span class="tag">Sold out</span></div></section>
<section><h2>Mains</h2>
<div class="item"><h3>Lemon Chicken</h3><p class="desc">Half bird, greens</p><span class="price"><del>$21</del> $19</span></div>
<div class="item"><h3>Catch of the Day</h3><p class="desc">Ask what came in</p><span class="price">Market price</span></div>
<div class="item"><h3>Lemon Chicken</h3><p class="desc">Half bird, greens</p><span class="price"><del>$21</del> $19</span></div>
<div class="item"><h3>Short Rib</h3><p class="desc">Red wine</p><span class="price">$2B.00</span></div></section>
<footer><p>Free delivery over $30</p></footer></body></html>""")
W("table.html", """<html><body><h1>Marlow Pizza</h1><p>All prices in Canadian dollars.</p><h2>Pizza</h2><table><tr><th>Pie</th><th>Small</th><th>Large</th></tr>
<tr><td>Garden Pie<br><small>Peppers, onion</small></td><td>$11</td><td>$17.50</td></tr><tr><td>White Pie</td><td>$12</td><td>-</td></tr><tr><td>Plain Pie</td><td></td><td></td></tr></table>
<h2>Drinks</h2><ul><li>Iced Tea <b>$3</b></li><li>Lemonade (large) $4.25<li>Sparkling Water<li>Root Beer ... $3.50</ul></body></html>""")
W("flat.html", """<html><body><h1>Salon Nine</h1><h2>Hair</h2><h4>Haircut</h4><p>30 min $25</p><h4>Color</h4><p>Includes toner</p><p>from $80</p><h4>Consultation</h4><p>15 minutes with a stylist</p>
<h2>Nails</h2><h4>Manicure</h4><p>$22</p><h4>Gel Set</h4><p>$38.00</p></body></html>""")
W("lines.html", """<html><body><h1>Dock Grill</h1><h2>Baskets</h2><p>Fish Basket - cod, slaw $14<br>Shrimp Basket $15.50<br>Wings 6 pc $8, 12 pc $15</p></body></html>""")
W("grid.html", """<html><body><h1>Odd Grid</h1><div><div><p>Ham Roll</p><p>Egg Roll</p><p>Tuna Roll</p><p>Beef Roll</p></div><div><p>$5</p><p>$6</p><p>$7</p><p>$8</p></div></div></body></html>""")
W("js.html", """<html><body><div id="app"></div><script src="/app.js"></script></body></html>""")
W("cards_v2.html", (D / "cards.html").read_text().replace("$9<", "$10<").replace("Sold out", "").replace('<div class="item"><h3>Bread Board</h3><p class="desc">Three breads, whipped butter</p></div>', "").replace("<h2>Mains</h2>", '<h2>Mains</h2><div class="item"><h3>Veggie Pot Pie</h3><span class="price">$16</span></div>').replace("Bowl</span> <span class=\"price\">$6.50", "Bowl</span> <span class=\"price\">$7"))
MENU = [("Small Plates", [("Corn Ribs", "Chili butter, lime", "$8"), ("Blistered Beans", "Garlic, sesame", "$7.50"), ("House Pickles", "Five kinds", None), ("Hummus", "Warm pita", "$9")]),
        ("Big Plates", [("Skirt Steak", "Charred scallion sauce", "$27"), ("Baked Ziti", "Three cheeses", "$17"), ("Roast Carrots", "Yogurt, dill", "$14.25"), ("Oysters", "Per half dozen", "MP")])]
def pdf(name, cols=2, gap=True):
    c = canvas.Canvas(str(D / name), pagesize=(612, 792), invariant=1); c.setFont("Helvetica-Bold", 22); c.drawCentredString(306, 740, "The Copper Table")
    for i, (s, items) in enumerate(MENU):
        x = 50 + (270 * i if cols == 2 else 0); y = 690 if cols == 2 else 690 - i * 250; r = x + (235 if cols == 2 else 500)
        c.setFont("Helvetica-Bold", 16); c.drawString(x, y, s); y -= 28
        for n, d, p in items:
            c.setFont("Helvetica-Bold", 11); c.drawString(x, y, n)
            if p: c.setFont("Helvetica", 11); c.drawRightString(r, y, p)
            c.setFont("Helvetica", 9); c.drawString(x, y - 13, d); y -= 38
    c.setFont("Helvetica", 9); c.drawCentredString(306, 60, "Split plate charge $3"); c.save()
pdf("two_column.pdf"); pdf("one_column.pdf", 1)
def F(s, b=False): return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if b else ''}.ttf", s)
im = Image.new("RGB", (1000, 1100), "#fbf7ee"); d = ImageDraw.Draw(im); d.text((500, 50), "Night Market", font=F(54, 1), fill="#222", anchor="mm"); y = 130
for s, items in [("Noodles", [("Sesame Noodles", "Cold, with cucumber", "$11"), ("Beef Broth Noodles", "Slow simmered", "$14.50"), ("Rice Noodles", "Peanut and lime", "$12.75")]), ("Sweets", [("Mango Pudding", "Coconut cream", "$6"), ("Fried Dough", "Cinnamon sugar", "$5.25")])]:
    d.text((80, y), s, font=F(42, 1), fill="#222"); y += 80
    for n, e, p in items: d.text((80, y), n, font=F(30), fill="#222"); d.text((920, y), p, font=F(30), fill="#222", anchor="ra"); d.text((80, y + 44), e, font=F(21), fill="#555"); y += 104
    y += 20
im.save(D / "photo.png")
