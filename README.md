# SERS — Smart Emergency Response System

**AI-Powered Road Accident Severity Prediction & Automated Hospital Dispatch Platform**

> **Digital Egypt Pioneers Initiative (DEPI) — Capstone Project (IBM Data Science Track)**  
> An end-to-end intelligent emergency management web application built on the **2025 UK Road Safety Open Dataset (STATS19)**. SERS replaces manual accident triage with sub-second Machine Learning severity classification, automated Haversine-based nearest-hospital alerting, and real-time traffic hotspot analytics.

---

## Problem & End-to-End Solution

When a road accident occurs, manual severity assessment and emergency coordination often lead to critical delays in ambulance dispatch and ER bed preparation. **SERS** solves this with a 4-stage automated workflow:

1. **Data Engineering & Relational Modeling:** Built on the official 2025 UK STATS19 dataset (`50.1 MB` across `Collisions`, `Vehicles`, and `Casualties`). Decoded numeric codes into human-readable labels, structured a normalized SQLite database (`road_safety.db`), removed target-leaking features, applied domain-aware imputation (e.g., `0 cc` for non-motorized vehicles), and aggregated vehicle/casualty risk indicators per collision.
2. **Machine Learning Pipeline (`< 1s` Inference):** Benchmarked 9 classification algorithms after handling class imbalance with **SMOTE** and packaged the preprocessing transformations + trained classifier into a single serialized pipeline (`accident_severity_pipeline.joblib`) pre-loaded at server startup.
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

* **Source:** [UK Department for Transport (DfT) — Road Safety Open Data (STATS19)](https://www.gov.uk/government/statistical-data-sets/road-safety-open-data),
