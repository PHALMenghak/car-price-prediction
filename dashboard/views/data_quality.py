"""Data operations: persisted evidence only; never start pipeline jobs."""
import pandas as pd
import plotly.express as px
import streamlit as st
from dashboard import components as ui
from dashboard.services import analytics_service as data
from dashboard.config import STATUS_COLORS

def render(scope=None):
    ui.header("Data Operations", "Ingestion evidence, pipeline results, freshness, and data contracts across the full dataset.")
    evidence = data.operations()
    manifest, runs, batches = evidence["manifest"], evidence["runs"], evidence["batches"]
    gold = data.read_frame(data.GOLD_LISTINGS_PATH)
    silver = data.read_frame(data.SILVER_CARS_PATH)
    ml = data.read_frame(data.GOLD_ML_PATH)
    ui.kpis([("Bronze observations", f"{batches.Rows.sum():,}" if not batches.empty else "Unavailable"),
             ("Silver observations", f"{len(silver):,}" if not silver.empty else "Unavailable"),
             ("Gold listings", f"{len(gold):,}" if not gold.empty else "Unavailable"),
             ("ML feature rows", f"{len(ml):,}" if not ml.empty else "Unavailable")])
    st.subheader("Scraping status & freshness")
    if manifest:
        st.info(f"Last recorded ingestion: {manifest.get('timestamp', 'Unknown')} • {manifest.get('batch_total', 'Unknown')} batch records • {manifest.get('duration_seconds', 'Unknown')} seconds")
        st.caption("A saved ingestion manifest confirms an artifact was written. Live scraper activity is not monitored.")
        with st.expander("Ingestion evidence"):
            st.json(manifest)
    else:
        st.info("No ingestion manifest available. Scraping status is unknown.")
    rows = []
    for label, frame in [("Silver", silver), ("Gold listings", gold), ("ML features", ml)]:
        latest, hours = data.freshness(frame)
        rows.append({"Dataset": label, "Latest observation": latest, "Age (hours)": hours})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Observation age measures source freshness. dbt execution time measures transformation freshness.")
    st.subheader("Pipeline history")
    if not batches.empty:
        ui.chart(px.bar(batches, x="Batch", y="Rows", color_discrete_sequence=ui.PALETTE), "ops_batches", "Saved ingestion batches")
    else:
        st.info("No Bronze batch artifacts found.")
    if runs.empty:
        st.info("No dbt run results found. Validation status is unknown.")
    else:
        tests = runs[runs.Node.str.startswith("test.", na=False)]
        ui.kpis([("Recorded test results", f"{len(tests):,}"),
                 ("Passed", str(tests.Status.eq("pass").sum())),
                 ("Failed / errors", str(tests.Status.isin(["fail", "error"]).sum())),
                 ("Warnings / skipped", str(tests.Status.isin(["warn", "skipped"]).sum()))])
        st.caption("Only retained run_results artifacts are shown. The default dbt file is overwritten by later runs; this is not a complete execution archive.")
        st.dataframe(runs, hide_index=True, use_container_width=True)
    st.subheader("Missing values & duplicates")
    dataset_name = st.selectbox("Inspect dataset", ["Silver observations", "Gold listings", "ML features"], key="ops_dataset")
    frame = {"Silver observations": silver, "Gold listings": gold, "ML features": ml}[dataset_name]
    missing, duplicates = data.quality(frame)
    if frame.empty:
        st.info("This dataset is unavailable or empty.")
        return
    grain = ["listing_id", "scrape_date"] if dataset_name == "Silver observations" else ["listing_id"]
    duplicate_count = int(frame.duplicated(grain).sum()) if set(grain).issubset(frame) else None
    ui.kpis([("Duplicate rows at dataset grain", str(duplicate_count) if duplicate_count is not None else "Unavailable"),
             ("Rows", f"{len(frame):,}"), ("Fields with missing values", str(missing.Missing.gt(0).sum()))])
    st.caption("Duplicate grain: " + " + ".join(grain) + ". Repeated listings on separate Silver observation dates are expected.")
    ui.chart(px.bar(missing.head(15), x="Missing (%)", y="Field", orientation="h", color_discrete_sequence=ui.PALETTE), "ops_missing", "Least complete fields")
    with st.expander("All field completeness results"):
        st.dataframe(missing, hide_index=True, use_container_width=True)
    if "data_quality_status" in frame:
        counts = frame.data_quality_status.fillna("UNKNOWN").value_counts().rename_axis("Status").reset_index(name="Rows")
        ui.chart(px.bar(counts, x="Status", y="Rows", color="Status", color_discrete_map=STATUS_COLORS), "ops_status", "Data validation classifications")
        flagged = frame[~frame.data_quality_status.isin(["VALID", "WARNING"])]
        with st.expander(f"Flagged records ({len(flagged):,})"):
            columns = [c for c in ["listing_id", "scrape_date", "vehicle_brand", "vehicle_model", "price", "data_quality_status", "data_quality_reasons"] if c in flagged]
            st.dataframe(flagged[columns].head(200), hide_index=True, use_container_width=True)
