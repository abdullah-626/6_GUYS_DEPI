# 📉 Customer Churn Prediction & Automated Retraining System

> **DEPI (Digital Egypt Pioneers Initiative) Graduation Project — Team: 6 Guys**

---

## 📌 Summary

Customer churn directly impacts business revenue and long-term growth. Traditional retention approaches are often reactive—identifying dissatisfied customers only after they cancel their subscriptions.

This project delivers a **production-oriented, end-to-end Machine Learning & MLOps system** that transitions retention from reactive to proactive. The system ingests customer demographic, service usage, and billing data, predicts churn probability in real time via a containerized **REST API**, visualizes actionable KPIs through an interactive **Streamlit Dashboard**, and monitors incoming data distributions to trigger **automated retraining** with a validation promotion gate when **Data Drift** is detected.

### 📊 Dataset & Model Performance Highlights
* **Dataset:** IBM Telco Customer Churn (`7,043` records, `21` raw features, `26.54%` positive churn class).
* **Data Quality & Leakage Prevention:** Handled blank string entries in `TotalCharges`, removed identifier columns, and wrapped all imputation, scaling, and encoding inside a leakage-safe `scikit-learn` `Pipeline`.
* **Model Comparison (Test Set — `1,409` customers):**

| Model | ROC-AUC | PR-AUC | Default F1 (`0.50`) | Tuned Best F1 | Optimal Threshold |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Random Forest** | `0.8369` | `0.6484` | `0.6246` | `0.6260` | `0.48` |
| **Gradient Boosting** | `0.8391` | `0.6434` | `0.5769` | `0.6317` | `0.35` |
| **XGBoost (Selected)** | **`0.8404`** | **`0.6521`** | **`0.6347`** | **`0.6389`** | **`0.51`** |

---

## 🛠️ Technology Stack

| Category | Technologies & Tools |
| :--- | :--- |
| **Programming Language** | Python 3.11 |
| **Data Processing & EDA** | Pandas, NumPy, Matplotlib, Seaborn, Jupyter |
| **Machine Learning** | Scikit-learn (`Pipeline`, `ColumnTransformer`, `RandomForest`, `GradientBoosting`), XGBoost, Joblib |
| **Experiment Tracking** | MLflow (SQLite backend: `sqlite:///mlflow.db`) |
| **API & Serving** | FastAPI, Uvicorn, Pydantic |
| **Containerization & Cloud** | Docker, Azure ML / Container Deployment ready |
| **Monitoring & MLOps** | Custom Statistical Data Drift Detector + Automated Retraining with Promotion Gate |
| **User Interface** | Streamlit, Requests |

---

## 🏗️ System Architecture

The system is designed as a modular, decoupled pipeline separating data processing, model training, real-time inference, monitoring, and presentation:

```text
┌─────────────────────────────┐
│   Raw Customer Data (CSV)   │
└──────────────┬──────────────┘
               │
               ▼
┌─────────────────────────────┐     ┌────────────────────────────────────┐
│  Data Cleaning & Splitting  │────►│    EDA & Demographic Bias Check    │
│      (src/cleaning.py)      │     │  (notebooks/01_eda_and_bias.ipynb) │
└──────────────┬──────────────┘     └────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────┐
│     Feature Engineering     │
│      & ColumnTransformer    │
│      (src/features.py)      │
└──────────────┬──────────────┘
               │
               ▼
┌─────────────────────────────┐     ┌────────────────────────────────────┐
│   Model Training & Tuning   │────►│   MLflow Experiment Tracking DB    │
│  (RF, GB, XGBoost + Thresh) │     │          (sqlite:///mlflow.db)     │
│        (src/train.py)       │     └────────────────────────────────────┘
└──────────────┬──────────────┘
               │ Saves best_churn_model.joblib & evaluation_metrics.json
               ▼
┌─────────────────────────────┐     ┌────────────────────────────────────┐
│   Containerized REST API    │◄───►│   Data Drift & Auto-Retraining     │
│  FastAPI + Docker (:8080)   │     │   with Model Promotion Gate        │
│   (src/api/app.py)          │     │      (src/drift_retrain.py)        │
└──────────────┬──────────────┘     └────────────────────────────────────┘
               │ HTTP / JSON (/health, /predict, /predict/batch)
               ▼
┌─────────────────────────────┐
│  Interactive Web Dashboard  │
│      Streamlit (:8501)      │
│      (dashboard/app.py)     │
└─────────────────────────────┘
```

---

## 🖥️ User Interface (UI)

The **Streamlit Dashboard** (`dashboard/app.py`) provides business stakeholders and retention teams with an intuitive web interface connected directly to the live Dockerized FastAPI service:

1. **Sidebar Health Monitor:** Displays real-time connection status to the FastAPI backend (`http://127.0.0.1:8080/health`) and the currently active model.
2. **Model & Evaluation KPIs:** Displays top-level metrics (`Selected Best Model`, `Optimal Threshold`, `ROC-AUC`, `PR-AUC`) along with an expandable comparison table of all candidate models.
3. **Single Customer Prediction Tab:**
   * Allows pre-filling customer attributes from sample dataset rows or manually editing fields (`Contract`, `tenure`, `MonthlyCharges`, add-on services, etc.).
   * Returns real-time **Churn Probability (%)**, **Predicted Class (`Churn` / `Retain`)**, and **Risk Tier (`High` / `Medium` / `Low`)**.
4. **Batch Scoring & Drift Status Tab:**
   * Scores multiple customer records simultaneously via `/predict/batch` and displays results in an interactive table.
   * Displays the latest **Data Drift & Retraining Report** (`artifacts/drift_report.json`) to track distribution shifts and model promotion status.

---

## 📂 Project Folder Tree

```text
Customer Churn Prediction/
├── artifacts/                       # Generated model binaries, metrics, and drift reports
│   ├── best_churn_model.joblib      # Persisted winning ML pipeline (preprocessor + XGBoost)
│   ├── evaluation_metrics.json      # Model comparison metrics and optimal threshold
│   └── drift_report.json            # Latest data drift and retraining execution report
├── dashboard/
│   └── app.py                       # Interactive Streamlit web dashboard
├── data/
│   ├── raw/                         # Original untouched dataset (WA_Fn-UseC_-Telco-Customer-Churn.csv)
│   ├── processed/                   # Intermediate or split datasets (if exported)
│   └── reports/                     # Saved EDA plots and bias analysis outputs
├── notebooks/
│   ├── 01_eda_and_bias.ipynb        # Exploratory Data Analysis & demographic bias inspection
│   └── 02_experiments.ipynb         # Scratchpad for rapid prototyping
├── src/
│   ├── __init__.py
│   ├── config.py                    # Shared paths and configuration constants
│   ├── cleaning.py                  # Raw data loading, cleaning, and stratified splitting
│   ├── features.py                  # Domain feature engineering and ColumnTransformer builder
│   ├── train.py                     # Multi-model training, threshold tuning, and MLflow logging
│   ├── drift_retrain.py             # Statistical drift detection and gated automated retraining
│   └── api/
│       └── app.py                   # FastAPI REST service (/health, /predict, /predict/batch)
├── tests/                           # Unit and integration tests
├── Dockerfile                       # Container definition for the FastAPI inference service
├── mlflow.db                        # Local SQLite database for MLflow tracking
├── requirements.txt                 # Python package dependencies
└── README.md                        # Project documentation
```

---

## 🚀 How to Install & Run

### 1. Prerequisites
* **Python 3.11+**
* **Docker Desktop** (running)
* **Dataset:** Place `WA_Fn-UseC_-Telco-Customer-Churn.csv` inside `data/raw/`.

### 2. Clone & Setup Virtual Environment
```powershell
# Create and activate virtual environment (Windows PowerShell)
python -m venv .venv
& ".\.venv\Scripts\Activate.ps1"

# Install required Python packages
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Run the ML Pipeline (Training & MLflow Logging)
```powershell
# Train Random Forest, Gradient Boosting, and XGBoost; save best model & metrics
python src/train.py

# (Optional) Launch MLflow UI to inspect logged experiments
mlflow ui --backend-store-uri sqlite:///mlflow.db
```

### 4. Build & Run the API with Docker
```powershell
# Build the Docker image
docker build -t churn-api:latest .

# Run the container exposing port 8080
docker run -d --name churn-api-container -p 8080:8080 churn-api:latest
```
* **Verify API:** Open `http://127.0.0.1:8080/docs` (Swagger UI) or `http://127.0.0.1:8080/health`.

### 5. Launch the Streamlit Dashboard
```powershell
streamlit run dashboard/app.py
```
* Open the browser at `http://localhost:8501`.

### 6. Test Data Drift & Automated Retraining
```powershell
# Run standard check (normal incoming batch)
python src/drift_retrain.py

# Simulate strong data drift to trigger automated retraining & promotion gate
python src/drift_retrain.py --simulate-drift
```

### 7. Shutdown & Restart Commands
```powershell
# Stop the Docker container (preserves container for fast restart)
docker stop churn-api-container

# Restart the container later
docker start churn-api-container
```
*(Press `Ctrl + C` in the terminal to stop Streamlit or MLflow UI.)*

---

## 👥 Team — 6 Guys (DEPI)

| Member | Role & Responsibilities |
| :--- | :--- |
| **Abdullah Mohame** *(Team Leader)* | Project coordination, Gradient Boosting & XGBoost modeling, MLflow tracking, FastAPI/Docker deployment, and Drift/Retraining pipeline. |
| **Sayed Hany** | Data collection, cleaning (`TotalCharges` & missing values), stratified splitting, and class imbalance strategy. |
| **Farouk Mohamed** | Exploratory Data Analysis (EDA), demographic bias investigation, and feature engineering/selection. |
| **Youssif Hamada** | Random Forest & ensemble modeling, hyperparameter tuning, and threshold optimization for business impact. |
| **Mahmoud Khaled** | Interactive Streamlit dashboard development and REST API integration. |