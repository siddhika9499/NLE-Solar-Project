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
Company name, Google Maps link, location, industry (Industrial by default), rooftop area plus an optional additional area, and tilt (south, north, east or west), satellite screenshot (+ optional email). North-facing area is counted at 50%. Auto-detected locations are shown for review before report generation.
The app calculates capacity, generation, annual return, CO₂, trees, cost and payback, and builds the PDF.
Then preview: **Report · All numbers · Site image & chart · Email draft**. The email draft is fully editable,
with a live HTML preview, **Send test to myself**, and **Send to client** (needs a confirmation tick).
Enter a location name or provide a Maps link that can be used to detect one. A location is required;
when only a location is entered, the report creates a Google Maps search link automatically.

## Feature 2 – Bulk (Excel + images)
Upload the Excel + all satellite images (or one ZIP). Images match by Excel row number (`3.png` = row 3),
an `Image` column, or the company name. Then: generate all → preview each company (PDF + editable email) →
tick who to send → choose **Dry run / Test (to me) / LIVE** → results, run-summary Excel and ZIP download.
LIVE needs you to type `SEND`. Companies already SENT are skipped on re-runs (`output/logs/send_log.csv`).
A blank Excel template can be downloaded from the Bulk page.
The new template uses one **Rooftop Area** and a **Tilt** value; existing workbooks with Area 1 / Area 2 / Area 3 remain supported.
Each row must include a location; a Google Maps search link is generated if the Link cell is blank.

## Feature 3 – Report history
Every newly generated single or bulk report is saved to **Report history**, including reports that have not
been emailed. Select a report to preview or download its PDF, edit and send its email, mark it as already sent,
or permanently delete its history entry and PDF. History and sent status persist in
`output/logs/report_history.sqlite3`; generated PDF filenames are made unique so newer reports do not overwrite
older history entries.

## Settings page
Contact person/phone/email for the PDF footer and email signature,
subject template, tariff, and all calculation factors (same formulas as your Excel). Saved in `config.json`.

## Folder map
```
app.py            the UI
nle/calc.py       Excel reading, validation, formulas
nle/pdf_report.py PDF layout + per-company chart (optional QR image: assets/qr.png)
nle/emailer.py    email draft, Gmail sender, send log
nle/pipeline.py   PDF/ZIP helpers      nle/geo.py  Maps link -> location
assets/logo.png   brand logo           sample_data/  your Excel
output/           pdf/, charts/, email_previews/, logs/ (send log + report history database)
```

## What changed in this version
- **New report design** (green theme, circles). To include a QR code, add your own image as `assets/qr.png`.
- **Personalised chart**: annual generation = capacity × 3.8 × 365; each month = annual × that month's share
  (Jan 9.03 %, Feb 8.74 % … from your Excel). Edit the shares in Settings, or per company under *Advanced*.
- **Maps button** (📍) next to the Google Maps link box opens Google Maps in a new tab.
- App theme changed to green; header now shows only the logo and "Solar Report Studio".
- Trees = annual kWh ÷ 60 (setting "kWh per tree"); cost = capacity × ₹32,000.
