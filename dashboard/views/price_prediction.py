"""Vehicle appraisal form; comparables and ML remain separate evidence."""
import pandas as pd
import streamlit as st
from dashboard import components as ui
from dashboard.services import analytics_service as data, prediction_service as ml, valuation_service as valuation

def render(scope=None):
    ui.header("Vehicle Valuation & Prediction", "Compare a saved-model estimate with observed asking prices for similar vehicles.")
    all_rows = data.market_rows(data.listings())
    if all_rows.empty:
        st.info("Restore Gold listings to populate the vehicle form and comparable listings.")
        return
    left, right = st.columns(2)
    with left:
        brands = ui.options(all_rows, "vehicle_brand")
        brand = st.selectbox("Vehicle brand", brands, index=brands.index("Toyota") if "Toyota" in brands else 0, key="valuation_brand")
    selected = all_rows[all_rows.vehicle_brand.eq(brand)]
    with right:
        models = ui.options(selected, "vehicle_model")
        if st.session_state.get("valuation_model") not in models:
            st.session_state.valuation_model = models[0]
        model = st.selectbox("Vehicle model", models, key="valuation_model")
    selected = selected[selected.vehicle_model.eq(model)]
    st.caption("Brand/model choices use all available inventory. Sidebar filters constrain comparable listings.")
    with st.form("vehicle_form"):
        cols = st.columns(3)
        with cols[0]:
            year = st.number_input("Model year", min_value=1950, max_value=pd.Timestamp.now().year + 1, value=int(selected.vehicle_year.median()), step=1)
            body = st.selectbox("Body type", ui.options(all_rows, "vehicle_body_type"))
            fuel = st.selectbox("Fuel type", ui.options(all_rows, "vehicle_fuel_type"))
        with cols[1]:
            transmission = st.selectbox("Transmission", ui.options(all_rows, "vehicle_transmission"))
            color = st.selectbox("Color", ui.options(all_rows, "vehicle_color"))
            condition = st.selectbox("Condition", ui.options(all_rows, "vehicle_condition"))
        with cols[2]:
            tax = st.selectbox("Documents", ["Plate Number", "Tax Paper"])
            full = st.checkbox("Full option")
            mileage_known = st.checkbox("Mileage disclosed")
            mileage = st.number_input("Mileage (km)", min_value=0, max_value=2000000, value=50000, step=1000)
        asking = st.number_input("Asking price (USD; 0 to skip)", min_value=0.0, max_value=10000000.0, value=0.0, step=500.0)
        submitted = st.form_submit_button("Estimate vehicle value", type="primary")
    st.caption("Mileage ranks comparables when disclosed. The saved pipeline does not use mileage or province. Prices reflect listing data, not a vehicle inspection.")
    signature = (brand, model, repr(scope), data.version(data.GOLD_LISTINGS_PATH), data.version(data.SILVER_CARS_PATH), data.version(ml.MODEL_PATH), data.version(ml.METADATA_PATH))
    if submitted:
        inputs = dict(vehicle_brand=brand, vehicle_model=model, vehicle_year=int(year), vehicle_body_type=body,
                      vehicle_fuel_type=fuel, vehicle_transmission=transmission, vehicle_color=color,
                      vehicle_condition=condition, is_plate_number=int(tax == "Plate Number"), has_full_option=int(full))
        result, error = None, None
        try:
            result = ml.predict_price(**inputs)
        except Exception as exc:
            error = str(exc)
        matches = valuation.comparables(data.filter_frame(all_rows, scope or {}), brand, model, year, mileage if mileage_known else None)
        st.session_state.valuation = dict(signature=signature, result=result, error=error, matches=matches, asking=asking, year=year)
    saved = st.session_state.get("valuation")
    if not saved or saved["signature"] != signature:
        st.info("Complete the vehicle form and submit to calculate a valuation for the current scope.")
        return
    result, matches = saved["result"], saved["matches"]
    summary = valuation.summarize(matches)
    st.subheader(f"{brand} {model} · {saved['year']}")
    if saved["error"]:
        st.warning(saved["error"])
    ui.kpis([("ML predicted price", ui.format_currency(result["fair_price"]) if result else "Unavailable"),
             ("Estimated market value", ui.format_currency(summary["median"]) if summary["median"] is not None else "Unavailable"),
             ("Comparable listings", str(summary["count"]))])
    st.caption("Estimated market value is the median asking price of the scoped same-brand/model listings within ±2 model years. It is not blended with the ML prediction.")
    if result and result["low_range"] is not None:
        st.info(f"Model calibration range: {ui.format_currency(result['low_range'])} – {ui.format_currency(result['high_range'])}")
        coverage = result.get("test_interval_coverage_pct")
        st.caption(f"{result.get('interval_method') or 'Saved calibration interval'}." + (f" Recorded test coverage: {coverage:.1f}%." if coverage is not None else ""))
    if summary["count"]:
        st.info(f"Comparable price range (25th–75th percentile): {ui.format_currency(summary['low'])} – {ui.format_currency(summary['high'])}")
        if summary["count"] < 5:
            st.warning("Fewer than five comparables: the market estimate and range have limited support.")
        columns = [c for c in ["listing_id", "vehicle_brand", "vehicle_model", "vehicle_year", "price", "vehicle_mileage_km", "province", "scrape_date", "listing_url"] if c in matches]
        st.dataframe(matches[columns], hide_index=True, use_container_width=True)
    else:
        st.info("No comparable listings within ±2 years match the current filters.")
    if saved["asking"] > 0:
        st.subheader("Asking-price comparison")
        for label, reference in [("ML prediction", result["fair_price"] if result else None), ("Comparable median", summary["median"])]:
            if reference is not None:
                comparison = valuation.asking_comparison(saved["asking"], reference)
                st.write(f"Against {label}: {comparison['difference']:+,.0f} USD ({comparison['percent']:+.1f}%).")
    if result:
        with st.expander("Prediction inputs and provenance"):
            st.write(f"Model: {result['model_name']}")
            st.json(result["input_features"])
