"""Glue: record -> chart + PDF, PDF -> preview image, ZIP packaging."""
import io, zipfile, shutil
from datetime import datetime
from pathlib import Path
from .calc import slugify
from .config import PDF_DIR, CHART_DIR, ensure_dirs
from .pdf_report import make_chart, draw_report


def build_pdf(rec, cfg, used_names=None):
    ensure_dirs()
    used_names = used_names if used_names is not None else set()
    fname = f"{cfg.pdf_prefix}{slugify(rec['company'])}.pdf"
    if fname in used_names or (PDF_DIR / fname).exists():
        stem = Path(fname).stem
        suffix = datetime.now().strftime("%Y%m%d_%H%M%S")
        fname = f"{stem}_{suffix}.pdf"
        counter = 2
        while fname in used_names or (PDF_DIR / fname).exists():
            fname = f"{stem}_{suffix}_{counter}.pdf"
            counter += 1
    used_names.add(fname)
    pdf_path = PDF_DIR / fname
    chart_png = CHART_DIR / f"chart_{Path(fname).stem.replace(cfg.pdf_prefix, '')}.png"
    make_chart(rec, chart_png, cfg)
    draw_report(rec, chart_png, pdf_path, cfg)
    if not pdf_path.exists() or pdf_path.stat().st_size < 5000:
        raise RuntimeError("PDF file is empty")
    return pdf_path


def pdf_to_png(pdf_path, dpi=110):
    import pymupdf
    with pymupdf.open(str(pdf_path)) as doc:
        return doc[0].get_pixmap(dpi=dpi).tobytes("png")


def make_zip(paths_by_folder):
    """paths_by_folder: {'pdf': [Path,...], 'email_previews': [...]} -> zip bytes"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, paths in paths_by_folder.items():
            for p in paths:
                p = Path(p)
                if p.exists(): z.write(p, f"{folder}/{p.name}")
    return buf.getvalue()


def save_uploads(files, dest):
    """Save Streamlit UploadedFile objects (images or a .zip of images) safely into dest."""
    dest = Path(dest)
    if dest.exists(): shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    root = dest.resolve()
    for f in files or []:
        if f.name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(f.getvalue())) as z:
                for m in z.infolist():
                    nm = Path(m.filename).name
                    if m.is_dir() or m.filename.startswith("__MACOSX") or nm.startswith("."): continue
                    target = (dest / nm).resolve()
                    if root not in target.parents: continue
                    target.write_bytes(z.read(m)); n += 1
        else:
            (dest / Path(f.name).name).write_bytes(f.getvalue()); n += 1
    return n
