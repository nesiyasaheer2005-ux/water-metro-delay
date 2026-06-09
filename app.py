"""
app.py — Kochi Water Metro Live Delay Prediction
=================================================
Notification methods:
  1. Expo Push Notifications (FREE) → mobile app alerts
  2. Twilio SMS (optional fallback)

New API endpoints for mobile app:
  POST /register_token  → save Expo push token
  POST /api/delay       → get delay info + trigger push
  GET  /api/routes      → list all routes
"""

import pandas as pd
from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
from datetime import datetime, timedelta
from geopy.distance import geodesic

from services.weather_service import fetch_live_weather
from services.delay_service   import calculate_delay
from services.ais_service     import start_tracking, get_vessel_position
from services.sms_service     import send_sms, send_arrival_sms
from services.expo_notify import (
    register_token, get_token, send_push,
    send_delay_push, send_arrival_push, send_pretip_push
)

app  = Flask(__name__)
CORS(app)   # Allow Expo mobile app to call Flask APIs

CSV_PATH = r"C:\Users\NESIYA SAHEER\OneDrive\Attachments\wms\water_metro_schedule.csv"

TERMINAL_COORDS = {
    "High Court":     (9.9816, 76.2999),
    "Fortkochi":      (9.9667, 76.2425),
    "Fort Kochi":     (9.9667, 76.2425),
    "Vypin":          (10.02,  76.26),
    "Bolgatty":       (9.99,   76.275),
    "South Chittoor": (10.01,  76.27),
    "Eloor":          (10.05,  76.28),
    "Cheranalloor":   (10.06,  76.285),
    "Vytilla":        (9.967,  76.318),
    "Kakkanad":       (9.95,   76.34),
}

# Start AISStream tracking
start_tracking()

# Weather cache (10 min)
_wx_cache = {"data": None, "at": None}

def get_weather():
    now = datetime.now()
    if (not _wx_cache["data"] or not _wx_cache["at"] or
            (now - _wx_cache["at"]).total_seconds() > 600):
        _wx_cache["data"] = fetch_live_weather()
        _wx_cache["at"]   = now
    return _wx_cache["data"]


def get_active_trip(route_rows):
    """Find currently running or next upcoming trip."""
    now = datetime.now()
    next_upcoming = None
    for _, row in route_rows.iterrows():
        try:
            dep = datetime.strptime(str(row["DEPARTURE_TIME"]).strip(), "%H:%M:%S").replace(
                year=now.year, month=now.month, day=now.day)
            arr = datetime.strptime(str(row["ARRIVAL_TIME"]).strip(), "%H:%M:%S").replace(
                year=now.year, month=now.month, day=now.day)
            if dep <= now <= arr:
                return row
            if dep > now and next_upcoming is None:
                next_upcoming = row
        except Exception:
            continue
    return next_upcoming if next_upcoming is not None else route_rows.iloc[-1]


def get_route_distance(route_name):
    parts = route_name.split(" - ")
    if len(parts) != 2:
        return None
    origin = TERMINAL_COORDS.get(parts[0].strip())
    dest   = TERMINAL_COORDS.get(parts[1].strip())
    if origin and dest:
        return round(geodesic(origin, dest).km, 2)
    return None


def get_next_services(route_rows, delay_minutes, count=2, full_penalty=None):
    """
    Live Dep = FIXED once boat departed.
    Live Arr = REDUCES as trip progresses.
    """
    now      = datetime.now()
    services = []
    for _, row in route_rows.iterrows():
        try:
            dep_str   = str(row["DEPARTURE_TIME"]).strip()
            arr_str   = str(row["ARRIVAL_TIME"]).strip()
            sched_dep = datetime.strptime(dep_str, "%H:%M:%S").replace(
                year=now.year, month=now.month, day=now.day)
            sched_arr = datetime.strptime(arr_str, "%H:%M:%S").replace(
                year=now.year, month=now.month, day=now.day)

            # Calculate actual live_arr first to decide if trip is past
            is_running = sched_dep <= now <= sched_arr
            is_future  = sched_dep > now
            is_past    = now > sched_arr

            # Skip fully completed trips — live arrival already passed
            if is_past and not is_running:
                continue

            if is_running:
                original_delay  = full_penalty if full_penalty is not None else delay_minutes
                live_dep        = sched_dep + timedelta(minutes=original_delay)
                # mins_to_dep > 0 means boat hasn't physically departed yet (delayed)
                mins_to_dep     = max(0, round((live_dep - now).total_seconds() / 60))
                total_min       = max(1, (sched_arr - sched_dep).total_seconds() / 60)
                elapsed_min     = (now - sched_dep).total_seconds() / 60
                progress        = min(1.0, elapsed_min / total_min)
                remaining_delay = round(full_penalty * (1.0 - progress)) if full_penalty else 0
                live_arr        = sched_arr + timedelta(minutes=remaining_delay)
                display_delay   = remaining_delay
            else:
                live_dep      = sched_dep + timedelta(minutes=delay_minutes)
                live_arr      = sched_arr + timedelta(minutes=delay_minutes)
                mins_to_dep   = max(0, round((live_dep - now).total_seconds() / 60))
                display_delay = delay_minutes

            # FIX: Removed the recursive references key targeting self object array to avoid serialization crashes
            services.append({
                "dep_sched":   sched_dep.strftime("%H:%M"),
                "arr_sched":   sched_arr.strftime("%H:%M"),
                "dep_live":    live_dep.strftime("%H:%M"),
                "arr_live":    live_arr.strftime("%H:%M"),
                "delay":       display_delay,
                "is_running":  is_running,
                "mins_to_dep": mins_to_dep
            })
            if len(services) >= count:
                break
        except Exception as e:
            print(f"[Schedule] {e}")
    return services


# ── Track sent notifications ─────────────────────────────────────
_notif_sent = {}

def _notif_key(kind, route, dep_time, identifier):
    return f"{kind}|{route}|{dep_time}|{identifier}"

def _already_sent(key):
    return _notif_sent.get(key, False)

def _mark_sent(key):
    _notif_sent[key] = True


def handle_notifications(identifier, expo_token, phone,
                         route, dep_time, trip_state,
                         delay_minutes, full_penalty,
                         alert_label, wave_height, services):
    """
    Send SMS/Push in ALL 3 situations:
      1. PRE-TRIP  → SMS with expected delay (or on-time notice)
      2. RUNNING   → SMS with current delay
      3. COMPLETED → SMS with arrival notice
    Each alert sent only ONCE per trip per user.
    """
    notif_status = None
    mins_to_dep  = services[0].get("mins_to_dep", 0) if services else 0

    # ── 1. PRE-TRIP — notify before trip starts ─────────────────
    if trip_state == "pre_trip":
        key = _notif_key("pretip", route, dep_time, identifier)
        if not _already_sent(key):
            # Expo push notification
            if expo_token:
                title = f" KWM — Departing in {mins_to_dep}m"
                body  = f"Route: {route} | {'Expected delay: +' + str(full_penalty) + 'm' if full_penalty > 0 else 'On Time ✅'}"
                ok, msg = send_push(expo_token, title, body)
                notif_status = f" {msg}"
            # Twilio SMS
            if phone:
                ok, msg = send_sms(phone, route, full_penalty, alert_label, wave_height, services)
                notif_status = (notif_status or "") + f" |  {msg}"
            _mark_sent(key)
        else:
            notif_status = "Pre-trip alert already sent"

    # ── 2. RUNNING — notify about current delay ──────────────────
    elif trip_state == "running":
        key = _notif_key("running", route, dep_time, identifier)
        if not _already_sent(key):
            # Expo push notification
            if expo_token:
                ok, msg = send_delay_push(
                    expo_token, route, delay_minutes, alert_label, wave_height)
                notif_status = f" {msg}"
            # Twilio SMS
            if phone:
                ok, msg = send_sms(
                    phone, route, delay_minutes, alert_label, wave_height, services)
                notif_status = (notif_status or "") + f" |  {msg}"
            _mark_sent(key)
        else:
            notif_status = f"ℹ Running alert already sent (+{delay_minutes}m)"

    # ── 3. COMPLETED — arrival notification ──────────────────────
    elif trip_state == "completed":
        key = _notif_key("arrival", route, dep_time, identifier)
        if not _already_sent(key):
            # Expo push notification
            if expo_token:
                ok, msg = send_arrival_push(expo_token, route)
                notif_status = f" {msg}"
            # Twilio SMS
            if phone:
                ok, msg = send_arrival_sms(phone, route)
                notif_status = (notif_status or "") + f" |  {msg}"
            _mark_sent(key)
        else:
            notif_status = " Arrival alert already sent"

    return notif_status


# ════════════════════════════════════════════════════════════════
# WEB ROUTES (browser)
# ════════════════════════════════════════════════════════════════

@app.route("/", methods=["GET", "POST"])
def index():
    df         = pd.read_csv(CSV_PATH)
    routes     = sorted(df["ROUTE"].unique().tolist())
    result     = None
    sms_status = None
    weather    = get_weather()

    if request.method == "POST":
        sel_route  = request.form.get("route",       "").strip()
        phone      = request.form.get("phone",       "").strip()
        expo_token = request.form.get("expo_token",  "").strip()
        route_rows = df[df["ROUTE"] == sel_route].copy()

        if route_rows.empty:
            return render_template("index.html", routes=routes,
                                   weather=weather, result=None,
                                   error=f"Route '{sel_route}' not found.")

        active_row = get_active_trip(route_rows)
        dep_time   = str(active_row["DEPARTURE_TIME"]).strip()
        arr_time   = str(active_row["ARRIVAL_TIME"]).strip()

        vessel_pos = get_vessel_position(sel_route, dep_time, arr_time)

        delay_info    = calculate_delay(
            route_name         = sel_route,
            weather            = weather,
            vessel_position    = vessel_pos,
            departure_time_str = dep_time,
            arrival_time_str   = arr_time,
        )
        delay_minutes = delay_info["delay_minutes"]
        trip_state    = delay_info["trip_state"]
        full_penalty  = delay_info["full_penalty"]

        distance_km = get_route_distance(sel_route)
        services    = get_next_services(
            route_rows, delay_minutes, count=2, full_penalty=full_penalty)

        # ─── FALLBACK CODE: Fetch the token from your smartphone's registration ───
        if not expo_token:
            expo_token = get_token(phone) if phone else None
            
            if not expo_token:
                expo_token = get_token("9995551234")
                
            if not expo_token:
                try:
                    from services.expo_notify import _token_store
                    if _token_store:
                        expo_token = list(_token_store.values())[-1]
                except Exception:
                    pass

        # Handle all notifications (Expo + SMS)
        identifier = expo_token or phone or "web_user"
        sms_status = handle_notifications(
            identifier   = identifier,
            expo_token   = expo_token,
            phone        = phone,
            route        = sel_route,
            dep_time     = dep_time,
            trip_state   = trip_state,
            delay_minutes= delay_minutes,
            full_penalty = full_penalty,
            alert_label  = delay_info["alert_label"],
            wave_height  = weather["wave_height_m"],
            services     = services,
        )

        result = {
            "route":           sel_route,
            "delay":           delay_minutes,
            "full_penalty":    full_penalty,
            "alert":           delay_info["alert"],
            "alert_label":     delay_info["alert_label"],
            "reasons":         delay_info["reasons"],
            "sensitivity":     delay_info["sensitivity"],
            "progress_pct":    delay_info["progress_pct"],
            "trip_state":      trip_state,
            "distance_km":     distance_km,
            "services":        services,
            "weather":         weather,
            "vessel_lat":      vessel_pos.get("lat"),
            "vessel_lon":      vessel_pos.get("lon"),
            "vessel_dist":     vessel_pos.get("dist_remaining_km"),
            "vessel_source":   vessel_pos.get("source"),
            "vessel_status":   vessel_pos.get("status_label"),
            "vessel_arrived":  delay_info["arrived"],
            "tracking_source": vessel_pos.get("source"),
            "active_dep":      dep_time,
            "active_arr":      arr_time,
        }

    return render_template("index.html",
                           routes=routes,
                           result=result,
                           weather=weather,
                           sms_status=sms_status)


# ════════════════════════════════════════════════════════════════
# MOBILE API ROUTES (Expo React Native app)
# ════════════════════════════════════════════════════════════════

@app.route("/register_token", methods=["POST"])
def api_register_token():
    """Mobile app sends Expo push token on startup."""
    data  = request.get_json()
    token = data.get("token", "").strip()
    phone = data.get("phone", "").strip()

    if not token:
        return jsonify({"success": False, "message": "No token"}), 400

    identifier = phone or token[:20]
    register_token(identifier, token)
    print(f"[API] Token registered for {identifier} -> {token}")
    return jsonify({"success": True, "message": "Token registered ✅"})


@app.route("/api/routes", methods=["GET"])
def api_routes():
    """Return all available routes for mobile dropdown."""
    df     = pd.read_csv(CSV_PATH)
    routes = sorted(df["ROUTE"].unique().tolist())
    return jsonify({"routes": routes})


@app.route("/api/delay", methods=["POST"])
def api_delay():
    """
    Mobile app polls this every 30s to get live delay.
    Also triggers Expo push if delay changes.
    """
    data       = request.get_json()
    sel_route  = data.get("route",      "").strip()
    expo_token = data.get("token",      "").strip()
    phone      = data.get("phone",      "").strip()

    df         = pd.read_csv(CSV_PATH)
    route_rows = df[df["ROUTE"] == sel_route].copy()
    weather    = get_weather()

    if route_rows.empty:
        return jsonify({"error": f"Route not found: {sel_route}"}), 404

    active_row = get_active_trip(route_rows)
    dep_time   = str(active_row["DEPARTURE_TIME"]).strip()
    arr_time   = str(active_row["ARRIVAL_TIME"]).strip()

    vessel_pos  = get_vessel_position(sel_route, dep_time, arr_time)
    delay_info  = calculate_delay(
        route_name         = sel_route,
        weather            = weather,
        vessel_position    = vessel_pos,
        departure_time_str = dep_time,
        arrival_time_str   = arr_time,
    )
    delay_minutes = delay_info["delay_minutes"]
    trip_state    = delay_info["trip_state"]
    full_penalty  = delay_info["full_penalty"]

    services = get_next_services(
        route_rows, delay_minutes, count=2, full_penalty=full_penalty)

    # Send Expo push notification
    identifier = phone or (expo_token[:20] if expo_token else "api_user")
    handle_notifications(
        identifier    = identifier,
        expo_token    = expo_token,
        phone         = phone,
        route         = sel_route,
        dep_time      = dep_time,
        trip_state    = trip_state,
        delay_minutes = delay_minutes,
        full_penalty  = full_penalty,
        alert_label   = delay_info["alert_label"],
        wave_height   = weather["wave_height_m"],
        services      = services,
    )

    return jsonify({
        "route":         sel_route,
        "delay_minutes": delay_minutes,
        "full_penalty":  full_penalty,
        "alert":         delay_info["alert"],
        "alert_label":   delay_info["alert_label"],
        "progress_pct":  delay_info["progress_pct"],
        "trip_state":    trip_state,
        "arrived":       delay_info["arrived"],
        "wave_height":   weather["wave_height_m"],
        "wind_speed":    weather["wind_speed_kmh"],
        "rain":          weather["rain_mm"],
        "description":   weather["description"],
        "vessel_dist":   vessel_pos.get("dist_remaining_km"),
        "vessel_source": vessel_pos.get("source"),
        "services":      services,
        "active_dep":    dep_time,
        "active_arr":    arr_time,
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)