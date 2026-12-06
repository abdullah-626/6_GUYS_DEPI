"""Feature engineering and preprocessing.

Builds model-ready features and defines the reusable preprocessing pipeline
(encoding, scaling, derived columns) so training and inference transform data
the same way.
"""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def add_engineered_features(df: pd.DataFrame) -> pd.DataFrame:
    """Create interpretable domain features without touching the target variable."""
    engineered_df = df.copy()

    # Ratio of total charges to expected charges based on tenure (guards against division by zero)
    if {"TotalCharges", "MonthlyCharges", "tenure"}.issubset(engineered_df.columns):
        expected_total = engineered_df["MonthlyCharges"] * np.maximum(engineered_df["tenure"], 1)
        engineered_df["charge_ratio_to_expected"] = np.where(
            engineered_df["tenure"] > 0,
            engineered_df["TotalCharges"] / np.maximum(expected_total, 1e-6),
            1.0,
        )

    # Flag high-risk month-to-month contracts found during EDA
    if "Contract" in engineered_df.columns:
        engineered_df["is_month_to_month"] = (
            engineered_df["Contract"].astype(str).str.strip() == "Month-to-month"
        ).astype("int64")

    # Count active optional add-on services to capture service stickiness
    addon_cols = [
        "OnlineSecurity",
        "OnlineBackup",
        "DeviceProtection",
        "TechSupport",
        "StreamingTV",
        "StreamingMovies",
    ]
    available_addons = [col for col in addon_cols if col in engineered_df.columns]
    if available_addons:
        engineered_df["active_addons_count"] = sum(
            (engineered_df[col].astype(str).str.strip() == "Yes").astype("int64")
            for col in available_addons
        )

    return engineered_df


def identify_feature_columns(df: pd.DataFrame, target_col: str = "Churn"):
    """Separate numeric and categorical feature columns cleanly."""
    feature_df = df.drop(columns=[target_col], errors="ignore")

    numeric_cols = feature_df.select_dtypes(include=["number"]).columns.tolist()
    categorical_cols = feature_df.select_dtypes(
        include=["object", "string", "category", "bool"]
    ).columns.tolist()

    # Ensure no overlap between numeric and categorical lists
    categorical_cols = [col for col in categorical_cols if col not in numeric_cols]
    return numeric_cols, categorical_cols


def build_preprocessor(numeric_cols: list[str], categorical_cols: list[str]) -> ColumnTransformer:
    """Build a leakage-safe preprocessing transformer for numeric and categorical features."""
    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )

    categorical_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )

    preprocessor = ColumnTransformer(
        transformers=[
            ("num", numeric_pipeline, numeric_cols),
            ("cat", categorical_pipeline, categorical_cols),
        ],
        remainder="drop",
    )
    return preprocessor


if __name__ == "__main__":
    from cleaning import clean_churn_data, load_raw_data, split_features_target

    project_root = Path(__file__).resolve().parent.parent
    raw_file = project_root / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"

    raw_df = load_raw_data(raw_file)
    clean_df = clean_churn_data(raw_df)
    X_train, X_test, y_train, y_test = split_features_target(clean_df)

    # Apply feature engineering on train and test independently (no target leakage)
    X_train_fe = add_engineered_features(X_train)
    X_test_fe = add_engineered_features(X_test)

    num_cols, cat_cols = identify_feature_columns(X_train_fe, target_col="Churn")
    preprocessor = build_preprocessor(num_cols, cat_cols)

    # Fit strictly on X_train_fe, then transform X_test_fe
    X_train_transformed = preprocessor.fit_transform(X_train_fe)
    X_test_transformed = preprocessor.transform(X_test_fe)

    print(f"Engineered X_train shape: {X_train_fe.shape}")
    print(f"Numeric features ({len(num_cols)}): {num_cols}")
    print(f"Categorical features ({len(cat_cols)}): {cat_cols}")
    print(f"Transformed X_train shape: {X_train_transformed.shape}")
    print(f"Transformed X_test shape: {X_test_transformed.shape}")