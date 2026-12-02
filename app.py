from __future__ import annotations

import csv
import tempfile
from datetime import date
from pathlib import Path

import streamlit as st

from clean import DEFAULT_WINDOW_END, DEFAULT_WINDOW_START, STATUS_ORDER, clean_renewals

st.set_page_config(page_title="PKHosting Renewals Cleanup", page_icon="📊", layout="wide")

st.title("📊 Subscription Renewals Data Cleaning & Audit Pipeline")
st.caption("Cleans messy billing records, resolves duplicates, logs audit issues, and calculates collectible PKR revenue.")

st.sidebar.header("Pipeline Settings")
uploaded_file = st.sidebar.file_uploader("Upload raw renewals CSV (optional)", type=["csv"])
window_start = st.sidebar.date_input("Renewal window start", value=date.fromisoformat(DEFAULT_WINDOW_START))
window_end = st.sidebar.date_input("Renewal window end", value=date.fromisoformat(DEFAULT_WINDOW_END))

with tempfile.TemporaryDirectory() as tmpdir:
    tmp_path = Path(tmpdir)
    if uploaded_file is not None:
        raw_path = tmp_path / "uploaded_raw.csv"
        raw_path.write_bytes(uploaded_file.getvalue())
        source_label = f"Uploaded: `{uploaded_file.name}`"
    else:
        raw_path = Path("renewals_raw.csv")
        source_label = "Default dataset: `renewals_raw.csv` (34 rows)"

    clean_out = tmp_path / "clean.csv"
    issues_out = tmp_path / "issues.csv"

    summary = clean_renewals(
        input_csv=raw_path,
        clean_csv=clean_out,
        issues_csv=issues_out,
        window_start=window_start.isoformat(),
        window_end=window_end.isoformat(),
    )

    clean_bytes = clean_out.read_bytes()
    issues_bytes = issues_out.read_bytes()
    clean_rows = list(csv.DictReader(clean_out.open("r", encoding="utf-8")))
    issue_rows = list(csv.DictReader(issues_out.open("r", encoding="utf-8")))

st.info(f"**Source:** {source_label} | **Window:** `{summary.window_start}` to `{summary.window_end}`")

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Rows In", summary.rows_in)
c2.metric("Valid Kept", summary.kept)
c3.metric("Dropped", summary.dropped)
c4.metric("Flagged (Kept)", summary.flagged)
c5.metric(f"Billable Due ({summary.window_count})", f"PKR {summary.window_total_pkr:,.2f}")

st.subheader("Totals by Subscription Status")
status_table = [
    {
        "Status": s,
        "Records": summary.status_counts.get(s, 0),
        "Total PKR": f"{summary.status_sums_pkr.get(s, 0):,.2f}",
        "Billable": "Yes" if s in {"active", "pending_renewal"} else "No",
    }
    for s in STATUS_ORDER
]
st.dataframe(status_table, use_container_width=True, hide_index=True)

tab_clean, tab_issues = st.tabs([f"✅ Cleaned Data ({len(clean_rows)})", f"🧾 Audit Log ({len(issue_rows)})"])
with tab_clean:
    st.dataframe(clean_rows, use_container_width=True, hide_index=True)
    st.download_button("Download clean.csv", data=clean_bytes, file_name="clean.csv", mime="text/csv")
with tab_issues:
    st.dataframe(issue_rows, use_container_width=True, hide_index=True)
    st.download_button("Download issues.csv", data=issues_bytes, file_name="issues.csv", mime="text/csv")
