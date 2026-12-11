"""NLE solar report: one A4 page, built with reportlab (layout measured from the approved sample PDF)."""
import io
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .calc import MONTHS, indian
from .config import ASSETS, CHART_DIR

GREEN_D, GREEN, GREEN_B, GREEN_L = "#0B5D32", "#1B7A57", "#2BBE76", "#5FD39A"
INK, GREY, LINE = "#111111", "#6B7280", "#D9DDE1"

_FONTS = ASSETS / "fonts"
for _n, _f in (("NLE", "Carlito-Regular.ttf"), ("NLE-B", "Carlito-Bold.ttf"), ("NLE-I", "Carlito-Italic.ttf")):
    if _n not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(_n, str(_FONTS / _f)))
    font_manager.fontManager.addfont(str(_FONTS / _f))

W, H = 595.2756, 841.8898
S = W / 910.0                      # layout below is in "sample pixels" (910 px wide), y measured from the top
BODY_SHIFT = 55


def _c(hexs):
    from reportlab.lib.colors import HexColor
    return HexColor(hexs)


def make_chart(rec, path):
    """Per-company chart: monthly kWh = annual generation x month share (Excel: 381425 x 9.03% = 34,458)."""
    vals = [float(v) for v in rec["monthly"]]
    plt.rcParams["font.family"] = "Carlito"
    fig, ax = plt.subplots(figsize=(10.0, 2.15), dpi=300)
    top = max(vals) if max(vals) > 0 else 1
    bars = ax.bar(MONTHS, vals, width=0.62, color=GREEN, zorder=3)
    step = _nice_step(top)
    ax.set_ylim(0, step * (int(top / step) + 2))
    ax.set_yticks([i * step for i in range(int(ax.get_ylim()[1] / step) + 1)])
    ax.set_yticklabels([indian(t) for t in ax.get_yticks()], fontsize=8.5, color="#333")
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + step * 0.12, indian(round(v)), ha="center", va="bottom",
                fontsize=8.8, fontweight="bold", color=GREEN)
    ax.set_ylabel("kWh / month", fontsize=8.5, color=GREY, style="italic")
    ax.tick_params(axis="x", length=0, labelsize=9, colors="#222")
    ax.tick_params(axis="y", length=0)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#333")
    fig.subplots_adjust(left=0.085, right=0.995, top=0.97, bottom=0.14)
    fig.savefig(path, dpi=300, facecolor="white")
    plt.close(fig)
    return path


def _nice_step(top):
    for s in (1, 2, 2.5, 5):
        pass
    import math
    raw = top / 4.0
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _rounded_clip(c, x, y, w, h, r):
    p = c.beginPath(); p.roundRect(x, y, w, h, r); c.clipPath(p, stroke=0, fill=0)


def _cover(path, tw, th):
    """Crop an image to the target aspect (centre) so it fills the box."""
    im = Image.open(path).convert("RGB")
    ta = tw / th
    a = im.width / im.height
    if a > ta:
        nw = int(im.height * ta); x0 = (im.width - nw) // 2; im = im.crop((x0, 0, x0 + nw, im.height))
    else:
        nh = int(im.width / ta); y0 = (im.height - nh) // 2; im = im.crop((0, y0, im.width, y0 + nh))
    if im.width > 1600:
        im = im.resize((1600, int(1600 / ta)))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=90); buf.seek(0)
    return ImageReader(buf)


def build_report(rec, cfg, out_path):
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    from .calc import slugify
    chart_png = CHART_DIR / f"chart_{slugify(rec['company'])}.png"
    make_chart(rec, chart_png)

    c = canvas.Canvas(str(out_path), pagesize=(W, H))
    c.setTitle(f"Solar Potential Report – {rec['company']}")
    c.setAuthor(cfg.sender_name)

    def Y(y):
        # Keep the logo/title block fixed while moving the report body up.
        if y >= 220:
            y -= BODY_SHIFT
        return H - y * S

    def text(x, y, s, font="NLE", size=12, color=INK, align="l", spacing=0.0):
        c.setFillColor(_c(color)); c.setFont(font, size * S)
        x, y = x * S, Y(y)
        if spacing:
            w = pdfmetrics.stringWidth(s, font, size * S) + spacing * S * (len(s) - 1)
            x = x - w / 2 if align == "c" else (x - w if align == "r" else x)
            t = c.beginText(x, y); t.setFont(font, size * S); t.setCharSpace(spacing * S); t.textOut(s); t.setCharSpace(0); c.drawText(t)
        elif align == "c":
            c.drawCentredString(x, y, s)
        elif align == "r":
            c.drawRightString(x, y, s)
        else:
            c.drawString(x, y, s)

    def hline(x1, x2, y, color=LINE, w=1.0):
        c.setStrokeColor(_c(color)); c.setLineWidth(w * S); c.line(x1 * S, Y(y), x2 * S, Y(y))

    # ---------------- header
    logo = ASSETS / "logo.png"
    if logo.is_file():
        lw, lh = Image.open(logo).size
        h_ = 60.0; w_ = h_ * lw / lh
        c.drawImage(str(logo), 83 * S, Y(62 + h_), w_ * S, h_ * S, mask="auto")
    # ---------------- title
    text(298, 84, "Solar Potential Report for", size=25, color="#1a1a1a")
    name = rec["company"]; size = 30
    while pdfmetrics.stringWidth(name, "NLE-B", size * S) > (840 - 298) * S and size > 16:
        size -= 1
    text(298, 115, name, font="NLE-B", size=size, color=GREEN)
    sub_parts = [x for x in (rec["location"], rec["type"]) if x]
    sub = "  |  ".join(sub_parts)
    sub_size = 15
    available = (840 - 298) * S
    sub_width = pdfmetrics.stringWidth(sub, "NLE", sub_size * S) + 1.2 * (len(sub) - 1) * S
    if sub_width <= available:
        text(298, 141, sub, size=sub_size, color="#555555", spacing=1.2)
    else:
        for i, part in enumerate(sub_parts):
            part_size = 15
            while pdfmetrics.stringWidth(part, "NLE", part_size * S) > available and part_size > 9:
                part_size -= 1
            text(298, 141 + i * 19, part, size=part_size, color="#555555", spacing=1.2)

    # ---------------- section headers with brackets
    def section(x1, x2, label, y=270):
        mid = (x1 + x2) / 2
        w = pdfmetrics.stringWidth(label, "NLE-B", 11.5 * S) / S + 2.6 * (len(label) - 1)
        c.setStrokeColor(_c(GREEN)); c.setLineWidth(1.2 * S)
        for a, b in ((x1, mid - w / 2 - 14), (mid + w / 2 + 14, x2)):
            c.line(a * S, Y(y), b * S, Y(y))
        c.line(x1 * S, Y(y), x1 * S, Y(y - 7)); c.line(x2 * S, Y(y), x2 * S, Y(y - 7))
        text(mid, y + 4, label, font="NLE-B", size=11.5, color=GREEN, align="c", spacing=2.6)

    section(88, 440, "SITE LOCATION")
    section(485, 835, "YOUR SOLAR POTENTIAL")

    # ---------------- site image
    bx, by, bw, bh = 83, 295, 360, 401
    c.saveState()
    _rounded_clip(c, bx * S, Y(by + bh), bw * S, bh * S, 10 * S)
    if rec.get("site_image") and Path(str(rec["site_image"])).is_file():
        c.drawImage(_cover(rec["site_image"], bw, bh), bx * S, Y(by + bh), bw * S, bh * S)
    else:
        c.setFillColor(_c("#EEF2F0")); c.rect(bx * S, Y(by + bh), bw * S, bh * S, stroke=0, fill=1)
        text(bx + bw / 2, by + bh / 2, "Site image not provided", size=15, color=GREY, align="c")
    c.restoreState()
    c.setStrokeColor(_c(LINE)); c.setLineWidth(1 * S); c.roundRect(bx * S, Y(by + bh), bw * S, bh * S, 10 * S)

    # ---------------- solar potential circles
    pb = rec["payback"]
    items = [
        ("Solar Plant Capacity", indian(rec["capacity"]), "kW", "Potential", GREEN_D, "w"),
        ("Annual Generation", indian(round(rec["gen"])), "kWh", "per year", GREEN, "w"),
        ("Annual Return", "₹" + indian(round(rec["ret"])), "INR", "per year", GREEN, "w"),
        ("Payback Period", f"{pb:.2f}" if pb == pb else "-", "Years", "approx.", GREEN_B, "w"),
        ("CO₂ Offset", indian(round(rec["co2"])), "kg", "per year", GREEN_L, "w"),
        ("Trees Equivalent", indian(round(rec["trees"])), "Trees", "per year", None, "g"),
    ]
    for i, (label, val, unit, cap_, col, tc) in enumerate(items):
        cx = (570, 752)[i % 2]; row = i // 2
        y0 = (303, 436, 570)[row]; cy = y0 + 47
        text(cx, y0 + 2, label.replace("CO₂", "CO\u2082"), font="NLE-B", size=14, color="#111", align="c")
        r = 39
        if col:
            c.setFillColor(_c(col)); c.circle(cx * S, Y(cy), r * S, stroke=0, fill=1)
        else:
            c.setFillColor(_c("#FFFFFF")); c.setStrokeColor(_c(GREEN)); c.setLineWidth(1.6 * S)
            c.circle(cx * S, Y(cy), (r - 1) * S, stroke=1, fill=1)
        vs = 24
        while pdfmetrics.stringWidth(val, "NLE-B", vs * S) > 66 * S and vs > 10:
            vs -= 1
        fg = GREEN if tc == "g" else "#FFFFFF"
        text(cx, cy + 3, val, font="NLE-B", size=vs, color=fg, align="c")
        text(cx, cy + 20, unit, size=12, color=fg, align="c")
        text(cx, cy + 64, cap_, size=12.5, color="#666666", align="c")

    # ---------------- monthly chart
    text(83, 724, "MONTHLY SOLAR ENERGY GENERATION", font="NLE-B", size=11.5, color=GREEN, spacing=2.2)
    cw, ch = 757, 757 * 2.15 / 10.0
    c.drawImage(str(chart_png), 83 * S, Y(733 + ch), cw * S, ch * S)

    # ---------------- project table
    text(83, 914, "PROJECT DETAILS & KEY INFORMATION", font="NLE-B", size=11.5, color=GREEN, spacing=2.2)
    hline(83, 840, 927, "#222222", 1.6)
    heads = [("Approx. Electricity", "Tariff (INR/kWh)"), ("Solar Plant", "Capacity (kW)"),
             ("Annual Generation", "(Elec Units)"), ("Annual", "Return (INR)"),
             ("CO2 Offset", "(KG per Year)"), ("Number of", "Trees per Year"),
             ("Cost of Solar Plant", "(INR. Crore)"), ("Payback", "Period (Years)")]
    vals = [f"{rec['rate']:.2f}", indian(rec["capacity"]), indian(round(rec["gen"])), indian(round(rec["ret"])),
            indian(round(rec["co2"])), indian(round(rec["trees"])), f"{rec['cost']:.2f}",
            f"{pb:.2f}" if pb == pb else "-"]
    xs = [127, 213, 325, 425, 516, 606, 699, 788]
    for x, (h1, h2), v in zip(xs, heads, vals):
        text(x, 942, h1, size=11, color="#555", align="c"); text(x, 956, h2, size=11, color="#555", align="c")
        text(x, 997, v, font="NLE-B", size=15.5, color="#111", align="c")
    hline(83, 840, 1031, "#222222", 1.6)
    heads2 = ["Date", "Customer Name", "Link", "Location", "Type", "Total Area (sft)"]
    xs2 = [133, 251, 432, 600, 694, 790]
    link = rec["link"] or "-"
    cust = rec["company"]
    cs = 13
    while pdfmetrics.stringWidth(cust, "NLE-B", cs * S) > 150 * S and cs > 8:
        cs -= 1
    ls = 10
    while pdfmetrics.stringWidth(link, "NLE", ls * S) > 250 * S and ls > 6:
        ls -= 0.5
    for x, h in zip(xs2, heads2):
        text(x, 1050, h, size=11, color="#555", align="c")
    text(133, 1083, rec["date"], font="NLE-B", size=13, align="c")
    text(251, 1083, cust, font="NLE-B", size=cs, align="c")
    text(432, 1083, link, size=ls, color="#444", align="c")
    text(600, 1083, rec["location"] or "-", font="NLE-B", size=13, color=GREEN, align="c")
    text(694, 1083, rec["type"].upper(), font="NLE-B", size=13, color=GREEN, align="c")
    text(790, 1083, indian(round(rec["total_area"])), font="NLE-B", size=13, align="c")
    # ---------------- QR + contact
    hline(83, 840, 1119, "#222222", 1.6)
    qr = ASSETS / "qr.png"
    if qr.is_file():
        c.drawImage(str(qr), 83 * S, Y(1135 + 70), 70 * S, 70 * S)
    text(170, 1149, "Contact us for a personal consultation",
         font="NLE-B", size=14.5, color="#111")
    text(83, 1226, "CONTACT FOR MORE DETAILS", font="NLE-B", size=11.5, color=GREEN_B, spacing=1.5)
    text(285, 1226, cfg.contact_name, font="NLE-B", size=14, color="#111")
    text(445, 1226, cfg.contact_email, size=14, color="#333")
    text(840, 1226, cfg.contact_phone, size=14, color="#333", align="r")
    c.showPage(); c.save()
    return out_path
