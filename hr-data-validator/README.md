# 🧹 Messy HR Data Validator & Health Dashboard

Upload any onboarding CSV → every row is validated by **deterministic code** with a plain-English reason per failure →
see a health dashboard → download **Clean Records** and **Error Report** CSVs. **Aadhaar is masked everywhere**
(`XXXX-XXXX-1234`) — in the UI and in both exports.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py                                    # then click "Load Sample Messy CSV"

pip install -r requirements-dev.txt && pytest -q        # 117 tests
python generate_sample.py                               # regenerate data/sample_messy_hr.csv
```
Hosted option: push to GitHub → share.streamlit.io → pick `app.py`.

## Layout

| File | Role |
|---|---|
| `validators.py` | Pure per-field rules + Aadhaar Verhoeff + masking. No Streamlit/pandas. |
| `pipeline.py` | CSV parsing, column auto-mapping, row validation, duplicate detection, summaries, safe export. |
| `app.py` | Streamlit UI only (settings, mapping, dashboard, downloads). |
| `generate_sample.py` → `data/sample_messy_hr.csv` | Self-created messy data; each row carries its expected verdict. |
| `tests/` | Rule tests + a test asserting the app agrees with every sample row's expected verdict. |

## How I broke the problem down

1. **Ingest defensively** – read everything as strings (never let pandas guess types: `0987…` and `9.87E+09` are the classic corruptions). Detect encoding (UTF-8/BOM → cp1252 → latin-1) and delimiter (`, ; tab |`). Ragged rows are *flagged*, never silently shifted or dropped; blank lines are counted and ignored.
2. **Map columns** – headers are normalised and matched to aliases (`Emp ID`, `Mobile No.`, `Aadhar`, `DOJ`…). The user can override each mapping; unmapped required fields fail every row with a clear message, unmapped optional fields are skipped. Nothing crashes on missing/extra columns.
3. **Normalise, then validate** – each field returns *either* a cleaned value *or* one specific error, plus "auto-fix" notes (e.g. removed `+91`, `HR` → `Human Resources`). Row passes only if all fields pass and it isn't a duplicate.
4. **Report & export** – dashboard from the same result object; exports built from masked data only.

### Deterministic code vs AI
All validation is deterministic: rules must be auditable, repeatable and explainable per row ("why was my row rejected?"), and HR data is sensitive. **No AI sees any row data in v1.** AI is a good *assistant layer*, not a gatekeeper — see "Next".

## Rules

| Field | Rule |
|---|---|
| Employee ID | Required; letters/digits/`._/-`; `1001.0` → `1001`. **All** rows sharing an ID (case-insensitive) are flagged — the file can't tell us which is right. |
| Name | 2–100 chars; letters in any script (incl. Devanagari marks) plus `. ' -`; no digits/symbols. |
| Email | One `@`, dotted domain, no spaces/`..`; lower-cased. Probable domain typos (`gmial.com`) → *warning*, not error. |
| Phone | Indian mobile. Strips spaces/dashes/`+91`/`91`/leading `0`; 10 digits, starts 6–9, not `9999999999`; Excel sci-notation rejected. |
| Aadhaar | 12 digits (spaces/hyphens OK), not starting 0/1, not repeated digits, **Verhoeff checksum** (toggle in sidebar). |
| Date of Joining | ISO, `DD/MM/YYYY`, `DD-Mon-YYYY`, `March 3, 2023`, 2-digit years, Excel serials → ISO. Real calendar date, ≥ 1980, ≤ today + 90 days (upcoming joiners are normal in onboarding). `12/25/2023` is read as MM/DD with a note; ambiguous `03/04/2023` is read DD/MM with a "please confirm" note. |
| Department | Matched to an editable allowed list via synonyms (`HR`) and spelling tolerance (`enginering`); missing/unknown → error. |

## Sensitive-data handling
* Aadhaar is masked at the moment of validation; raw digits are never stored in any output frame, error message, export or the raw-upload preview.
* Raw-upload preview also masks any other bare 12-digit cell. Unrecognised columns are **excluded from exports by default** (opt-in; still auto-masked).
* Exports are neutralised against spreadsheet formula injection (`=`, `@`, `+cmd`) and written UTF-8-BOM so Excel renders non-ASCII names.
* A test scans every export for any unmasked 12-digit number.

## Edge cases covered (see `tests/` and the sample file)
Broken emails (`@@`, no `@`, trailing `@`, spaces, no TLD) · phones with 9/11 digits, letters, wrong first digit, `+1`, Excel `9.87654E+09`, placeholders · Aadhaar with 11/13 digits, letters, leading 0, checksum typo, sci-notation, blank, `222222222222` · impossible dates (`31/02/2023`, `2023-13-45`), text (`next monday`), blank, far-future, pre-1980 · missing / unknown / aliased / misspelt departments · duplicate and case-variant IDs, missing ID · blank rows, rows with extra/missing fields · empty file, header-only file, duplicate/blank headers, `; | tab` delimiters, cp1252 encoding, missing and unexpected columns.

## Trade-offs & known limits
* **The clean export contains only masked Aadhaar**, as the brief requires — it cannot be the system of record for the number itself. In production, tokenise/encrypt Aadhaar in a vault at ingestion and export the token.
* Checksum validation proves a number is *well-formed*, not that it *exists* (that needs UIDAI e-KYC). If your data has random 12-digit placeholders, switch the checksum off.
* Phone rules are India-mobile only (no landlines/international) by design.
* Everything runs in memory (tested at 20k rows in seconds); for >1M rows I'd stream in chunks.
* Row numbers are record numbers in the file (header = 1); a multi-line quoted cell can shift them from the spreadsheet row.

## What I'd build next
1. **Optional AI assist, never AI judge:** LLM fallback for column mapping when headers are unrecognisable (headers only — no row data) and "suggested fix" for rejected departments/emails, shown for human approval.
2. **Fix-in-place:** editable error table → re-validate → merge into clean set.
3. **Cross-file checks:** duplicate against existing HR master (by ID, email, hashed Aadhaar).
4. **Audit & governance:** run log, rule versioning, per-tenant rule config (JSON), role-based access, auto-expiring uploads.
5. **API/CLI mode** reusing `pipeline.py` for automated ingestion; per-rule metrics trend over time.

Live app: https://messy-hr-data-validator-88dnml35vgla9orskcznsl.streamlit.app/
Demo recording (2 min): https://drive.google.com/file/d/1Tu_yzjN5fQgH4BGMOaP3FE2YtiuOEH4E/view?usp=sharing
