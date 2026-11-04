"""Settings: defaults -> config.json (editable in the UI) ; secrets -> .env / environment."""
import json, os
from dataclasses import dataclass, asdict, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config.json"
OUT_ROOT = ROOT / "output"
PDF_DIR, CHART_DIR = OUT_ROOT / "pdf", OUT_ROOT / "charts"
PREVIEW_DIR, LOG_DIR, UPLOAD_DIR = OUT_ROOT / "email_previews", OUT_ROOT / "logs", OUT_ROOT / "uploads"
SEND_LOG = LOG_DIR / "send_log.csv"

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


@dataclass
class Settings:
    # brand / contact (shown in PDF footer + email signature)
    sender_name: str = "Northern Light Energy"
    contact_name: str = "Siddhika Pujari"
    contact_phone: str = "9988xyz"                # <- put the real number in Settings
    contact_email: str = "contact@example.com"
    qr_target_template: str = "mailto:{contact_email}?subject=Electricity%20bills%20-%20{company}"
    yaxis_label: str = "Energy Generation\n(kWh/Day)"
    page_size: str = "A4"                         # "A4" or "TEMPLATE"
    pdf_prefix: str = "Solar_Report_"
    email_subject_template: str = "Rooftop Solar Potential Report for {company} - {capacity} kW at {location}"
    # calculation rules (same as your Excel formulas)
    default_rate: float = 10.5                    # INR / kWh
    usable_area_factor: float = 0.8
    sqft_per_kw: float = 70
    yield_kwh_per_kw_day: float = 3.7
    co2_kg_per_kwh: float = 0.65
    trees_per_kwh: float = 0.0168
    cost_per_kw_inr: float = 32000
    # default monthly kWh/day profile (average of your Excel sheet) - Jan..Dec
    monthly_profile: tuple = (6.31, 6.88, 7.19, 6.70, 6.31, 6.31, 7.01, 6.40, 6.73, 6.26, 6.63, 6.26)
    # sending
    delay_between_emails_sec: int = 3
    max_emails_per_run: int = 400
    max_retries: int = 2


def load_settings() -> Settings:
    s = Settings()
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            for f in fields(Settings):
                if f.name in data:
                    v = data[f.name]
                    setattr(s, f.name, tuple(v) if f.name == "monthly_profile" else v)
        except Exception:
            pass
    return s


def save_settings(s: Settings):
    CONFIG_FILE.write_text(json.dumps(asdict(s), indent=2, ensure_ascii=False), encoding="utf-8")


def env_credentials():
    return os.environ.get("GMAIL_ADDRESS", ""), os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")


def ensure_dirs():
    for d in (PDF_DIR, CHART_DIR, PREVIEW_DIR, LOG_DIR, UPLOAD_DIR):
        d.mkdir(parents=True, exist_ok=True)
