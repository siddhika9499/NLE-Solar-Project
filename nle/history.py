"""Persistent history for generated solar reports."""
import json
import math
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .calc import IST
from .config import LOG_DIR, PDF_DIR

HISTORY_DB = LOG_DIR / "report_history.sqlite3"


def _connect(db_path=HISTORY_DB):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS reports (
            report_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            company TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Generated',
            pdf_path TEXT NOT NULL,
            source TEXT NOT NULL,
            record_json TEXT NOT NULL,
            draft_json TEXT NOT NULL,
            sent_at TEXT
        )"""
    )
    return conn


@contextmanager
def _database(db_path=HISTORY_DB):
    conn = _connect(db_path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _json_safe(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "item"):
        return _json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def add_report(record, draft, pdf_path, source, db_path=None):
    report_id = uuid.uuid4().hex
    created_at = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    saved_record = dict(record)
    saved_record["site_image"] = str(saved_record["site_image"]) if saved_record.get("site_image") else None
    with _database(db_path or HISTORY_DB) as conn:
        conn.execute(
            """INSERT INTO reports
               (report_id, created_at, company, pdf_path, source, record_json, draft_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (report_id, created_at, record["company"], str(Path(pdf_path).resolve()), source,
             json.dumps(_json_safe(saved_record), allow_nan=False),
             json.dumps(_json_safe(draft), allow_nan=False)),
        )
    return report_id


def list_reports(db_path=None):
    with _database(db_path or HISTORY_DB) as conn:
        rows = conn.execute(
            """SELECT report_id, created_at, company, status, pdf_path, source, sent_at
               FROM reports ORDER BY created_at DESC, rowid DESC"""
        ).fetchall()
    return [dict(row) for row in rows]


def get_report(report_id, db_path=None):
    with _database(db_path or HISTORY_DB) as conn:
        row = conn.execute("SELECT * FROM reports WHERE report_id = ?", (report_id,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["record"] = json.loads(result.pop("record_json"))
    result["draft"] = json.loads(result.pop("draft_json"))
    if result["record"].get("site_image"):
        result["record"]["site_image"] = Path(result["record"]["site_image"])
    return result


def update_draft(report_id, draft, db_path=None):
    with _database(db_path or HISTORY_DB) as conn:
        cursor = conn.execute(
            "UPDATE reports SET draft_json = ? WHERE report_id = ?",
            (json.dumps(_json_safe(draft), allow_nan=False), report_id),
        )
    if cursor.rowcount == 0:
        raise KeyError(f"Report not found: {report_id}")


def set_sent(report_id, sent=True, db_path=None):
    status = "Sent" if sent else "Generated"
    sent_at = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S") if sent else None
    with _database(db_path or HISTORY_DB) as conn:
        cursor = conn.execute(
            "UPDATE reports SET status = ?, sent_at = ? WHERE report_id = ?",
            (status, sent_at, report_id),
        )
    if cursor.rowcount == 0:
        raise KeyError(f"Report not found: {report_id}")


def delete_report(report_id, db_path=None):
    report = get_report(report_id, db_path)
    if report is None:
        raise KeyError(f"Report not found: {report_id}")
    pdf_path = Path(report["pdf_path"]).resolve()
    pdf_dir = PDF_DIR.resolve()
    if pdf_path.parent != pdf_dir:
        raise ValueError("Refusing to delete a report file outside the PDF output folder")
    if pdf_path.exists():
        pdf_path.unlink()
    with _database(db_path or HISTORY_DB) as conn:
        conn.execute("DELETE FROM reports WHERE report_id = ?", (report_id,))
