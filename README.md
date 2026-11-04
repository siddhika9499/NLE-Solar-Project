# ☀️ NLE Solar Report Studio

Branded rooftop-solar PDF reports + email sending, as a local web app (Streamlit).
No database, no separate backend: one Python process, files saved in `output/`.

## Run in VS Code
1. Open this folder in VS Code (`File → Open Folder`).
2. Open a terminal (`Ctrl+`` `) and run **one** of:
   - Windows: `run.bat`
   - Mac/Linux: `./run.sh`
   
   (First time it creates `.venv` and installs the packages; it then opens the app in your browser at http://localhost:8501.)
3. Manual way: `python -m venv .venv` → activate → `pip install -r requirements.txt` → `streamlit run app.py`
4. To debug: press **F5** (config "NLE Solar App (Streamlit)" is included). Select the `.venv` interpreter when VS Code asks.

## Sending email (Gmail)
Create a Google **App Password** (Google Account → Security → 2-Step Verification → App passwords).
Either type it in the app's sidebar (kept only in memory) or copy `.env.example` → `.env` and fill it in.

## Feature 1 – Single company (form)
Company name, Google Maps link, industry type, rooftop area(s), satellite screenshot (+ optional email).
The app calculates capacity, generation, annual return, CO₂, trees, cost and payback, and builds the PDF.
Then preview: **Report · All numbers · Site image & chart · Email draft**. The email draft is fully editable,
with a live HTML preview, **Send test to myself**, and **Send to client** (needs a confirmation tick).
The location name is auto-detected from the Maps link if you leave it blank (needs internet; optional).

## Feature 2 – Bulk (Excel + images)
Upload the Excel + all satellite images (or one ZIP). Images match by Excel row number (`3.png` = row 3),
an `Image` column, or the company name. Then: generate all → preview each company (PDF + editable email) →
tick who to send → choose **Dry run / Test (to me) / LIVE** → results, run-summary Excel and ZIP download.
LIVE needs you to type `SEND`. Companies already SENT are skipped on re-runs (`output/logs/send_log.csv`).
A blank Excel template can be downloaded from the Bulk page.

## Feature 3 – Report history
Every newly generated single or bulk report is saved to **Report history**, including reports that have not
been emailed. Select a report to preview or download its PDF, edit and send its email, mark it as already sent,
or permanently delete its history entry and PDF. History and sent status persist in
`output/logs/report_history.sqlite3`; generated PDF filenames are made unique so newer reports do not overwrite
older history entries.

## Settings page
Contact person/phone/email (PDF footer + email signature — **replace the placeholder phone `9988xyz` and email `contact@example.com`**),
subject template, tariff, and all calculation factors (same formulas as your Excel). Saved in `config.json`.

## Folder map
```
app.py            the UI
nle/calc.py       Excel reading, validation, formulas
nle/pdf_report.py PDF + chart design (ported from the notebook)
nle/emailer.py    email draft, Gmail sender, send log
nle/pipeline.py   PDF/ZIP helpers      nle/geo.py  Maps link -> location
assets/logo.png   brand logo           sample_data/  your Excel
output/           pdf/, charts/, email_previews/, logs/ (send log + report history database)
```
