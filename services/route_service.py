import pandas as pd
from datetime import datetime

CSV_PATH = "data/water_metro_schedule.csv"

def load_schedule():
    df = pd.read_csv(CSV_PATH)
    df.columns = df.columns.str.lower().str.strip()
    df["departure_time"] = pd.to_datetime(df["departure_time"], format="%H:%M", errors="coerce")
    df["arrival_time"] = pd.to_datetime(df["arrival_time"], format="%H:%M", errors="coerce")

    return df

def get_all_routes():
    df = load_schedule()
    return df["route"].unique().tolist()

def get_next_boats(route):
    df = load_schedule()
    now = datetime.now().time()

    boats = df[
        (df["route"] == route) &
        (df["departure_time"].dt.time > now)
    ].head(2)

    return boats[["departure_time", "arrival_time"]].astype(str).to_dict("records")

def get_alternate_routes(route):
    df = load_schedule()
    return df[df["route"] != route]["route"].unique().tolist()
