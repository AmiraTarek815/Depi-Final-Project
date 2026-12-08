```markdown
# 🚑 SERS — Smart Emergency Response System

**AI-Powered Road Accident Severity Prediction & Automated Hospital Dispatch Platform**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Scikit-Learn](https://img.shields.io/badge/Scikit--Learn-ML%20Pipeline-F7931E?style=flat&logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![SQLite](https://img.shields.io/badge/Database-SQLite%20%2F%20SQLAlchemy-003B57?style=flat&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![DEPI](https://img.shields.io/badge/DEPI-IBM%20Data%20Science%20Track-0B1B3D?style=flat)](https://depi.gov.eg/)

> **Digital Egypt Pioneers Initiative (DEPI) — Capstone Project (IBM Data Science Track)**  
> An end-to-end intelligent emergency management web application built on the **2025 UK Road Safety Open Dataset (STATS19)**. SERS replaces manual accident triage with sub-second Machine Learning severity classification, automated Haversine-based nearest-hospital alerting, and real-time traffic hotspot analytics.

---

## 📋 Table of Contents
- [Overview & Key Features](#-overview--key-features)
- [System Architecture](#-system-architecture)
- [Dataset & Data Engineering Pipeline](#-dataset--data-engineering-pipeline)
- [Machine Learning Benchmark & Pipeline](#-machine-learning-benchmark--pipeline)
- [Project Structure](#-project-structure)
- [Installation & Local Setup](#-installation--local-setup)

---

## 🚀 Overview & Key Features

* **⚡ Real-Time Severity Prediction (`< 1s`):** Predicts collision severity (**Slight**, **Serious**, or **Fatal**) immediately upon dispatcher report submission using a pre-loaded scikit-learn pipeline (`accident_severity_pipeline.joblib`).
* **🏥 Automated Haversine Hospital Routing:** When an incident is classified as **Fatal** or **Serious**, the backend computes exact great-circle distances (`haversine_km`) across **12 seeded UK hospitals**, estimates ambulance ETA, and dispatches an instant alert to the nearest facility.
* **🔄 Live STATS19 Database Sync:** Every reported incident is persisted in operational tables and simultaneously synced into historical `collision`, `vehicle`, and `casualty` tables (`LIVE-` prefix) with automatic `@lru_cache` invalidation so analytics update in real time.
* **🔐 Role-Based Access Control (RBAC):** Secured with `bcrypt` password hashing, stateless **HS256 JWT** tokens, and **HMAC-SHA256** signed dispatch notes tailored for three operational roles:
  * **Emergency Dispatcher (`OFFICER`):** Submits incident scene parameters and views instant AI risk assessments.
  * **Hospital Manager (`DOCTOR`):** Monitors a prioritized live emergency feed scoped to their hospital and acknowledges incoming casualties.
  * **Traffic Analyst (`ADMIN`):** Explores regional accident trends, KPIs, and interactive hotspot heatmaps.

---

## 🏗️ System Architecture

SERS follows a **3-Tier Layered Modular Monolith** architecture:

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    Presentation Tier (HTML5 / CSS3 / JS)                │
│   Landing Page  │  JWT Login  │  Incident Desk  │  Hospital Feed  │  BI │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │ REST API (JSON / JWT)
┌────────────────────────────────────▼────────────────────────────────────┐
│                    Application Tier (FastAPI Backend)                   │
│  ┌──────────────┐  ┌──────────────────┐  ┌───────────────────────────┐  │
│  │ Auth & RBAC  │  │ Incidents & Alert│  │ In-Process ML Service     │  │
│  │ (JWT/bcrypt) │  │ Haversine Router │  │ (Joblib Pipeline < 1s)    │  │
│  └──────────────┘  └──────────────────┘  └───────────────────────────┘  │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │ Embedded Plotly / Dash Analytics App mounted at /analytics        │  │
│  └───────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │ SQLAlchemy ORM
┌────────────────────────────────────▼────────────────────────────────────┐
│                       Data Tier (SQLite — road_safety.db)               │
│  Historical STATS19: collision │ vehicle │ casualty                     │
│  Operational Tables: hospitals (12) │ users (3) │ incidents │ alerts    │
└─────────────────────────────────────────────────────────────────────────┘

```

---

## 📊 Dataset & Data Engineering Pipeline

* **Source:** [UK Department for Transport (DfT) — Road Safety Open Data (STATS19)](https://www.gov.uk/government/statistical-data-sets/road-safety-open-data), **2025 Final Validated Release** (`50.1 MB` across `Collisions`, `Vehicles`, and `Casualties` CSVs).
* **Decoding & Database (`Final_Decoding_Dataframes.ipynb` & `Database.ipynb`):** Translated numeric STATS19 codes into readable labels and loaded all three normalized tables into `road_safety.db` with enforced foreign keys.
* **Cleaning & Feature Engineering (`Cleaning.ipynb`):**
* Dropped target-leaking, constant, and high-cardinality columns based on a structured feature audit.
* Standardized `-1` and text unknown tokens into `NaN` / `"Unknown"` and applied domain-aware imputation (e.g., `0 cc` for non-motorized vehicles, type medians for motor vehicles).
* Consolidated granular categories and aggregated vehicle/casualty risk flags (`has_two_wheeler`, `any_overturned`, `any_left_road`, `has_pedestrian`) into a unified collision-level dataset.



---

## 🤖 Machine Learning Benchmark & Pipeline

Evaluated **9 classification algorithms** on the unified 2025 dataset (with post-split outlier clipping, `log1p` transform, `StandardScaler`, and `SMOTE` oversampling):

| Rank | Model | Test Accuracy | Train Accuracy | Weighted F1 |
| --- | --- | --- | --- | --- |
| 1 | Gradient Boosting | 74.90% | 75.07% | 0.6859 |
| 2 | XGBoost | 74.85% | 74.81% | 0.6808 |
| 3 | Neural Network (MLP) | 74.60% | 74.64% | 0.6799 |
| **4** | **Random Forest (Deployed)** | **74.23%** | **75.06%** | **0.6481** |
| 5 | AdaBoost | 74.16% | 74.04% | 0.6507 |

* **Production Artifact (`notebooks/Pipeline.ipynb` → `model/accident_severity_pipeline.joblib`):** Packages custom feature clipping (`FunctionTransformer`), `ColumnTransformer` (`StandardScaler`, `OrdinalEncoder`, `OneHotEncoder`), and the trained classifier into a single reproducible artifact loaded once at FastAPI startup.

---

## 📁 Project Structure

```text
Depi-Final-Project/
├── database/
│   └── road_safety.db                  # Auto-downloaded from GitHub Releases on first run
├── docs/
│   ├── Final Project Documentation.pdf # Full SDLC, UML, ERD & API specification
│   ├── SERS_Presentation.pdf           # Project defense slide deck
│   └── UK_Road_Casualty_2025_Column_Guide.docx
├── model/
│   └── accident_severity_pipeline.joblib # Serialized scikit-learn ML pipeline
├── notebooks/
│   ├── Final_Decoding_Dataframes.ipynb # Numeric code → plain English decoding
│   ├── Database.ipynb                  # SQLite schema creation & SQL exploration
│   ├── Cleaning.ipynb                  # Auditing, missing standardization, imputation & joins
│   ├── modeling.ipynb                  # EDA, SMOTE & 9-model benchmark
│   └── Pipeline.ipynb                  # End-to-end ColumnTransformer + joblib export
├── website/
│   ├── Backend/
│   │   ├── main.py                     # FastAPI entry point, lifespan pre-loading & Dash mount
│   │   ├── database.py                 # SQLAlchemy ORM models, Haversine & UK hospital seeding
│   │   ├── auth.py                     # JWT authentication, RBAC & HMAC note signing
│   │   ├── preprocessing.py            # Custom transformers for joblib pipeline loading
│   │   ├── dashboard.py                # Embedded Plotly/Dash analytics application
│   │   ├── routers/
│   │   │   ├── auth_router.py          # /api/v1/auth endpoints
│   │   │   ├── incidents_router.py     # /api/v1/incidents/report + live STATS19 sync
│   │   │   ├── alerts_router.py        # /api/v1/alerts/live + acknowledgement
│   │   │   └── dashboard_router.py     # /api/v1/dashboard/metrics (cached + live merge)
│   │   └── services/
│   │       └── ml_service.py           # 24-feature builder & sub-second inference
│   └── Frontend/
│       ├── index.html                  # Landing page & live system status
│       ├── login.html                  # Role-based authentication portal
│       ├── report.html                 # Emergency Dispatcher Incident Desk
│       ├── hospital.html               # Hospital Live Emergency Alert Feed
│       ├── dashboard.html              # Traffic Intelligence Analytics Dashboard
│       └── assets/                     # Modular JS API clients & CSS stylesheets
└── requirements.txt

```

---

## ⚙️ Installation & Local Setup

### 1. Clone the Repository

```bash
git clone [https://github.com/AmiraTarek815/Depi-Final-Project.git](https://github.com/AmiraTarek815/Depi-Final-Project.git)
cd Depi-Final-Project

```

### 2. Create & Activate a Virtual Environment

```bash
python -m venv venv

# Windows (PowerShell)
.\venv\Scripts\Activate.ps1

# macOS / Linux
source venv/bin/activate

```

### 3. Install Dependencies

```bash
pip install -r requirements.txt

```

### 4. Run the Application

> **Note:** On first startup, `database.py` will automatically download `road_safety.db` from GitHub Releases if it is not present in `database/`, and seed the 12 UK hospitals and demo user accounts.

```bash
cd website/Backend
uvicorn main:app --reload --host 127.0.0.1 --port 8000

```

### 5. Access the Platform

* **Web Application:** `http://127.0.0.1:8000/app`
* **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`
* **Embedded Dash Analytics:** `http://127.0.0.1:8000/analytics/`
* **Health Check:** `http://127.0.0.1:8000/api/v1/health`

```

```
