from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

app = FastAPI(
    title="Strava GPT Bridge",
    version="1.0.1",
    description="A small FastAPI bridge between Strava and a Custom GPT Action.",
)

STRAVA_CLIENT_ID = os.getenv("STRAVA_CLIENT_ID", "")
STRAVA_CLIENT_SECRET = os.getenv("STRAVA_CLIENT_SECRET", "")
STRAVA_REFRESH_TOKEN = os.getenv("STRAVA_REFRESH_TOKEN", "")
STRAVA_BASE_URL = "https://www.strava.com/api/v3"
TOKEN_URL = "https://www.strava.com/oauth/token"

# In-memory cache to avoid refreshing every request.
_token_cache: Dict[str, Any] = {"access_token": None, "expires_at": 0}

# Faster fail for GPT Actions / Render cold starts
TOKEN_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
STRAVA_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def _require_env() -> None:
    missing = [
        name
        for name, value in {
            "STRAVA_CLIENT_ID": STRAVA_CLIENT_ID,
            "STRAVA_CLIENT_SECRET": STRAVA_CLIENT_SECRET,
            "STRAVA_REFRESH_TOKEN": STRAVA_REFRESH_TOKEN,
        }.items()
        if not value
    ]
    if missing:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "missing_environment_variables",
                "missing": missing,
                "message": "Set the missing Strava credentials before using this API.",
            },
        )


async def get_access_token() -> str:
    _require_env()

    now = int(time.time())
    cached_token = _token_cache.get("access_token")
    expires_at = int(_token_cache.get("expires_at") or 0)

    # Reuse token if still valid for at least another minute
    if cached_token and expires_at - 60 > now:
        return str(cached_token)

    payload = {
        "client_id": STRAVA_CLIENT_ID,
        "client_secret": STRAVA_CLIENT_SECRET,
        "refresh_token": STRAVA_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }

    try:
        async with httpx.AsyncClient(timeout=TOKEN_TIMEOUT) as client:
            resp = await client.post(TOKEN_URL, data=payload)
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail={
                "error": "token_refresh_timeout",
                "message": "Timed out while refreshing Strava access token.",
            },
        )
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=502,
            detail={
                "error": "token_refresh_request_failed",
                "message": str(e),
            },
        )

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail={
                "error": "token_refresh_failed",
                "status_code": resp.status_code,
                "response": resp.text,
            },
        )

    data = resp.json()
    _token_cache["access_token"] = data["access_token"]
    _token_cache["expires_at"] = int(data["expires_at"])
    return str(data["access_token"])


async def strava_get(path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    token = await get_access_token()
    headers = {"Authorization": f"Bearer {token}"}

    try:
        async with httpx.AsyncClient(timeout=STRAVA_TIMEOUT) as client:
            resp = await client.get(
                f"{STRAVA_BASE_URL}{path}",
                headers=headers,
                params=params,
            )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail={
                "error": "strava_api_timeout",
                "path": path,
                "message": "Timed out while calling Strava API.",
            },
        )
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=502,
            detail={
                "error": "strava_api_request_failed",
                "path": path,
                "message": str(e),
            },
        )

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail={
                "error": "strava_api_error",
                "path": path,
                "status_code": resp.status_code,
                "response": resp.text,
            },
        )

    return resp.json()


def meters_to_km(meters: Optional[float]) -> Optional[float]:
    return round(meters / 1000, 2) if meters is not None else None


def seconds_to_hms(total_seconds: Optional[int]) -> Optional[str]:
    if total_seconds is None:
        return None
    total_seconds = int(total_seconds)
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def pace_per_km(distance_m: Optional[float], moving_seconds: Optional[int]) -> Optional[str]:
    if not distance_m or not moving_seconds or distance_m <= 0:
        return None
    sec_per_km = moving_seconds / (distance_m / 1000)
    mins = int(sec_per_km // 60)
    secs = int(round(sec_per_km % 60))
    if secs == 60:
        mins += 1
        secs = 0
    return f"{mins}:{secs:02d}/km"


def simplify_activity(a: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": a.get("id"),
        "name": a.get("name"),
        "sport_type": a.get("sport_type") or a.get("type"),
        "start_date_local": a.get("start_date_local"),
        "distance_km": meters_to_km(a.get("distance")),
        "moving_time": seconds_to_hms(a.get("moving_time")),
        "elapsed_time": seconds_to_hms(a.get("elapsed_time")),
        "average_pace": pace_per_km(a.get("distance"), a.get("moving_time")),
        "average_heartrate": a.get("average_heartrate"),
        "max_heartrate": a.get("max_heartrate"),
        "average_speed_m_s": a.get("average_speed"),
        "max_speed_m_s": a.get("max_speed"),
        "elevation_gain_m": a.get("total_elevation_gain"),
        "suffer_score": a.get("suffer_score"),
        "average_watts": a.get("average_watts"),
        "kilojoules": a.get("kilojoules"),
        "trainer": a.get("trainer"),
        "commute": a.get("commute"),
        "manual": a.get("manual"),
    }


@app.get("/health")
async def health() -> Dict[str, bool]:
    return {"ok": True}


@app.get("/athlete")
async def get_athlete() -> Any:
    athlete = await strava_get("/athlete")
    return {
        "id": athlete.get("id"),
        "username": athlete.get("username"),
        "firstname": athlete.get("firstname"),
        "lastname": athlete.get("lastname"),
        "city": athlete.get("city"),
        "country": athlete.get("country"),
    }


@app.get("/activities")
async def list_activities(
    per_page: int = Query(default=10, ge=1, le=50),
    page: int = Query(default=1, ge=1),
    sport_type: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    params: Dict[str, Any] = {"per_page": per_page, "page": page}
    activities = await strava_get("/athlete/activities", params=params)
    items = [simplify_activity(a) for a in activities]

    if sport_type:
        items = [
            a for a in items
            if (a.get("sport_type") or "").lower() == sport_type.lower()
        ]

    return {"count": len(items), "activities": items}


@app.get("/activities/latest")
async def latest_activity(sport_type: Optional[str] = Query(default=None)) -> Any:
    # Keep this small for faster GPT Action calls
    data = await list_activities(per_page=5, page=1, sport_type=sport_type)
    if not data["activities"]:
        raise HTTPException(status_code=404, detail="No matching activities found.")
    return data["activities"][0]


@app.get("/activities/{activity_id}")
async def activity_detail(activity_id: int) -> Any:
    a = await strava_get(f"/activities/{activity_id}")
    result = simplify_activity(a)
    result["description"] = a.get("description")
    result["calories"] = a.get("calories")
    result["device_name"] = a.get("device_name")
    result["laps_count"] = len(a.get("laps") or [])
    result["best_efforts_count"] = len(a.get("best_efforts") or [])
    return result


@app.get("/activities/{activity_id}/laps")
async def activity_laps(activity_id: int) -> Any:
    laps = await strava_get(f"/activities/{activity_id}/laps")
    cleaned: List[Dict[str, Any]] = []

    for lap in laps:
        cleaned.append(
            {
                "lap_index": lap.get("lap_index"),
                "name": lap.get("name"),
                "distance_km": meters_to_km(lap.get("distance")),
                "moving_time": seconds_to_hms(lap.get("moving_time")),
                "average_speed_m_s": lap.get("average_speed"),
                "average_pace": pace_per_km(lap.get("distance"), lap.get("moving_time")),
                "average_heartrate": lap.get("average_heartrate"),
                "max_heartrate": lap.get("max_heartrate"),
                "elevation_gain_m": lap.get("total_elevation_gain"),
            }
        )

    return {"activity_id": activity_id, "laps": cleaned}


@app.exception_handler(HTTPException)
async def http_exception_handler(_, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
