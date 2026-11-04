"""Email drafting, Gmail SMTP sending, and the permanent send log."""
import csv, html, smtplib, ssl, time
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
import pandas as pd
from .calc import IST, fnum, fmt_cost, indian, clean
from .config import SEND_LOG, LOG_DIR

LOG_COLS = ["timestamp", "run_id", "mode", "excel_row", "company", "email",
            "status", "pdf_file", "message", "dedupe_key"]


# ----------------------------------------------------------------------------- drafting
def draft_email(rec, cfg):
    """Returns an editable draft: subject, to (list), body_text, plus the rich html and the generated text
    (used to detect whether the user edited the body)."""
    area_total = sum(rec["area"])
    cap, loc = fnum(rec["capacity"]), rec["location"] or "your premises"
    subject = cfg.email_subject_template.format(company=rec["company"], capacity=cap, location=loc)
    rate_txt = f" (at an estimated ₹{rec['rate']:.2f}/kWh tariff)" if rec["rate"] == rec["rate"] else ""
    area_txt = f" and roughly {indian(round(area_total))} sq. ft. of rooftop area" if area_total > 0 else ""
    facts = [("Recommended solar plant capacity", f"{cap} kW"),
             ("Estimated annual generation", f"{fnum(rec['gen'])} kWh"),
             ("Estimated annual savings", f"₹{fnum(rec['ret'])}{rate_txt}"),
             ("Estimated project investment", f"{fmt_cost(rec['cost'])}"),
             ("Indicative payback period", f"about {rec['payback']:.2f} years"),
             ("CO₂ emissions avoided", f"~{fnum(rec['co2'])} kg per year (equal to ~{fnum(rec['trees'])} trees)")]
    sig = [cfg.contact_name, cfg.sender_name, f"Phone: {cfg.contact_phone}", f"Email: {cfg.contact_email}"]
    intro = (f"Thank you for your interest in rooftop solar. Based on a satellite assessment of your facility at {loc}"
             f"{area_txt}, we have prepared a Solar Potential Report for {rec['company']}. The full report is attached as a PDF.")
    why = (f"In practical terms, a {cap} kW rooftop plant could meet a significant share of your daytime power needs, "
           f"reduce the electricity you buy from the grid and help shield you from future tariff increases. "
           f"At the estimated figures the investment would be recovered in about {rec['payback']:.2f} years, "
           f"after which the plant continues to generate for many years at very low running cost.")
    caveat = ("Please note that these are indicative estimates based on satellite imagery, the assumed tariff and standard "
              "performance assumptions. Final capacity, savings and cost will be confirmed after a site survey and a review of your electricity bills.")
    nxt = ("If you would like to proceed, simply reply to this email with your latest electricity bill and we will prepare a detailed proposal. "
           "We would be happy to arrange a call or a site visit at your convenience.")
    text = "\n\n".join([f"Dear {rec['company']} Team,", intro, "Key highlights:\n" + "\n".join(f"  - {k}: {v}" for k, v in facts),
                        why, caveat, nxt, "Warm regards,\n" + "\n".join(sig)])
    rows = "".join(f"<tr><td style='padding:6px 12px;border-bottom:1px solid #D5E3F2'>{html.escape(k)}</td>"
                   f"<td style='padding:6px 12px;border-bottom:1px solid #D5E3F2'><b>{html.escape(v)}</b></td></tr>" for k, v in facts)
    html_body = (f"<div style='font-family:Arial,sans-serif;font-size:14px;color:#12295B;max-width:640px'>"
                 f"<p>Dear {html.escape(rec['company'])} Team,</p><p>{html.escape(intro)}</p>"
                 f"<table style='border-collapse:collapse;background:#F1F7FD;border:1px solid #D5E3F2;width:100%'>{rows}</table>"
                 f"<p>{html.escape(why)}</p><p style='color:#44597A;font-size:12.5px'>{html.escape(caveat)}</p><p>{html.escape(nxt)}</p>"
                 f"<p>Warm regards,<br>{'<br>'.join(html.escape(x) for x in sig)}</p></div>")
    return dict(subject=subject, to=", ".join(rec["emails"]), body_text=text, generated_text=text, html=html_body)


def text_to_html(text):
    paras = [p for p in text.split("\n\n") if p.strip()]
    inner = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paras)
    return f"<div style='font-family:Arial,sans-serif;font-size:14px;color:#12295B;max-width:640px'>{inner}</div>"


def current_html(draft):
    """Rich HTML if the body is untouched, otherwise HTML built from the edited text."""
    return draft["html"] if draft["body_text"] == draft["generated_text"] else text_to_html(draft["body_text"])


def compose_message(draft, pdf_path, from_addr, to_list, cfg, subject_prefix=""):
    msg = EmailMessage()
    msg["From"] = formataddr((cfg.sender_name, from_addr)); msg["To"] = ", ".join(to_list)
    msg["Reply-To"] = cfg.contact_email; msg["Subject"] = subject_prefix + draft["subject"]
    msg["Message-ID"] = make_msgid()
    msg.set_content(draft["body_text"]); msg.add_alternative(current_html(draft), subtype="html")
    msg.add_attachment(Path(pdf_path).read_bytes(), maintype="application", subtype="pdf", filename=Path(pdf_path).name)
    return msg


# ----------------------------------------------------------------------------- sending
class FatalSendError(Exception): pass

class Mailer:
    def __init__(self, user, password, max_retries=2):
        self.user, self.pw, self.server, self.max_retries = user, password, None, max_retries
    def connect(self):
        self.close()
        s = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=60)
        try: s.login(self.user, self.pw)
        except smtplib.SMTPAuthenticationError:
            raise FatalSendError("Gmail rejected the login. Check the Gmail address and use a 16-character App Password "
                                 "(Google Account -> Security -> 2-Step Verification -> App passwords).")
        self.server = s
    def close(self):
        try:
            if self.server: self.server.quit()
        except Exception: pass
        self.server = None
    def send(self, msg):
        for attempt in range(self.max_retries + 1):
            try:
                if self.server is None: self.connect()
                self.server.send_message(msg); return
            except FatalSendError: raise
            except smtplib.SMTPRecipientsRefused: raise
            except smtplib.SMTPDataError as e:
                err = (e.smtp_error or b"").decode("utf-8", "ignore").lower()
                if e.smtp_code in (421, 450, 451, 452) or "limit" in err or "5.4.5" in err or "quota" in err:
                    raise FatalSendError(f"Gmail sending limit reached ({e.smtp_code}). Try again later: already-sent rows are skipped.")
                raise
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, ssl.SSLError, TimeoutError, OSError):
                self.close()
                if attempt == self.max_retries: raise
                time.sleep(5 * (attempt + 1))


# ----------------------------------------------------------------------------- log + duplicate protection
def log_event(run_id, mode, rec, status, pdf_file="", message="", email=""):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    row = dict(timestamp=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"), run_id=run_id, mode=mode,
               excel_row=rec.get("excel_row", ""), company=rec.get("company", ""),
               email=email or ", ".join(rec.get("emails", [])), status=status, pdf_file=pdf_file,
               message=message, dedupe_key=rec.get("dedupe_key", ""))
    new = not SEND_LOG.exists()
    with open(SEND_LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLS)
        if new: w.writeheader()
        w.writerow(row)
    return row

def load_sent_keys():
    if not SEND_LOG.exists(): return set()
    d = pd.read_csv(SEND_LOG, dtype=str).fillna("")
    return set(d.loc[d["status"] == "SENT", "dedupe_key"])

def read_log():
    if not SEND_LOG.exists(): return pd.DataFrame(columns=LOG_COLS[:-1])
    return pd.read_csv(SEND_LOG, dtype=str).fillna("").drop(columns=["dedupe_key"], errors="ignore").iloc[::-1]
