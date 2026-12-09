"""Drift monitoring and retraining trigger.

Compares production data against the training reference distribution and
decides when the model has drifted enough to be retrained.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import auc, precision_recall_curve, roc_auc_score
from xgboost import XGBClassifier
from sklearn.pipeline import Pipeline

# Ensure project root is on sys.path when executed directly
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.cleaning import clean_churn_data, load_raw_data, split_features_target
from src.features import add_engineered_features, build_preprocessor, identify_feature_columns

try:
    import mlflow

    MLFLOW_AVAILABLE = True
except ImportError:
    MLFLOW_AVAILABLE = False


def compute_numeric_drift(ref_series: pd.Series, cur_series: pd.Series) -> float:
    """Compute normalized mean shift between reference and current numeric series."""
    ref_vals = pd.to_numeric(ref_series, errors="coerce").dropna()
    cur_vals = pd.to_numeric(cur_series, errors="coerce").dropna()
    if ref_vals.empty or cur_vals.empty:
        return 0.0

    scale = max(float(ref_vals.std()), 1e-6)
    return abs(float(cur_vals.mean()) - float(ref_vals.mean())) / scale


def compute_categorical_drift(ref_series: pd.Series, cur_series: pd.Series) -> float:
    """Compute Total Variation Distance (0 to 1) between two categorical distributions."""
    ref_dist = ref_series.astype(str).value_counts(normalize=True)
    cur_dist = cur_series.astype(str).value_counts(normalize=True)
    all_categories = ref_dist.index.union(cur_dist.index)

    tvd = 0.5 * sum(
        abs(float(cur_dist.get(cat, 0.0)) - float(ref_dist.get(cat, 0.0)))
        for cat in all_categories
    )
    return float(tvd)


def detect_data_drift(
    reference_df: pd.DataFrame,
    current_df: pd.DataFrame,
    drift_threshold: float = 0.25,
) -> dict:
    """Evaluate feature-level drift and decide whether retraining should be triggered."""
    feature_scores: dict[str, float] = {}
    drifted_features: list[str] = []

    for col in reference_df.columns:
        if col not in current_df.columns:
            continue

        if pd.api.types.is_numeric_dtype(reference_df[col]):
            score = compute_numeric_drift(reference_df[col], current_df[col])
        else:
            score = compute_categorical_drift(reference_df[col], current_df[col])

        rounded_score = round(float(score), 4)
        feature_scores[col] = rounded_score
        if rounded_score >= drift_threshold:
            drifted_features.append(col)

    mean_drift = round(float(np.mean(list(feature_scores.values()))), 4) if feature_scores else 0.0
    drift_ratio = round(len(drifted_features) / max(len(feature_scores), 1), 4)

    # Trigger retraining if at least 25% of features drifted or average drift is high
    drift_detected = (drift_ratio >= 0.25) or (mean_drift >= drift_threshold)

    return {
        "drift_detected": drift_detected,
        "drift_threshold": drift_threshold,
        "mean_drift_score": mean_drift,
        "drifted_feature_count": len(drifted_features),
        "drift_ratio": drift_ratio,
        "drifted_features": drifted_features,
        "feature_scores": feature_scores,
    }


def evaluate_pr_roc(model: Pipeline, X_eval_fe: pd.DataFrame, y_eval: pd.Series) -> tuple[float, float]:
    """Return (pr_auc, roc_auc) for a fitted model pipeline."""
    y_true = y_eval.to_numpy()
    y_proba = model.predict_proba(X_eval_fe)[:, 1]
    roc_val = float(roc_auc_score(y_true, y_proba))
    precision_vals, recall_vals, _ = precision_recall_curve(y_true, y_proba)
    pr_val = float(auc(recall_vals, precision_vals))
    return pr_val, roc_val


def run_drift_and_retrain(
    project_root: Path,
    simulate_drift: bool = False,
    drift_threshold: float = 0.25,
) -> dict:
    """Check drift on simulated incoming batch and retrain with a promotion gate if needed."""
    raw_file = project_root / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"
    artifacts_dir = project_root / "artifacts"
    model_path = artifacts_dir / "best_churn_model.joblib"
    metrics_path = artifacts_dir / "evaluation_metrics.json"
    drift_report_path = artifacts_dir / "drift_report.json"

    if not model_path.exists():
        raise FileNotFoundError(f"Existing model not found at {model_path}. Run src/train.py first.")

    raw_df = load_raw_data(raw_file)
    clean_df = clean_churn_data(raw_df)
    X_train, X_test, y_train, y_test = split_features_target(clean_df)

    # Split training data into a reference baseline and a simulated incoming batch
    split_idx = int(len(X_train) * 0.8)
    X_ref = X_train.iloc[:split_idx].copy()
    y_ref = y_train.iloc[:split_idx].copy()
    X_incoming = X_train.iloc[split_idx:].copy()
    y_incoming = y_train.iloc[split_idx:].copy()

    # Optional scenario to simulate strong data drift (e.g., price/contract shift)
    if simulate_drift:
        if "MonthlyCharges" in X_incoming.columns:
            X_incoming["MonthlyCharges"] = X_incoming["MonthlyCharges"] * 1.45
        if "tenure" in X_incoming.columns:
            X_incoming["tenure"] = np.maximum(1, (X_incoming["tenure"] * 0.35).astype(int))
        if "Contract" in X_incoming.columns:
            X_incoming["Contract"] = "Month-to-month"

    drift_summary = detect_data_drift(X_ref, X_incoming, drift_threshold=drift_threshold)

    current_model = joblib.load(model_path)
    X_test_fe = add_engineered_features(X_test)
    old_pr_auc, old_roc_auc = evaluate_pr_roc(current_model, X_test_fe, y_test)

    retrained = False
    promoted = False
    new_pr_auc = old_pr_auc
    new_roc_auc = old_roc_auc

    if MLFLOW_AVAILABLE:
        db_path = (project_root / "mlflow.db").resolve().as_posix()
        mlflow.set_tracking_uri(f"sqlite:///{db_path}")
        mlflow.set_experiment("customer_churn_depi")

    if drift_summary["drift_detected"]:
        retrained = True
        X_combined = pd.concat([X_ref, X_incoming], ignore_index=True)
        y_combined = pd.concat([y_ref, y_incoming], ignore_index=True)

        X_combined_fe = add_engineered_features(X_combined)
        num_cols, cat_cols = identify_feature_columns(X_combined_fe, target_col="Churn")
        preprocessor = build_preprocessor(num_cols, cat_cols)

        neg_count = int((y_combined == 0).sum())
        pos_count = max(int((y_combined == 1).sum()), 1)
        scale_pos_weight = neg_count / pos_count

        candidate_pipeline = Pipeline(
            steps=[
                ("preprocessor", preprocessor),
                (
                    "classifier",
                    XGBClassifier(
                        n_estimators=300,
                        learning_rate=0.05,
                        max_depth=4,
                        subsample=0.8,
                        colsample_bytree=0.8,
                        scale_pos_weight=scale_pos_weight,
                        eval_metric="logloss",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
            ]
        )
        candidate_pipeline.fit(X_combined_fe, y_combined)
        new_pr_auc, new_roc_auc = evaluate_pr_roc(candidate_pipeline, X_test_fe, y_test)

        # Promotion gate: promote only if new PR-AUC is at least equal to current PR-AUC
        if new_pr_auc >= old_pr_auc:
            promoted = True
            joblib.dump(candidate_pipeline, model_path)
            if metrics_path.exists():
                metrics_payload = json.loads(metrics_path.read_text(encoding="utf-8"))
                metrics_payload["last_retrained_at"] = datetime.now(timezone.utc).isoformat()
                metrics_payload["retrained_pr_auc"] = round(new_pr_auc, 4)
                metrics_payload["retrained_roc_auc"] = round(new_roc_auc, 4)
                metrics_path.write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")

        if MLFLOW_AVAILABLE:
            with mlflow.start_run(run_name="drift_triggered_retrain"):
                mlflow.log_params(
                    {
                        "simulate_drift": simulate_drift,
                        "drift_threshold": drift_threshold,
                        "promoted": promoted,
                    }
                )
                mlflow.log_metrics(
                    {
                        "mean_drift_score": drift_summary["mean_drift_score"],
                        "drift_ratio": drift_summary["drift_ratio"],
                        "old_pr_auc": round(old_pr_auc, 4),
                        "new_pr_auc": round(new_pr_auc, 4),
                        "old_roc_auc": round(old_roc_auc, 4),
                        "new_roc_auc": round(new_roc_auc, 4),
                    }
                )

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "simulate_drift": simulate_drift,
        "drift_summary": drift_summary,
        "retrained": retrained,
        "promoted": promoted,
        "old_pr_auc": round(old_pr_auc, 4),
        "new_pr_auc": round(new_pr_auc, 4),
        "old_roc_auc": round(old_roc_auc, 4),
        "new_roc_auc": round(new_roc_auc, 4),
    }
    drift_report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    root_dir = Path(__file__).resolve().parent.parent
    # Pass --simulate-drift on CLI to demonstrate drift detection and retraining
    sim_flag = "--simulate-drift" in sys.argv
    result = run_drift_and_retrain(root_dir, simulate_drift=sim_flag)
    print(json.dumps(result, indent=2))