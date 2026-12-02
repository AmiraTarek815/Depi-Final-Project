"""
SERS — ML Service
Single responsibility: local model loading, feature mapping, and inference.
Eliminates circular `from main import pipeline` and centralises all ML logic.
"""
import sys
import time
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

BASE_DIR   = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
ROOT_DIR   = BASE_DIR.parent.parent
MODEL_PATH = ROOT_DIR / "model" / "accident_severity_pipeline.joblib"

# ── joblib pickle compatibility shim ──────────────────────────────────────────
# The .joblib was pickled with transform_features living in __main__.
# Registering it here ensures the shim runs before joblib.load() regardless
# of whether uvicorn spawns a worker subprocess.
from preprocessing import transform_features, bool_cols  # noqa: F401
sys.modules["__main__"].transform_features = transform_features

logger = logging.getLogger(__name__)

_pipeline = None   # module-level singleton — loaded once at startup


# ── Public accessors ───────────────────────────────────────────────────────────
def get_pipeline():
    return _pipeline


def load_pipeline() -> None:
    """Load the scikit-learn pipeline from the repository model directory."""
    global _pipeline
    if not MODEL_PATH.exists() or MODEL_PATH.stat().st_size == 0:
        raise FileNotFoundError(
            f"[SERS] ML model not found at {MODEL_PATH}. "
            "Ensure model/accident_severity_pipeline.joblib is present."
        )
    _pipeline = joblib.load(MODEL_PATH)
    logger.info("[SERS] ML pipeline loaded successfully from %s.", MODEL_PATH)


# ── Feature mapping tables ─────────────────────────────────────────────────────
_WEATHER_MAP = {
    "Fine":       "Fine no high winds",
    "Rain":       "Raining no high winds",
    "Heavy Rain": "Raining + high winds",
    "Snow":       "Snowing no high winds",
    "Fog":        "Fog or mist",
    "Wind":       "Fine + high winds",
}

_LIGHT_MAP = {
    "Daylight":    "Daylight",
    "Dark - Lit":  "Darkness - lights lit",
    "Dark - Unlit":"Darkness - no lighting",
    "Dawn/Dusk":   "Darkness - lighting unknown",
}

_ROAD_MAP = {
    "Single Carriageway": "Single carriageway",
    "Dual Carriageway":   "Dual carriageway",
    "Roundabout":         "Roundabout",
    "One Way":            "One way street",
    "Motorway":           "Dual carriageway",   # Fixed: Motorway is a dual carriageway in STATS19
}

# road_surface inferred from weather when caller does not supply it
_SURFACE_FROM_WEATHER = {
    "Rain":       "Wet or damp",
    "Heavy Rain": "Wet or damp",
    "Snow":       "Snow",
    "Fog":        "Dry",
    "Fine":       "Dry",
    "Wind":       "Dry",
}

_TWO_WHEELER = {"Motorcycle", "Bicycle"}


# ── Feature builder ────────────────────────────────────────────────────────────
def build_model_input(data) -> dict:
    """
    Map a ReportRequest to the full feature vector expected by the pipeline.

    Key fixes applied vs. original code:
    - Motorway → Dual carriageway (not Single carriageway)
    - first_road_class overridden to "Motorway" when road_type is Motorway
    - has_two_wheeler: explicit True is never overwritten by vehicle_type default
    - road_surface_conditions: auto-inferred from weather when not supplied
    """
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)

    weather_key   = data.weather   or "Fine"
    road_type_key = data.road_type or "Single Carriageway"

    # road surface: use explicit value if supplied; otherwise infer from weather
    surface = data.road_surface_conditions
    if not surface:
        surface = _SURFACE_FROM_WEATHER.get(weather_key, "Dry")

    # first_road_class: motorway roads should carry the Motorway class
    first_class = data.first_road_class or "A"
    if road_type_key == "Motorway":
        first_class = "Motorway"

    # has_two_wheeler: explicit flag wins; also set when vehicle_type is a two-wheeler
    two_wheeler = bool(data.has_two_wheeler) or (
        (data.vehicle_type or "") in _TWO_WHEELER
    )

    return {
        "longitude":        data.longitude,
        "latitude":         data.latitude,
        "number_of_vehicles": data.number_of_vehicles or 1,
        "first_road_class": first_class,
        "road_type":        _ROAD_MAP.get(road_type_key, road_type_key),
        "speed_limit":      data.speed_limit or 30,
        "junction_detail":  data.junction_detail or "Not at junction or within 20 metres",
        "second_road_class": data.second_road_class or "Unclassified",
        "pedestrian_crossing": (
            data.pedestrian_crossing
            or "No physical crossing facilities within 50 metres"
        ),
        "light_conditions":  _LIGHT_MAP.get(data.light or "Daylight", data.light or "Daylight"),
        "weather_conditions": _WEATHER_MAP.get(weather_key, weather_key),
        "road_surface_conditions": surface,
        "urban_or_rural_area": data.urban_or_rural_area or "Urban",
        "did_police_officer_attend_scene_of_accident": (
            data.did_police_officer_attend_scene_of_accident or "No"
        ),
        "trunk_road_flag":  data.trunk_road_flag or "Non-trunk",
        "hour":    data.hour  if data.hour  is not None else now.hour,
        "month":   data.month if data.month is not None else now.month,
        "is_weekend": (
            data.is_weekend if data.is_weekend is not None
            else int(now.weekday() >= 5)
        ),
        "has_two_wheeler":   two_wheeler,
        "any_overturned":    bool(data.any_overturned),
        "any_left_road":     bool(data.any_left_road),
        "max_engine_cc":     data.max_engine_cc if data.max_engine_cc is not None else 1600.0,
        "has_pedestrian":    bool(data.has_pedestrian),
        "mean_casualty_age": (
            data.mean_casualty_age if data.mean_casualty_age is not None else 35.0
        ),
    }


# ── Inference ──────────────────────────────────────────────────────────────────
def predict(data) -> dict:
    """
    Run ML inference and return a result dict.

    - Single predict_proba() call; class index from argmax(probs).
    - Works with any classes_ ordering (int codes or string labels).
    - Raises HTTP 503 if the pipeline hasn't loaded yet.
    """
    from fastapi import HTTPException

    pipeline = get_pipeline()
    if pipeline is None:
        raise HTTPException(
            status_code=503,
            detail="ML model not ready. The server may still be starting up — try again shortly.",
        )

    model_input = build_model_input(data)
    df = pd.DataFrame([model_input])

    t0   = time.perf_counter()
    probs = pipeline.predict_proba(df)[0]          # single call
    inference_ms = (time.perf_counter() - t0) * 1000

    # Derive predicted class from argmax — independent of classes_ ordering
    pred_idx = int(np.argmax(probs))
    classes  = list(pipeline.classes_)

    # Build a label map that handles both int-coded and string-coded classes
    _INT_LABELS = {0: "Slight", 1: "Serious", 2: "Fatal"}
    if isinstance(classes[0], str):
        label_map = {c: c for c in classes}
    else:
        label_map = _INT_LABELS

    severity   = label_map.get(classes[pred_idx], str(classes[pred_idx]))
    confidence = round(float(probs[pred_idx]) * 100, 2)

    # Build probability dict dynamically from pipeline.classes_
    prob_dict: dict = {}
    for idx, cls in enumerate(classes):
        label = label_map.get(cls, str(cls))
        prob_dict[label] = round(float(probs[idx]) * 100, 2)

    # Guarantee all three keys always exist
    for key in ("Slight", "Serious", "Fatal"):
        prob_dict.setdefault(key, 0.0)

    return {
        "severity":      severity,
        "confidence":    confidence,
        "inference_ms":  round(inference_ms, 2),
        "inference_sec": round(inference_ms / 1000, 3),
        "probabilities": prob_dict,
        "road_surface":  model_input["road_surface_conditions"],
        "model_input":   model_input,
    }
