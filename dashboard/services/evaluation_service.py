"""Real inference diagnostics, kept separate from recorded holdout evidence."""
import numpy as np
import pandas as pd
import streamlit as st
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from dashboard.services import analytics_service as data
from dashboard.services import prediction_service as ml


@st.cache_data(show_spinner=False, ttl=300)
def _evaluate(data_version: tuple, model_version: tuple, metadata_version: tuple) -> dict:
    bundle = ml.load_champion_bundle()
    frame = data.read_frame(data.GOLD_ML_PATH)
    if bundle is None or frame.empty or "split_group" not in frame:
        return {"df": pd.DataFrame(), "reason": "Saved pipeline or labelled test partition unavailable."}
    test = frame[frame.split_group.eq("test")].copy()
    required = set(bundle["features"]) | {"price", "log_price", "listing_id"}
    if test.empty or not required.issubset(test.columns):
        return {"df": pd.DataFrame(), "reason": "Test rows or required features unavailable; no substitute rows are used."}
    if test.listing_id.duplicated().any() or set(test.listing_id) & set(frame.loc[~frame.split_group.eq("test"), "listing_id"]):
        raise ValueError("Test listing identifiers overlap or repeat; evaluation is disabled.")
    pred_log = bundle["pipeline"].predict(test[bundle["features"]])
    predicted = ml.inverse_predictions(pred_log, bundle)
    actual = test.price.to_numpy()
    if not np.isfinite(actual).all() or (actual <= 0).any():
        raise ValueError("Test prices contain invalid values.")
    result = test[[c for c in ("listing_id", "vehicle_brand", "vehicle_model") if c in test]].copy()
    result["actual_price"] = actual
    result["predicted_price"] = predicted
    result["residual_usd"] = actual - predicted
    result["residual_log"] = test.log_price.to_numpy() - pred_log
    return {"df": result, "test_count": len(test), "is_real": True, "verified_holdout": False,
            "reason": "Current feature-store test partition; original training/test IDs were not saved, so independence from model training cannot be verified.",
            "dataset_rows": len(frame), "recorded_dataset_rows": bundle.get("dataset_rows"),
            "recorded_test_rows": bundle.get("test_rows"),
            "r2_log": float(r2_score(test.log_price, pred_log)), "r2_usd": float(r2_score(actual, predicted)),
            "rmse_usd": float(np.sqrt(mean_squared_error(actual, predicted))),
            "mae_usd": float(mean_absolute_error(actual, predicted)),
            "median_ae_usd": float(np.median(abs(actual - predicted))),
            "mape_pct": float(np.mean(abs(actual - predicted) / actual) * 100),
            "within_15pct": float(np.mean(abs(actual - predicted) / actual <= .15) * 100)}


def current_diagnostics() -> dict:
    return _evaluate(data.version(data.GOLD_ML_PATH), data.version(ml.MODEL_PATH), data.version(ml.METADATA_PATH))
