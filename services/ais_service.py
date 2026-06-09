"""
services/ais_service.py
=================================
Kochi Water Metro AIS Tracking Service
LIVE AIS + Simulated fallback
FULL CORRECTED VERSION
"""

import asyncio
import websockets
import json
import threading
import math
import ssl

from datetime import datetime


# =========================================================
# SSL FIX
# =========================================================
# Bypass expired SSL certificate issue
# Suitable for student/project usage

ssl_context = ssl._create_unverified_context()


# =========================================================
# CONFIG
# =========================================================

AIS_API_KEY = "79af547ec4254ff30f0ab395f9e7647cd8da047f"

AIS_BOUNDING_BOX = [
    [[9.85, 76.15], [10.15, 76.45]]
]

BOAT_SPEED_KMH = 18.0


# =========================================================
# TERMINALS
# =========================================================

TERMINALS = {
    "High Court":     (9.9816, 76.2999),
    "Fortkochi":      (9.9667, 76.2425),
    "Fort Kochi":     (9.9667, 76.2425),
    "Vypin":          (10.0200, 76.2600),
    "Bolgatty":       (9.9900, 76.2750),
    "South Chittoor": (10.0100, 76.2700),
    "Eloor":          (10.0500, 76.2800),
    "Cheranalloor":   (10.0600, 76.2850),
    "Vytilla":        (9.9670, 76.3180),
    "Kakkanad":       (9.9500, 76.3400),
}


# =========================================================
# GLOBAL LIVE STATE
# =========================================================

VESSEL_STATE = {
    "lat": None,
    "lon": None,
    "speed_kmh": BOAT_SPEED_KMH,
    "ts": None,
    "source": "waiting",
    "mmsi": None,
    "vessel_name": "Water Metro",
    "ais_connected": False,
}


# =========================================================
# HAVERSINE DISTANCE
# =========================================================

def _haversine(c1, c2):

    if not c1 or not c2:
        return 0

    R = 6371

    lat1 = math.radians(c1[0])
    lon1 = math.radians(c1[1])

    lat2 = math.radians(c2[0])
    lon2 = math.radians(c2[1])

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return R * 2 * math.asin(math.sqrt(a))


# =========================================================
# PARSE ROUTE
# =========================================================

def _parse_terminals(route_name):

    if " - " in route_name:

        parts = route_name.split(" - ", 1)

        return (
            parts[0].strip(),
            parts[1].strip()
        )

    return None, None


# =========================================================
# LABELS
# =========================================================

def _ais_label():

    if VESSEL_STATE["ais_connected"]:

        return "🟡 AIS connected · Simulated"

    return "🟡 Simulated mode"


def _default_state():

    return {
        "lat": None,
        "lon": None,
        "dist_remaining_km": None,
        "speed_kmh": BOAT_SPEED_KMH,
        "source": "waiting",
        "status_label": "Initializing...",
        "arrived": False,
    }


# =========================================================
# MAIN POSITION FUNCTION
# =========================================================

def get_vessel_position(
    route_name,
    departure_time_str,
    arrival_time_str=None
):

    now = datetime.now()

    origin_name, dest_name = _parse_terminals(route_name)

    origin_coord = TERMINALS.get(origin_name)
    dest_coord = TERMINALS.get(dest_name)

    total_dist = (
        _haversine(origin_coord, dest_coord)
        if origin_coord and dest_coord
        else 3.0
    )

    dep = None
    arr = None

    # =====================================================
    # PARSE DEPARTURE TIME
    # =====================================================

    try:

        dep = datetime.strptime(
            departure_time_str.strip(),
            "%H:%M:%S"
        ).replace(
            year=now.year,
            month=now.month,
            day=now.day
        )

    except Exception:
        pass

    # =====================================================
    # PARSE ARRIVAL TIME
    # =====================================================

    if arrival_time_str:

        try:

            arr = datetime.strptime(
                arrival_time_str.strip(),
                "%H:%M:%S"
            ).replace(
                year=now.year,
                month=now.month,
                day=now.day
            )

        except Exception:
            pass

    # =====================================================
    # LIVE AIS DATA
    # =====================================================

    if (
        VESSEL_STATE["source"] == "live"
        and
        VESSEL_STATE["ts"]
        and
        (
            now - VESSEL_STATE["ts"]
        ).total_seconds() < 60
    ):

        lat = VESSEL_STATE["lat"]
        lon = VESSEL_STATE["lon"]

        dist = (
            round(
                _haversine(
                    (lat, lon),
                    dest_coord
                ),
                2
            )
            if dest_coord
            else 0
        )

        return {
            "lat": lat,
            "lon": lon,
            "dist_remaining_km": dist,
            "speed_kmh": VESSEL_STATE["speed_kmh"],
            "source": "live",
            "status_label":
                f"🟢 LIVE AIS · MMSI {VESSEL_STATE['mmsi']}",
            "arrived": dist < 0.2,
        }

    # =====================================================
    # NO DEPARTURE TIME
    # =====================================================

    if dep is None:
        return _default_state()

    # =====================================================
    # PRE-TRIP
    # =====================================================

    if now < dep:

        if origin_coord:
            lat, lon = origin_coord
        else:
            lat, lon = (9.9816, 76.2999)

        return {
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "dist_remaining_km": round(total_dist, 2),
            "speed_kmh": BOAT_SPEED_KMH,
            "source": "simulated",
            "status_label": _ais_label(),
            "arrived": False,
        }

    # =====================================================
    # COMPLETED
    # =====================================================

    if arr and now > arr:

        if dest_coord:
            lat, lon = dest_coord
        else:
            lat, lon = (9.95, 76.34)

        return {
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "dist_remaining_km": 0.0,
            "speed_kmh": 0.0,
            "source": "simulated",
            "status_label": _ais_label(),
            "arrived": True,
        }

    # =====================================================
    # RUNNING
    # =====================================================

    total_min = (
        max(
            1,
            (arr - dep).total_seconds() / 60
        )
        if arr
        else 25
    )

    elapsed_min = (
        now - dep
    ).total_seconds() / 60

    progress = min(
        1.0,
        elapsed_min / total_min
    )

    dist_remaining = round(
        total_dist * (1.0 - progress),
        2
    )

    # =====================================================
    # INTERPOLATE POSITION
    # =====================================================

    if origin_coord and dest_coord:

        lat = (
            origin_coord[0]
            + (
                dest_coord[0]
                - origin_coord[0]
            ) * progress
        )

        lon = (
            origin_coord[1]
            + (
                dest_coord[1]
                - origin_coord[1]
            ) * progress
        )

    else:

        lat, lon = (9.9816, 76.2999)

    return {
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "dist_remaining_km": dist_remaining,
        "speed_kmh": BOAT_SPEED_KMH,
        "source": "simulated",
        "status_label": _ais_label(),
        "arrived": dist_remaining < 0.2,
    }


# =========================================================
# AIS LISTENER
# =========================================================

async def _ais_listener():

    global VESSEL_STATE

    url = "wss://stream.aisstream.io/v0/stream"

    while True:

        try:

            async with websockets.connect(
                url,
                ssl=ssl_context,
                open_timeout=20,
                ping_interval=20,
                ping_timeout=20
            ) as ws:

                await ws.send(json.dumps({

                    "APIKey": AIS_API_KEY,

                    "BoundingBoxes": AIS_BOUNDING_BOX,

                    "FilterMessageTypes": [
                        "PositionReport"
                    ]

                }))

                VESSEL_STATE["ais_connected"] = True

                print("[AIS] Connected ✅")

                async for raw in ws:

                    try:

                        data = json.loads(raw)

                        if "Message" not in data:
                            continue

                        pos = data["Message"].get(
                            "PositionReport",
                            {}
                        )

                        lat = pos.get("Latitude", 0)
                        lon = pos.get("Longitude", 0)

                        sog = pos.get("Sog", 0)

                        mmsi = pos.get(
                            "UserID",
                            "?"
                        )

                        if lat == 0 and lon == 0:
                            continue

                        if not (
                            9.85 <= lat <= 10.15
                            and
                            76.15 <= lon <= 76.45
                        ):
                            continue

                        VESSEL_STATE.update({

                            "lat": lat,

                            "lon": lon,

                            "speed_kmh":
                                max(1.0, sog * 1.852),

                            "ts": datetime.now(),

                            "source": "live",

                            "mmsi": mmsi,

                        })

                        print(
                            f"[AIS] LIVE "
                            f"MMSI={mmsi} "
                            f"lat={lat} lon={lon}"
                        )

                    except Exception as msg_error:

                        print(
                            f"[AIS] Message Error: "
                            f"{msg_error}"
                        )

        except ssl.SSLError as ssl_error:

            VESSEL_STATE["ais_connected"] = False

            print(
                f"[AIS] SSL Error: "
                f"{ssl_error}"
            )

            await asyncio.sleep(10)

        except websockets.exceptions.ConnectionClosed as closed_error:

            VESSEL_STATE["ais_connected"] = False

            print(
                f"[AIS] Connection Closed: "
                f"{closed_error}"
            )

            await asyncio.sleep(5)

        except Exception as e:

            VESSEL_STATE["ais_connected"] = False

            print(f"[AIS] Error: {e}")

            await asyncio.sleep(10)


# =========================================================
# START TRACKING
# =========================================================

def start_tracking():

    threading.Thread(
        target=lambda: asyncio.run(_ais_listener()),
        daemon=True
    ).start()

    print("[AIS] Tracking started.")