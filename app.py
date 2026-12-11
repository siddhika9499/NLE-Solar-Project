"""Northern Light Energy - Solar Report Studio  (run:  streamlit run app.py)"""
import base64, io, re, time, html as html_mod
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from nle.config import (ROOT, UPLOAD_DIR, PDF_DIR, PREVIEW_DIR, LOG_DIR, SEND_LOG, Settings,
                        load_settings, save_settings, env_credentials, ensure_dirs)
from nle.calc import (MONTHS, INDUSTRY_TYPES, IMAGE_EXTS, IST, clean, fnum, fmt_cost, slugify, make_record,
                      prepare_records, excel_template_bytes)
from nle.emailer import (draft_email, current_html, compose_message, Mailer, FatalSendError,
                         log_event, load_sent_keys, read_log, LOG_COLS)
from nle.pipeline import build_pdf, pdf_to_png, make_zip, save_uploads
from nle.history import add_report, delete_report, get_report, list_reports, set_sent, update_draft
from nle.geo import resolve_map_link

st.set_page_config(page_title="NLE Solar Report Studio", page_icon="☀️", layout="wide")
ensure_dirs()

# ------------------------------------------------------------------ styling
st.markdown("""
<style>
.block-container {padding-top: 1.4rem; max-width: 1280px;}
.nle-hero {background: linear-gradient(100deg,#0B5D32 0%,#1B7A57 60%,#2BBE76 100%); color:#fff;
  padding: 16px 26px; border-radius: 14px; display:flex; align-items:center; gap:18px; margin-bottom: 18px;}
.nle-hero .logo {background:#fff; border-radius:10px; padding:6px 12px; display:flex; align-items:center;}
.nle-hero img {height: 52px;}
.nle-hero h1 {font-size: 1.7rem; margin:0; color:#fff; padding:0; letter-spacing:.3px;}
div[data-testid="stMetric"] {background:#EAF6EF; border:1px solid #CBE8D7; padding:10px 14px; border-radius:12px;}
div[data-testid="stMetricValue"] {color:#0B5D32;}
.pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:.78rem; font-weight:600;}
.pill.ok {background:#DFF3E3; color:#17612B;} .pill.warn {background:#FFF1D6; color:#8A5A00;}
.pill.bad {background:#FBDDDD; color:#8E1B1B;}
.stTabs [data-baseweb="tab"] {font-weight:600;}
a.mapbtn {display:flex; align-items:center; justify-content:center; width:42px; height:42px; margin-top:1.72rem;
  border-radius:10px; border:1px solid #1B7A57; background:#EAF6EF; font-size:1.3rem; text-decoration:none !important;}
a.mapbtn:hover {background:#1B7A57;}
</style>
""", unsafe_allow_html=True)

logo_b64 = base64.b64encode((ROOT / "assets" / "logo.png").read_bytes()).decode()
st.markdown(f"""<div class="nle-hero"><div class="logo"><img src="data:image/png;base64,{logo_b64}"></div>
<h1>Solar Report Studio</h1></div>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ state
if "cfg" not in st.session_state:
    st.session_state.cfg = load_settings()
cfg: Settings = st.session_state.cfg
ss = st.session_state
ss.setdefault("gmail_user", env_credentials()[0])
ss.setdefault("gmail_pw", env_credentials()[1])


def creds():
    return clean(ss.gmail_user), (ss.gmail_pw or "").replace(" ", "")


def html_preview(markup, height=520):
    """Render email HTML (already escaped by the engine). Uses st.iframe on new Streamlit, falls back on older."""
    doc = f"<div style='background:#fff;padding:12px;font-family:Arial,sans-serif'>{markup}</div>"
    if hasattr(st, "iframe"):
        st.iframe(doc, height=height)
    else:
        components.html(doc, height=height, scrolling=True)


def pill(text, kind="ok"):
    return f"<span class='pill {kind}'>{html_mod.escape(text)}</span>"


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### Navigation")
    page = st.radio("Go to", ["➕ Single company", "📦 Bulk (Excel + images)", "🗂 Report history",
                              "📜 Send log", "⚙️ Settings"],
                    label_visibility="collapsed")
    st.divider()
    st.markdown("### 📧 Gmail sender")
    st.text_input("Gmail address", key="gmail_user", placeholder="you@gmail.com")
    st.text_input("App password (16 chars)", key="gmail_pw", type="password",
                  help="Google Account → Security → 2-Step Verification → App passwords. Kept in memory only; "
                       "or put it in the .env file.")
    u, p = creds()
    st.markdown(pill("Credentials set", "ok") if (u and p) else pill("Not set – preview only", "warn"),
                unsafe_allow_html=True)
    st.caption("Nothing is ever sent without your explicit confirmation.")

if re.search(r"[A-Za-z]", cfg.contact_phone):
    st.warning("⚠ Contact phone number still looks like a placeholder (“%s”). Update it in **⚙️ Settings** "
               "before sending to customers." % cfg.contact_phone)


# ================================================================== shared widgets
def metrics_table(rec):
    items = [("Plant capacity", "capacity", "kW", "capacity"), ("Annual generation", "gen", "kWh", "generation"),
             ("Annual return", "ret", "₹", "annual return"), ("CO₂ offset", "co2", "kg/yr", "CO2"),
             ("Trees equivalent", "trees", "per yr", "trees"), ("Project cost", "cost", "₹ crore", "cost"),
             ("Payback", "payback", "years", "payback"), ("Utility rate", "rate", "₹/kWh", None)]
    rows = []
    for label, k, unit, dn in items:
        v = rec[k]
        txt = "-" if v != v else (f"{v:.2f}" if k in ("cost", "payback", "rate") else fnum(v))
        src = "Tariff setting" if k == "rate" else ("Calculated" if dn in rec["derived"] else "Entered / provided")
        rows.append({"Metric": label, "Value": txt, "Unit": unit, "Source": src})
    return pd.DataFrame(rows)


def draft_editor(prefix, draft, rec):
    """Editable email draft. Widget keys are `{prefix}_to|subj|body`; returns the draft with live values."""
    for k, f in (("to", "to"), ("subj", "subject"), ("body", "body_text")):
        ss.setdefault(f"{prefix}_{k}", draft[f])
    c1, c2 = st.columns([1, 1])
    c1.text_input("To (comma-separated)", key=f"{prefix}_to")
    c2.text_input("Subject", key=f"{prefix}_subj")
    left, right = st.columns(2)
    with left:
        st.text_area("Email body (editable)", key=f"{prefix}_body", height=470)
        if st.button("↺ Reset to generated draft", key=f"{prefix}_reset"):
            ss[f"{prefix}_to"], ss[f"{prefix}_subj"], ss[f"{prefix}_body"] = draft["to"], draft["subject"], draft["body_text"]
            st.rerun()
    draft = dict(draft, to=ss[f"{prefix}_to"], subject=ss[f"{prefix}_subj"], body_text=ss[f"{prefix}_body"])
    with right:
        st.markdown("**Live preview**")
        html_preview(current_html(draft), 470)
    return draft


def send_with_confirmation(prefix, rec, pdf_path, draft, history_id=None):
    u, p = creds()
    to_list = [e for e in re.split(r"[;,\s]+", draft["to"]) if e]
    st.markdown(f"**Attachment:** `{Path(pdf_path).name}`  ·  **Recipients:** {', '.join(to_list) or '—'}")
    if not (u and p):
        st.info("Add your Gmail address + App password in the sidebar to enable sending."); return
    already = rec["dedupe_key"] in load_sent_keys()
    if already: st.warning("This company + email was already SENT earlier (see Send log).")
    c1, c2 = st.columns(2)
    if c1.button(f"📨 Send test to myself ({u})", key=f"{prefix}_test", width="stretch"):
        try:
            m = Mailer(u, p, cfg.max_retries)
            m.send(compose_message(draft, pdf_path, u, [u], cfg, "[TEST] ")); m.close()
            log_event(datetime.now(IST).strftime("%Y%m%d_%H%M%S"), "TEST", rec, "TEST_SENT", Path(pdf_path).name, "single", u)
            st.success(f"Test email sent to {u}.")
        except Exception as e:
            st.error(f"Send failed: {e}")
    ok = c2.checkbox("I reviewed the report and email — send to the client" + (" **again**" if already else ""), key=f"{prefix}_ok")
    if c2.button("🚀 Send to client", key=f"{prefix}_send", type="primary", width="stretch",
                 disabled=not (ok and to_list)):
        try:
            m = Mailer(u, p, cfg.max_retries)
            m.send(compose_message(draft, pdf_path, u, to_list, cfg))
            m.close()
        except FatalSendError as e:
            st.error(str(e))
            return
        except Exception as e:
            st.error(f"Send failed: {type(e).__name__}: {e}")
            return
        try:
            log_event(datetime.now(IST).strftime("%Y%m%d_%H%M%S"), "SEND", rec, "SENT", Path(pdf_path).name,
                      "single", ", ".join(to_list))
            if history_id:
                set_sent(history_id)
            st.success(f"✅ Sent to {', '.join(to_list)}"); st.balloons()
        except Exception as e:
            st.error(f"Email was sent, but its history/log could not be updated: {type(e).__name__}: {e}")


# ================================================================== PAGE 1 : single company
def page_single():
    st.subheader("Create a report for one company")
    st.caption("Fill in the basics — capacity, generation, savings, CO₂, trees, cost and payback are calculated automatically.")

    if "single_location_suggestion" in ss:
        ss["single_location"] = ss.pop("single_location_suggestion")
        ss["single_location_detected"] = True
    c1, c2 = st.columns(2)
    company = c1.text_input("Company name *", placeholder="e.g. Frontline Electronics")
    with c2:
        lk, mb = st.columns([12, 1.6], vertical_alignment="bottom")
        link = lk.text_input("Google Maps link", placeholder="https://maps.app.goo.gl/…")
        mb.markdown('<a class="mapbtn" href="https://www.google.com/maps" target="_blank" rel="noopener" '
                    'title="Open Google Maps to copy a link">📍</a>', unsafe_allow_html=True)
    location = st.text_input("Location / area name *", key="single_location",
                             placeholder="Enter the site locality, or leave empty to try the map link")
    if ss.pop("single_location_detected", False):
        st.info("Please verify the detected location above, edit it if needed, then generate the report.")
    c3, c4 = st.columns(2)
    industry = c3.selectbox("Industry", INDUSTRY_TYPES, index=0, accept_new_options=True)
    email_raw = c4.text_input("Client email(s)", placeholder="name@company.com (optional now, editable later)")
    c5, c6, c7, c8 = st.columns(4)
    a1 = c5.number_input("Rooftop area (sq ft) *", min_value=0.0, step=100.0, format="%.0f")
    a2 = c6.number_input("Additional rooftop area (sq ft)", min_value=0.0, step=100.0, format="%.0f",
                         help="Optional. Added to the first rooftop area.")
    tilt = c7.selectbox("Tilt", ["South", "North", "East", "West"])
    total_area = (a1 + a2) * (0.5 if tilt == "North" else 1.0)
    c8.metric("Total area (sq ft)", f"{total_area:,.0f}")
    shot = st.file_uploader("Satellite view screenshot (with the red map pin)", type=["png", "jpg", "jpeg", "webp"])
    auto_geo = st.checkbox("Try to auto-detect location from map link (needs internet)", value=True)
    with st.expander("⚙ Advanced – tariff, monthly profile, manual overrides"):
        rate = st.number_input("Utility rate (₹/kWh)", min_value=0.0, value=float(cfg.default_rate), step=0.5)
        yld_run = st.number_input("Yield (kWh per kW per day)", min_value=0.1, value=float(cfg.yield_kwh_per_kw_day), step=0.1,
                                  help="Annual generation = capacity × yield × 365")
        st.markdown("**Monthly share of annual generation (%) – drives this company's chart**")
        prof = st.data_editor(pd.DataFrame({"Month": MONTHS, "Share %": list(cfg.monthly_share_pct)}),
                              hide_index=True, disabled=["Month"], width="stretch", height=250)
        st.caption("Chart value for each month = annual generation × that month's %.")
        st.markdown("**Override calculated values** (leave 0 to auto-calculate)")
        o = st.columns(4)
        ov_cap = o[0].number_input("Capacity (kW)", min_value=0.0, step=10.0)
        ov_gen = o[1].number_input("Annual generation (kWh)", min_value=0.0, step=1000.0)
        ov_ret = o[2].number_input("Annual return (₹)", min_value=0.0, step=10000.0)
        ov_cost = o[3].number_input("Cost (₹ crore)", min_value=0.0, step=0.1)
    go = st.button("⚡ Generate report", type="primary", width="stretch")

    if go:
        if not clean(company): st.error("Please enter the company name."); return
        if a1 + a2 <= 0 and ov_cap <= 0: st.error("Enter a rooftop area (or override the capacity)."); return
        notes, site_path = [], None
        if shot is not None:
            d = UPLOAD_DIR / "single"; d.mkdir(parents=True, exist_ok=True)
            site_path = d / f"{slugify(company)}{Path(shot.name).suffix.lower()}"
            site_path.write_bytes(shot.getvalue())
        else:
            notes.append("No satellite screenshot uploaded – the report will show a placeholder.")
        loc = clean(location)
        if not loc and link and auto_geo:
            with st.spinner("Detecting location from the map link…"):
                g = resolve_map_link(clean(link))
            if g and g["locality"]:
                ss.single_location_suggestion = g["locality"]
                st.rerun()
            else:
                st.error("Could not reliably detect a location from that link. Enter the site locality manually.")
                return
        if not loc:
            st.error("Enter a location, or provide a Google Maps link that can be used to detect one.")
            return
        nan = float("nan")
        pv = dict(cap=ov_cap or nan, gen=ov_gen or nan, ret=ov_ret or nan, co2=nan, trees=nan, cost=ov_cost or nan, pb=nan)
        rec, errs = make_record(company=clean(company), location=loc, type_=industry, link=link, area=[a1 + a2],
                                rate=rate, months=list(prof["Share %"]), provided=pv, emails_raw=email_raw,
                                site_image=site_path, cfg=replace(cfg, yield_kwh_per_kw_day=float(yld_run)),
                                tilt=tilt)
        if errs: st.error("; ".join(errs)); return
        with st.spinner("Building the PDF…"):
            try: pdf = build_pdf(rec, cfg)
            except Exception as e: st.error(f"PDF failed: {type(e).__name__}: {e}"); return
        d = draft_email(rec, cfg)
        try:
            history_id = add_report(rec, d, pdf, "Single")
        except Exception as e:
            st.error(f"Report was generated but could not be saved to history: {type(e).__name__}: {e}")
            return
        for k in ("s_to", "s_subj", "s_body"): ss.pop(k, None)
        ss.single = dict(rec=rec, pdf=pdf, draft=d, notes=notes, history_id=history_id)

    r = ss.get("single")
    if not r: return
    rec, pdf, draft = r["rec"], r["pdf"], r["draft"]
    st.divider()
    st.markdown(f"### {rec['company']}")
    for n in r["notes"] + rec["warnings"]:
        if n.startswith("No sat"): st.warning(n)
        else: st.info(n)
    m = st.columns(6)
    m[0].metric("Capacity", f"{fnum(rec['capacity'])} kW"); m[1].metric("Generation", f"{fnum(rec['gen'])} kWh")
    m[2].metric("Annual return", f"₹ {fnum(rec['ret'])}"); m[3].metric("CO₂ offset", f"{fnum(rec['co2'])} kg")
    m[4].metric("Cost", fmt_cost(rec["cost"]).replace("₹", "₹ ")); m[5].metric("Payback", f"{rec['payback']:.2f} yrs")

    t1, t2, t3, t4 = st.tabs(["📄 Report preview", "🔢 All numbers", "🛰 Site image & chart", "✉️ Email draft & send"])
    with t1:
        l, rt = st.columns([2, 1])
        l.image(pdf_to_png(pdf, 120), width="stretch")
        rt.download_button("⬇ Download PDF", Path(pdf).read_bytes(), file_name=Path(pdf).name,
                           mime="application/pdf", width="stretch")
        rt.caption("Tip: change an input and press **Generate report** again to refresh.")
    with t2:
        st.dataframe(metrics_table(rec), hide_index=True, width="stretch")
        st.caption("Capacity = ROUNDUP(0.8 × total area ÷ 70). Annual generation = capacity × 3.8 × 365; each month = annual × that month's share. Rules are in ⚙️ Settings.")
    with t3:
        a, b = st.columns(2)
        if rec["site_image"]: a.image(str(rec["site_image"]), caption="Uploaded satellite view", width="stretch")
        else: a.info("No satellite image uploaded.")
        chart = next(iter((ROOT / "output" / "charts").glob(f"chart_{slugify(rec['company'])}*.png")), None)
        if chart: b.image(str(chart), caption="Monthly generation chart (kWh per month)", width="stretch")
    with t4:
        live = draft_editor("s", draft, rec)
        st.divider()
        send_with_confirmation("s", rec, pdf, live, r.get("history_id"))


# ================================================================== PAGE 2 : bulk
def get_bulk_draft(i, b):
    base = b["drafts"][i]
    return dict(base, to=ss.get(f"b{i}_to", base["to"]), subject=ss.get(f"b{i}_subj", base["subject"]),
                body_text=ss.get(f"b{i}_body", base["body_text"]))


def run_summary_xlsx(log_rows, gwarn):
    df = pd.DataFrame(log_rows, columns=LOG_COLS).drop(columns="dedupe_key") if log_rows else pd.DataFrame(columns=LOG_COLS[:-1])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        df.to_excel(xw, sheet_name="Run log", index=False)
        if len(df): df["status"].value_counts().rename_axis("status").reset_index(name="count").to_excel(xw, sheet_name="Counts", index=False)
        pd.DataFrame({"data_warning": gwarn or ["none"]}).to_excel(xw, sheet_name="Data warnings", index=False)
    return buf.getvalue()


def page_bulk():
    st.subheader("Bulk mode – Excel + site images → reports → emails")
    c1, c2 = st.columns([1, 1])
    with c1:
        xl = st.file_uploader("1 · Excel file (.xlsx)", type=["xlsx", "xlsm"])
        st.download_button("⬇ Download blank Excel template", excel_template_bytes(cfg), "NLE_template.xlsx",
                           help="Use one rooftop-area column and select the roof tilt.")
    with c2:
        imgs = st.file_uploader("2 · Satellite images (many) or one ZIP", type=["png", "jpg", "jpeg", "webp", "zip"],
                                accept_multiple_files=True)
        st.caption("Images are matched by **Excel row number** (`3.png` → row 3), or an *Image* column, or the "
                   "company name (`Frontline_Electronics.png`).")

    limit = st.number_input("Limit to first N companies (0 = all)", min_value=0, value=0, step=1,
                            help="Handy for a trial run.")
    if st.button("⚡ Validate & generate all reports", type="primary", disabled=xl is None):
        d = UPLOAD_DIR / "bulk"; d.mkdir(parents=True, exist_ok=True)
        xpath = d / "data.xlsx"; xpath.write_bytes(xl.getvalue())
        n_img = save_uploads(imgs, d / "images")
        try:
            records, skipped, gwarn, blank = prepare_records(xpath, d / "images", cfg)
        except Exception as e:
            st.error(f"Could not read the Excel file: {e}"); return
        if limit: records = records[:int(limit)]
        pdfs, drafts, history_ids, failed, used = {}, {}, {}, [], set()
        bar, txt = st.progress(0.0), st.empty()
        for i, rec in enumerate(records):
            txt.write(f"Generating **{rec['company']}** ({i + 1}/{len(records)})")
            try:
                pdf = build_pdf(rec, cfg, used)
                draft = draft_email(rec, cfg)
                history_ids[i] = add_report(rec, draft, pdf, "Bulk")
                pdfs[i], drafts[i] = pdf, draft
            except Exception as e:
                failed.append(f"{rec['company']}: {type(e).__name__}: {e}")
            bar.progress((i + 1) / max(len(records), 1))
        txt.empty(); bar.empty()
        for k in [k for k in list(ss.keys()) if re.match(r"b\d+_", k)]: ss.pop(k)
        ss.bulk = dict(records=records, skipped=skipped, gwarn=gwarn, blank=blank, pdfs=pdfs, drafts=drafts,
                       history_ids=history_ids, failed=failed, n_img=n_img,
                       run_id=datetime.now(IST).strftime("%Y%m%d_%H%M%S"), log=[], sel=None)
        for s_ in skipped:
            log_event(ss.bulk["run_id"], "PREP", dict(excel_row=s_["excel_row"], company=s_["company"]), "INVALID_ROW", message=s_["reason"])

    b = ss.get("bulk")
    if not b: return
    ok_idx = [i for i in b["pdfs"]]
    st.divider()
    k = st.columns(5)
    k[0].metric("Reports ready", len(ok_idx)); k[1].metric("Invalid rows", len(b["skipped"]))
    k[2].metric("Images uploaded", b["n_img"]); k[3].metric("Missing site image", sum(1 for i in ok_idx if not b["records"][i]["site_image"]))
    k[4].metric("No valid email", sum(1 for i in ok_idx if b["records"][i]["email_status"] != "ok"))
    for w in b["gwarn"]: st.warning("DATA WARNING: " + w)
    if b["skipped"]:
        with st.expander(f"✗ {len(b['skipped'])} invalid row(s) skipped"):
            st.dataframe(pd.DataFrame(b["skipped"]), hide_index=True, width="stretch")
    for f in b["failed"]: st.error("PDF failed – " + f)
    if not ok_idx: return

    sent_keys = load_sent_keys()
    table = pd.DataFrame([{
        "Excel row": b["records"][i]["excel_row"], "Company": b["records"][i]["company"],
        "Capacity (kW)": b["records"][i]["capacity"], "Payback (yrs)": round(b["records"][i]["payback"], 2),
        "To": ", ".join(b["records"][i]["emails"]) or "—",
        "Site image": "✓" if b["records"][i]["site_image"] else "✗",
        "Email": b["records"][i]["email_status"],
        "Already sent": "yes" if b["records"][i]["dedupe_key"] in sent_keys else "",
        "Notes": "; ".join((["calculated: " + ", ".join(b["records"][i]["derived"])] if b["records"][i]["derived"] else [])
                           + b["records"][i]["warnings"]),
    } for i in ok_idx])

    t1, t2, t3 = st.tabs(["🔎 Preview each company", "📋 Overview", "🚀 Send emails"])
    with t1:
        names = {i: f"{b['records'][i]['company']}  (row {b['records'][i]['excel_row']})" for i in ok_idx}
        pick = st.selectbox("Company", ok_idx, format_func=lambda i: names[i])
        rec, pdf = b["records"][pick], b["pdfs"][pick]
        for w in rec["warnings"]: st.info(w)
        if not rec["site_image"]: st.warning("No site image found for this company – placeholder used.")
        a, c = st.columns([1, 1.25])
        with a:
            st.image(pdf_to_png(pdf, 100), width="stretch")
            st.download_button("⬇ Download this PDF", Path(pdf).read_bytes(), Path(pdf).name, "application/pdf",
                               key=f"dl{pick}")
        with c:
            st.markdown("**Email draft (editable)**")
            for kk, f in (("to", "to"), ("subj", "subject"), ("body", "body_text")):
                ss.setdefault(f"b{pick}_{kk}", b["drafts"][pick][f])
            st.text_input("To", key=f"b{pick}_to"); st.text_input("Subject", key=f"b{pick}_subj")
            st.text_area("Body", key=f"b{pick}_body", height=300)
            with st.expander("Rendered HTML preview", expanded=False):
                html_preview(current_html(get_bulk_draft(pick, b)), 460)
    with t2:
        st.dataframe(table, hide_index=True, width="stretch")
        zip_bytes = make_zip({"pdf": list(b["pdfs"].values())})
        st.download_button("⬇ Download all PDFs (ZIP)", zip_bytes, f"NLE_reports_{b['run_id']}.zip", "application/zip")
    with t3:
        send_section(b, ok_idx, table)


def send_section(b, ok_idx, table):
    u, p = creds()
    st.markdown("Tick the companies to include, choose a mode, then confirm.")
    sel_df = table[["Company", "To", "Email", "Already sent"]].copy()
    sel_df.insert(0, "Send", [(table.loc[n, "Email"] == "ok") for n in range(len(table))])
    edited = st.data_editor(sel_df, hide_index=True, width="stretch",
                            disabled=["Company", "To", "Email", "Already sent"], key="bulk_sel")
    chosen = [ok_idx[n] for n in range(len(ok_idx)) if edited.loc[n, "Send"]]
    mode = st.radio("Mode", ["🧪 Dry run – build previews only, send nothing",
                             "📨 Test – send every email to MY address instead of the clients",
                             "🚀 LIVE – send to the real clients"], index=0)
    c1, c2, c3 = st.columns(3)
    delay = c1.slider("Delay between emails (sec)", 0, 15, int(cfg.delay_between_emails_sec))
    max_n = c2.number_input("Max emails this run", 1, 2000, int(cfg.max_emails_per_run))
    skip_dupes = c3.checkbox("Skip companies already SENT", value=True)
    live, test, dry = mode.startswith("🚀"), mode.startswith("📨"), mode.startswith("🧪")
    if not dry and not (u and p):
        st.info("Add your Gmail address + App password in the sidebar to enable sending."); return
    confirm = True
    if live:
        st.warning(f"LIVE mode will email **{len(chosen)}** client(s) from **{u}**.")
        confirm = st.text_input("Type SEND to confirm").strip() == "SEND"
    if st.button(f"Run ({len(chosen)} selected)", type="primary", disabled=not (chosen and confirm)):
        run_send(b, chosen, dry, test, live, u, p, delay, int(max_n), skip_dupes)

    if b["log"]:
        st.divider()
        ldf = pd.DataFrame(b["log"])
        st.markdown("#### Results of the last run")
        st.dataframe(ldf["status"].value_counts().rename_axis("status").reset_index(name="count"), hide_index=True)
        st.dataframe(ldf.drop(columns=["dedupe_key"]), hide_index=True, width="stretch")
        previews = sorted(PREVIEW_DIR.glob("*.html"))
        z = make_zip({"pdf": list(b["pdfs"].values()), "email_previews": previews})
        d1, d2 = st.columns(2)
        d1.download_button("⬇ Run summary (Excel)", run_summary_xlsx(b["log"], b["gwarn"]), f"run_summary_{b['run_id']}.xlsx")
        d2.download_button("⬇ PDFs + previews (ZIP)", z, f"NLE_run_{b['run_id']}.zip", "application/zip")


def run_send(b, chosen, dry, test, live, user, pw, delay, max_n, skip_dupes):
    mode_label = "LIVE" if live else ("TEST" if test else "DRY")
    run_id = datetime.now(IST).strftime("%Y%m%d_%H%M%S"); b["run_id"] = run_id
    b["log"] = []
    def L(rec, status, pdf="", msg="", email=""):
        b["log"].append(log_event(run_id, mode_label, rec, status, pdf, msg, email))
    mailer = Mailer(user, pw, cfg.max_retries) if not dry else None
    sent_keys, seen, emailed = load_sent_keys(), set(), 0
    bar, status = st.progress(0.0), st.empty()
    try:
        for n, i in enumerate(chosen, 1):
            rec, pdf = b["records"][i], b["pdfs"][i]; fname = Path(pdf).name
            status.write(f"Processing **{rec['company']}** ({n}/{len(chosen)})")
            bar.progress(n / len(chosen))
            if rec["dedupe_key"] in seen:
                L(rec, "SKIPPED_DUPLICATE", fname, "Same company+email appears twice"); continue
            seen.add(rec["dedupe_key"])
            if rec["email_status"] != "ok":
                L(rec, "SKIPPED_NO_EMAIL" if rec["email_status"] == "missing" else "INVALID_EMAIL", fname, "No valid email"); continue
            if live and skip_dupes and rec["dedupe_key"] in sent_keys:
                L(rec, "SKIPPED_DUPLICATE", fname, "Already SENT in an earlier run"); continue
            draft = get_bulk_draft(i, b)
            to_real = [e for e in re.split(r"[;,\s]+", draft["to"]) if e]
            if dry:
                (PREVIEW_DIR / (Path(fname).stem + ".html")).write_text(
                    f"<p><b>To:</b> {html_mod.escape(', '.join(to_real))}<br><b>Subject:</b> {html_mod.escape(draft['subject'])}<br>"
                    f"<b>Attachment:</b> {html_mod.escape(fname)}</p><hr>{current_html(draft)}", encoding="utf-8")
                L(rec, "PREVIEW_OK", fname); continue
            if emailed >= max_n:
                L(rec, "SKIPPED_LIMIT", fname, f"Reached max {max_n} emails"); break
            to_list = [user] if test else to_real
            prefix = f"[TEST - intended for {', '.join(to_real)}] " if test else ""
            try:
                mailer.send(compose_message(draft, pdf, user, to_list, cfg, prefix)); emailed += 1
                L(rec, "TEST_SENT" if test else "SENT", fname, "", ", ".join(to_list))
                if live: sent_keys.add(rec["dedupe_key"])
                if live and i in b.get("history_ids", {}):
                    try:
                        set_sent(b["history_ids"][i])
                    except Exception as e:
                        st.error(f"Email sent to {rec['company']}, but report history could not be updated: {e}")
                time.sleep(delay)
            except FatalSendError as e:
                L(rec, "SEND_FAILED", fname, str(e)); st.error(f"⛔ Stopped: {e}"); break
            except Exception as e:
                L(rec, "SEND_FAILED", fname, f"{type(e).__name__}: {e}")
    finally:
        if mailer: mailer.close()
        bar.empty(); status.empty()
    st.success({"DRY": "Dry run complete – previews saved.", "TEST": "Test run complete – check your inbox.",
                "LIVE": f"Live run complete – {emailed} email(s) sent."}[mode_label])


# ================================================================== PAGE 3 : log
def page_history():
    st.subheader("Generated report history")
    reports = list_reports()
    if not reports:
        st.info("No reports in history yet. Newly generated single and bulk reports will appear here.")
        return

    st.dataframe(pd.DataFrame([{
        "Generated": report["created_at"],
        "Company": report["company"],
        "Status": report["status"],
        "Created from": report["source"],
        "Sent at": report["sent_at"] or "—",
    } for report in reports]), hide_index=True, width="stretch")
    selected_id = st.selectbox(
        "Choose a report to view or manage",
        [report["report_id"] for report in reports],
        format_func=lambda report_id: next(
            f"{r['company']} · {r['created_at']} · {r['status']}"
            for r in reports if r["report_id"] == report_id
        ),
    )
    report = get_report(selected_id)
    if report is None:
        st.error("This report no longer exists in history.")
        return
    pdf_path = Path(report["pdf_path"])
    if not pdf_path.is_file():
        st.error(f"Saved PDF is missing: {pdf_path.name}")
        return

    rec, draft = report["record"], report["draft"]
    st.divider()
    st.markdown(f"### {rec['company']} · {report['status']}")
    st.caption(f"Generated {report['created_at']} · {report['source']} report")
    preview_col, action_col = st.columns([1.2, 1])
    with preview_col:
        st.image(pdf_to_png(pdf_path, 120), width="stretch")
        st.download_button(
            "⬇ Download PDF", pdf_path.read_bytes(), file_name=pdf_path.name,
            mime="application/pdf", key=f"history_download_{selected_id}",
        )
    with action_col:
        st.markdown("#### Email this report")
        prefix = f"history_{selected_id}"
        edited_draft = draft_editor(prefix, draft, rec)
        try:
            update_draft(selected_id, edited_draft)
        except Exception as e:
            st.error(f"Could not save email draft: {type(e).__name__}: {e}")
        send_with_confirmation(prefix, rec, pdf_path, edited_draft, selected_id)

    st.divider()
    left, right = st.columns(2)
    with left:
        if st.checkbox("Confirm this report has already been sent", key=f"history_mark_confirm_{selected_id}"):
            if st.button("✓ Mark as already sent", key=f"history_mark_{selected_id}"):
                try:
                    log_event(datetime.now(IST).strftime("%Y%m%d_%H%M%S"), "MANUAL", rec, "SENT",
                              pdf_path.name, "Marked as already sent from report history")
                    set_sent(selected_id)
                    st.success("Report marked as sent.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not mark report as sent: {type(e).__name__}: {e}")
    with right:
        if st.checkbox("Confirm permanent deletion of this report", key=f"history_delete_confirm_{selected_id}"):
            if st.button("🗑 Delete report record and PDF", key=f"history_delete_{selected_id}"):
                try:
                    delete_report(selected_id)
                    st.success("Report and history record deleted.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not delete report: {type(e).__name__}: {e}")


# ================================================================== PAGE 4 : log
def page_log():
    st.subheader("Permanent send log")
    df = read_log()
    if df.empty: st.info("Nothing logged yet."); return
    st.dataframe(df, hide_index=True, width="stretch")
    st.download_button("⬇ Download log (CSV)", SEND_LOG.read_bytes(), "send_log.csv", "text/csv")
    st.caption("Companies marked SENT are skipped in LIVE bulk runs, so re-running is safe.")


# ================================================================== PAGE 5 : settings
def page_settings():
    st.subheader("Settings")
    with st.form("settings"):
        st.markdown("**Brand & email contact**")
        a, b_, c = st.columns(3)
        sender = a.text_input("Sender display name", cfg.sender_name)
        cname = b_.text_input("Contact person", cfg.contact_name)
        cphone = c.text_input("Contact phone", cfg.contact_phone)
        cemail = a.text_input("Contact email", cfg.contact_email)
        c.caption("Optional PDF QR code: add your image as `assets/qr.png`.")
        subj = st.text_input("Email subject template", cfg.email_subject_template, help="{company} {capacity} {location}")
        st.markdown("**Calculation rules** (same as your Excel formulas)")
        d = st.columns(6)
        rate = d[0].number_input("Default tariff ₹/kWh", value=float(cfg.default_rate))
        uaf = d[1].number_input("Usable area factor", value=float(cfg.usable_area_factor))
        sqft = d[2].number_input("sq ft per kW", value=float(cfg.sqft_per_kw))
        yld = d[3].number_input("kWh/kW/day", value=float(cfg.yield_kwh_per_kw_day))
        co2 = d[4].number_input("CO₂ kg/kWh", value=float(cfg.co2_kg_per_kwh))
        trees = d[5].number_input("kWh per tree", value=float(cfg.kwh_per_tree))
        cost = st.number_input("Cost per kW (₹)", value=float(cfg.cost_per_kw_inr), step=1000.0)
        st.markdown("**Default monthly share of annual generation (%)** – used for every company's chart")
        prof = st.data_editor(pd.DataFrame({"Month": MONTHS, "Share %": list(cfg.monthly_share_pct)}), hide_index=True,
                              disabled=["Month"], height=250)
        if st.form_submit_button("💾 Save settings", type="primary"):
            new = Settings(**{**cfg.__dict__, "sender_name": sender, "contact_name": cname, "contact_phone": cphone,
                              "contact_email": cemail,
                              "email_subject_template": subj, "default_rate": rate, "usable_area_factor": uaf,
                              "sqft_per_kw": sqft, "yield_kwh_per_kw_day": yld, "co2_kg_per_kwh": co2,
                              "kwh_per_tree": trees, "cost_per_kw_inr": cost,
                              "monthly_share_pct": tuple(float(x) for x in prof["Share %"])})
            save_settings(new); ss.cfg = new
            st.success("Saved to config.json"); st.rerun()


{"➕ Single company": page_single, "📦 Bulk (Excel + images)": page_bulk,
 "🗂 Report history": page_history, "📜 Send log": page_log, "⚙️ Settings": page_settings}[page]()
