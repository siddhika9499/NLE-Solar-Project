"""Excel reading, validation and the solar formulas."""
import io, math, re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
INDUSTRY_TYPES = ["Industrial", "Commercial", "Institution", "Hospital", "School / College", "Residential", "Warehouse", "Other"]
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
NAN = float("nan")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def clean(x):
    if x is None:
        return ""
    if isinstance(x, float) and math.isnan(x):
        return ""
    return str(x).strip()


def slugify(s):
    s = re.sub(r"[^A-Za-z0-9]+", "_", clean(s)).strip("_")
    return s or "company"


def indian(n, decimals=0):
    """12345678 -> 1,23,45,678 (lakh / crore grouping)."""
    if n is None or n != n:
        return "-"
    neg = n < 0
    n = abs(n)
    s = f"{n:.{decimals}f}"
    ip, _, dp = s.partition(".")
    if len(ip) > 3:
        head, tail = ip[:-3], ip[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head:
            parts.insert(0, head)
        ip = ",".join(parts + [tail])
    return ("-" if neg else "") + ip + ("." + dp if dp else "")


def fnum(v):
    return "-" if v is None or v != v else indian(round(v))


def fmt_cost(v):
    return "-" if v is None or v != v else f"₹{v:.2f} Cr"


def _isnan(v):
    return v is None or v != v


def split_emails(raw):
    good, bad = [], []
    for e in re.split(r"[;,\s]+", clean(raw)):
        if not e:
            continue
        (good if EMAIL_RE.match(e) else bad).append(e)
    return good, bad


def monthly_values(annual_kwh, shares):
    """Monthly kWh = annual x month share (Excel: 381425 x 9.03% = 34458)."""
    tot = float(sum(shares)) or 1.0
    return [annual_kwh * float(s) / tot for s in shares]


def make_record(company, location, type_, link, area, rate, months, provided, emails_raw, site_image, cfg,
                excel_row=None, tilt=None):
    """Build one report record. `months` = 12 monthly shares (%). Returns (record, errors)."""
    errs, warns, derived = [], [], []
    a = [float(x) if not _isnan(x) else 0.0 for x in (list(area) + [0, 0, 0])[:3]]
    tilt = clean(tilt).title()
    if tilt and tilt not in {"South", "North", "East", "West"}:
        errs.append("Tilt must be South, North, East, or West")
    if tilt and not any(a[1:]):
        total_area = a[0] * (0.5 if tilt == "North" else 1.0)
    else:
        total_area = a[0] + 0.5 * a[1] + a[2]
    p = provided or {}

    cap = p.get("cap", NAN)
    if _isnan(cap):
        if total_area <= 0:
            errs.append("No rooftop area or capacity given")
            cap = NAN
        else:
            cap = math.ceil(cfg.usable_area_factor * total_area / cfg.sqft_per_kw - 1e-9)
            derived.append("capacity")
    gen = p.get("gen", NAN)
    if _isnan(gen) and not _isnan(cap):
        gen = round(cap * cfg.yield_kwh_per_kw_day * 365); derived.append("generation")
    ret = p.get("ret", NAN)
    if _isnan(ret) and not _isnan(gen):
        ret = round(gen * rate); derived.append("annual return")
    co2 = p.get("co2", NAN)
    if _isnan(co2) and not _isnan(gen):
        co2 = round(gen * cfg.co2_kg_per_kwh); derived.append("CO2")
    trees = p.get("trees", NAN)
    if _isnan(trees) and not _isnan(gen):
        trees = round(gen / cfg.kwh_per_tree); derived.append("trees")
    cost = p.get("cost", NAN)
    if _isnan(cost) and not _isnan(cap):
        cost = cap * cfg.cost_per_kw_inr / 1e7; derived.append("cost")
    pb = p.get("pb", NAN)
    if _isnan(pb) and not _isnan(cost) and not _isnan(ret) and ret > 0:
        pb = cost * 1e7 / ret; derived.append("payback")

    shares = [float(x) for x in months] if months and len(months) == 12 else list(cfg.monthly_share_pct)
    monthly = monthly_values(gen if not _isnan(gen) else 0.0, shares)

    good, bad = split_emails(emails_raw)
    if good:
        status = "ok"
    elif bad:
        status = "invalid"; warns.append("Email address looks invalid: " + ", ".join(bad))
    else:
        status = "missing"
    loc = clean(location)
    map_link = clean(link)
    if loc and not map_link:
        map_link = f"https://maps.google.com/?q={quote(loc)}"
    if not loc:
        errs.append("Location name is required")
    comp = clean(company)
    rec = dict(
        company=comp, location=loc, type=clean(type_) or "Industrial", link=map_link, areas=a, tilt=tilt,
        total_area=total_area, rate=float(rate), capacity=cap, gen=gen, ret=ret, co2=co2, trees=trees,
        cost=cost, payback=pb, shares=shares, monthly=monthly, derived=derived, warnings=warns,
        emails=good, email_status=status, site_image=site_image if site_image else None,
        excel_row=excel_row, date=datetime.now(IST).strftime("%d/%m/%Y"),
        dedupe_key=slugify(comp).lower() + "|" + ",".join(sorted(e.lower() for e in good)),
    )
    return rec, errs


# ------------------------------------------------------------------ bulk Excel
_ALIASES = {
    "company": ["company", "companyname", "customer", "customername", "name", "client"],
    "link": ["link", "googlemapslink", "maplink", "maps", "googlemaps", "location link"],
    "location": ["location", "locality", "locationname", "place"],
    "type": ["type", "industrytype", "industry", "category"],
    "area1": ["area1", "area1sqft", "rooftoparea", "rooftopareasqft", "totalarea", "totalareasft", "areasqft", "areasft", "area"],
    "area2": ["area2", "area2sqft", "area2northslope"],
    "area3": ["area3", "area3sqft"],
    "tilt": ["tilt", "rooftoptilt", "direction"],
    "email": ["email", "emails", "clientemail", "emailid", "mail"],
    "image": ["image", "imagefile", "screenshot", "photo"],
    "cap": ["capacity", "capacitykw", "solarplantcapacity", "solarplantcapacitykw"],
    "gen": ["annualgeneration", "generation", "annualgenerationkwh"],
    "ret": ["annualreturn", "annualreturninr", "return"],
    "cost": ["cost", "costcrore", "costofsolarplant"],
    "rate": ["rate", "utilityrate", "tariff"],
}


def _norm(h):
    return re.sub(r"[^a-z0-9]", "", str(h).lower())


def _map_columns(df):
    norm = {_norm(c): c for c in df.columns}
    out = {}
    for key, names in _ALIASES.items():
        for n in names:
            n = _norm(n)
            if n in norm and norm[n] not in out.values():
                out[key] = norm[n]; break
    return out


def _num(v):
    v = clean(v).replace(",", "")
    try:
        return float(v) if v else NAN
    except ValueError:
        return NAN


def _find_image(images_dir, row, name, slug, explicit):
    if not images_dir or not Path(images_dir).is_dir():
        return None
    files = {p.stem.lower(): p for p in Path(images_dir).rglob("*") if p.suffix.lower() in IMAGE_EXTS}
    full = {p.name.lower(): p for p in files.values()}
    if explicit and explicit.lower() in full:
        return full[explicit.lower()]
    if explicit and Path(explicit).stem.lower() in files:
        return files[Path(explicit).stem.lower()]
    for key in (str(row), slug.lower(), clean(name).lower()):
        if key in files:
            return files[key]
    return None


def prepare_records(xlsx_path, images_dir, cfg):
    df = pd.read_excel(xlsx_path, dtype=object)
    df = df.dropna(how="all")
    cm = _map_columns(df)
    gwarn = []
    if "company" not in cm:
        raise ValueError("Excel needs a company-name column (e.g. 'Customer Name').")
    if not any(k in cm for k in ("area1", "cap")):
        gwarn.append("No rooftop-area column found – capacity can't be calculated.")
    records, skipped, blank = [], [], 0
    for idx, row in df.iterrows():
        excel_row = int(idx) + 2
        g = lambda k: row[cm[k]] if k in cm else None
        company = clean(g("company"))
        if not company:
            blank += 1; continue
        rate = _num(g("rate")); rate = cfg.default_rate if rate != rate else rate
        pv = dict(cap=_num(g("cap")), gen=_num(g("gen")), ret=_num(g("ret")), co2=NAN, trees=NAN,
                  cost=_num(g("cost")), pb=NAN)
        img = _find_image(images_dir, excel_row, company, slugify(company), clean(g("image")))
        rec, errs = make_record(company, clean(g("location")), clean(g("type")) or "Industrial", clean(g("link")),
                                [_num(g("area1")), _num(g("area2")), _num(g("area3"))], rate,
                                list(cfg.monthly_share_pct), pv, clean(g("email")), img, cfg, excel_row,
                                tilt=clean(g("tilt")) or None)
        if errs:
            skipped.append(dict(excel_row=excel_row, company=company, reason="; ".join(errs))); continue
        records.append(rec)
    return records, skipped, gwarn, blank


def excel_template_bytes(cfg):
    cols = ["Customer Name", "Link", "Location", "Type", "Rooftop Area (sq ft)", "Tilt", "Email", "Image"]
    ex = ["ABC Suppliers", "https://maps.app.goo.gl/xxxx", "Pune Station", "Industrial", 23999, "South",
          "name@company.com", "2.png"]
    buf = io.BytesIO()
    pd.DataFrame([ex], columns=cols).to_excel(buf, index=False)
    return buf.getvalue()
