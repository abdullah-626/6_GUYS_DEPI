"""Interactive churn dashboard.

Presents predictions, customer segments, and model performance to business
users (for example with Streamlit or Dash).
"""
import json
from pathlib import Path
import sys
from typing import Any
import pandas as pd
import requests
import streamlit as st

# Ensure project root is on sys.path when running Streamlit directly
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

METRICS_PATH = PROJECT_ROOT / "artifacts" / "evaluation_metrics.json"
DRIFT_REPORT_PATH = PROJECT_ROOT / "artifacts" / "drift_report.json"
SAMPLE_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"


def _load_json_safe(path: Path) -> dict[str, Any] | None:
    """Safely read a JSON file if it exists."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _check_api_health(api_url: str) -> dict[str, Any] | None:
    """Query the FastAPI /health endpoint to verify service availability."""
    try:
        resp = requests.get(f"{api_url.rstrip('/')}/health", timeout=5)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def _predict_single_customer(api_url: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Send a single customer record to the /predict endpoint."""
    resp = requests.post(f"{api_url.rstrip('/')}/predict", json=payload, timeout=15)
    resp.raise_for_status()
    return resp.json()


def _predict_batch_customers(api_url: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Send a batch of customer records to the /predict/batch endpoint."""
    resp = requests.post(
        f"{api_url.rstrip('/')}/predict/batch",
        json={"customers": records},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def _render_kpis(metrics_data: dict[str, Any] | None) -> None:
    """Display top-level model evaluation KPIs."""
    st.subheader("Model & Evaluation KPIs")
    if not metrics_data:
        st.info("Evaluation metrics file not found yet. Run src/train.py to generate KPIs.")
        return

    best_model = str(metrics_data.get("best_model", "N/A")).upper()
    best_threshold = metrics_data.get("best_threshold", 0.50)
    models_dict = metrics_data.get("models", {})
    best_stats = models_dict.get(metrics_data.get("best_model", ""), {})

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Selected Best Model", best_model)
    col2.metric("Optimal Threshold", best_threshold)
    col3.metric("ROC-AUC", best_stats.get("roc_auc", "N/A"))
    col4.metric("PR-AUC", best_stats.get("pr_auc", "N/A"))

    with st.expander("All Candidate Models Comparison"):
        rows = []
        for m_name, m_vals in models_dict.items():
            rows.append(
                {
                    "Model": m_name,
                    "ROC-AUC": m_vals.get("roc_auc"),
                    "PR-AUC": m_vals.get("pr_auc"),
                    "Default F1 (0.50)": m_vals.get("default_f1"),
                    "Best F1": m_vals.get("best_f1_at_threshold"),
                    "Best Threshold": m_vals.get("best_threshold"),
                }
            )
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True)


def _load_sample_customers() -> pd.DataFrame | None:
    """Load sample rows from the raw dataset to prefill customer inputs."""
    if not SAMPLE_DATA_PATH.exists():
        return None
    df = pd.read_csv(SAMPLE_DATA_PATH)
    df["TotalCharges"] = pd.to_numeric(
        df["TotalCharges"].astype(str).str.strip(), errors="coerce"
    ).fillna(0.0)
    return df


def _render_single_prediction_tab(api_url: str, sample_df: pd.DataFrame | None) -> None:
    """Render interactive form and prediction panel for a single customer."""
    st.subheader("Single Customer Churn Risk Prediction")

    default_row: dict[str, Any] = {
        "gender": "Female",
        "SeniorCitizen": 0,
        "Partner": "Yes",
        "Dependents": "No",
        "tenure": 2,
        "PhoneService": "Yes",
        "MultipleLines": "No",
        "InternetService": "Fiber optic",
        "OnlineSecurity": "No",
        "OnlineBackup": "No",
        "DeviceProtection": "No",
        "TechSupport": "No",
        "StreamingTV": "Yes",
        "StreamingMovies": "No",
        "Contract": "Month-to-month",
        "PaperlessBilling": "Yes",
        "PaymentMethod": "Electronic check",
        "MonthlyCharges": 79.85,
        "TotalCharges": 159.70,
    }

    if sample_df is not None and not sample_df.empty:
        selected_idx = st.selectbox(
            "Prefill from sample dataset row (optional)",
            options=list(range(min(50, len(sample_df)))),
            format_func=lambda idx: f"Row #{idx} | Contract: {sample_df.loc[idx, 'Contract']} | Tenure: {sample_df.loc[idx, 'tenure']}m",
        )
        row = sample_df.loc[selected_idx]
        for key in default_row:
            if key in row and pd.notna(row[key]):
                default_row[key] = row[key]

    with st.form("single_customer_form"):
        c1, c2, c3 = st.columns(3)

        with c1:
            gender = st.selectbox("gender", ["Female", "Male"], index=0 if default_row["gender"] == "Female" else 1)
            SeniorCitizen = st.selectbox("SeniorCitizen", [0, 1], index=1 if int(default_row["SeniorCitizen"]) == 1 else 0)
            Partner = st.selectbox("Partner", ["No", "Yes"], index=1 if default_row["Partner"] == "Yes" else 0)
            Dependents = st.selectbox("Dependents", ["No", "Yes"], index=1 if default_row["Dependents"] == "Yes" else 0)
            tenure = st.number_input("tenure (months)", min_value=0, max_value=120, value=int(default_row["tenure"]))
            PhoneService = st.selectbox("PhoneService", ["Yes", "No"], index=0 if default_row["PhoneService"] == "Yes" else 1)

        with c2:
            MultipleLines = st.selectbox(
                "MultipleLines",
                ["No", "Yes", "No phone service"],
                index=["No", "Yes", "No phone service"].index(str(default_row["MultipleLines"]))
                if str(default_row["MultipleLines"]) in ["No", "Yes", "No phone service"]
                else 0,
            )
            InternetService = st.selectbox(
                "InternetService",
                ["DSL", "Fiber optic", "No"],
                index=["DSL", "Fiber optic", "No"].index(str(default_row["InternetService"]))
                if str(default_row["InternetService"]) in ["DSL", "Fiber optic", "No"]
                else 0,
            )
            OnlineSecurity = st.selectbox(
                "OnlineSecurity",
                ["No", "Yes", "No internet service"],
                index=["No", "Yes", "No internet service"].index(str(default_row["OnlineSecurity"]))
                if str(default_row["OnlineSecurity"]) in ["No", "Yes", "No internet service"]
                else 0,
            )
            OnlineBackup = st.selectbox(
                "OnlineBackup",
                ["No", "Yes", "No internet service"],
                index=["No", "Yes", "No internet service"].index(str(default_row["OnlineBackup"]))
                if str(default_row["OnlineBackup"]) in ["No", "Yes", "No internet service"]
                else 0,
            )
            DeviceProtection = st.selectbox(
                "DeviceProtection",
                ["No", "Yes", "No internet service"],
                index=["No", "Yes", "No internet service"].index(str(default_row["DeviceProtection"]))
                if str(default_row["DeviceProtection"]) in ["No", "Yes", "No internet service"]
                else 0,
            )
            TechSupport = st.selectbox(
                "TechSupport",
                ["No", "Yes", "No internet service"],
                index=["No", "Yes", "No internet service"].index(str(default_row["TechSupport"]))
                if str(default_row["TechSupport"]) in ["No", "Yes", "No internet service"]
                else 0,
            )

        with c3:
            StreamingTV = st.selectbox(
                "StreamingTV",
                ["No", "Yes", "No internet service"],
                index=["No", "Yes", "No internet service"].index(str(default_row["StreamingTV"]))
                if str(default_row["StreamingTV"]) in ["No", "Yes", "No internet service"]
                else 0,
            )
            StreamingMovies = st.selectbox(
                "StreamingMovies",
                ["No", "Yes", "No internet service"],
                index=["No", "Yes", "No internet service"].index(str(default_row["StreamingMovies"]))
                if str(default_row["StreamingMovies"]) in ["No", "Yes", "No internet service"]
                else 0,
            )
            Contract = st.selectbox(
                "Contract",
                ["Month-to-month", "One year", "Two year"],
                index=["Month-to-month", "One year", "Two year"].index(str(default_row["Contract"]))
                if str(default_row["Contract"]) in ["Month-to-month", "One year", "Two year"]
                else 0,
            )
            PaperlessBilling = st.selectbox(
                "PaperlessBilling",
                ["Yes", "No"],
                index=0 if default_row["PaperlessBilling"] == "Yes" else 1,
            )
            PaymentMethod = st.selectbox(
                "PaymentMethod",
                [
                    "Electronic check",
                    "Mailed check",
                    "Bank transfer (automatic)",
                    "Credit card (automatic)",
                ],
                index=[
                    "Electronic check",
                    "Mailed check",
                    "Bank transfer (automatic)",
                    "Credit card (automatic)",
                ].index(str(default_row["PaymentMethod"]))
                if str(default_row["PaymentMethod"])
                in [
                    "Electronic check",
                    "Mailed check",
                    "Bank transfer (automatic)",
                    "Credit card (automatic)",
                ]
                else 0,
            )
            MonthlyCharges = st.number_input(
                "MonthlyCharges ($)",
                min_value=0.0,
                max_value=500.0,
                value=float(default_row["MonthlyCharges"]),
                step=0.5,
            )
            TotalCharges = st.number_input(
                "TotalCharges ($)",
                min_value=0.0,
                max_value=50000.0,
                value=float(default_row["TotalCharges"]),
                step=1.0,
            )

        submitted = st.form_submit_button("Predict Churn Risk")

    if submitted:
        payload = {
            "gender": gender,
            "SeniorCitizen": int(SeniorCitizen),
            "Partner": Partner,
            "Dependents": Dependents,
            "tenure": int(tenure),
            "PhoneService": PhoneService,
            "MultipleLines": MultipleLines,
            "InternetService": InternetService,
            "OnlineSecurity": OnlineSecurity,
            "OnlineBackup": OnlineBackup,
            "DeviceProtection": DeviceProtection,
            "TechSupport": TechSupport,
            "StreamingTV": StreamingTV,
            "StreamingMovies": StreamingMovies,
            "Contract": Contract,
            "PaperlessBilling": PaperlessBilling,
            "PaymentMethod": PaymentMethod,
            "MonthlyCharges": float(MonthlyCharges),
            "TotalCharges": float(TotalCharges),
        }
        try:
            result = _predict_single_customer(api_url, payload)
            prob_pct = round(float(result["churn_probability"]) * 100, 2)
            st.success("Prediction received from REST API.")
            m1, m2, m3 = st.columns(3)
            m1.metric("Churn Probability", f"{prob_pct}%")
            m2.metric("Predicted Class", "Churn (1)" if result["churn_prediction"] == 1 else "Retain (0)")
            m3.metric("Risk Tier", str(result["risk_level"]))
            st.json(result)
        except Exception as exc:
            st.error(f"Failed to call prediction API: {exc}")


def _render_batch_and_drift_tab(api_url: str, sample_df: pd.DataFrame | None) -> None:
    """Render batch scoring and latest data drift report view."""
    st.subheader("Batch Scoring via REST API")
    if sample_df is not None and not sample_df.empty:
        batch_size = st.slider("Number of sample customers to score", min_value=5, max_value=100, value=20, step=5)
        if st.button("Score Sample Batch"):
            feature_cols = [
                "gender",
                "SeniorCitizen",
                "Partner",
                "Dependents",
                "tenure",
                "PhoneService",
                "MultipleLines",
                "InternetService",
                "OnlineSecurity",
                "OnlineBackup",
                "DeviceProtection",
                "TechSupport",
                "StreamingTV",
                "StreamingMovies",
                "Contract",
                "PaperlessBilling",
                "PaymentMethod",
                "MonthlyCharges",
                "TotalCharges",
            ]
            batch_df = sample_df[feature_cols].head(batch_size).copy()
            records = batch_df.to_dict(orient="records")
            try:
                api_res = _predict_batch_customers(api_url, records)
                preds_df = pd.DataFrame(api_res.get("predictions", []))
                combined_view = pd.concat([batch_df.reset_index(drop=True), preds_df], axis=1)
                st.dataframe(combined_view, use_container_width=True)
            except Exception as exc:
                st.error(f"Batch prediction failed: {exc}")

    st.divider()
    st.subheader("Latest Data Drift & Retraining Report")
    drift_data = _load_json_safe(DRIFT_REPORT_PATH)
    if drift_data:
        st.json(drift_data)
    else:
        st.info("No drift report found yet. Run src/drift_retrain.py to generate artifacts/drift_report.json.")


def main() -> None:
    """Main entry point for the Streamlit customer churn dashboard."""
    st.set_page_config(page_title="Customer Churn & MLOps Dashboard", layout="wide")
    st.title("Customer Churn Prediction & MLOps Dashboard")

    st.sidebar.header("API Connection")
    api_url = st.sidebar.text_input("FastAPI Base URL", value="http://127.0.0.1:8080")

    health = _check_api_health(api_url)
    if health and health.get("status") == "ok":
        st.sidebar.success(f"API Connected ({health.get('model_name')})")
    else:
        st.sidebar.warning("API not reachable. Ensure Docker container / FastAPI is running.")

    metrics_data = _load_json_safe(METRICS_PATH)
    sample_df = _load_sample_customers()

    _render_kpis(metrics_data)
    st.divider()

    tab1, tab2 = st.tabs(["Single Customer Prediction", "Batch Scoring & Drift Status"])
    with tab1:
        _render_single_prediction_tab(api_url, sample_df)
    with tab2:
        _render_batch_and_drift_tab(api_url, sample_df)


if __name__ == "__main__":
    main()