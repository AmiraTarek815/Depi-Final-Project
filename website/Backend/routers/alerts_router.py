"""
SERS — Alerts router.
GET   /api/v1/alerts/live            — Live Emergency Feed (DOCTOR / ADMIN)
PATCH /api/v1/alerts/{id}/acknowledge — Idempotent acknowledgement
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case
from sqlalchemy.orm import Session, joinedload

from database import (
    get_db, Alert, Incident, Hospital, User,
    AlertStatusEnum, SeverityEnum, RoleEnum, to_utc_iso,
)
from auth import require_roles, verify_note_token

router = APIRouter(prefix="/api/v1/alerts", tags=["Alerts"])

_SEV_ORDER    = {"Fatal": 0, "Serious": 1, "Slight": 2}
_STATUS_ORDER = {"NEW": 0, "ACKNOWLEDGED": 1}


def _serialize(a: Alert) -> dict:
    inc  = a.incident
    hosp = a.hospital
    return {
        "id":              a.id,
        "incident_id":     a.incident_id,
        "status":          a.status.value,
        "sent_at":         to_utc_iso(a.sent_at),
        "acknowledged_at": to_utc_iso(a.acknowledged_at),
        "acknowledged_by": a.acknowledged_by,
        "note":            a.note,
        "distance_km":     a.distance_km,
        "eta_minutes":     a.eta_minutes,
        "hospital": {
            "id":            hosp.id,
            "name":          hosp.name,
            "latitude":      hosp.latitude,
            "longitude":     hosp.longitude,
            "contact_phone": hosp.contact_phone,
        } if hosp else None,
        "incident": {
            "id":           inc.id,
            "latitude":     inc.latitude,
            "longitude":    inc.longitude,
            "severity":     inc.predicted_severity.value,
            "confidence":   inc.confidence,
            "weather":      inc.weather,
            "light":        inc.light,
            "road_type":    inc.road_type,
            "vehicle_type": inc.vehicle_type,
            "speed_limit":  inc.speed_limit,
            "created_at":   to_utc_iso(inc.created_at),
        } if inc else None,
    }


@router.get("/live", summary="Live emergency alert feed — NEW first, Fatal first")
def get_live_alerts(
    status_filter:   Optional[str] = Query(None, alias="status",   description="NEW | ACKNOWLEDGED"),
    severity_filter: Optional[str] = Query(None, alias="severity", description="Fatal | Serious | Slight"),
    limit:           int           = Query(50, ge=1, le=200),
    current_user: User = Depends(require_roles(RoleEnum.DOCTOR, RoleEnum.ADMIN)),
    db: Session        = Depends(get_db),
):
    # Use joinedload to eliminate N+1 queries
    q = (
        db.query(Alert)
        .options(joinedload(Alert.incident), joinedload(Alert.hospital))
        .join(Incident)
    )

    # RBAC: doctors see only their hospital's alerts
    if current_user.role == RoleEnum.DOCTOR:
        if not current_user.hospital_id:
            return []
        q = q.filter(Alert.hospital_id == current_user.hospital_id)

    # Optional filters
    if status_filter in ("NEW", "ACKNOWLEDGED"):
        try:
            q = q.filter(Alert.status == AlertStatusEnum(status_filter))
        except ValueError:
            pass

    if severity_filter in ("Fatal", "Serious", "Slight"):
        try:
            q = q.filter(Incident.predicted_severity == SeverityEnum(severity_filter))
        except ValueError:
            pass

    status_rank = case(
        (Alert.status == AlertStatusEnum.NEW, 0),
        else_=1,
    )
    sev_rank = case(
        (Incident.predicted_severity == SeverityEnum.Fatal, 0),
        (Incident.predicted_severity == SeverityEnum.Serious, 1),
        else_=2,
    )
    alerts = (
        q.order_by(status_rank, sev_rank, Alert.sent_at.desc())
        .limit(limit)
        .all()
    )
    return [_serialize(a) for a in alerts]


@router.patch("/{alert_id}/acknowledge", summary="Acknowledge alert (idempotent)")
def acknowledge_alert(
    alert_id: int,
    current_user: User = Depends(require_roles(RoleEnum.DOCTOR, RoleEnum.ADMIN)),
    db: Session        = Depends(get_db),
):
    alert = (
        db.query(Alert)
        .options(joinedload(Alert.incident), joinedload(Alert.hospital))
        .filter(Alert.id == alert_id)
        .first()
    )
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    if current_user.role == RoleEnum.DOCTOR and alert.hospital_id != current_user.hospital_id:
        raise HTTPException(status_code=403, detail="Alert belongs to a different hospital")

    # Idempotent: only update timestamps if not already acknowledged
    if alert.status != AlertStatusEnum.ACKNOWLEDGED:
        alert.status          = AlertStatusEnum.ACKNOWLEDGED
        alert.acknowledged_at = datetime.now(timezone.utc)
        alert.acknowledged_by = current_user.full_name
        db.commit()
        db.refresh(alert)

    return _serialize(alert)


class AlertNoteRequest(BaseModel):
    note:       str = Field(..., max_length=500, description="Optional note for emergency hospital")
    note_token: str = Field(..., description="Token issued on report submission")


@router.patch("/{alert_id}/note", summary="Attach optional emergency note to dispatched alert")
def update_alert_note(
    alert_id: int,
    body: AlertNoteRequest,
    db: Session = Depends(get_db),
):
    alert = (
        db.query(Alert)
        .options(joinedload(Alert.incident), joinedload(Alert.hospital))
        .filter(Alert.id == alert_id)
        .first()
    )
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    if not verify_note_token(alert.id, alert.incident_id, body.note_token):
        raise HTTPException(status_code=403, detail="Invalid note token for this alert")

    cleaned = body.note.strip()
    alert.note = cleaned if cleaned else None
    db.commit()
    db.refresh(alert)
    return _serialize(alert)
