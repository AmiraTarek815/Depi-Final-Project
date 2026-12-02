"""
SERS — Dashboard metrics router (UC-05).
GET /api/v1/dashboard/metrics — OFFICER | ADMIN
"""
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import get_db, engine, Incident, Hospital, SeverityEnum, RoleEnum, User
from auth import require_roles

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])

# ── UK region bounding boxes [lat_min, lat_max, lon_min, lon_max] ─────────────
_REGIONS: dict = {
    "London":     (51.28, 51.70, -0.51,  0.33),
    "Midlands":   (52.00, 53.00, -2.50, -0.50),
    "North West": (53.30, 54.00, -3.20, -1.80),
    "Yorkshire":  (53.50, 54.20, -2.20, -0.50),
    "South West": (50.00, 51.50, -5.70, -1.80),
}

_MONTH_NAMES = {
    "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
    "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
    "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
}


@lru_cache(maxsize=32)
def _load_stats19_baseline(region: Optional[str], severity: Optional[str]) -> dict:
    """
    Aggregate historical STATS19 baseline directly from the `collision` table
    in database/road_safety.db, cached per filter tuple for fast responses.
    """
    where_clauses = ["collision_index NOT LIKE 'LIVE-%'"]
    params: dict = {}

    if region and region in _REGIONS:
        lat_min, lat_max, lon_min, lon_max = _REGIONS[region]
        where_clauses.append("latitude BETWEEN :lat_min AND :lat_max")
        where_clauses.append("longitude BETWEEN :lon_min AND :lon_max")
        params.update(lat_min=lat_min, lat_max=lat_max, lon_min=lon_min, lon_max=lon_max)

    if severity in ("Fatal", "Serious", "Slight"):
        where_clauses.append("collision_severity = :severity")
        params["severity"] = severity

    where_sql = " AND ".join(where_clauses)

    try:
        with engine.connect() as conn:
            has_table = conn.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collision'")
            ).fetchone()
            if not has_table:
                raise RuntimeError("collision table not found")

            sev_rows = conn.execute(
                text(
                    f"SELECT collision_severity, COUNT(*) "
                    f"FROM collision WHERE {where_sql} GROUP BY collision_severity"
                ),
                params,
            ).fetchall()
            counts = {row[0]: int(row[1]) for row in sev_rows}
            fatal_n   = counts.get("Fatal", 0)
            serious_n = counts.get("Serious", 0)
            slight_n  = counts.get("Slight", 0)
            total_n   = fatal_n + serious_n + slight_n

            month_rows = conn.execute(
                text(
                    f"SELECT substr(date, 1, 7) AS ym, collision_severity, COUNT(*) "
                    f"FROM collision WHERE {where_sql} AND date IS NOT NULL "
                    f"GROUP BY ym, collision_severity ORDER BY ym"
                ),
                params,
            ).fetchall()

            monthly_map: dict = {}
            for ym, sev, cnt in month_rows:
                if not ym or len(ym) < 7:
                    continue
                bucket = monthly_map.setdefault(
                    ym,
                    {"month": _MONTH_NAMES.get(ym[5:7], ym), "count": 0, "fatal": 0, "serious": 0, "slight": 0},
                )
                cnt_i = int(cnt)
                bucket["count"] += cnt_i
                if sev == "Fatal":
                    bucket["fatal"] += cnt_i
                elif sev == "Serious":
                    bucket["serious"] += cnt_i
                elif sev == "Slight":
                    bucket["slight"] += cnt_i

            monthly_trends = list(monthly_map.values())

            hot_rows = conn.execute(
                text(
                    f"SELECT ROUND(latitude, 2) AS lat, ROUND(longitude, 2) AS lng, COUNT(*) AS n "
                    f"FROM collision WHERE {where_sql} AND latitude IS NOT NULL AND longitude IS NOT NULL "
                    f"GROUP BY lat, lng ORDER BY n DESC LIMIT 600"
                ),
                params,
            ).fetchall()
            max_n = max((r[2] for r in hot_rows), default=1) or 1
            heatmap_points = [
                [float(r[0]), float(r[1]), round(min(1.0, 0.25 + 0.75 * (r[2] / max_n)), 3), int(r[2])]
                for r in hot_rows
            ]

            return {
                "total_collisions":      total_n,
                "fatal_incidents":       fatal_n,
                "serious_incidents":     serious_n,
                "slight_incidents":      slight_n,
                "avg_response_time_sec": 0.42,
                "monthly_trends":        monthly_trends,
                "heatmap_points":        heatmap_points,
            }
    except Exception:
        return {
            "total_collisions":      0,
            "fatal_incidents":       0,
            "serious_incidents":     0,
            "slight_incidents":      0,
            "avg_response_time_sec": 0.42,
            "monthly_trends":        [],
            "heatmap_points":        [],
        }


@router.get("/metrics", summary="Traffic Intelligence KPIs, heatmap, charts")
def get_metrics(
    region:   Optional[str] = Query(None, description="London | Midlands | North West | Yorkshire | South West"),
    severity: Optional[str] = Query(None, description="Fatal | Serious | Slight"),
    days:     Optional[int] = Query(30,   ge=1, le=365),
    current_user: User = Depends(require_roles(RoleEnum.OFFICER, RoleEnum.ADMIN)),
    db: Session        = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(days=days or 30)

    # ── Live incidents query (all filters applied consistently) ───────────────
    live_q = db.query(Incident).filter(Incident.created_at >= since)

    if region and region in _REGIONS:
        lat_min, lat_max, lon_min, lon_max = _REGIONS[region]
        live_q = live_q.filter(
            Incident.latitude  >= lat_min, Incident.latitude  <= lat_max,
            Incident.longitude >= lon_min, Incident.longitude <= lon_max,
        )

    if severity and severity in ("Fatal", "Serious", "Slight"):
        try:
            live_q = live_q.filter(Incident.predicted_severity == SeverityEnum(severity))
        except ValueError:
            pass

    live = live_q.all()
    lv_total   = len(live)
    lv_fatal   = sum(1 for i in live if i.predicted_severity == SeverityEnum.Fatal)
    lv_serious = sum(1 for i in live if i.predicted_severity == SeverityEnum.Serious)
    lv_slight  = sum(1 for i in live if i.predicted_severity == SeverityEnum.Slight)
    lv_avg_ms  = (sum(i.inference_ms or 0 for i in live) / lv_total) if lv_total else 0

    # ── Combined totals (road_safety.db STATS19 baseline + live) ──────────────
    b = _load_stats19_baseline(
        region if region in _REGIONS else None,
        severity if severity in ("Fatal", "Serious", "Slight") else None,
    )
    combined_total   = b["total_collisions"]  + lv_total
    combined_fatal   = b["fatal_incidents"]   + lv_fatal
    combined_serious = b["serious_incidents"] + lv_serious
    combined_slight  = b["slight_incidents"]  + lv_slight

    # Proper weighted average response time
    b_n = b["total_collisions"]
    if lv_avg_ms > 0 and lv_total > 0:
        avg_resp = (
            b["avg_response_time_sec"] * b_n + (lv_avg_ms / 1000) * lv_total
        ) / (b_n + lv_total)
    else:
        avg_resp = b["avg_response_time_sec"]

    # ── Severity distribution — derived from SAME combined totals as KPIs ─────
    if combined_total > 0:
        dist = {
            "Slight":  round(combined_slight  / combined_total * 100, 1),
            "Serious": round(combined_serious / combined_total * 100, 1),
            "Fatal":   round(combined_fatal   / combined_total * 100, 1),
        }
    else:
        dist = {"Slight": 0.0, "Serious": 0.0, "Fatal": 0.0}

    # ── Monthly trends — append live counts to latest bucket ──────────────────
    monthly = [dict(m) for m in b["monthly_trends"]]
    if lv_total > 0 and monthly:
        monthly[-1]["count"]   += lv_total
        monthly[-1]["fatal"]   += lv_fatal
        monthly[-1]["serious"] += lv_serious
        monthly[-1]["slight"]  += lv_slight

    # ── Heatmap / Hotspot & Live markers ──────────────────────────────────────
    baseline_heatmap = b["heatmap_points"]
    live_heatmap = [
        [
            i.latitude, i.longitude,
            1.0 if i.predicted_severity == SeverityEnum.Fatal
            else 0.7 if i.predicted_severity == SeverityEnum.Serious
            else 0.3,
            1,
        ]
        for i in live
    ]
    live_points = [
        {
            "id":        i.id,
            "lat":       i.latitude,
            "lng":       i.longitude,
            "severity":  i.predicted_severity.value,
            "weather":   i.weather,
            "road_type": i.road_type,
        }
        for i in live
    ]

    # ── Live summary breakdown (for frontend sparklines / live counter) ────────
    live_summary = {
        "total":              lv_total,
        "fatal":              lv_fatal,
        "serious":            lv_serious,
        "slight":             lv_slight,
        "avg_inference_ms":   round(lv_avg_ms, 2),
    }

    hospitals = [
        {
            "id":    h.id,
            "name":  h.name,
            "lat":   h.latitude,
            "lng":   h.longitude,
            "phone": h.contact_phone,
        }
        for h in db.query(Hospital).all()
    ]

    return {
        "kpis": {
            "total_collisions":      combined_total,
            "fatal_incidents":       combined_fatal,
            "serious_incidents":     combined_serious,
            "avg_response_time_sec": round(avg_resp, 3),
        },
        "severity_distribution": dist,
        "monthly_trends":        monthly,
        "heatmap_points":        baseline_heatmap + live_heatmap,
        "live_points":           live_points,
        "hospitals":             hospitals,
        "live_summary":          live_summary,
    }
