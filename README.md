# CLEARPROP — Property Data Intelligence

**Challenge:** New Western Software Development Intern Build Challenge  
**Selected track:** Track 3 — Messy Property Data  
**Stack:** Python, Streamlit, pandas, Supabase PostgreSQL, SQLite (local development), unittest

CLEARPROP takes messy property listing records from a CSV and produces a reviewable, auditable dataset. It standardizes safe formatting inconsistencies, flags suspicious or missing values, detects exact and possible duplicate candidates, records human decisions, and exports only approved records.

> The included sample data is synthetic and reproducible. It is not a claim about real property listings. The original source row is retained next to the normalized row. For the actual challenge evaluation, import the official [`messy-properties.csv`](https://github.com/manpow/intern-build-challenge/blob/main/data/messy-properties.csv) file through the UI; the built-in dataset exists only as an immediately available demo.

## The 30-second product story

1. Import a CSV from the **Import data** screen, or load the built-in synthetic demo.
2. Review the Overview: total records, approved records, items awaiting review, safe corrections, and issue counts.
3. Open the Review queue. Compare original and normalized values, inspect duplicate candidates side by side, correct a field, approve a retained record, or reject a duplicate/outlier.
4. Export only approved rows as a CSV.
5. Inspect the Audit trail to see who changed what, before and after, and why.

## Product decisions and data rules

### Safe automatic normalization

- Trim/collapse whitespace and standardize casing for known display fields.
- Standardize known city aliases (`Kansas Cty` → `Kansas City`) and source labels.
- Parse numeric values containing commas, currency symbols, or a recognized square-foot suffix (for example `$144,000.0` and `2,630 sqft`).
- Convert recognized date formats to ISO `YYYY-MM-DD`.
- Store state abbreviations uppercase.

The raw source dictionary is never overwritten. Automatic changes are recorded with field, before value, after value, and reason.

### Things the system deliberately does not guess

- Missing ZIP codes are not inferred from city/state.
- Missing beds, baths, square footage, prices, and other numeric values are not filled with averages or defaults.
- Suspicious prices or square footage are not silently corrected.
- Duplicate candidates are not automatically merged and conflicting values are not silently selected.

### Duplicate rule

- **Exact candidate:** normalized address + city + state match. ZIP is excluded because the challenge explicitly includes bad/missing ZIP codes.
- **Property-ID conflict:** the same non-empty source property `id` appears with different address details. This is flagged as an identity conflict, not assumed to be a duplicate truth.
- **Possible candidate:** same city/state, same leading street number, and normalized address string similarity ≥ 0.93.
- Both rules only create a review group. A human compares source and property values, approves the retained row, and rejects duplicate copies. No row is deleted during the scan.

This is a pragmatic matching heuristic for synthetic and small-batch data, not a universal property identity system. It may miss differently formatted addresses and may create false positives; human confirmation is therefore required.

### Validation rules

- Required for a trusted record: address, city, state and list price.
- State must be a two-letter abbreviation.
- ZIP must contain exactly five digits.
- Plausibility checks flag list price outside $10,000–$3,000,000, square footage outside 400–10,000, bedrooms/bathrooms outside 0–20, and year built outside 1700–2035.
- Missing beds, baths or square footage is reviewable, not auto-rejected.

These thresholds are explicit demo assumptions, not authoritative underwriting rules. They should be configurable and validated against a company's market and data sources before production use.

## Persistence and deployment architecture

- Local development uses a SQLite database file (`clearprop_local.db`).
- Public deployment must use Supabase PostgreSQL. Import batches, raw/normalized records, review status and audit events are stored in database tables.
- `sql/schema.sql` creates the tables and indexes. Row Level Security is enabled; the Streamlit server connects using a server-side secret key.
- Do not put the Supabase service-role/secret key in frontend code, screenshots, Git history, or a public README. Add it only to local ignored secrets or Streamlit Community Cloud's Secrets interface.

A local SQLite file is not a valid persistence strategy for a redeployable cloud submission. Do not submit the deployed app until Supabase has been configured and the persistence smoke test below passes.

## Run locally (Windows PowerShell)

```powershell
cd clearprop
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit, normally `http://localhost:8501`.

To rebuild the narrated storyboard video, install `tools/requirements-video.txt` and FFmpeg (including `ffprobe`), then run `python tools/create_walkthrough.py --out CLEARPROP_walkthrough_preview.mp4`. The script uses eSpeak where available, or `pyttsx3` as a fallback. The generated video is a pre-deployment storyboard preview, not a substitute for recording the deployed app.

### Run core tests

```powershell
python -m unittest discover -s tests -v
```

The 12 tests cover currency/unit parsing, date normalization and ambiguity, non-inference of missing ZIPs, auditable whitespace normalization, outlier handling, exact duplicate routing, property-ID conflicts, near-duplicate matching, house-number mismatch protection, issue summaries and SQLite audit persistence.

## Free deployment guide (Streamlit Community Cloud + Supabase)

The intended free-tier setup is **Streamlit Community Cloud** for the app and **Supabase Free** for persistent PostgreSQL. Free plans and quotas can change; confirm current limits before deploying. Supabase Free projects can pause after a week of inactivity, so this is suitable for an evaluation demo but does not provide a production uptime guarantee.

1. Create a free GitHub repository and push this entire project folder. Keep `.streamlit/secrets.toml` out of Git.
2. Create a free Supabase project. Open its SQL Editor and run the complete contents of `sql/schema.sql` once.
3. In Supabase project settings, copy the Project URL and a server-side secret/service-role API key. Never use a secret key in browser-side code.
4. On Streamlit Community Cloud, sign in with GitHub, choose **Create app**, select the repository and branch, set the main file to `app.py`, then open **Advanced settings**.
5. Paste the following into the app's Secrets box, replacing the placeholders:

```toml
SUPABASE_URL = "https://YOUR-PROJECT-REF.supabase.co"
SUPABASE_KEY = "YOUR-SERVER-SIDE-SUPABASE-SECRET"
```

6. Deploy. The sidebar must show **PostgreSQL connected**, not **Local SQLite mode**.
7. Load the synthetic demo, approve/reject at least one review item, refresh the app, and confirm the decision remains. Then push a harmless README change to GitHub (causing a redeploy) and confirm the same records still exist.
8. Open the deployed public URL in a private/incognito window to verify no login wall or owner session is required.

Official deployment references:
- Streamlit Community Cloud: https://docs.streamlit.io/deploy/streamlit-community-cloud
- Streamlit secrets: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management
- Streamlit + Supabase connection: https://docs.streamlit.io/develop/tutorials/databases/supabase
- Supabase pricing/free plan: https://supabase.com/pricing

## Pre-submission verification checklist

- [ ] Supabase is connected in the deployed app; no SQLite warning is visible.
- [ ] Seed CSV can be imported through the UI (do not modify the source file by hand).
- [ ] A refresh preserves the import, review decision and audit event.
- [ ] A GitHub-triggered redeploy preserves those records.
- [ ] Exact duplicate candidates are visible and can be resolved without silent merging.
- [ ] The export contains only approved records.
- [ ] Tests pass locally and the command is shown in this README.
- [ ] Video walkthrough is 3–5 minutes and shows the deployed app, not only a storyboard.
- [ ] AI interaction history and one-page logs are accurate; do not fabricate tool conversations.
- [ ] The final email includes the real public deployment URL, repo URL and Google Drive video URL.

## Known limitations / next improvements

- Address matching is intentionally conservative and not geospatial. A production system should incorporate parcel identifiers, standardized address parsing, source-specific provenance and human-tuned match thresholds.
- The current app is a single shared demo workspace without user accounts or role-based permissions. It uses synthetic data only; it is not designed for confidential property or customer records.
- Source precedence is not used to silently overwrite conflicting listing values. The present implementation exposes source/value differences for a human choice; a production system should define per-field trust policies with business owners.
- The current SQL schema is suitable for this public, synthetic-data evaluation. Production use would need authenticated users, tenant isolation, stronger audit immutability, retention/rollback controls, observability and backups.

## Repository map

```text
clearprop/
├── app.py                       # Streamlit product UI
├── core/
│   ├── normalizer.py             # Safe normalization + validation rules
│   ├── pipeline.py               # Ingestion, duplicate candidates, summaries
│   ├── store.py                  # SQLite / Supabase persistence adapters
│   └── demo.py                   # Reproducible synthetic records
├── demo_data/                   # Generated demo CSV
├── docs/
│   ├── AI_LOG.md
│   ├── AI_INTERACTION_TRANSCRIPT.md
│   └── DECISION_LOG.md
├── sql/schema.sql                # Supabase schema + RLS
├── tests/test_pipeline.py        # Core logic unit tests
├── tools/create_walkthrough.py   # Python-coded narrated video generator
├── requirements.txt
└── README.md
```
