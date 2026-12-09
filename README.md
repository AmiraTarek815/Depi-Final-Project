# SERS — Smart Emergency Response System

**AI-Powered Road Accident Severity Prediction & Automated Hospital Dispatch Platform**

**Live Deployment:** [https://depi-final-project-production-e4ce485d.up.railway.app](https://depi-final-project-production-e4ce485d.up.railway.app)

> **Digital Egypt Pioneers Initiative (DEPI) — Capstone Project (IBM Data Science Track)**  
> An end-to-end intelligent emergency management web application built on the **2025 UK Road Safety Open Dataset (STATS19)**. SERS replaces manual accident triage with sub-second Machine Learning severity classification, automated Haversine-based nearest-hospital alerting, and real-time traffic hotspot analytics.

---

## Live Links

* **Web Application:** [https://depi-final-project-production-e4ce485d.up.railway.app/app](https://depi-final-project-production-e4ce485d.up.railway.app/app)
* **Interactive API Documentation (Swagger UI):** [https://depi-final-project-production-e4ce485d.up.railway.app/docs](https://depi-final-project-production-e4ce485d.up.railway.app/docs)
* **Embedded Dash Analytics:** [https://depi-final-project-production-e4ce485d.up.railway.app/analytics/](https://depi-final-project-production-e4ce485d.up.railway.app/analytics/)
* **System Health Check:** [https://depi-final-project-production-e4ce485d.up.railway.app/api/v1/health](https://depi-final-project-production-e4ce485d.up.railway.app/api/v1/health)

---

## Problem & End-to-End Solution

When a road accident occurs, manual severity assessment and emergency coordination often lead to critical delays in ambulance dispatch and ER bed preparation. **SERS** solves this with a 4-stage automated workflow:

1. **Data Engineering & Relational Modeling:** Built on the official 2025 UK STATS19 dataset (`50.1 MB` across `Collisions`, `Vehicles`, and `Casualties`). Decoded numeric codes into human-readable labels, structured a normalized SQLite database (`road_safety.db`), removed target-leaking features, applied domain-aware imputation (e.g., `0 cc` for non-motorized vehicles), and aggregated vehicle/casualty risk indicators per collision.
2. **Machine Learning Pipeline (`< 1s` Inference):** Calibrated our production pipeline using **class-balanced weighting** to prioritize life-saving sensitivity (Recall) on severe and fatal crashes over raw majority-class accuracy, packaging preprocessing + inference into a single serialized artifact (`accident_severity_pipeline.joblib`).
3. **FastAPI Backend & Haversine Hospital Routing:** When a dispatcher submits an incident and the model predicts **Fatal** or **Serious** severity, the backend computes exact great-circle distances (`haversine_km`) across **12 seeded UK hospitals**, estimates ambulance ETA, dispatches an instant alert to the nearest hospital, and syncs the new report directly into the historical STATS19 tables (`LIVE-` prefix) with automatic cache invalidation.
4. **Role-Based Web Application & Live Analytics:** Delivers tailored views secured by JWT & RBAC — an **Incident Desk** for dispatchers, a prioritized **Live Emergency Feed** for hospital doctors, and an interactive **Traffic Intelligence Dashboard** with hotspot heatmaps for traffic analysts.

---

## Key Features

* **Real-Time Severity Prediction (`< 1s`):** Predicts collision severity (**Slight**, **Serious**, or **Fatal**) immediately upon dispatcher report submission using a pre-loaded scikit-learn pipeline (`accident_severity_pipeline.joblib`).
* **Automated Haversine Hospital Routing:** Computes exact geographic distances (`haversine_km`) across **12 seeded UK hospitals**, estimates ambulance ETA, and dispatches instant alerts for **Fatal** or **Serious** incidents.
* **Live STATS19 Database Sync:** Persists every reported incident in operational tables while simultaneously syncing it into historical `collision`, `vehicle`, and `casualty` tables (`LIVE-` prefix) with `@lru_cache` invalidation so analytics update live.
* **Role-Based Access Control (RBAC):** Secured with `bcrypt` password hashing, stateless **HS256 JWT** tokens, and **HMAC-SHA256** signed dispatch notes across three roles:
  * **Emergency Dispatcher (`OFFICER`):** Submits incident scene parameters and views instant AI risk assessments.
  * **Hospital Manager (`DOCTOR`):** Monitors a prioritized live emergency feed scoped to their hospital and acknowledges incoming casualties.
  * **Traffic Analyst (`ADMIN`):** Explores regional accident trends, KPIs, and interactive hotspot heatmaps.

---

## System Architecture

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

## Dataset & Data Engineering Pipeline

* **Source:** [UK Department for Transport (DfT) — Road Safety Open Data (STATS19)](https://www.gov.uk/government/statistical-data-sets/road-safety-open-data), **2025 Final Validated Release** (`50.1 MB` across `Collisions`, `Vehicles`, and `Casualties` CSVs).
* **Decoding & Database (`Final_Decoding_Dataframes.ipynb` & `Database.ipynb`):** Translated numeric STATS19 codes into readable labels and loaded all three normalized tables into `road_safety.db` with enforced foreign keys.
* **Cleaning & Feature Engineering (`Cleaning.ipynb`):**
  * Dropped target-leaking, constant, and high-cardinality columns based on a structured feature audit.
  * Standardized `-1` and text unknown tokens into `NaN` / `"Unknown"` and applied domain-aware imputation (e.g., `0 cc` for non-motorized vehicles, type medians for motor vehicles).
  * Consolidated granular categories and aggregated vehicle/casualty risk flags (`has_two_wheeler`, `any_overturned`, `any_left_road`, `has_pedestrian`) into a unified collision-level dataset.

---

## Class-Balanced Production ML Pipeline (`Pipeline.ipynb` → `accident_severity_pipeline.joblib`)

Because the STATS19 dataset is heavily skewed toward minor incidents (`~73.7% Slight`), uncalibrated models achieved ~74% overall accuracy by predicting almost exclusively `Slight` (resulting in **4% Recall on Serious** and **0% Recall on Fatal**).

In emergency response, missing a life-threatening crash (`False Negative`) is far costlier than dispatching a precautionary hospital alert. By applying **class-balanced weighting** inside our end-to-end `scikit-learn` pipeline (`FunctionTransformer` + `ColumnTransformer` + Classifier), we traded overall accuracy (`62.0%`, `0.65 Weighted F1`) to dramatically improve minority-class detection:

| Severity Class | Support | Precision | Recall (Baseline → Production) | F1-Score |
| :--- | :---: | :---: | :---: | :---: |
| **0 — Slight** | 14,935 | 0.84 | 99% → **65%** | 0.73 |
| **1 — Serious** | 5,032 | 0.37 | 4% → **56%** | 0.44 |
| **2 — Fatal** | 290 | 0.08 | 0% → **29%** | 0.12 |
| **Macro Avg** | **20,257** | **0.43** | **35% → 50%** | **0.43** |

---

## Project Structure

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
│   ├── modeling.ipynb                  # EDA, SMOTE & model evaluation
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

## Installation & Local Setup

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

### 5. Access the Platform Locally
* **Web Application:** `http://127.0.0.1:8000/app`
* **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`
* **Embedded Dash Analytics:** `http://127.0.0.1:8000/analytics/`
* **Health Check:** `http://127.0.0.1:8000/api/v1/health`
```
