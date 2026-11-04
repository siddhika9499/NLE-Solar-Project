"""PDF + chart rendering (ported 1:1 from the Colab notebook)."""
import io, math
from datetime import datetime
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image
import qrcode
import urllib.parse
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from .calc import MONTHS, IST, indian, fnum

ASSETS = Path(__file__).resolve().parent.parent / "assets"
_fd = Path(matplotlib.get_data_path()) / "fonts" / "ttf"      # DejaVu ships with matplotlib (has the Rupee sign)
for _n, _f in (("NLE", "DejaVuSans.ttf"), ("NLE-Bold", "DejaVuSans-Bold.ttf"), ("NLE-Italic", "DejaVuSans-Oblique.ttf")):
    try: pdfmetrics.getFont(_n)
    except KeyError: pdfmetrics.registerFont(TTFont(_n, str(_fd / _f)))

def make_chart(rec, out_png, cfg):
    vals = rec["months"]
    fig, ax = plt.subplots(figsize=(9.35, 2.9), dpi=300)
    fig.patch.set_alpha(0); ax.set_facecolor("none")
    bars = ax.bar([m[:3] for m in MONTHS], vals, color="#2A7BBE", width=0.58, zorder=3)
    ymax = max(4, 2 * math.ceil(max(vals) * 1.2 / 2))
    ax.set_ylim(0, ymax); ax.set_yticks(range(0, ymax + 1, 2))
    ax.grid(axis="y", color="#D5E0EC", lw=0.8, zorder=0)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + ymax * 0.015, f"{v:.2f}", ha="center",
                va="bottom", fontsize=10.5, color="#12295B")
    for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#9FB3C8")
    ax.tick_params(axis="both", length=0, labelsize=11, colors="#12295B")
    ax.set_ylabel(cfg.yaxis_label, fontsize=10.5, color="#12295B")
    fig.subplots_adjust(left=0.085, right=0.995, top=0.95, bottom=0.14)
    fig.savefig(out_png, transparent=True); plt.close(fig)


DW, DH = 1024, 1536
NAVY, HEAD, BAR = HexColor("#12295B"), HexColor("#0F4F82"), HexColor("#2A7BBE")
CARD, CARD_LN, MUTED, LINKC = HexColor("#E7F0FA"), HexColor("#CFE0F1"), HexColor("#3A5F8F"), HexColor("#1565C0")


def _logo_reader(cfg):
    return ImageReader(str(ASSETS / "logo.png"))

def load_site_image(path, box_w, box_h):
    """Cover-crop the satellite image to the report box, centred on the red map pin."""
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(int)
    mask = (a[..., 0] > 200) & (a[..., 1] < 90) & (a[..., 2] < 80) & (a[..., 0] - a[..., 1] > 130)
    ys, xs = np.nonzero(mask)
    px, py = (int(np.median(xs)), int(np.median(ys))) if len(xs) >= 30 else (im.width // 2, im.height // 2)
    t = box_w / box_h
    if im.width / im.height > t: ch = im.height; cw = int(round(ch * t))
    else: cw = im.width; ch = int(round(cw / t))
    cx = px + 0.12 * cw                                   # nudge right so the map label stays visible
    left = int(min(max(cx - cw / 2, 0), im.width - cw)); top = int(min(max(py - ch / 2, 0), im.height - ch))
    crop = im.crop((left, top, left + cw, top + ch))
    if crop.width > 1000: crop = crop.resize((1000, int(1000 / t)), Image.LANCZOS)
    buf = io.BytesIO(); crop.save(buf, "JPEG", quality=90); buf.seek(0)
    return ImageReader(buf)

def make_qr(rec, cfg):
    data = cfg.qr_target_template.format(contact_email=cfg.contact_email, company=urllib.parse.quote(rec["company"]))
    img = qrcode.make(data, border=1).convert("RGB")
    buf = io.BytesIO(); img.save(buf, "PNG"); buf.seek(0)
    return ImageReader(buf)

def draw_report(rec, chart_png, out_path, cfg):
    pw, ph = (A4 if cfg.page_size.upper() == "A4" else (210 * 2.8346, 315 * 2.8346))
    c = rl_canvas.Canvas(str(out_path), pagesize=(pw, ph))
    c.setTitle(f"Solar Potential Report - {rec['company']}"); c.setAuthor("Northern Light Energy")
    s = min(pw / DW, ph / DH); ox, oy = (pw - DW * s) / 2, (ph - DH * s) / 2
    # page background (full page, so side margins match)
    c.saveState(); p = c.beginPath(); p.rect(0, 0, pw, ph); c.clipPath(p, stroke=0, fill=0)
    c.linearGradient(0, ph, 0, 0, (HexColor("#FFFFFF"), HexColor("#E9F2FB")), extend=True); c.restoreState()
    c.saveState(); c.translate(ox, oy); c.scale(s, s)
    Y = lambda y: DH - y

    def txt(x, y, t, font="NLE", size=14, color=NAVY, align="l"):
        c.setFont(font, size); c.setFillColor(color)
        {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[align](x, Y(y), t)
    def width(t, font, size, cs=0): return pdfmetrics.stringWidth(t, font, size) + cs * len(t)
    def fit(t, font, size, maxw, mn=7):
        while size > mn and width(t, font, size) > maxw: size -= 0.5
        return size
    def wrap(t, font, size, maxw, maxlines, mn=8):
        sz = size
        while True:
            lines, cur = [], ""
            for w in t.split():
                trial = (cur + " " + w).strip()
                if width(trial, font, sz) <= maxw or not cur: cur = trial
                else: lines.append(cur); cur = w
            lines.append(cur)
            if (len(lines) <= maxlines and all(width(l, font, sz) <= maxw for l in lines)) or sz <= mn:
                if len(lines) > maxlines: lines = lines[:maxlines]; lines[-1] = lines[-1][:-1] + "…"
                return lines, sz
            sz -= 0.5
    def rrect(x, y, w, h, r=10, fill=None, stroke=None, lw=1):
        if fill: c.setFillColor(fill)
        if stroke: c.setStrokeColor(stroke); c.setLineWidth(lw)
        c.roundRect(x, Y(y + h), w, h, r, stroke=1 if stroke else 0, fill=1 if fill else 0)
    def rect(x, y, w, h, fill): c.setFillColor(fill); c.rect(x, Y(y + h), w, h, stroke=0, fill=1)
    def line(x1, y1, x2, y2, color=CARD_LN, lw=1): c.setStrokeColor(color); c.setLineWidth(lw); c.line(x1, Y(y1), x2, Y(y2))
    def poly(pts, fill=None, stroke=None, lw=1.5):
        pth = c.beginPath(); pth.moveTo(pts[0][0], Y(pts[0][1]))
        for px_, py_ in pts[1:]: pth.lineTo(px_, Y(py_))
        pth.close()
        if fill: c.setFillColor(fill)
        if stroke: c.setStrokeColor(stroke); c.setLineWidth(lw)
        c.drawPath(pth, stroke=1 if stroke else 0, fill=1 if fill else 0)
    def circle(x, y, r, fill=None, stroke=None, lw=1.5):
        if fill: c.setFillColor(fill)
        if stroke: c.setStrokeColor(stroke); c.setLineWidth(lw)
        c.circle(x, Y(y), r, stroke=1 if stroke else 0, fill=1 if fill else 0)
    def link(x, y, w, h, url):
        if url: c.linkURL(url, (x, Y(y + h), x + w, Y(y)), relative=1, thickness=0)

    # ---------------- header ----------------
    c.drawImage(_logo_reader(cfg), 24, Y(28 + 91), 100, 91, mask="auto")
    line(143, 36, 143, 120, HexColor("#A9BDD6"), 1.5)
    for t, base in (("NORTHERN LIGHT", 62), ("ENERGY", 95)):
        sz = 30
        while width(t, "NLE", sz, sz * 0.12) > 322 and sz > 12: sz -= 0.5
        c.saveState(); c.setFillColor(NAVY)
        tx = c.beginText(166, Y(base)); tx.setFont("NLE", sz); tx.setCharSpace(sz * 0.12); tx.textOut(t); c.drawText(tx); c.restoreState()
    tg = "CLEAN ENERGY   |   BRIGHTER TOMORROW"; sz = 12.5
    while width(tg, "NLE", sz, 1.2) > 322 and sz > 8: sz -= 0.25
    c.saveState(); tx = c.beginText(167, Y(117)); tx.setFont("NLE", sz); tx.setFillColor(MUTED); tx.setCharSpace(1.2); tx.textOut(tg); c.drawText(tx); c.restoreState()
    t = "Solar Potential Report"; txt(1000, 70, t, "NLE-Bold", fit(t, "NLE-Bold", 36, 520), NAVY, "r")
    t = f"For {rec['company']}"; txt(1000, 104, t, "NLE", fit(t, "NLE", 22, 520, 11), NAVY, "r")
    line(32, 143, 993, 143, HexColor("#5C8DB8"), 1)

    # ---------------- site image + location card ----------------
    rrect(32, 535, 474, 96, 10, CARD, CARD_LN)
    bx, by, bw, bh = 32, 185, 474, 366
    if rec["site_image"]:
        c.saveState(); p = c.beginPath(); p.roundRect(bx, Y(by + bh), bw, bh, 10); c.clipPath(p, stroke=0, fill=0)
        c.drawImage(load_site_image(rec["site_image"], bw, bh), bx, Y(by + bh), bw, bh); c.restoreState()
        rrect(bx, by, bw, bh, 10, None, CARD_LN, 1)
    else:
        rrect(bx, by, bw, bh, 10, HexColor("#DCE8F4"), CARD_LN)
        txt(bx + bw / 2, by + bh / 2, "Site image not available", "NLE", 18, MUTED, "c")
    poly([(62, 566), (74, 566), (68, 586)], fill=NAVY); circle(68, 568, 8, fill=NAVY); circle(68, 568, 3, fill=white)
    loc = f"{rec['company']}  |  {rec['location']}" if rec["location"] else rec["company"]
    txt(86, 584, loc, "NLE", fit(loc, "NLE", 16, 405, 9), NAVY)
    if rec["link"]:
        sz = fit(rec["link"], "NLE", 15.5, 405, 8)
        circle(68, 610, 7, fill=HexColor("#EA4335")); circle(68, 610, 2.5, fill=white)
        txt(86, 615, rec["link"], "NLE", sz, LINKC)
        c.setStrokeColor(LINKC); c.setLineWidth(0.8); c.line(86, Y(618), 86 + width(rec["link"], "NLE", sz), Y(618))
        link(86, 600, width(rec["link"], "NLE", sz), 20, rec["link"])

    # ---------------- KPI cards ----------------
    def icon(kind, cx, cy):
        circle(cx, cy, 22, fill=white, stroke=NAVY, lw=2)
        if kind == "solar":
            poly([(cx-12, cy-9), (cx+12, cy-9), (cx+15, cy+5), (cx-15, cy+5)], None, NAVY, 1.6)
            line(cx-4, cy-9, cx-5, cy+5, NAVY, 1.2); line(cx+4, cy-9, cx+5, cy+5, NAVY, 1.2); line(cx-13.5, cy-2, cx+13.5, cy-2, NAVY, 1.2)
            line(cx, cy+5, cx, cy+11, NAVY, 1.6); line(cx-7, cy+11, cx+7, cy+11, NAVY, 1.6)
        elif kind == "bolt":
            poly([(cx+3, cy-15), (cx-8, cy+3), (cx-1, cy+3), (cx-4, cy+15), (cx+8, cy-4), (cx+1, cy-4)], NAVY)
        elif kind == "rupee":
            txt(cx, cy + 10, "₹", "NLE-Bold", 28, NAVY, "c")
        elif kind == "co2":
            for dx, dy, r in ((-8, 2, 7), (0, -4, 9), (9, 2, 7)): circle(cx+dx, cy+dy, r, fill=NAVY)
            rect(cx-8, cy+2, 17, 8, NAVY); txt(cx, cy+8, "CO₂", "NLE-Bold", 8.5, white, "c")
        elif kind == "tree":
            poly([(cx, cy-16), (cx-9, cy-4), (cx+9, cy-4)], NAVY); poly([(cx, cy-9), (cx-11, cy+4), (cx+11, cy+4)], NAVY)
            poly([(cx, cy-2), (cx-13, cy+10), (cx+13, cy+10)], NAVY); rect(cx-2, cy+10, 4, 5, NAVY)
        elif kind == "clock":
            circle(cx, cy, 14, None, NAVY, 2); line(cx, cy, cx, cy-9, NAVY, 2); line(cx, cy, cx+7, cy+3, NAVY, 2)

    cards = [
        ("solar", "Solar Plant Capacity", "", fnum(rec["capacity"]), "kW", "(Recommended)"),
        ("bolt", "Annual Generation", "", fnum(rec["gen"]), "kWh", "(Elec Units / Year)"),
        ("rupee", "Annual Return", "₹ ", fnum(rec["ret"]), "", "(INR / Year)"),
        ("co2", "CO₂ Offset", "", fnum(rec["co2"]), "kg", "(Per Year)"),
        ("tree", "Trees Equivalent", "", fnum(rec["trees"]), "", "(Per Year)"),
        ("clock", "Payback Period", "", f"{rec['payback']:.2f}", "Years", "(Approx.)")]
    xs, ws, ys = (532, 774), (225, 220), (181, 335, 490)
    for i, (ic, title, pre, val, unit, sub) in enumerate(cards):
        x, w, y = xs[i % 2], ws[i % 2], ys[i // 2]
        rrect(x, y, w, 136, 10, CARD, CARD_LN)
        icon(ic, x + 38, y + 36)
        txt(x + 70, y + 42, title, "NLE-Bold", fit(title, "NLE-Bold", 15, w - 78), NAVY)
        main = pre + val; sz = 32
        while sz > 12 and width(main, "NLE-Bold", sz) + (width(" " + unit, "NLE-Bold", sz * 0.62) if unit else 0) > w - 30: sz -= 0.5
        txt(x + 18, y + 92, main, "NLE-Bold", sz, NAVY)
        if unit: txt(x + 18 + width(main, "NLE-Bold", sz), y + 92, " " + unit, "NLE-Bold", sz * 0.62, NAVY)
        txt(x + 18, y + 121, sub, "NLE", 15, MUTED)

    # ---------------- chart panel ----------------
    rrect(33, 665, 960, 350, 10, HexColor("#FBFDFF"), CARD_LN)
    txt(52, 703, "Monthly Solar Energy Generation", "NLE-Bold", 27, NAVY)
    c.drawImage(str(chart_png), 45, Y(715 + 290), 935, 290, mask="auto")

    # ---------------- key information tables ----------------
    txt(32, 1072, "Project Details & Key Information", "NLE-Bold", 27, NAVY)
    def table(y, hh, rh, edges, heads, vals, hsize, vsize, custom=None):
        x0, x1 = edges[0], edges[-1]
        c.saveState(); p = c.beginPath(); p.roundRect(x0, Y(y + hh + rh), x1 - x0, hh + rh, 8); c.clipPath(p, stroke=0, fill=0)
        rect(x0, y, x1 - x0, hh, HEAD); rect(x0, y + hh, x1 - x0, rh, white); c.restoreState()
        for i in range(len(edges) - 1):
            xa, xb = edges[i], edges[i + 1]; cw = xb - xa - 12
            lines = heads[i]; lh = hsize + 4; top = y + hh / 2 - (len(lines) - 1) * lh / 2 + hsize * 0.35
            sz = min(fit(l, "NLE-Bold", hsize, cw, 6) for l in lines)
            for j, l in enumerate(lines): txt((xa + xb) / 2, top + j * lh, l, "NLE-Bold", sz, white, "c")
            if i: line(xa, y + 8, xa, y + hh - 8, HexColor("#5C8DB8"), 1); line(xa, y + hh, xa, y + hh + rh, CARD_LN, 1)
            if custom and i in custom: custom[i](xa, xb, y + hh, rh)
            else:
                v = vals[i]; txt((xa + xb) / 2, y + hh + rh / 2 + vsize * 0.35, v, "NLE-Bold", fit(v, "NLE-Bold", vsize, cw, 8), NAVY, "c")
        rrect(x0, y, x1 - x0, hh + rh, 8, None, CARD_LN, 1.2)
    table(1098, 77, 62, [32, 150, 273, 419, 548, 665, 783, 892, 993],
          [["Est. Utility", "Rate", "(INR./kWh)"], ["Solar Plant", "Capacity", "(kW)"], ["Annual", "Generation", "(Elec Units)"],
           ["Annual", "Return", "(INR)"], ["CO₂ Offset", "(KG PER YEAR)"], ["Number of Trees", "per Year"],
           ["Cost of Solar", "Plant", "(INR. Crore)"], ["Payback", "Period", "(Years)"]],
          [f"{rec['rate']:.2f}" if rec["rate"] == rec["rate"] else "-", fnum(rec["capacity"]), fnum(rec["gen"]), fnum(rec["ret"]),
           fnum(rec["co2"]), fnum(rec["trees"]), f"{rec['cost']:.2f}", f"{rec['payback']:.2f}"], 14.5, 19)

    def v_company(xa, xb, y0, rh):
        lines, sz = wrap(rec["company"], "NLE", 13.5, xb - xa - 14, 2)
        top = y0 + rh / 2 - (len(lines) - 1) * (sz + 3) / 2 + sz * 0.35
        for j, l in enumerate(lines): txt((xa + xb) / 2, top + j * (sz + 3), l, "NLE", sz, NAVY, "c")
    def v_link(xa, xb, y0, rh):
        if not rec["link"]: txt((xa + xb) / 2, y0 + rh / 2 + 4, "-", "NLE", 14, NAVY, "c"); return
        sz = fit(rec["link"], "NLE", 10.5, xb - xa - 36, 6); tw = width(rec["link"], "NLE", sz)
        circle(xa + 14, y0 + rh / 2, 5, fill=NAVY)
        txt(xa + 26, y0 + rh / 2 + sz * 0.35, rec["link"], "NLE", sz, LINKC)
        link(xa + 26, y0 + rh / 2 - 8, tw, 16, rec["link"])
    a = [("-" if v <= 0 else indian(round(v))) for v in rec["area"]]
    table(1254, 50, 59, [32, 131, 263, 465, 594, 702, 787, 914, 993],
          [["DATE"], ["CUSTOMER NAME"], ["LINK"], ["LOCATION"], ["TYPE"], ["AREA 1", "(sft)"],
           ["AREA 2 – IF NORTH", "SLOPE CONSIDER 50%", "AREA ONLY (sft)"], ["AREA 3", "(sft)"]],
          [datetime.now(IST).strftime("%d/%m/%Y"), "", "", rec["location"] or "-", (rec["type"] or "-").upper(), a[0], a[1], a[2]],
          11, 14, custom={1: v_company, 2: v_link})
    # (table() prints plain values in bold; re-draw non-custom cells in regular weight is unnecessary)

    # ---------------- footer ----------------
    line(32, 1385, 993, 1385, HexColor("#9FB8D2"), 1)
    c.drawImage(make_qr(rec, cfg), 32, Y(1398 + 84), 84, 84)
    for j, l in enumerate(("Scan to share", "electricity bills or", "details")): txt(128, 1424 + j * 20, l, "NLE-Bold", 13, NAVY)
    line(260, 1400, 260, 1480, HexColor("#9FB8D2"), 1)
    txt(291, 1420, "For More Information & Support", "NLE-Bold", 15.5, NAVY)
    items = [("person", cfg.contact_name), ("phone", cfg.contact_phone), ("mail", cfg.contact_email)]
    sz = 14
    while sz > 10 and sum(18 + 8 + width(t, "NLE", sz) for _, t in items) + 2 * 34 > 455: sz -= 0.5
    cx = 291
    for k, (kind, t) in enumerate(items):
        iy = 1452
        if kind == "person": circle(cx + 7, iy - 5, 4.5, fill=NAVY); c.saveState(); c.setFillColor(NAVY); c.ellipse(cx, Y(iy+10), cx+14, Y(iy+1), stroke=0, fill=1); c.restoreState()
        elif kind == "phone": rrect(cx + 2, iy - 11, 10, 18, 2, None, NAVY, 1.6)
        else: rrect(cx, iy - 9, 16, 12, 1.5, None, NAVY, 1.6); line(cx, iy - 9, cx + 8, iy - 2, NAVY, 1.2); line(cx + 16, iy - 9, cx + 8, iy - 2, NAVY, 1.2)
        txt(cx + 26, iy + 1, t, "NLE", sz, NAVY)
        cx += 26 + width(t, "NLE", sz) + 17
        if k < 2: line(cx, 1436, cx, 1458, HexColor("#9FB8D2"), 1); cx += 17
    txt(993, 1423, "Let’s build a sustainable", "NLE-Italic", 16, NAVY, "r")
    txt(993, 1446, "future together.", "NLE-Italic", 16, NAVY, "r")
    txt(993, 1470, "– Northern Light Energy", "NLE", 12, MUTED, "r")

    # ---------------- bottom wave ----------------
    def wave(col, p0, c1, c2, p1, base):
        pth = c.beginPath(); pth.moveTo(p0[0], Y(p0[1])); pth.curveTo(c1[0], Y(c1[1]), c2[0], Y(c2[1]), p1[0], Y(p1[1]))
        pth.lineTo(p1[0], Y(base)); pth.lineTo(p0[0], Y(base)); pth.close(); c.setFillColor(col); c.drawPath(pth, stroke=0, fill=1)
    wave(HexColor("#7DBE3F"), (-90, 1520), (300, 1470), (700, 1500), (1114, 1470), 1536)
    wave(HexColor("#2FA6A0"), (-90, 1524), (300, 1482), (700, 1512), (1114, 1484), 1536)
    wave(HexColor("#1B4A87"), (-90, 1530), (300, 1498), (700, 1524), (1114, 1504), 1536)
    c.restoreState(); c.showPage(); c.save()

