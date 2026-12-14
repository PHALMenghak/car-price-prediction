"""Recorded model evidence plus clearly separated current-data diagnostics."""
import pandas as pd
import plotly.express as px
import streamlit as st
from dashboard import components as ui
from dashboard.services import analytics_service as data, prediction_service as ml, evaluation_service as evaluation

def render(scope=None):
    ui.header("Model Performance & Insights", "Recorded evaluation results, model comparison, and real prediction diagnostics.")
    meta = data.read_json(ml.METADATA_PATH)
    tournament = data.read_json(ml.TOURNAMENT_PATH)
    performance = meta.get("performance", {})
    st.subheader("Recorded holdout evaluation")
    if performance:
        ui.kpis([("MAE (USD)", ui.format_currency(performance.get("test_mae_usd"))),
                 ("RMSE (USD)", ui.format_currency(performance.get("test_rmse_usd"))),
                 ("R² (log price)", f"{performance['test_r2_log']:.3f}" if performance.get("test_r2_log") is not None else "Unavailable"),
                 ("Test rows", str(meta.get("test_rows", "Unavailable")))])
        st.caption(f"{meta.get('champion_model', 'Unknown model')} • Trained {meta.get('trained_at', 'Unknown')} • Source: models/model_metadata.json")
    else:
        st.info("Recorded holdout metrics are unavailable.")
    leaderboard = pd.DataFrame(tournament.get("validation_leaderboard", []))
    if not leaderboard.empty:
        st.subheader("Model comparison · validation selection subset")
        st.caption(f"Selection rule: {tournament.get('selection_metric', 'Not recorded')}. These validation scores are separate from the champion holdout scores above.")
        st.dataframe(leaderboard, hide_index=True, use_container_width=True)
        if {"Model Architecture", "MAE ($)"}.issubset(leaderboard):
            ui.chart(px.bar(leaderboard, x="Model Architecture", y="MAE ($)", color_discrete_sequence=ui.PALETTE), "model_comparison")
    else:
        st.info("No recorded model comparison is available.")
    st.subheader("Feature importance")
    importance = ml.get_model_feature_importances()
    if importance.empty:
        st.info("No feature importance tied to the saved model is available.")
    else:
        ui.chart(px.bar(importance, x="Importance", y="Feature", orientation="h", color_discrete_sequence=ui.PALETTE), "model_importance")
        st.caption("Recorded permutation importance, normalized across positive values. Relative model sensitivity does not imply a causal price effect.")
    st.subheader("Current test-partition diagnostics")
    diagnostics = evaluation.current_diagnostics()
    st.warning(diagnostics["reason"])
    frame = diagnostics["df"]
    if frame.empty:
        return
    st.caption(f"Current dataset: {diagnostics['dataset_rows']:,} rows; recorded training dataset: {diagnostics.get('recorded_dataset_rows')}. Current test partition: {len(frame):,}; recorded test rows: {diagnostics.get('recorded_test_rows')}.")
    ui.kpis([("Current-partition MAE", ui.format_currency(diagnostics["mae_usd"])),
             ("Current-partition RMSE", ui.format_currency(diagnostics["rmse_usd"])),
             ("Current-partition R² (USD)", f"{diagnostics['r2_usd']:.3f}"),
             ("Current-partition R² (log)", f"{diagnostics['r2_log']:.3f}")])
    left, right = st.columns(2)
    with left:
        fig = px.scatter(frame, x="actual_price", y="predicted_price", hover_data=["vehicle_brand", "vehicle_model"], labels={"actual_price": "Actual asking price (USD)", "predicted_price": "Predicted price (USD)"})
        upper = max(frame.actual_price.max(), frame.predicted_price.max())
        fig.add_shape(type="line", x0=0, y0=0, x1=upper, y1=upper, line=dict(dash="dash", color="#64748b"))
        ui.chart(fig, "model_actual_predicted", "Actual vs. predicted prices")
    with right:
        ui.chart(px.histogram(frame, x="residual_usd", nbins=60, labels={"residual_usd": "Actual − predicted (USD)"}, color_discrete_sequence=ui.PALETTE), "model_residual_hist", "Residual distribution")
    fig = px.scatter(frame, x="predicted_price", y="residual_usd", hover_data=["vehicle_brand", "vehicle_model"], labels={"predicted_price": "Predicted price (USD)", "residual_usd": "Actual − predicted (USD)"})
    fig.add_hline(y=0, line_dash="dash")
    ui.chart(fig, "model_residual_scatter", "Residuals vs. predicted price")
    st.download_button("Download current-partition diagnostics", frame.to_csv(index=False), "current_partition_diagnostics.csv", "text/csv")
