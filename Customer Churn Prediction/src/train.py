"""Model training and evaluation entry point.

Trains churn classifiers, compares them with the agreed metrics, and persists
the selected model plus evaluation artifacts for the API and dashboard.
"""
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import (
    auc,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from cleaning import clean_churn_data, load_raw_data, split_features_target
from features import add_engineered_features, build_preprocessor, identify_feature_columns

try:
    import mlflow

    MLFLOW_AVAILABLE = True
except ImportError:
    MLFLOW_AVAILABLE = False


def build_candidate_models(preprocessor, y_train: pd.Series) -> dict[str, Pipeline]:
    """Build candidate classification pipelines for RF, GB, and XGBoost."""
    neg_count = int((y_train == 0).sum())
    pos_count = max(int((y_train == 1).sum()), 1)
    scale_pos_weight = neg_count / pos_count

    models = {
        "random_forest": Pipeline(
            steps=[
                ("preprocessor", preprocessor),
                (
                    "classifier",
                    RandomForestClassifier(
                        n_estimators=300,
                        max_depth=12,
                        min_samples_split=5,
                        class_weight="balanced",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
        "gradient_boosting": Pipeline(
            steps=[
                ("preprocessor", preprocessor),
                (
                    "classifier",
                    GradientBoostingClassifier(
                        n_estimators=200,
                        learning_rate=0.05,
                        max_depth=4,
                        random_state=42,
                    ),
                ),
            ]
        ),
        "xgboost": Pipeline(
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
        ),
    }
    return models


def find_best_threshold(y_true: np.ndarray, y_proba: np.ndarray) -> tuple[float, float]:
    """Find probability threshold that maximizes F1-score on evaluated probabilities."""
    thresholds = np.linspace(0.20, 0.80, 61)
    best_thresh = 0.50
    best_f1 = -1.0

    for thresh in thresholds:
        preds = (y_proba >= thresh).astype(int)
        score = f1_score(y_true, preds, zero_division=0)
        if score > best_f1:
            best_f1 = score
            best_thresh = float(thresh)

    return best_thresh, float(best_f1)


def evaluate_model(model: Pipeline, X_test_fe: pd.DataFrame, y_test: pd.Series) -> dict:
    """Compute ROC-AUC, PR-AUC, threshold metrics, and confusion matrix."""
    y_true = y_test.to_numpy()
    y_proba = model.predict_proba(X_test_fe)[:, 1]

    roc_auc = float(roc_auc_score(y_true, y_proba))
    precision_vals, recall_vals, _ = precision_recall_curve(y_true, y_proba)
    pr_auc = float(auc(recall_vals, precision_vals))

    # Default 0.50 threshold metrics
    y_pred_default = (y_proba >= 0.50).astype(int)
    cm_default = confusion_matrix(y_true, y_pred_default).tolist()

    # Tuned threshold metrics
    best_thresh, best_f1 = find_best_threshold(y_true, y_proba)
    y_pred_tuned = (y_proba >= best_thresh).astype(int)
    cm_tuned = confusion_matrix(y_true, y_pred_tuned).tolist()

    return {
        "roc_auc": round(roc_auc, 4),
        "pr_auc": round(pr_auc, 4),
        "default_threshold": 0.50,
        "default_precision": round(float(precision_score(y_true, y_pred_default, zero_division=0)), 4),
        "default_recall": round(float(recall_score(y_true, y_pred_default, zero_division=0)), 4),
        "default_f1": round(float(f1_score(y_true, y_pred_default, zero_division=0)), 4),
        "confusion_matrix_default": cm_default,
        "best_threshold": round(best_thresh, 4),
        "best_f1_at_threshold": round(best_f1, 4),
        "tuned_precision": round(float(precision_score(y_true, y_pred_tuned, zero_division=0)), 4),
        "tuned_recall": round(float(recall_score(y_true, y_pred_tuned, zero_division=0)), 4),
        "confusion_matrix_tuned": cm_tuned,
        "classification_report_tuned": classification_report(y_true, y_pred_tuned, output_dict=False),
    }


def train_and_select_best_model(project_root: Path):
    """Run training across candidate models, log metrics, and save best pipeline."""
    raw_file = project_root / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"
    artifacts_dir = project_root / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    raw_df = load_raw_data(raw_file)
    clean_df = clean_churn_data(raw_df)
    X_train, X_test, y_train, y_test = split_features_target(clean_df)

    # Apply deterministic feature engineering before fitting pipeline
    X_train_fe = add_engineered_features(X_train)
    X_test_fe = add_engineered_features(X_test)

    num_cols, cat_cols = identify_feature_columns(X_train_fe, target_col="Churn")
    preprocessor = build_preprocessor(num_cols, cat_cols)
    models = build_candidate_models(preprocessor, y_train)

    if MLFLOW_AVAILABLE:
        # Use SQLite tracking backend instead of legacy filesystem ./mlruns store
        db_path = (project_root / "mlflow.db").resolve().as_posix()
        mlflow.set_tracking_uri(f"sqlite:///{db_path}")
        mlflow.set_experiment("customer_churn_depi")

    results = {}
    best_model_name = None
    best_model_pipeline = None
    best_score = -1.0

    for name, pipeline in models.items():
        if MLFLOW_AVAILABLE:
            with mlflow.start_run(run_name=name):
                pipeline.fit(X_train_fe, y_train)
                metrics = evaluate_model(pipeline, X_test_fe, y_test)
                mlflow.log_params({"model_name": name, "best_threshold": metrics["best_threshold"]})
                mlflow.log_metrics(
                    {
                        "roc_auc": metrics["roc_auc"],
                        "pr_auc": metrics["pr_auc"],
                        "default_f1": metrics["default_f1"],
                        "best_f1": metrics["best_f1_at_threshold"],
                        "tuned_precision": metrics["tuned_precision"],
                        "tuned_recall": metrics["tuned_recall"],
                    }
                )
        else:
            pipeline.fit(X_train_fe, y_train)
            metrics = evaluate_model(pipeline, X_test_fe, y_test)

        results[name] = {k: v for k, v in metrics.items() if k != "classification_report_tuned"}

        print(f"\n=== Model: {name} ===")
        print(
            f"ROC-AUC: {metrics['roc_auc']} | PR-AUC: {metrics['pr_auc']} | "
            f"Default F1 (0.50): {metrics['default_f1']} | Best F1 ({metrics['best_threshold']}): {metrics['best_f1_at_threshold']}"
        )
        print(f"Confusion Matrix @ 0.50: {metrics['confusion_matrix_default']}")
        print(f"Confusion Matrix @ {metrics['best_threshold']}: {metrics['confusion_matrix_tuned']}")

        # Select best model primarily by PR-AUC (strong for imbalanced churn) with ROC-AUC tie-breaker
        selection_score = metrics["pr_auc"] + 0.01 * metrics["roc_auc"]
        if selection_score > best_score:
            best_score = selection_score
            best_model_name = name
            best_model_pipeline = pipeline

    # Persist best end-to-end pipeline and evaluation summary
    best_model_path = artifacts_dir / "best_churn_model.joblib"
    joblib.dump(best_model_pipeline, best_model_path)

    summary_payload = {
        "best_model": best_model_name,
        "best_threshold": results[best_model_name]["best_threshold"],
        "models": results,
    }
    metrics_path = artifacts_dir / "evaluation_metrics.json"
    metrics_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    print(f"\nBest model selected: {best_model_name} (saved to {best_model_path})")
    print(f"Best threshold: {summary_payload['best_threshold']}")
    print(f"Evaluation summary saved to {metrics_path}")
    if not MLFLOW_AVAILABLE:
        print("Note: 'mlflow' is not installed yet. Install with: pip install mlflow")


if __name__ == "__main__":
    root_dir = Path(__file__).resolve().parent.parent
    train_and_select_best_model(root_dir)