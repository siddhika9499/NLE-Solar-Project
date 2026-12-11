"""PDF / ZIP helpers."""
import io, shutil, zipfile
from datetime import datetime
from pathlib import Path

import pymupdf

from .calc import IMAGE_EXTS, slugify
from .config import PDF_DIR
from .pdf_report import build_report


def build_pdf(rec, cfg, used=None):
    """Build the PDF with a unique filename (so history entries never overwrite each other)."""
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"Solar_Report_{slugify(rec['company'])}_{stamp}"
    name, n = base, 1
    while (PDF_DIR / f"{name}.pdf").exists() or (used is not None and name in used):
        n += 1; name = f"{base}_{n}"
    if used is not None:
        used.add(name)
    return str(build_report(rec, cfg, PDF_DIR / f"{name}.pdf"))


def pdf_to_png(pdf, dpi=110):
    doc = pymupdf.open(str(pdf))
    try:
        return doc[0].get_pixmap(dpi=dpi).tobytes("png")
    finally:
        doc.close()


def make_zip(groups):
    """groups: {folder: [paths]} -> zip bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, paths in groups.items():
            for p in paths:
                p = Path(p)
                if p.is_file():
                    z.write(p, f"{folder}/{p.name}")
    return buf.getvalue()


def save_uploads(files, dest):
    """Save uploaded images (or ZIPs of images) to dest. Returns number of images saved."""
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in files or []:
        suf = Path(f.name).suffix.lower()
        if suf == ".zip":
            with zipfile.ZipFile(io.BytesIO(f.getvalue())) as z:
                for info in z.infolist():
                    nm = Path(info.filename).name
                    if info.is_dir() or nm.startswith(".") or Path(nm).suffix.lower() not in IMAGE_EXTS:
                        continue
                    (dest / nm).write_bytes(z.read(info)); n += 1
        elif suf in IMAGE_EXTS:
            (dest / Path(f.name).name).write_bytes(f.getvalue()); n += 1
    return n
