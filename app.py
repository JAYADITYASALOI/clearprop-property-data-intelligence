from __future__ import annotations

import io
import json
from datetime import datetime

import pandas as pd
import streamlit as st

from core.demo import make_demo_rows
from core.normalizer import normalize_record
from core.pipeline import process_rows, summarize
from core.store import build_store

st.set_page_config(page_title="CLEARPROP | Property Data Intelligence", page_icon="⌂", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');
:root { --ink:#172b4d; --muted:#68778d; --blue:#275dad; --mint:#dff4eb; --border:#e5eaf1; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.block-container { padding-top: 1.35rem; padding-bottom: 3rem; max-width: 1440px; }
h1,h2,h3 { font-family:'Manrope',sans-serif; letter-spacing:-.03em; color:var(--ink); }
[data-testid="stMetric"] { background:#fff; border:1px solid var(--border); border-radius:14px; padding:16px 18px; box-shadow:0 3px 16px rgba(24,43,77,.035); }
[data-testid="stMetricLabel"] { color:#68778d; font-weight:600; }
[data-testid="stMetricValue"] { color:#172b4d; font-family:'Manrope',sans-serif; }
div[data-testid="stTabs"] button { font-weight:600; }
section[data-testid="stSidebar"] { background:#f7f9fc; border-right:1px solid var(--border); }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius:14px; }
div.stButton > button { border-radius:9px; font-weight:600; }
div.stDownloadButton > button { border-radius:9px; font-weight:600; }
.cp-kicker { color:#52709a; font-size:.72rem; font-weight:800; letter-spacing:.13em; text-transform:uppercase; }
.cp-subtitle { color:#68778d; margin-top:-.5rem; }
.cp-card { background:#fff; border:1px solid #e5eaf1; border-radius:14px; padding:16px 18px; }
.cp-pill { display:inline-block; padding:4px 9px; border-radius:999px; font-size:11px; font-weight:700; background:#eef3fb; color:#28558e; }
.cp-warning { background:#fff7e7; border:1px solid #f4d9a3; padding:12px 14px; border-radius:10px; color:#745015; }
.cp-success { background:#eaf7f0; border:1px solid #ccebd9; padding:12px 14px; border-radius:10px; color:#1d6845; }
[data-testid="stDataFrame"] { border:1px solid var(--border); border-radius:10px; overflow:hidden; }
</style>
""", unsafe_allow_html=True)


def _get_secret_value(name: str):
    try:
        return st.secrets.get(name)
    except Exception:
        return None


@st.cache_resource
def get_repository():
    return build_store(st.secrets)


store, store_kind = get_repository()


def money(value):
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"


def load_csv(uploaded_file) -> list[dict]:
    frame = pd.read_csv(uploaded_file, dtype=str, keep_default_na=False)
    if frame.empty:
        raise ValueError("The uploaded CSV contains no data rows.")
    if len(frame.columns) < 2:
        raise ValueError("The file must contain a header row and at least two columns.")
    return frame.to_dict(orient="records")


def current_batches():
    try:
        return store.list_batches()
    except Exception as exc:
        st.error(f"Database read failed: {exc}")
        return []


def selected_batch_id(batches):
    if not batches:
        return None
    options = {f"{b.get('source_name','Import')} · {str(b.get('created_at',''))[:16]} · {b.get('total_records',0)} rows · {str(b.get('id',''))[:6]}": b["id"] for b in batches}
    chosen = st.selectbox("Import batch", list(options.keys()), key="batch_selector")
    return options[chosen]


def count_issue_codes(records):
    counts = {}
    for record in records:
        issues = record.get("issues") or []
        for issue in issues:
            code = issue.get("code", "UNKNOWN")
            counts[code] = counts.get(code, 0) + 1
    return counts


# Sidebar / global framing
with st.sidebar:
    st.markdown("<div class='cp-kicker'>Property operations</div>", unsafe_allow_html=True)
    st.markdown("# ⌂ CLEARPROP")
    st.caption("Property Data Intelligence")
    st.divider()
    page = st.radio("Workspace", ["Overview", "Import data", "Review queue", "Clean export", "Audit trail"], label_visibility="collapsed")
    st.divider()
    if store_kind == "supabase":
        st.success("PostgreSQL connected", icon="🟢")
    else:
        st.warning("Local SQLite mode", icon="🧪")
        st.caption("For a public deployment, configure Supabase secrets. Local SQLite files do not survive a cloud redeploy.")
    st.caption("Demo data is synthetic. No real personal data is used.")

st.markdown("<div class='cp-kicker'>TRUST THE RECORD, NOT THE SPREADSHEET</div>", unsafe_allow_html=True)
col_brand, col_meta = st.columns([3, 1])
with col_brand:
    st.title("Property data, made dependable.")
    st.markdown("<p class='cp-subtitle'>Normalize safe inconsistencies. Surface risky conflicts. Keep every human decision auditable.</p>", unsafe_allow_html=True)
with col_meta:
    st.markdown("<div style='text-align:right;padding-top:18px;color:#68778d;font-size:12px'>CLEARPROP / BUILD 01<br>DETERMINISTIC QUALITY ENGINE</div>", unsafe_allow_html=True)

if store_kind == "sqlite":
    st.markdown("<div class='cp-warning'><b>Persistence setup required before submission.</b> The local preview uses SQLite. Create a free Supabase project, run <code>sql/schema.sql</code>, and add the project URL and service-role key to Streamlit secrets before deploying. The app will then use persistent PostgreSQL.</div>", unsafe_allow_html=True)

batches = current_batches()

if page == "Import data":
    st.subheader("Bring a source into the quality pipeline")
    st.write("Upload the original messy CSV. CLEARPROP preserves the raw row, applies only reversible formatting corrections, validates the result, and routes uncertain records to review.")
    upload_tab, demo_tab = st.tabs(["Upload CSV", "Try synthetic demo data"])
    with upload_tab:
        uploaded = st.file_uploader("Choose a CSV file", type=["csv"], help="The source file is never modified. Its original row is stored alongside the normalized version.")
        if uploaded:
            st.caption(f"{uploaded.name} · {uploaded.size:,} bytes")
            try:
                preview_rows = load_csv(uploaded)
                st.dataframe(pd.DataFrame(preview_rows).head(8), use_container_width=True, hide_index=True)
                st.info(f"Previewing {len(preview_rows):,} source rows. No database writes have happened yet.")
                if st.button("Run quality scan and save batch", type="primary", use_container_width=True):
                    with st.spinner("Normalizing, validating and finding duplicate candidates…"):
                        processed = process_rows(preview_rows)
                        summary = summarize(processed)
                        batch_id = store.create_batch(uploaded.name, processed, summary)
                    st.session_state["last_import_batch"] = batch_id
                    st.success(f"Import complete: {summary['total']} records scanned, {summary['needs_review']} sent to human review, {summary['auto_changes']} safe corrections recorded.")
                    st.rerun()
            except Exception as exc:
                st.error(f"Could not read this CSV: {exc}")
    with demo_tab:
        st.write("Load 78 deterministic synthetic records with casing noise, currency strings, unit suffixes, missing ZIP codes, outliers and intentional duplicate candidates. This gives reviewers a ready-to-explore example without real personal data.")
        if st.button("Load synthetic demo batch", type="primary", use_container_width=True):
            rows = make_demo_rows()
            processed = process_rows(rows)
            summary = summarize(processed)
            batch_id = store.create_batch("CLEARPROP synthetic demo · 78 rows", processed, summary)
            st.session_state["last_import_batch"] = batch_id
            st.success("Synthetic demo batch saved.")
            st.rerun()
    with st.expander("What the scanner will and will not do"):
        st.markdown("""
        **Automatically correct:** whitespace, known city aliases, standard display casing, parseable currency separators, square-foot suffixes and recognized date formats.

        **Never guess:** missing ZIP codes, bedrooms, bathrooms, prices, square footage, or which conflicting listing value is correct.

        **Route to a person:** invalid identifiers, implausible values, missing essentials, and exact or possible duplicate matches.
        """)

elif page == "Review queue":
    st.subheader("Human review queue")
    batch_id = selected_batch_id(batches)
    if not batch_id:
        st.info("Import a CSV or load the synthetic demo to start reviewing records.")
    else:
        pending = store.list_records(batch_id=batch_id, status="needs_review")
        st.caption(f"{len(pending)} records need a decision in this batch.")
        if not pending:
            st.success("The review queue is clear for this batch.")
        else:
            pending.sort(key=lambda r: (0 if r.get("duplicate_group") else 1, str(r.get("record_id"))))
            labels = []
            by_label = {}
            for row in pending:
                addr = row["normalized_record"].get("address", "Unknown address")
                city = row["normalized_record"].get("city", "")
                label = f"{row['record_id']} · {addr}, {city} · {len(row.get('issues') or [])} flags"
                labels.append(label); by_label[label] = row
            selected_label = st.selectbox("Choose a record", labels)
            item = by_label[selected_label]
            normalized = item["normalized_record"]
            raw_record = item["raw_record"]
            left, right = st.columns([1, 1])
            with left:
                st.markdown("**Original source row**")
                st.json(raw_record, expanded=True)
            with right:
                st.markdown("**Current normalized version**")
                st.json(normalized, expanded=True)
            if item.get("duplicate_group"):
                group_items = [r for r in store.list_records(batch_id=batch_id) if r.get("duplicate_group") == item["duplicate_group"]]
                with st.container(border=True):
                    st.markdown(f"**Duplicate candidate group · {item['duplicate_group']}**")
                    st.caption("CLEARPROP does not merge records automatically. Compare the candidates and decide which row to retain.")
                    compare_rows = []
                    for candidate in group_items:
                        c = candidate["normalized_record"]
                        compare_rows.append({"Record": candidate["record_id"], "Source": c.get("source"), "Address": c.get("address"), "City": c.get("city"), "ZIP": c.get("zip"), "List price": money(c.get("list_price")), "Status": candidate["status"], "Batch row": candidate["id"][:8]})
                    st.dataframe(pd.DataFrame(compare_rows), use_container_width=True, hide_index=True)
            if item.get("issues"):
                st.markdown("**Why this record was flagged**")
                for issue in item["issues"]:
                    st.warning(f"{issue.get('code')} · {issue.get('field')}: {issue.get('message')}")
            st.markdown("**Correct the fields that need a human decision**")
            edit_fields = ["address", "city", "state", "zip", "beds", "baths", "sqft", "list_price"]
            edited = {}
            edit_cols = st.columns(4)
            for i, field in enumerate(edit_fields):
                with edit_cols[i % 4]:
                    edited[field] = st.text_input(field.replace("_", " ").title(), value="" if normalized.get(field) is None else str(normalized.get(field, "")), key=f"edit_{item['id']}_{field}")
            reviewer = st.text_input("Reviewer", value="Reviewer", key=f"reviewer_{item['id']}")
            reason = st.text_input("Decision note (required)", placeholder="e.g. Confirmed against the signed listing sheet", key=f"reason_{item['id']}")
            actions = st.columns(3)
            with actions[0]:
                if st.button("Save corrections", key=f"save_{item['id']}", use_container_width=True):
                    merged = dict(normalized)
                    merged.update(edited)
                    corrected, _, remaining_issues = normalize_record(merged)
                    # Duplicate status is a relational issue; editing one row cannot resolve the group.
                    remaining_issues.extend([issue for issue in (item.get("issues") or []) if issue.get("code", "").startswith("DUPLICATE_")])
                    if not reason.strip():
                        st.error("Add a short decision note before saving.")
                    else:
                        store.update_record(item["id"], "needs_review", corrected, remaining_issues, reviewer.strip() or "Reviewer", reason.strip())
                        st.success("Corrections saved and sent back through validation. Review again before approval.")
                        st.rerun()
            with actions[1]:
                if st.button("Approve reviewed record", type="primary", key=f"approve_{item['id']}", use_container_width=True):
                    if not reason.strip():
                        st.error("Add a decision note to preserve the audit trail.")
                    else:
                        # Approved issues move into the immutable before/after audit event.
                        store.update_record(item["id"], "approved", normalized, [], reviewer.strip() or "Reviewer", "Human approval: " + reason.strip())
                        st.success("Record approved. Original flags remain visible in its audit history.")
                        st.rerun()
            with actions[2]:
                if st.button("Reject record", key=f"reject_{item['id']}", use_container_width=True):
                    if not reason.strip():
                        st.error("Add a decision note before rejection.")
                    else:
                        store.update_record(item["id"], "rejected", normalized, item.get("issues") or [], reviewer.strip() or "Reviewer", "Human rejection: " + reason.strip())
                        st.success("Record rejected and decision logged.")
                        st.rerun()

elif page == "Clean export":
    st.subheader("Export trusted records")
    batch_id = selected_batch_id(batches)
    if not batch_id:
        st.info("No import batches yet.")
    else:
        all_rows = store.list_records(batch_id=batch_id)
        approved = [r for r in all_rows if r["status"] == "approved"]
        rejected = sum(r["status"] == "rejected" for r in all_rows)
        pending = sum(r["status"] == "needs_review" for r in all_rows)
        c1, c2, c3 = st.columns(3)
        c1.metric("Approved", len(approved)); c2.metric("Still in review", pending); c3.metric("Rejected", rejected)
        if approved:
            export_rows = [r["normalized_record"] for r in approved]
            csv_bytes = pd.DataFrame(export_rows).to_csv(index=False).encode("utf-8")
            st.dataframe(pd.DataFrame(export_rows), use_container_width=True, hide_index=True)
            st.download_button("Download approved records · CSV", data=csv_bytes, file_name=f"clearprop-approved-{batch_id[:8]}.csv", mime="text/csv", type="primary")
        else:
            st.info("No approved records in this batch yet. Resolve the review queue first.")
        st.caption("Only approved records are included. Pending and rejected rows are excluded from the clean export.")

elif page == "Audit trail":
    st.subheader("A record of every human decision")
    batch_id = selected_batch_id(batches)
    if not batch_id:
        st.info("No audit history yet. Review a record to create an audit event.")
    else:
        events = store.audit_for_batch(batch_id)
        if events:
            view_rows = []
            for event in events:
                view_rows.append({
                    "When": event.get("created_at"), "Action": event.get("action"),
                    "Actor": event.get("actor"), "Reason": event.get("reason"),
                    "Record": str(event.get("record_pk", ""))[:8],
                })
            st.dataframe(pd.DataFrame(view_rows), use_container_width=True, hide_index=True)
            with st.expander("Inspect full before/after state"):
                for event in events:
                    st.markdown(f"**{event.get('actor')} · {event.get('reason')}**")
                    st.json({"before": event.get("before_state"), "after": event.get("after_state")}, expanded=False)
        else:
            st.info("No review decisions have been recorded for this batch.")

else:  # Overview
    st.subheader("Operations overview")
    if not batches:
        st.markdown("<div class='cp-card'><div class='cp-kicker'>No imports yet</div><h3>Start with a source file or a synthetic demo.</h3><p style='color:#68778d'>Import a messy property CSV to see normalization, duplicate detection, review routing and clean export in one workflow.</p></div>", unsafe_allow_html=True)
        if st.button("Load synthetic demo batch", type="primary"):
            rows = make_demo_rows(); processed = process_rows(rows); summary = summarize(processed)
            batch_id = store.create_batch("CLEARPROP synthetic demo · 78 rows", processed, summary)
            st.session_state["last_import_batch"] = batch_id
            st.rerun()
    else:
        batch_id = selected_batch_id(batches)
        rows = store.list_records(batch_id=batch_id)
        summary = summarize(rows)
        batch_meta = next((b for b in batches if b.get("id") == batch_id), {})
        original_summary = batch_meta.get("summary") or {}
        original_issue_total = sum((original_summary.get("issue_counts") or {}).values())
        current_issue_total = sum(len(r.get("issues") or []) for r in rows if r.get("status") == "needs_review")
        a, b, c, d = st.columns(4)
        a.metric("Records scanned", f"{summary['total']:,}")
        b.metric("Approved", f"{summary['approved']:,}")
        c.metric("Needs a decision", f"{summary['needs_review']:,}")
        d.metric("Safe corrections", f"{summary['auto_changes']:,}")

        st.markdown("### Quality signal")
        approved_pct = (summary["approved"] / summary["total"] * 100) if summary["total"] else 0
        pending_pct = (summary["needs_review"] / summary["total"] * 100) if summary["total"] else 0
        p1, p2 = st.columns([2, 1])
        with p1:
            st.progress(int(approved_pct), text=f"{approved_pct:.0f}% approved · {pending_pct:.0f}% awaiting review")
            st.caption("Quality signal is the share of records approved after automated checks or human review. It is not a claim that every source value is objectively true.")
        with p2:
            st.markdown(f"<div class='cp-card'><div class='cp-kicker'>Review backlog</div><div style='font:800 34px Manrope;color:#172b4d'>{summary['needs_review']}</div><div style='color:#68778d;font-size:13px'>Records requiring a human decision</div></div>", unsafe_allow_html=True)

        st.markdown("### What the scanner found")
        before_col, after_col = st.columns(2)
        before_col.metric("Issue occurrences at import", f"{original_issue_total:,}")
        after_col.metric("Open issue occurrences now", f"{current_issue_total:,}", delta=f"{current_issue_total - original_issue_total:+,} vs import", delta_color="inverse")
        issue_counts = count_issue_codes([r for r in rows if r.get("status") == "needs_review"])
        if issue_counts:
            issue_df = pd.DataFrame([{"Issue": k.replace("_", " ").title(), "Occurrences": v} for k, v in sorted(issue_counts.items(), key=lambda x: (-x[1], x[0]))])
            chart_col, table_col = st.columns([1, 1.3])
            with chart_col:
                st.bar_chart(issue_df.set_index("Issue"), horizontal=True, height=300)
            with table_col:
                st.dataframe(issue_df, hide_index=True, use_container_width=True, height=300)
        else:
            st.success("No open validation issues in this batch.")

        st.markdown("### Recent records")
        recent = []
        for r in rows[:10]:
            n = r["normalized_record"]
            recent.append({"Record": r["record_id"], "Address": n.get("address"), "City": n.get("city"), "List price": money(n.get("list_price")), "Flags": len(r.get("issues") or []), "Status": r["status"].replace("_", " ").title()})
        st.dataframe(pd.DataFrame(recent), use_container_width=True, hide_index=True)

    st.markdown("---")
    x1, x2, x3 = st.columns(3)
    with x1:
        st.markdown("**01 · Standardize**")
        st.caption("Fix casing, whitespace and parseable formats without inventing missing data.")
    with x2:
        st.markdown("**02 · Review**")
        st.caption("Route outliers, missing essentials and duplicate candidates to a human.")
    with x3:
        st.markdown("**03 · Trust & export**")
        st.caption("Persist every decision, then export only records approved by a reviewer.")

st.markdown("<div style='padding-top:28px;color:#8793a4;font-size:11px;text-align:center'>CLEARPROP · SYNTHETIC EVALUATION DATA · HUMAN-IN-THE-LOOP DATA QUALITY</div>", unsafe_allow_html=True)
