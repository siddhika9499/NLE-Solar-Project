"""Email draft, Gmail sender and permanent send log."""
import csv, html as html_mod, smtplib, ssl, time
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

from .calc import IST, fnum
from .config import LOG_DIR, SEND_LOG

LOG_COLS = ["timestamp", "run_id", "mode", "excel_row", "company", "status", "pdf", "message", "email", "dedupe_key"]


class FatalSendError(Exception):
    """Authentication / account problem – stop the whole run."""


def draft_email(rec, cfg):
    cap = fnum(rec["capacity"])
    loc = f" at {rec['location']}" if rec["location"] else ""
    body = (
        f"Dear {rec['company']} Team,\n\n"
        f"Greetings from {cfg.sender_name}!\n\n"
        f"We studied your rooftop{loc} and prepared a personalised solar potential report. "
        f"Please find it attached. In brief:\n\n"
        f"  • Solar plant capacity: {cap} kW\n"
        f"  • Annual generation: {fnum(rec['gen'])} kWh\n"
        f"  • Estimated annual saving: ₹{fnum(rec['ret'])}\n"
        f"  • Payback period: about {rec['payback']:.2f} years\n"
        f"  • CO₂ offset: {fnum(rec['co2'])} kg per year (≈ {fnum(rec['trees'])} trees)\n\n"
        f"To fine-tune the numbers, simply scan the QR code in the report (or reply to this email) and share "
        f"a recent electricity bill. We would be happy to arrange a site visit and a detailed proposal.\n\n"
        f"Warm regards,\n{cfg.contact_name}\n{cfg.sender_name}\n{cfg.contact_phone}\n{cfg.contact_email}\n"
    )
    subject = cfg.email_subject_template.format(company=rec["company"], capacity=cap, location=rec["location"])
    return dict(to=", ".join(rec["emails"]), subject=subject, body_text=body)


def current_html(draft):
    paras = [p for p in draft["body_text"].replace("\r", "").split("\n\n")]
    out = []
    for p in paras:
        out.append("<p style='margin:0 0 12px'>" + html_mod.escape(p).replace("\n", "<br>") + "</p>")
    return "".join(out)


def compose_message(draft, pdf_path, sender, to_list, cfg, subject_prefix=""):
    m = EmailMessage()
    m["From"] = f"{cfg.sender_name} <{sender}>"
    m["To"] = ", ".join(to_list)
    m["Subject"] = subject_prefix + draft["subject"]
    m["Reply-To"] = cfg.contact_email or sender
    m.set_content(draft["body_text"])
    m.add_alternative("<div style='font-family:Arial,sans-serif;font-size:14px;color:#111'>"
                      + current_html(draft) + "</div>", subtype="html")
    pdf_path = Path(pdf_path)
    m.add_attachment(pdf_path.read_bytes(), maintype="application", subtype="pdf", filename=pdf_path.name)
    return m


class Mailer:
    def __init__(self, user, password, retries=2):
        self.user, self.password, self.retries, self.smtp = user, password, retries, None

    def _connect(self):
        self.close()
        s = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=40)
        try:
            s.login(self.user, self.password)
        except smtplib.SMTPAuthenticationError as e:
            raise FatalSendError("Gmail rejected the login. Use a 16-character App Password "
                                 "(Google Account → Security → App passwords).") from e
        self.smtp = s

    def send(self, msg):
        last = None
        for attempt in range(self.retries + 1):
            try:
                if self.smtp is None:
                    self._connect()
                self.smtp.send_message(msg)
                return
            except FatalSendError:
                raise
            except Exception as e:
                last = e; self.smtp = None; time.sleep(1.5 * (attempt + 1))
        raise last

    def close(self):
        try:
            if self.smtp:
                self.smtp.quit()
        except Exception:
            pass
        self.smtp = None


def log_event(run_id, mode, rec, status, pdf="", message="", email=""):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    row = dict(timestamp=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"), run_id=run_id, mode=mode,
               excel_row=rec.get("excel_row") or "", company=rec.get("company", ""), status=status, pdf=pdf,
               message=message, email=email, dedupe_key=rec.get("dedupe_key", ""))
    new = not SEND_LOG.exists()
    with open(SEND_LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row


def read_log():
    if not SEND_LOG.exists():
        return pd.DataFrame(columns=LOG_COLS)
    return pd.read_csv(SEND_LOG, dtype=str).fillna("").iloc[::-1].reset_index(drop=True)


def load_sent_keys():
    df = read_log()
    if df.empty:
        return set()
    return set(df.loc[df["status"] == "SENT", "dedupe_key"]) - {""}
