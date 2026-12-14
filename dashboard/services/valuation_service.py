"""Comparable asking-price valuation, independent of UI and ML inference."""
from __future__ import annotations

import numpy as np
import pandas as pd


def comparables(df: pd.DataFrame, brand: str, model: str, year: int, mileage: float | None = None, tolerance: int = 2) -> pd.DataFrame:
    required = {"vehicle_brand", "vehicle_model", "vehicle_year", "price", "listing_id"}
    if df.empty or not required.issubset(df.columns):
        return pd.DataFrame()
    selected = df[df.vehicle_brand.eq(brand) & df.vehicle_model.eq(model)].copy()
    selected["Year distance"] = (pd.to_numeric(selected.vehicle_year, errors="coerce") - year).abs()
    selected = selected[selected["Year distance"].le(tolerance) & pd.to_numeric(selected.price, errors="coerce").gt(0)]
    selected = selected[np.isfinite(selected.price)].drop_duplicates("listing_id")
    sort = ["Year distance"]
    if mileage is not None and "vehicle_mileage_km" in selected:
        selected["Mileage distance"] = (selected.vehicle_mileage_km - mileage).abs()
        sort.append("Mileage distance")
    return selected.sort_values(sort + ["listing_id"], na_position="last").reset_index(drop=True)


def summarize(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"count": 0, "median": None, "low": None, "high": None}
    return {"count": len(df), "median": float(df.price.median()), "low": float(df.price.quantile(.25)), "high": float(df.price.quantile(.75))}


def asking_comparison(asking: float, reference: float) -> dict:
    if not np.isfinite([asking, reference]).all() or asking <= 0 or reference <= 0:
        raise ValueError("Asking and reference prices must be finite and positive.")
    difference = asking - reference
    return {"difference": difference, "percent": difference / reference * 100}
