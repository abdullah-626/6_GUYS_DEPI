"""Data cleaning utilities.

Loads the raw churn dataset and resolves quality issues: missing values,
duplicates, inconsistent dtypes, and messy category labels. Its output is the
clean dataset consumed by feature engineering.
"""
from pathlib import Path
import pandas as pd
from sklearn.model_selection import train_test_split


def load_raw_data(csv_path: Path) -> pd.DataFrame:
    """Load the raw customer churn CSV dataset with fallback to any CSV in raw dir."""
    if not csv_path.exists():
        # Search for any CSV file inside the parent directory as a safe fallback
        raw_dir = csv_path.parent
        csv_candidates = list(raw_dir.glob("*.csv")) if raw_dir.exists() else []
        if len(csv_candidates) == 1:
            csv_path = csv_candidates[0]
        elif len(csv_candidates) > 1:
            raise FileNotFoundError(
                f"Expected '{csv_path.name}', found multiple CSVs in {raw_dir}: {[p.name for p in csv_candidates]}"
            )
        else:
            raise FileNotFoundError(f"Raw dataset not found at: {csv_path}")
    return pd.read_csv(csv_path)


def clean_churn_data(df: pd.DataFrame) -> pd.DataFrame:
    """Clean raw churn features and encode the binary target variable."""
    cleaned_df = df.copy()

    # Drop identifier column because it carries no predictive signal
    if "customerID" in cleaned_df.columns:
        cleaned_df = cleaned_df.drop(columns=["customerID"])

    # Guard against accidental data leakage columns if a larger export is used
    leakage_cols = [col for col in ["Churn Score", "Churn Reason", "CLTV"] if col in cleaned_df.columns]
    if leakage_cols:
        cleaned_df = cleaned_df.drop(columns=leakage_cols)

    # Convert TotalCharges from string to numeric and handle blank entries cleanly
    if "TotalCharges" in cleaned_df.columns:
        cleaned_df["TotalCharges"] = pd.to_numeric(
            cleaned_df["TotalCharges"].astype(str).str.strip(),
            errors="coerce",
        )
        if "tenure" in cleaned_df.columns:
            zero_tenure_mask = cleaned_df["tenure"] == 0
            cleaned_df.loc[zero_tenure_mask, "TotalCharges"] = (
                cleaned_df.loc[zero_tenure_mask, "TotalCharges"].fillna(0.0)
            )
        cleaned_df["TotalCharges"] = cleaned_df["TotalCharges"].fillna(
            cleaned_df["TotalCharges"].median()
        )

    # Encode target labels ('No' -> 0, 'Yes' -> 1) as explicit integer dtype
    if "Churn" in cleaned_df.columns and cleaned_df["Churn"].dtype != "int64":
        mapped_target = cleaned_df["Churn"].astype(str).str.strip().map({"No": 0, "Yes": 1})
        if mapped_target.isna().any():
            unexpected_vals = cleaned_df.loc[mapped_target.isna(), "Churn"].unique().tolist()
            raise ValueError(f"Unexpected target values found in 'Churn': {unexpected_vals}")
        cleaned_df["Churn"] = mapped_target.astype("int64")

    # Strip trailing/leading whitespace on string/object columns for consistency
    str_cols = cleaned_df.select_dtypes(include=["object", "string"]).columns
    for col in str_cols:
        cleaned_df[col] = cleaned_df[col].astype(str).str.strip()

    return cleaned_df


def split_features_target(
    cleaned_df: pd.DataFrame,
    target_col: str = "Churn",
    test_size: float = 0.2,
    random_state: int = 42,
):
    """Split cleaned data into stratified train and test sets."""
    if target_col not in cleaned_df.columns:
        raise KeyError(f"Target column '{target_col}' is missing from dataframe.")

    X = cleaned_df.drop(columns=[target_col])
    y = cleaned_df[target_col].astype("int64")

    return train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
        stratify=y,
    )


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    raw_file = project_root / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"

    raw_df = load_raw_data(raw_file)
    clean_df = clean_churn_data(raw_df)
    X_train, X_test, y_train, y_test = split_features_target(clean_df)

    # English summary output for quick CLI verification
    print(f"Cleaned shape: {clean_df.shape}")
    print(f"X_train shape: {X_train.shape} | X_test shape: {X_test.shape}")
    print(f"Train churn rate: {y_train.mean():.4f} | Test churn rate: {y_test.mean():.4f}")