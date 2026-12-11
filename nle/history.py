"""Report history (SQLite)."""
import json, sqlite3, uuid
from datetime import datetime
from pathlib import Path

from .calc import IST
from .config import LOG_DIR

DB = LOG_DIR / "report_history.sqlite3"


def _conn():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS reports(
        report_id TEXT PRIMARY KEY, created_at TEXT, company TEXT, status TEXT, source TEXT, sent_at TEXT,
        pdf_path TEXT, record TEXT, draft TEXT)""")
    return c


def _now():
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


def add_report(rec, draft, pdf, source):
    rid = uuid.uuid4().hex[:12]
    with _conn() as c:
        c.execute("INSERT INTO reports VALUES(?,?,?,?,?,?,?,?,?)",
                  (rid, _now(), rec["company"], "Not sent", source, None, str(pdf),
                   json.dumps(rec, default=str), json.dumps(draft)))
    return rid


def list_reports():
    with _conn() as c:
        rows = c.execute("SELECT report_id,created_at,company,status,source,sent_at FROM reports "
                         "ORDER BY created_at DESC, rowid DESC").fetchall()
    return [dict(r) for r in rows]


def get_report(rid):
    with _conn() as c:
        r = c.execute("SELECT * FROM reports WHERE report_id=?", (rid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["record"], d["draft"] = json.loads(d["record"]), json.loads(d["draft"])
    return d


def set_sent(rid):
    with _conn() as c:
        c.execute("UPDATE reports SET status='Sent', sent_at=? WHERE report_id=?", (_now(), rid))


def update_draft(rid, draft):
    with _conn() as c:
        c.execute("UPDATE reports SET draft=? WHERE report_id=?", (json.dumps(draft), rid))


def delete_report(rid):
    r = get_report(rid)
    with _conn() as c:
        c.execute("DELETE FROM reports WHERE report_id=?", (rid,))
    if r:
        try:
            Path(r["pdf_path"]).unlink(missing_ok=True)
        except Exception:
            pass
