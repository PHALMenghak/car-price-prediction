"""Saved-pipeline inference. Never train or manufacture fallback estimates."""
from __future__ import annotations
import logging
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import streamlit as st
from dashboard.services.analytics_service import read_json, version

logger = logging.getLogger(__name__)
MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_PATH = MODEL_DIR / "champion_model.joblib"
METADATA_PATH = MODEL_DIR / "model_metadata.json"
TOURNAMENT_PATH = MODEL_DIR / "tournament_results.json"
FEATURE_COLUMNS = ["vehicle_brand", "vehicle_model", "vehicle_body_type", "vehicle_fuel_type", "vehicle_transmission", "vehicle_color", "vehicle_condition", "brand_category", "vehicle_age", "is_plate_number", "has_full_option"]
LUXURY_BRANDS = {"Lexus", "Mercedes-Benz", "BMW", "Land Rover", "Porsche", "Audi", "Cadillac", "Rolls-Royce", "Bentley"}


@st.cache_resource(show_spinner=False)
def _load_bundle(model_version: tuple, metadata_version: tuple) -> dict | None:
    if model_version[1] is None:
        return None
    try:
        bundle = joblib.load(model_version[0])
        if not isinstance(bundle, dict) or "pipeline" not in bundle or not bundle.get("features"):
            return None
        meta = read_json(Path(metadata_version[0]))
        if meta.get("trained_at") == bundle.get("trained_at"):
            bundle = {**meta, **bundle}
        return bundle
    except Exception:
        logger.exception("Saved pipeline could not be loaded")
        return None


def load_champion_bundle() -> dict | None:
    return _load_bundle(version(MODEL_PATH), version(METADATA_PATH))


def get_brand_category(brand: str) -> str:
    return "Luxury" if brand in LUXURY_BRANDS else "Mass_Market"


def inverse_predictions(values, bundle: dict) -> np.ndarray:
    inverse = bundle.get("prediction_inverse")
    if inverse not in {"exp", "expm1"}:
        raise ValueError("Saved model does not declare a supported price inverse.")
    result = (np.exp(values) if inverse == "exp" else np.expm1(values)) * float(bundle.get("smearing_factor", 1.0))
    if not np.isfinite(result).all() or (result <= 0).any():
        raise ValueError("The saved pipeline returned an invalid price.")
    return result


def predict_price(vehicle_brand: str, vehicle_model: str, vehicle_year: int,
                  vehicle_body_type: str = "SUV", vehicle_fuel_type: str = "Petrol",
                  vehicle_transmission: str = "Automatic", vehicle_color: str = "White",
                  vehicle_condition: str = "used", vehicle_province: str = "Phnom Penh",
                  is_plate_number: int = 1, has_full_option: int = 0) -> dict:
    if not vehicle_brand.strip() or not vehicle_model.strip():
        raise ValueError("Select a vehicle brand and model.")
    if not np.isfinite(vehicle_year) or int(vehicle_year) != vehicle_year or not 1950 <= vehicle_year <= pd.Timestamp.now().year + 1:
        raise ValueError("Model year is outside the supported range.")
    if is_plate_number not in (0, 1) or has_full_option not in (0, 1):
        raise ValueError("Document and option flags must be 0 or 1.")
    bundle = load_champion_bundle()
    if bundle is None:
        raise ValueError("Saved ML pipeline unavailable. Restore models/champion_model.joblib to enable predictions.")
    values = dict(vehicle_brand=vehicle_brand, vehicle_model=vehicle_model,
                  vehicle_body_type=vehicle_body_type, vehicle_fuel_type=vehicle_fuel_type,
                  vehicle_transmission=vehicle_transmission, vehicle_color=vehicle_color,
                  vehicle_condition=vehicle_condition, brand_category=get_brand_category(vehicle_brand),
                  vehicle_age=max(0, pd.Timestamp.now().year - int(vehicle_year)),
                  is_plate_number=is_plate_number, has_full_option=has_full_option)
    if set(bundle["features"]) - values.keys():
        raise ValueError("Saved model feature contract is incompatible with this vehicle form.")
    frame = pd.DataFrame([values])[bundle["features"]]
    prediction = float(bundle["pipeline"].predict(frame)[0])
    price = float(inverse_predictions(np.array([prediction]), bundle)[0])
    q90 = bundle.get("conformal_q90_usd")
    if q90 is not None and (not np.isfinite(q90) or q90 < 0):
        raise ValueError("Saved calibration interval is invalid.")
    low, high = (max(0., price - q90), price + q90) if q90 is not None else (None, None)
    return {"fair_price": price, "log_price": prediction, "low_range": low, "high_range": high,
            "conformal_low": low, "conformal_high": high,
            "model_name": bundle.get("model_name", "Saved pipeline"),
            "mape_pct": bundle.get("metrics", {}).get("mape"),
            "smearing_factor": bundle.get("smearing_factor", 1.0), "input_features": values,
            "interval_method": bundle.get("interval_method"),
            "test_interval_coverage_pct": bundle.get("test_interval_coverage_pct")}


def get_model_feature_importances() -> pd.DataFrame:
    stored = (load_champion_bundle() or {}).get("feature_importances", {})
    rows = [{"Feature": key, "Importance": float(value), "Impact": "Recorded permutation importance"}
            for key, value in stored.items() if isinstance(value, (int, float)) and np.isfinite(value)]
    if not rows:
        return pd.DataFrame(columns=["Feature", "Importance", "Impact"])
    result = pd.DataFrame(rows)
    total = result.Importance.clip(lower=0).sum()
    if total > 0:
        result.Importance = result.Importance.clip(lower=0) / total
    return result.sort_values("Importance")


def explain_prediction(**vehicle) -> dict:
    """Optional genuine SHAP; missing explanations are never synthesized."""
    result = predict_price(**vehicle)
    bundle = load_champion_bundle()
    try:
        import shap
        pipe = bundle["pipeline"]
        transformed = pipe.named_steps["prep"].transform(pd.DataFrame([result["input_features"]])[bundle["features"]])
        explanation = shap.TreeExplainer(pipe.named_steps["reg"])(transformed)
        names = pipe.named_steps["prep"].get_feature_names_out()
        return {"fair_price_usd": result["fair_price"], "is_shap": True,
                "contributions": [{"feature": name, "log_delta": float(value)} for name, value in zip(names, explanation.values[0])]}
    except Exception:
        logger.exception("SHAP explanation unavailable")
        return {"fair_price_usd": result["fair_price"], "is_shap": False, "contributions": []}


def compare_to_market(vehicle_brand: str, vehicle_model: str, predicted_price: float) -> dict:
    from dashboard.services.analytics_service import listings, market_rows
    data = market_rows(listings())
    matched = data[data.vehicle_brand.eq(vehicle_brand) & data.vehicle_model.eq(vehicle_model)] if not data.empty else data
    median = float(matched.price.median()) if not matched.empty else None
    diff = predicted_price - median if median is not None else None
    return {"market_median": median, "diff_usd": diff, "position": "Unavailable" if diff is None else ("Above asking median" if diff > 0 else "Below asking median"), "pos_badge": ""}
