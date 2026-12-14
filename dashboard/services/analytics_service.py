"""Read-only, version-aware data access for the five dashboard pages."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import streamlit as st

from dashboard.services.duckdb_service import (
    ROOT_DIR, GOLD_LISTINGS_PATH, SILVER_CARS_PATH, GOLD_ML_PATH,
    MANIFEST_PATH, DBT_RESULTS_PATH,
)


def version(path: Path) -> tuple:
    return (str(path), path.stat().st_mtime_ns, path.stat().st_size) if path.exists() else (str(path), None, None)


@st.cache_data(show_spinner=False, ttl=300)
def _parquet(stamp: tuple) -> pd.DataFrame:
    if stamp[1] is None:
        return pd.DataFrame()
    # Each query owns its connection; concurrent sessions never share a cursor.
    with duckdb.connect() as con:
        return con.execute("SELECT * FROM read_parquet(?)", [stamp[0]]).df()


def read_frame(path: Path) -> pd.DataFrame:
    return _parquet(version(path))


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object in {path.name}")
    return value


def listings() -> pd.DataFrame:
    return _listings(version(GOLD_LISTINGS_PATH), version(SILVER_CARS_PATH))


@st.cache_data(show_spinner=False, ttl=300)
def _listings(gold_version: tuple, silver_version: tuple) -> pd.DataFrame:
    df = read_frame(GOLD_LISTINGS_PATH)
    if df.empty:
        return df
    required = {"listing_id", "price", "vehicle_brand", "vehicle_model", "vehicle_year", "scrape_date"}
    if not required.issubset(df.columns):
        raise ValueError("Gold listings are missing required columns: " + ", ".join(sorted(required - set(df.columns))))
    silver = read_frame(SILVER_CARS_PATH)
    extra = [c for c in ("vehicle_mileage_km", "listing_url") if c in silver and c not in df]
    if extra and {"listing_id", "scrape_date"}.issubset(silver.columns):
        df = df.merge(silver[["listing_id", "scrape_date"] + extra].drop_duplicates(["listing_id", "scrape_date"]), on=["listing_id", "scrape_date"], how="left", validate="many_to_one")
    return df


def filter_frame(df: pd.DataFrame, scope: dict, dates: bool = True) -> pd.DataFrame:
    df = df.copy()
    for key, column in [("brands", "vehicle_brand"), ("models", "vehicle_model"), ("provinces", "province")]:
        if scope.get(key) and column in df:
            df = df[df[column].isin(scope[key])]
    for key, column in [("years", "vehicle_year"), ("prices", "price")]:
        if scope.get(key) and column in df:
            df = df[pd.to_numeric(df[column], errors="coerce").between(*scope[key])]
    if dates and scope.get("dates") and "scrape_date" in df:
        lo, hi = scope["dates"]
        df = df[pd.to_datetime(df.scrape_date, errors="coerce").dt.date.between(lo, hi)]
    return df


def market_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    price = pd.to_numeric(df.price, errors="coerce")
    return df[np.isfinite(price) & price.gt(0)].drop_duplicates("listing_id")


def history(scope: dict) -> pd.DataFrame:
    # Silver is the existing exported listing-observation history, not current inventory.
    df = read_frame(SILVER_CARS_PATH)
    if df.empty or not {"price", "scrape_date", "listing_id"}.issubset(df):
        return pd.DataFrame()
    if "data_quality_status" in df:
        df = df[df.data_quality_status.isin(["VALID", "WARNING"])]
    df = filter_frame(df, scope)
    df = df[pd.to_numeric(df.price, errors="coerce").gt(0)]
    df = df.drop_duplicates(["listing_id", "scrape_date"])
    return df.groupby("scrape_date", as_index=False).agg(median_price=("price", "median"), listings=("listing_id", "nunique"))


def freshness(df: pd.DataFrame) -> tuple[str, float | None]:
    col = "scraped_at" if "scraped_at" in df else "scrape_date"
    if df.empty or col not in df:
        return "Unavailable", None
    latest = pd.to_datetime(df[col], errors="coerce", utc=True).max()
    if pd.isna(latest):
        return "Unavailable", None
    return latest.strftime("%Y-%m-%d %H:%M UTC"), (pd.Timestamp.now(tz="UTC") - latest).total_seconds() / 3600


def quality(df: pd.DataFrame) -> tuple[pd.DataFrame, int | None]:
    if df.empty:
        return pd.DataFrame(), None
    missing = df.isna() | df.astype("string").apply(lambda s: s.str.strip().eq("").fillna(False))
    result = pd.DataFrame({"Field": df.columns, "Missing": missing.sum().values, "Missing (%)": missing.mean().values * 100})
    keys = [k for k in ("listing_id", "scrape_date") if k in df]
    duplicates = int(df.duplicated(keys).sum()) if "listing_id" in keys else None
    return result.sort_values("Missing (%)", ascending=False), duplicates


def operations() -> dict:
    paths = [MANIFEST_PATH, *sorted((ROOT_DIR / "dbt" / "target").glob("**/*run_results*.json")),
             *sorted((ROOT_DIR / "data" / "bronze").glob("cars_*.parquet"))]
    return _operations(tuple(version(p) for p in paths))


@st.cache_data(show_spinner=False, ttl=300)
def _operations(artifact_versions: tuple) -> dict:
    manifest = read_json(MANIFEST_PATH)
    runs = []
    for path in sorted((ROOT_DIR / "dbt" / "target").glob("**/*run_results*.json")):
        artifact = read_json(path)
        for row in artifact.get("results", []):
            runs.append({"Generated at": artifact.get("metadata", {}).get("generated_at"), "Node": row.get("unique_id"), "Status": row.get("status"), "Seconds": row.get("execution_time"), "Artifact": str(path.relative_to(ROOT_DIR))})
    batches = []
    for path in sorted((ROOT_DIR / "data" / "bronze").glob("cars_*.parquet")):
        with duckdb.connect() as con:
            count = con.execute("SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchone()[0]
        batches.append({"Batch": path.stem.removeprefix("cars_"), "Rows": count, "Artifact": path.name})
    return {"manifest": manifest, "runs": pd.DataFrame(runs), "batches": pd.DataFrame(batches)}
