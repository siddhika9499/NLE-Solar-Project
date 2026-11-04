"""Calculations, Excel validation and record building (ported from the notebook)."""
import math, re, unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
INDUSTRY_TYPES = ["INDUSTRY", "COMMERCIAL", "WAREHOUSE", "EDUCATION", "HOSPITAL", "RESIDENTIAL", "OTHER"]
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")

def num(v):
    """Any cell -> float, NaN when empty/unparseable."""
    if v is None: return float("nan")
    if isinstance(v, (int, float, np.integer, np.floating)): return float(v)
    s = re.sub(r"[₹,\s]", "", str(v))
    try: return float(s)
    except ValueError: return float("nan")

def clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)): return ""
    return re.sub(r"\s+", " ", str(v)).strip()

def indian(n, decimals=0):
    """Indian digit grouping: 4400000 -> 44,00,000"""
    n = float(n); neg = n < 0; n = abs(n)
    ip, _, fp = f"{n:.{decimals}f}".partition(".")
    if len(ip) > 3:
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", ip[:-3])
        ip = head + "," + ip[-3:]
    return ("-" if neg else "") + ip + ("." + fp if fp else "")

def fnum(x, decimals=0):
    if x != x: return "-"
    if decimals == 0 and abs(x - round(x)) > 1e-9: decimals = 1
    return indian(x, decimals)

def xl_ceil(x, step=1): return math.ceil(round(x / step, 9)) * step            # Excel ROUNDUP
def xl_round(x, step=1): return math.floor(x / step + 0.5) * step              # Excel ROUND (half up)

def fmt_cost(cost_cr):
    return f"₹{cost_cr:.2f} crore" if cost_cr >= 1 else f"₹{cost_cr*100:.1f} lakh"

def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return (re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_") or "company")[:80]

def norm_header(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower().replace("₂", "2")).strip()



def parse_emails(raw):
    parts = [p for p in re.split(r"[;,\s]+", clean(raw)) if p]
    return [p for p in parts if EMAIL_RE.match(p)], [p for p in parts if not EMAIL_RE.match(p)]


# =============================================================================
# Metric derivation - one function used by BOTH the manual form and the Excel pipeline.
# Values that are provided are never overwritten; only empty ones are calculated.
# =============================================================================
def derive_metrics(area, rate, provided, cfg):
    """provided: dict with keys cap, gen, ret, co2, trees, cost, pb (NaN = empty).
    Returns (values, derived_names, errors, warnings)."""
    nan = float("nan")
    cap, gen, ret = (provided.get(k, nan) for k in ("cap", "gen", "ret"))
    co2, trees, cost, pb = (provided.get(k, nan) for k in ("co2", "trees", "cost", "pb"))
    given = {k for k, v in provided.items() if v == v}
    rate = nan if (rate != rate or rate <= 0) else rate
    derived, errors, warns = [], [], []
    if cap != cap:
        if sum(area) > 0:
            cap = xl_ceil(cfg.usable_area_factor * sum(area) / cfg.sqft_per_kw); derived.append("capacity")
        else: errors.append("Plant capacity missing and no rooftop area to calculate it")
    if gen != gen and cap == cap: gen = xl_ceil(cap * cfg.yield_kwh_per_kw_day * 365, 1000); derived.append("generation")
    if ret != ret and gen == gen:
        if rate == rate: ret = xl_ceil(gen * rate, 1000); derived.append("annual return")
        else: errors.append("Annual return missing and no tariff to calculate it")
    if co2 != co2 and gen == gen: co2 = xl_round(gen * cfg.co2_kg_per_kwh, 100); derived.append("CO2")
    if trees != trees and gen == gen: trees = xl_round(gen * cfg.trees_per_kwh, 100); derived.append("trees")
    if cost != cost and cap == cap: cost = cap * cfg.cost_per_kw_inr / 1e7; derived.append("cost")
    if pb != pb and cost == cost and ret == ret and ret > 0: pb = cost / (ret / 1e7); derived.append("payback")
    if rate != rate: warns.append("Tariff missing - shown as '-'")
    if {"cap", "gen"} <= given and abs(gen - cap * cfg.yield_kwh_per_kw_day * 365) > max(0.02 * gen, 1000):
        warns.append("Provided generation differs >2% from capacity x yield x 365")
    if {"gen", "ret"} <= given and rate == rate and abs(ret - gen * rate) > max(0.02 * ret, 1000):
        warns.append("Provided annual return differs >2% from generation x tariff")
    if {"cost", "ret", "pb"} <= given and ret > 0 and abs(pb - cost / (ret / 1e7)) > 0.05:
        warns.append("Provided payback differs from cost / return")
    vals = dict(rate=rate, capacity=cap, gen=gen, ret=ret, co2=co2, trees=trees, cost=cost, payback=pb)
    return vals, derived, errors, warns


def make_record(*, company, location, type_, link, area, rate, months, provided, emails_raw, site_image,
                cfg, excel_row="", extra_warns=()):
    """Builds a report record. Returns (record_or_None, errors)."""
    errors, warns = [], list(extra_warns)
    if not company: errors.append("Missing customer name")
    months = [num(m) for m in months]
    miss = [MONTHS[i][:3] for i, m in enumerate(months) if math.isnan(m)]
    if miss: errors.append("Missing monthly value(s): " + ", ".join(miss))
    elif min(months) < 0: errors.append("Negative monthly value")
    elif max(months) > 12: warns.append("Monthly value above 12 - please check units")
    vals, derived, e2, w2 = derive_metrics(area, num(rate), provided, cfg)
    errors += e2; warns += w2
    good, bad = parse_emails(emails_raw)
    email_status = "ok" if good else ("missing" if not clean(emails_raw) else "invalid")
    if good and bad: warns.append("Ignored invalid address(es): " + ", ".join(bad))
    if errors: return None, errors
    link = clean(link)
    rec = dict(excel_row=excel_row, company=company, location=clean(location), type=clean(type_),
               link=link if link.lower().startswith("http") else "", months=months, area=list(area),
               emails=good, email_status=email_status, derived=derived, warnings=warns,
               site_image=Path(site_image) if site_image else None,
               dedupe_key=(",".join(sorted(e.lower() for e in good)) + "|" + company.lower()), **vals)
    return rec, []


# =============================================================================
# Excel (bulk) loading - columns are detected by header name
# =============================================================================
def map_columns(df):
    nh = {c: norm_header(c) for c in df.columns}
    def find(*patterns):
        for p in patterns:
            for c, h in nh.items():
                if re.search(p, h): return c
        return None
    cols = {
        "name": find(r"^customer name", r"^company", r"^customer"),
        "email": find(r"^e ?mail"), "link": find(r"^link", r"map"), "location": find(r"^location"),
        "type": find(r"^type"),
        "area1": find(r"^area 1\b"), "area2": find(r"^area 2\b"), "area3": find(r"^area 3\b"),
        "rate": find(r"utility rate", r"tariff"), "capacity": find(r"solar plant capacity", r"^capacity"),
        "gen": find(r"annual generation"), "ret": find(r"annual return"), "co2": find(r"co2 offset"),
        "trees": find(r"number of trees", r"^trees"), "cost": find(r"cost of solar"),
        "payback": find(r"payback"), "image": find(r"^image"),
    }
    cols["months"] = []
    for m in MONTHS:
        c = next((c for c, h in nh.items() if h.startswith(m[:3].lower()) and len(h) <= 10), None)
        cols["months"].append(c)
    missing = [k for k in ("name",) if not cols[k]] + [MONTHS[i] for i, c in enumerate(cols["months"]) if c is None]
    if missing:
        raise ValueError(f"Required Excel columns not found: {missing}")
    return cols


def find_site_image(excel_row, image_cell, company, img_dir):
    """Images are matched by (1) the 'Image' column, (2) Excel row number (3.png = row 3), (3) company name."""
    if not img_dir or not Path(img_dir).exists(): return None
    img_dir = Path(img_dir)
    files = {p.name.lower(): p for p in img_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS}
    cands = [clean(image_cell)] if clean(image_cell) else []
    cands += [f"{excel_row}{e}" for e in IMAGE_EXTS]
    cands += [f"{slugify(company)}{e}" for e in IMAGE_EXTS]
    for n in cands:
        if n and n.lower() in files: return files[n.lower()]
    comp = slugify(company).lower()
    for n, p in files.items():                       # loose match: file name contains company slug
        if comp and comp != "company" and comp in slugify(Path(n).stem).lower(): return p
    return None


def prepare_records(excel_path, img_dir, cfg):
    """Returns (records, skipped, global_warnings, blank_count). Never raises for a bad row."""
    df = pd.read_excel(excel_path, sheet_name=0)
    df.columns = [str(c).strip() for c in df.columns]
    cols = map_columns(df)
    records, skipped, blank = [], [], 0
    for idx, row in df.iterrows():
        excel_row = int(idx) + 2                                 # header is Excel row 1
        g = lambda k: row[cols[k]] if cols.get(k) else None
        months = [num(row[c]) for c in cols["months"]]
        name = clean(g("name"))
        if not any([name, clean(g("email")), clean(g("link")), clean(g("location")),
                    not math.isnan(num(g("area1")))] + [not math.isnan(m) for m in months]):
            blank += 1; continue
        area = [num(g(k)) for k in ("area1", "area2", "area3")]
        area = [0.0 if a != a else a for a in area]
        provided = dict(cap=num(g("capacity")), gen=num(g("gen")), ret=num(g("ret")), co2=num(g("co2")),
                        trees=num(g("trees")), cost=num(g("cost")), pb=num(g("payback")))
        rate = num(g("rate"))
        if rate != rate and cfg.default_rate: rate = float(cfg.default_rate)
        rec, errs = make_record(company=name, location=clean(g("location")), type_=g("type"), link=g("link"),
                                area=area, rate=rate, months=months, provided=provided, emails_raw=g("email"),
                                site_image=find_site_image(excel_row, g("image"), name, img_dir),
                                cfg=cfg, excel_row=excel_row)
        if errs: skipped.append({"excel_row": excel_row, "company": name or "(no name)", "reason": "; ".join(errs)})
        else: records.append(rec)
    gwarn = []
    if len(records) >= 3:
        same = sum(1 for r in records if r["months"][0] == r["months"][4] and r["months"][9] == r["months"][11])
        if same / len(records) >= 0.8:
            gwarn.append("In >=80% of rows May equals January and December equals October exactly - the monthly "
                         "values look copied/placeholder. Reports use them as provided; please verify the source data.")
    return records, skipped, gwarn, blank


def excel_template_bytes(cfg):
    """Blank Excel template with the exact headers the app understands + 1 example row."""
    import io
    cols = MONTHS + ["Est. Utility Rate (INR./kWh)", "Solar Plant Capacity (kW)", "Annual Generation (Elec Units)",
                     "Annual Return (INR)", "CO2 Offset (KG PER YEAR)", "Number of Trees per Year",
                     "Cost of Solar Plant (INR. Crore)", "Payback Period (Years)", "CUSTOMER NAME", "LINK",
                     "LOCATION", "TYPE", "AREA 1 (sft)", "AREA 2 (sft)", "AREA 3 (sft)", "Email"]
    ex = list(cfg.monthly_profile) + [cfg.default_rate, "", "", "", "", "", "", "", "Example Industries Pvt Ltd",
                                      "https://maps.app.goo.gl/xxxx", "MIDC Bhosari", "INDUSTRY", 20000, "", "",
                                      "client@example.com"]
    buf = io.BytesIO()
    pd.DataFrame([ex], columns=cols).to_excel(buf, index=False)
    return buf.getvalue()
