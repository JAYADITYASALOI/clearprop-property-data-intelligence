# CLEARPROP — Property Data Intelligence

**Challenge:** New Western Software Development Intern Build Challenge  
**Selected track:** Track 3 — Messy Property Data  
**Stack:** Python, Streamlit, pandas, Supabase PostgreSQL, SQLite (local development), unittest

CLEARPROP takes messy property listing records from a CSV and produces a reviewable, auditable dataset. It standardizes safe formatting inconsistencies, flags suspicious or missing values, detects exact and possible duplicate candidates, records human decisions, and exports only approved records.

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

### Run core tests

```powershell
python -m unittest discover -s tests -v
```

The 12 tests cover currency/unit parsing, date normalization and ambiguity, non-inference of missing ZIPs, auditable whitespace normalization, outlier handling, exact duplicate routing, property-ID conflicts, near-duplicate matching, house-number mismatch protection, issue summaries and SQLite audit persistence.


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
├── sql/schema.sql                # Supabase schema + RLS
├── tests/test_pipeline.py        # Core logic unit tests
├── requirements.txt
└── README.md
```
