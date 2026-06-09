import requests

# Dictionary to hold our mobile devices' push tokens in memory
_token_store = {}

def register_token(identifier, token):
    """Saves incoming device token properties."""
    _token_store[identifier] = token
    return True

def get_token(identifier):
    """Retrieves an active push token."""
    return _token_store.get(identifier, None)

def send_push(expo_token, title, body):
    """Sends a standardized JSON payload to the Expo notification gateway."""
    payload = {
        "to": expo_token,
        "sound": "default",
        "title": title,
        "body": body
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    try:
        r = requests.post("https://exp.host/--/api/v2/push/send", json=payload, headers=headers)
        return True, "Notification Dispatched "
    except Exception as e:
        return False, str(e)

def send_delay_push(expo_token, route, delay, label, wave_height):
    title = f" Alert: Delay on {route}"
    body = f"Boat is delayed by +{delay} mins. (Condition: {label})"
    return send_push(expo_token, title, body)

def send_arrival_push(expo_token, route):
    return send_push(expo_token, " Vessel Arrived", f"The boat on route {route} has reached its dock.")

def send_pretip_push(expo_token, route, mins):
    return send_push(expo_token, " Upcoming Departure", f"Your transit service on {route} leaves in {mins} minutes.")