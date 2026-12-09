"""Churn prediction API.

Serves the trained model over HTTP (for example with FastAPI or Flask) so
clients can submit a customer record and receive a churn probability.
"""
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sys
from typing import Any, Literal
import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# Ensure project root is on sys.path even when running this file directly as a script
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.features import add_engineered_features

MODEL_PATH = PROJECT_ROOT / "artifacts" / "best_churn_model.joblib"
METRICS_PATH = PROJECT_ROOT / "artifacts" / "evaluation_metrics.json"
DRIFT_REPORT_PATH = PROJECT_ROOT / "artifacts" / "drift_report.json"
FRONTEND_DIR = PROJECT_ROOT / "frontend"


class CustomerRecord(BaseModel):
    """Schema for a single customer's raw attributes used for churn inference."""

    gender: Literal["Male", "Female"] = Field(..., description="Customer gender")
    SeniorCitizen: int = Field(..., ge=0, le=1, description="Whether customer is a senior citizen (0 or 1)")
    Partner: Literal["Yes", "No"] = Field(..., description="Whether customer has a partner")
    Dependents: Literal["Yes", "No"] = Field(..., description="Whether customer has dependents")
    tenure: int = Field(..., ge=0, description="Number of months customer has stayed with the company")
    PhoneService: Literal["Yes", "No"] = Field(..., description="Whether customer has phone service")
    MultipleLines: str = Field(..., description="Multiple lines status")
    InternetService: str = Field(..., description="Internet service provider type")
    OnlineSecurity: str = Field(..., description="Online security add-on status")
    OnlineBackup: str = Field(..., description="Online backup add-on status")
    DeviceProtection: str = Field(..., description="Device protection add-on status")
    TechSupport: str = Field(..., description="Tech support add-on status")
    StreamingTV: str = Field(..., description="Streaming TV add-on status")
    StreamingMovies: str = Field(..., description="Streaming movies add-on status")
    Contract: str = Field(..., description="Contract term type")
    PaperlessBilling: Literal["Yes", "No"] = Field(..., description="Paperless billing flag")
    PaymentMethod: str = Field(..., description="Payment method")
    MonthlyCharges: float = Field(..., ge=0.0, description="Monthly charge amount")
    TotalCharges: float = Field(..., ge=0.0, description="Total charges amount")


class BatchCustomerRequest(BaseModel):
    """Schema for batch churn scoring."""

    customers: list[CustomerRecord] = Field(..., min_length=1, description="List of customer records")


_model_pipeline = None
_decision_threshold = 0.50
_model_name = "unknown"


def _load_artifacts() -> None:
    """Load the persisted model pipeline and optimal decision threshold from disk."""
    global _model_pipeline, _decision_threshold, _model_name

    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Trained model artifact not found at: {MODEL_PATH}")

    _model_pipeline = joblib.load(MODEL_PATH)

    if METRICS_PATH.exists():
        metrics_data = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        _decision_threshold = float(metrics_data.get("best_threshold", 0.50))
        _model_name = str(metrics_data.get("best_model", "best_model"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load model artifacts during application startup."""
    _load_artifacts()
    yield


app = FastAPI(
    title="Customer Churn Prediction API",
    description="Real-time REST API for predicting customer churn probability using the trained ML pipeline.",
    version="1.0.0",
    lifespan=lifespan,
)


def _classify_risk(prob: float, threshold: float) -> str:
    """Map churn probability to a human-readable risk tier."""
    if prob >= max(threshold + 0.20, 0.75):
        return "High"
    if prob >= threshold:
        return "Medium"
    return "Low"


def _score_dataframe(raw_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Run feature engineering and probability scoring on a customer DataFrame."""
    if _model_pipeline is None:
        _load_artifacts()

    fe_df = add_engineered_features(raw_df)
    probabilities = _model_pipeline.predict_proba(fe_df)[:, 1]

    responses: list[dict[str, Any]] = []
    for prob in probabilities:
        prob_float = float(prob)
        pred_label = int(prob_float >= _decision_threshold)
        responses.append(
            {
                "churn_probability": round(prob_float, 4),
                "churn_prediction": pred_label,
                "risk_level": _classify_risk(prob_float, _decision_threshold),
                "threshold_used": _decision_threshold,
                "model_name": _model_name,
            }
        )
    return responses


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Health check endpoint verifying model availability and threshold configuration."""
    model_loaded = _model_pipeline is not None or MODEL_PATH.exists()
    return {
        "status": "ok" if model_loaded else "model_missing",
        "model_name": _model_name,
        "threshold": _decision_threshold,
    }


@app.post("/predict")
def predict_single(customer: CustomerRecord) -> dict[str, Any]:
    """Predict churn probability and risk level for a single customer."""
    try:
        df = pd.DataFrame([customer.model_dump()])
        scored = _score_dataframe(df)
        return scored[0]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Prediction error: {exc}") from exc


@app.post("/predict/batch")
def predict_batch(payload: BatchCustomerRequest) -> dict[str, Any]:
    """Predict churn probabilities and risk levels for a batch of customers."""
    try:
        df = pd.DataFrame([item.model_dump() for item in payload.customers])
        scored = _score_dataframe(df)
        return {
            "count": len(scored),
            "predictions": scored,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Batch prediction error: {exc}") from exc


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{path.name} not found yet.")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/model-info")
def model_info() -> dict[str, Any]:
    """Evaluation metrics of all candidate models (for the web UI)."""
    return _read_json(METRICS_PATH)


@app.get("/drift")
def drift_report() -> dict[str, Any]:
    """Latest data drift & retraining report (for the web UI)."""
    return _read_json(DRIFT_REPORT_PATH)


# Web UI (must be mounted last so API routes take priority)
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    # Port 8080 avoids common Windows WinError 10013 port restrictions on 8000
    port = int(os.getenv("API_PORT", "8080"))
    uvicorn.run("src.api.app:app", host="127.0.0.1", port=port, reload=True)