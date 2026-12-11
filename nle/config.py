"""Paths, settings and credentials."""
import json, os
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
UPLOAD_DIR = OUTPUT / "uploads"
PDF_DIR = OUTPUT / "pdf"
CHART_DIR = OUTPUT / "charts"
PREVIEW_DIR = OUTPUT / "email_previews"
LOG_DIR = OUTPUT / "logs"
SEND_LOG = LOG_DIR / "send_log.csv"
CONFIG_FILE = ROOT / "config.json"
ASSETS = ROOT / "assets"

# Monthly share of the annual generation (%), from the Excel sheet (Jan..Dec).
# Computed as monthly kWh / yearly kWh of the reference sheet (840,798 kWh).
DEFAULT_MONTHLY_SHARE_PCT = tuple(
    round(v / 840798 * 100, 4)
    for v in (75958, 73511, 82924, 77950, 79822, 59969, 55990, 54328, 65694, 72421, 70160, 72071))


@dataclass
class Settings:
    sender_name: str = "Northern Light Energy"
    contact_name: str = "Your Name"
    contact_phone: str = ""
    contact_email: str = "contact@example.com"
    page_size: str = "A4"
    email_subject_template: str = "Solar Potential Report for {company} – {capacity} kW rooftop solar"
    default_rate: float = 10.5            # INR / kWh
    usable_area_factor: float = 0.8       # capacity = ROUNDUP(factor * area / sqft_per_kw)
    sqft_per_kw: float = 70.0
    yield_kwh_per_kw_day: float = 3.8     # annual = capacity x 3.8 x 365
    co2_kg_per_kwh: float = 0.65
    kwh_per_tree: float = 60.0            # trees = annual kWh / 60
    cost_per_kw_inr: float = 32000.0
    monthly_share_pct: tuple = DEFAULT_MONTHLY_SHARE_PCT
    max_retries: int = 2
    delay_between_emails_sec: float = 3.0
    max_emails_per_run: int = 200


def ensure_dirs():
    for d in (UPLOAD_DIR, PDF_DIR, CHART_DIR, PREVIEW_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    s = Settings()
    data = {}
    if CONFIG_FILE.is_file():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            names = {f.name for f in fields(Settings)}
            for k, v in data.items():
                if k in names:
                    setattr(s, k, tuple(v) if k == "monthly_share_pct" else v)
        except Exception:
            pass
    if len(s.monthly_share_pct) != 12:
        s.monthly_share_pct = DEFAULT_MONTHLY_SHARE_PCT
    return s


def save_settings(s: Settings):
    CONFIG_FILE.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")


def env_credentials():
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except Exception:
        pass
    return os.getenv("GMAIL_USER", ""), os.getenv("GMAIL_APP_PASSWORD", "")
