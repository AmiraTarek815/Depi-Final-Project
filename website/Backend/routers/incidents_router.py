"""
SERS — Incidents router.
UC-02 Report Incident + UC-03 Predict Severity + UC-04 Dispatch Alert.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload

from database import (
    get_db, Incident, Alert, Hospital, User,
    SeverityEnum, AlertStatusEnum, RoleEnum,
    haversine_km, to_utc_iso,
)
from auth import require_roles, create_note_token

router = APIRouter(prefix="/api/v1/incidents", tags=["Incidents"])

_VEHICLE_STATS19_MAP = {
    "Car":        "Car",
    "Motorcycle": "Motorcycle over 500cc",
    "Van":        "Van / Goods 3.5 tonnes mgw or under",
    "Truck":      "Goods 7.5 tonnes mgw and over",
    "Bus":        "Bus or coach (17 or more pass seats)",
    "Bicycle":    "Pedal cycle",
}


def _age_band(age: float) -> str:
    """Map numeric casualty age to exact STATS19 age band label."""
    a = int(round(age))
    if a <= 5:   return "0 - 5"
    if a <= 10:  return "6 - 10"
    if a <= 15:  return "11 - 15"
    if a <= 20:  return "16 - 20"
    if a <= 25:  return "21 - 25"
    if a <= 35:  return "26 - 35"
    if a <= 45:  return "36 - 45"
    if a <= 55:  return "46 - 55"
    if a <= 65:  return "56 - 65"
    if a <= 75:  return "66 - 75"
    return "Over 75"


def _sync_to_stats19_tables(
    db: Session,
    incident: Incident,
    body: "ReportRequest",
    model_input: dict,
    severity: str,
) -> None:
    """
    Insert the newly reported incident into `collision`, `vehicle`, and `casualty`
    in road_safety.db so historical + live analytics reflect every new incident.
    """
    existing = {
        r[0]
        for r in db.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('collision','vehicle','casualty')")
        ).fetchall()
    }
    if not {"collision", "vehicle", "casualty"}.issubset(existing):
        return

    now = datetime.now(timezone.utc)
    c_idx = f"LIVE-{incident.id:06d}"
    n_veh = int(body.number_of_vehicles or 1)

    db.execute(
        text(
            """
            INSERT INTO collision (
                collision_index, longitude, latitude, collision_severity,
                number_of_vehicles, number_of_casualties, date, day_of_week, time,
                first_road_class, road_type, speed_limit, junction_detail,
                second_road_class, pedestrian_crossing, light_conditions,
                weather_conditions, road_surface_conditions, urban_or_rural_area,
                did_police_officer_attend_scene_of_accident, trunk_road_flag
            ) VALUES (
                :collision_index, :longitude, :latitude, :collision_severity,
                :number_of_vehicles, :number_of_casualties, :date, :day_of_week, :time,
                :first_road_class, :road_type, :speed_limit, :junction_detail,
                :second_road_class, :pedestrian_crossing, :light_conditions,
                :weather_conditions, :road_surface_conditions, :urban_or_rural_area,
                :did_police_attend, :trunk_road_flag
            )
            """
        ),
        {
            "collision_index":     c_idx,
            "longitude":           body.longitude,
            "latitude":            body.latitude,
            "collision_severity":  severity,
            "number_of_vehicles":  n_veh,
            "number_of_casualties": 1,
            "date":                now.strftime("%Y-%m-%d"),
            "day_of_week":         now.strftime("%A"),
            "time":                now.strftime("%H:%M"),
            "first_road_class":    model_input.get("first_road_class", "A"),
            "road_type":           model_input.get("road_type", "Single carriageway"),
            "speed_limit":         body.speed_limit or 30,
            "junction_detail":     model_input.get("junction_detail", "Not at junction or within 20 metres"),
            "second_road_class":   model_input.get("second_road_class", "Unclassified"),
            "pedestrian_crossing": model_input.get("pedestrian_crossing", "No physical crossing facilities within 50 metres"),
            "light_conditions":    model_input.get("light_conditions", "Daylight"),
            "weather_conditions":  model_input.get("weather_conditions", "Fine no high winds"),
            "road_surface_conditions": model_input.get("road_surface_conditions", "Dry"),
            "urban_or_rural_area": body.urban_or_rural_area or "Urban",
            "did_police_attend":   model_input.get("did_police_officer_attend_scene_of_accident", "No"),
            "trunk_road_flag":     model_input.get("trunk_road_flag", "Non-trunk"),
        },
    )

    veh_label = _VEHICLE_STATS19_MAP.get(body.vehicle_type or "Car", "Car")
    engine_cc = int(round(body.max_engine_cc if body.max_engine_cc is not None else 1600))
    for v_ref in range(1, n_veh + 1):
        db.execute(
            text(
                """
                INSERT INTO vehicle (
                    collision_index, vehicle_reference, vehicle_type, engine_capacity_cc
                ) VALUES (
                    :collision_index, :vehicle_reference, :vehicle_type, :engine_capacity_cc
                )
                """
            ),
            {
                "collision_index":    c_idx,
                "vehicle_reference":  v_ref,
                "vehicle_type":       veh_label if v_ref == 1 else "Car",
                "engine_capacity_cc": engine_cc if v_ref == 1 else 1600,
            },
        )

    cas_age = body.mean_casualty_age if body.mean_casualty_age is not None else 35.0
    db.execute(
        text(
            """
            INSERT INTO casualty (
                collision_index, vehicle_reference, casualty_reference,
                casualty_class, sex_of_casualty, age_of_casualty,
                age_band_of_casualty, casualty_severity
            ) VALUES (
                :collision_index, 1, 1,
                :casualty_class, 'Male', :age_of_casualty,
                :age_band_of_casualty, :casualty_severity
            )
            """
        ),
        {
            "collision_index":      c_idx,
            "casualty_class":       "Pedestrian" if body.has_pedestrian else "Driver or rider",
            "age_of_casualty":      int(round(cas_age)),
            "age_band_of_casualty": _age_band(cas_age),
            "casualty_severity":    severity,
        },
    )


# ── Request schema with strict UK validation ───────────────────────────────────
class ReportRequest(BaseModel):
    # UK coordinate bounds
    latitude:  float = Field(..., ge=49.5,  le=61.0,  description="UK latitude")
    longitude: float = Field(..., ge=-8.5,  le=2.0,   description="UK longitude")

    weather:      Optional[str] = Field("Fine")
    light:        Optional[str] = Field("Daylight")
    road_type:    Optional[str] = Field("Single Carriageway")
    vehicle_type: Optional[str] = Field("Car")
    speed_limit:  Optional[int] = Field(30, ge=10, le=100)

    number_of_vehicles:                          Optional[int]   = Field(1,    ge=1,  le=50)
    first_road_class:                            Optional[str]   = Field("A")
    junction_detail:                             Optional[str]   = Field("Not at junction or within 20 metres")
    second_road_class:                           Optional[str]   = Field("Unclassified")
    pedestrian_crossing:                         Optional[str]   = Field("No physical crossing facilities within 50 metres")
    road_surface_conditions:                     Optional[str]   = Field(None)
    urban_or_rural_area:                         Optional[str]   = Field("Urban")
    did_police_officer_attend_scene_of_accident: Optional[str]   = Field("No")
    trunk_road_flag:                             Optional[str]   = Field("Non-trunk")
    hour:              Optional[int]   = Field(None, ge=0,  le=23)
    month:             Optional[int]   = Field(None, ge=1,  le=12)
    is_weekend:        Optional[int]   = Field(None, ge=0,  le=1)
    has_two_wheeler:   Optional[bool]  = Field(False)
    any_overturned:    Optional[bool]  = Field(False)
    any_left_road:     Optional[bool]  = Field(False)
    max_engine_cc:     Optional[float] = Field(1600.0, ge=0, le=20000)
    has_pedestrian:    Optional[bool]  = Field(False)
    mean_casualty_age: Optional[float] = Field(35.0, ge=0, le=120)


# ── Report endpoint (UC-02 + UC-03 + UC-04) ───────────────────────────────────
@router.post("/report", summary="Submit incident → ML prediction + auto-alert")
def report_incident(body: ReportRequest, db: Session = Depends(get_db)):
    from services.ml_service import predict
    result = predict(body)   # raises 503 if model not loaded

    severity = result["severity"]

    # UC-02: persist incident
    incident = Incident(
        latitude=body.latitude,
        longitude=body.longitude,
        weather=body.weather,
        light=body.light,
        road_type=body.road_type,
        vehicle_type=body.vehicle_type,
        speed_limit=body.speed_limit,
        number_of_vehicles=body.number_of_vehicles or 1,
        road_surface=result.get("road_surface"),
        urban_or_rural_area=body.urban_or_rural_area,
        has_pedestrian=bool(body.has_pedestrian),
        any_overturned=bool(body.any_overturned),
        any_left_road=bool(body.any_left_road),
        predicted_severity=SeverityEnum(severity),
        confidence=result["confidence"],
        inference_ms=result["inference_ms"],
    )
    db.add(incident)
    db.flush()   # get incident.id before alert & STATS19 inserts

    # Sync new incident into STATS19 tables (collision, vehicle, casualty)
    _sync_to_stats19_tables(db, incident, body, result.get("model_input", {}), severity)

    # UC-04: 100% alert trigger for Fatal/Serious
    alert_info = None
    if severity in ("Fatal", "Serious"):
        hospitals = db.query(Hospital).all()
        if not hospitals:
            raise HTTPException(status_code=500, detail="No hospitals seeded in database")

        nearest = min(
            hospitals,
            key=lambda h: haversine_km(body.latitude, body.longitude, h.latitude, h.longitude),
        )
        dist_km = haversine_km(body.latitude, body.longitude, nearest.latitude, nearest.longitude)
        eta_min = round((dist_km / 50) * 60, 1)   # ambulance average 50 km/h

        alert = Alert(
            incident_id=incident.id,
            hospital_id=nearest.id,
            distance_km=round(dist_km, 2),
            eta_minutes=eta_min,
            status=AlertStatusEnum.NEW,
        )
        db.add(alert)
        db.flush()

        alert_info = {
            "alert_id":      alert.id,
            "hospital_id":   nearest.id,
            "hospital_name": nearest.name,
            "hospital_lat":  nearest.latitude,
            "hospital_lng":  nearest.longitude,
            "contact_phone": nearest.contact_phone,
            "distance_km":   round(dist_km, 2),
            "eta_minutes":   eta_min,
            "status":        "NEW",
            "note":          None,
            "note_token":    create_note_token(alert.id, incident.id),
        }

    db.commit()
    db.refresh(incident)

    # Clear cached STATS19 baseline so Traffic Intel KPIs reflect the new incident immediately
    from routers.dashboard_router import _load_stats19_baseline
    _load_stats19_baseline.cache_clear()

    return {
        "incident_id":        incident.id,
        "predicted_severity": severity,
        "confidence_score":   result["confidence"],
        "inference_time_ms":  result["inference_ms"],
        "inference_time_sec": result["inference_sec"],
        "probabilities":      result["probabilities"],
        "alert_info":         alert_info,
    }


# ── Recent incidents (OFFICER / ADMIN) ────────────────────────────────────────
@router.get("/recent", summary="Recent live incidents")
def recent_incidents(
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_roles(RoleEnum.OFFICER, RoleEnum.ADMIN)),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Incident)
        .options(joinedload(Incident.alerts).joinedload(Alert.hospital))
        .order_by(Incident.created_at.desc())
        .limit(limit)
        .all()
    )

    def _serialize(i: Incident) -> dict:
        linked = i.alerts[0] if i.alerts else None
        return {
            "id":            i.id,
            "latitude":      i.latitude,
            "longitude":     i.longitude,
            "severity":      i.predicted_severity.value,
            "confidence":    i.confidence,
            "weather":       i.weather,
            "road_type":     i.road_type,
            "speed_limit":   i.speed_limit,
            "created_at":    to_utc_iso(i.created_at),
            "alert_status":  linked.status.value if linked else None,
            "hospital_name": linked.hospital.name if linked and linked.hospital else None,
        }

    return [_serialize(i) for i in rows]
