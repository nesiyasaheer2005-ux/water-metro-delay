"""
services/sms_service.py
========================
Twilio SMS for Kochi Water Metro delay alerts.
Works alongside Expo push notifications.

SETUP:
  1. Go to console.twilio.com
  2. Copy Account SID and Auth Token from Dashboard
  3. Paste below
  4. Verify recipient number at:
     console.twilio.com → Phone Numbers → Verified Caller IDs
"""

from twilio.rest import Client

TWILIO_SID   = "AC46c48a8db086718b26458bff29b03d0d"  # your Account SID
TWILIO_AUTH  = "b24c504f1d51ac5732d7bc9ad686237e"          # from console.twilio.com
TWILIO_PHONE = "+14175516446"                 # your Twilio number


def _format_phone(phone):
    """Convert any Indian number to E.164 format (+91XXXXXXXXXX)."""
    phone = str(phone).strip().replace(" ", "").replace("-", "")
    if phone.startswith("+"):
        return phone
    if phone.startswith("0"):
        phone = phone[1:]
    if len(phone) == 10 and phone[0] in "6789":
        return f"+91{phone}"
    if len(phone) == 12 and phone.startswith("91"):
        return f"+{phone}"
    return f"+{phone}"


def send_sms(phone, route, delay_minutes, alert_label, wave_height, services):
    """Send delay alert SMS. Returns (success, message)."""
    if not phone or not phone.strip():
        return False, "No phone number provided"

    if "your_real_auth_token" in TWILIO_AUTH:
        return False, " Twilio Auth Token not set in sms_service.py"

    to_number = _format_phone(phone)

    if services:
        s1       = services[0]
        svc_text = f"Next: Dep {s1['dep_sched']} Live {s1['dep_live']} Arr {s1['arr_live']}"
    else:
        svc_text = "Check schedule for next service."

    body = (
        f"Kochi Water Metro Alert\n"
        f"Route : {route}\n"
        f"Status: {alert_label}\n"
        f"Delay : +{delay_minutes} min\n"
        f"Waves : {wave_height}m\n"
        f"{svc_text}\n"
        f"- KWM Delay Tracker"
    )

    try:
        client  = Client(TWILIO_SID, TWILIO_AUTH)
        message = client.messages.create(
            body=body, from_=TWILIO_PHONE, to=to_number)
        print(f"[SMS]  Sent to {to_number} | SID={message.sid}")
        return True, f" SMS sent to {to_number}"
    except Exception as e:
        err = str(e)
        print(f"[SMS]  {err}")
        if "20003" in err:
            return False, " Wrong Twilio credentials. Check SID and Auth Token at console.twilio.com"
        elif "21608" in err or "unverified" in err.lower():
            return False, f" Trial account: verify {to_number} at console.twilio.com → Verified Caller IDs"
        elif "21211" in err:
            return False, f" Invalid phone number: {to_number}"
        return False, f" SMS failed: {err}"


def send_arrival_sms(phone, route):
    """Send arrival notification SMS. Returns (success, message)."""
    if not phone or not phone.strip():
        return False, "No phone number provided"

    if "your_real_auth_token" in TWILIO_AUTH:
        return False, " Twilio Auth Token not set"

    to_number = _format_phone(phone)
    body = (
        f"Kochi Water Metro\n"
        f"Route : {route}\n"
        f"Status: Boat has arrived at terminal \n"
        f"Have a safe journey!\n"
        f"- KWM Delay Tracker"
    )

    try:
        client  = Client(TWILIO_SID, TWILIO_AUTH)
        message = client.messages.create(
            body=body, from_=TWILIO_PHONE, to=to_number)
        print(f"[SMS]  Arrival SMS to {to_number} | SID={message.sid}")
        return True, f" Arrival SMS sent to {to_number}"
    except Exception as e:
        print(f"[SMS]  {str(e)}")
        return False, f" Arrival SMS failed: {str(e)}"