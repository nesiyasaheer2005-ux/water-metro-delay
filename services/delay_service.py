"""
services/delay_service.py
==========================
Uses departure/arrival times as SINGLE source of truth for progress.
Progress in delay_service ALWAYS matches progress in ais_service.

States:
  pre_trip  → full weather penalty shown, countdown to departure
  running   → delay reduces linearly from full_penalty to 0
  completed → delay = 0, On Time
"""

from datetime import datetime

ROUTE_SENSITIVITY = {
    "High Court - Fortkochi":      "high",
    "Fort Kochi - High Court":     "high",
    "High Court - Vypin":          "high",
    "Vypin - High Court":          "high",
    "High Court - Bolgatty":       "low",
    "Bolgatty - High Court":       "low",
    "High Court - South Chittoor": "medium",
    "South Chittoor - High Court": "medium",
    "South Chittoor - Eloor":      "low",
    "Eloor - South Chittoor":      "low",
    "Eloor - Cheranalloor":        "low",
    "Cheranalloor - Eloor":        "low",
    "Vytilla - Kakkanad":          "low",
    "Kakkanad - Vytilla":          "low",
}
MULTIPLIER = {"high": 1.5, "medium": 1.0, "low": 0.5}


def _get_weather_penalty(route_name, weather):
    sensitivity = ROUTE_SENSITIVITY.get(route_name, "medium")
    mult        = MULTIPLIER[sensitivity]
    wind  = weather.get("wind_speed_kmh", 0)
    gusts = weather.get("wind_gusts_kmh", 0)
    rain  = weather.get("rain_mm",        0)
    wave  = weather.get("wave_height_m",  0)
    code  = weather.get("weather_code",   0)
    penalty = 0
    reasons = []

    if wind >= 60 or gusts >= 75:
        penalty += 30; reasons.append(f"Severe wind {wind:.0f} km/h")
    elif wind >= 45 or gusts >= 55:
        penalty += 15; reasons.append(f"Strong wind {wind:.0f} km/h")
    elif wind >= 30:
        penalty += 7;  reasons.append(f"Moderate wind {wind:.0f} km/h")
    elif wind >= 20:
        penalty += 3;  reasons.append(f"Breezy {wind:.0f} km/h")

    if wave >= 1.5:
        penalty += 25; reasons.append(f"Very rough waves {wave:.1f} m ⛔")
    elif wave >= 1.0:
        penalty += 15; reasons.append(f"Rough waves {wave:.1f} m 🔴")
    elif wave >= 0.6:
        penalty += 8;  reasons.append(f"Moderate waves {wave:.1f} m 🟠")
    elif wave >= 0.3:
        penalty += 3;  reasons.append(f"Slight waves {wave:.1f} m 🟡")

    if rain >= 20:
        penalty += 20; reasons.append(f"Heavy rain {rain:.1f} mm")
    elif rain >= 10:
        penalty += 10; reasons.append(f"Moderate rain {rain:.1f} mm")
    elif rain >= 3:
        penalty += 5;  reasons.append(f"Light rain {rain:.1f} mm")

    if code in [95, 96, 99]:
        penalty += 25; reasons.append("Active thunderstorm ⛈️")
    elif code == 82:
        penalty += 15; reasons.append("Violent rain showers")
    elif code == 65:
        penalty += 10; reasons.append("Heavy rain")
    elif code in [45, 48]:
        penalty += 8;  reasons.append("Fog 🌫️")

    return round(penalty * mult), reasons


def calculate_delay(route_name, weather, vessel_position=None,
                    departure_time_str=None, arrival_time_str=None):

    full_penalty, wx_reasons = _get_weather_penalty(route_name, weather)
    now = datetime.now()

    # Parse times
    dep = arr = None
    try:
        dep = datetime.strptime(departure_time_str.strip(), "%H:%M:%S").replace(
            year=now.year, month=now.month, day=now.day)
        arr = datetime.strptime(arrival_time_str.strip(), "%H:%M:%S").replace(
            year=now.year, month=now.month, day=now.day)
    except Exception as e:
        print(f"[Delay] Time parse error: {e}")

    dist_km = None
    source  = "simulated"
    if vessel_position:
        dist_km = vessel_position.get("dist_remaining_km")
        source  = vessel_position.get("source", "simulated")

    reasons = []

    # ── STATE: PRE-TRIP ─────────────────────────────────────────
    if dep and now < dep:
        mins_to_dep = round((dep - now).total_seconds() / 60)
        live_delay  = full_penalty
        progress    = 0
        state       = "pre_trip"

        reasons.append(f"🕐 Next departure in {mins_to_dep} min "
                       f"(at {dep.strftime('%H:%M')})")
        if live_delay > 0:
            reasons.append(f"⚠️ Expected delay at departure: +{live_delay}m")
            reasons.extend(wx_reasons)
        else:
            reasons.append("No weather delay expected ✅")

    # ── STATE: RUNNING ──────────────────────────────────────────
    elif dep and arr and dep <= now <= arr:
        total_min   = max(1, (arr - dep).total_seconds() / 60)
        elapsed_min = (now - dep).total_seconds() / 60
        progress    = min(1.0, elapsed_min / total_min)
        live_delay  = round(full_penalty * (1.0 - progress))
        state       = "running"

        icon = "📡" if source == "live" else "🟡"
        if dist_km is not None:
            reasons.append(f"{icon} Distance to terminal: {dist_km:.2f} km")
        reasons.append(
            f"⏱️ Trip {round(progress*100)}% complete — "
            f"delay: +{full_penalty}m → +{live_delay}m"
        )
        if live_delay > 0:
            reasons.extend(wx_reasons)
        else:
            reasons.append("Delay cleared ✅")

    # ── STATE: COMPLETED ────────────────────────────────────────
    elif arr and now > arr:
        live_delay = 0
        progress   = 1.0
        state      = "completed"
        reasons.append("🏁 Trip completed — boat has arrived at terminal ✅")
        reasons.append("Next service coming up soon")

    # ── FALLBACK ────────────────────────────────────────────────
    else:
        live_delay = full_penalty
        progress   = 0.0
        state      = "unknown"
        reasons.extend(wx_reasons if wx_reasons else ["Checking schedule..."])

    # Alert level
    if live_delay == 0:
        alert, label = "on_time",   "On Time ✅"
    elif live_delay <= 5:
        alert, label = "minor",     "Minor Delay 🟡"
    elif live_delay <= 15:
        alert, label = "moderate",  "Moderate Delay 🟠"
    elif live_delay <= 30:
        alert, label = "major",     "Major Delay 🔴"
    else:
        alert, label = "suspended", "Possible Suspension ⛔"

    print(f"[Delay] {route_name} | state={state} | "
          f"progress={round(progress*100)}% | "
          f"full={full_penalty}m | live={live_delay}m")

    return {
        "delay_minutes": live_delay,
        "full_penalty":  full_penalty,
        "progress_pct":  round(progress * 100),
        "trip_state":    state,
        "alert":         alert,
        "alert_label":   label,
        "reasons":       reasons,
        "sensitivity":   ROUTE_SENSITIVITY.get(route_name, "medium"),
        "arrived":       state == "completed",
    }