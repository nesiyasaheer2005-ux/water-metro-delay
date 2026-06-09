"""
test_sms.py
============
Run: python test_sms.py
Diagnoses exactly why SMS is not working.
"""
from twilio.rest import Client

# ── FILL THESE IN ────────────────────────────────────────
TWILIO_SID   = "your_account_sid"       # from console.twilio.com
TWILIO_AUTH  = "your_auth_token"        # from console.twilio.com  
TWILIO_FROM  = "+1xxxxxxxxxx"           # your Twilio number
MY_PHONE     = "+918590797057"          # your mobile number
# ─────────────────────────────────────────────────────────

print("\n" + "="*50)
print("  TWILIO SMS DIAGNOSTIC")
print("="*50)

# Check 1: credentials not placeholder
if "your_account" in TWILIO_SID or "your_auth" in TWILIO_AUTH:
    print("\n STEP 1 FAILED: Fill in real credentials!")
    print("   Open test_sms.py and replace:")
    print("   TWILIO_SID  = AC23cc21131104a9f7b7c42384bf76dc47")
    print("   TWILIO_AUTH =a375d5f68c3296e7984eb58e1464a1a7")
    print("   TWILIO_FROM = +16824137803")
    print("\n   Get from: https://console.twilio.com")
    exit()

print("\n STEP 1: Credentials look real")

# Check 2: connect to Twilio
try:
    client  = Client(TWILIO_SID, TWILIO_AUTH)
    account = client.api.accounts(TWILIO_SID).fetch()
    print(f"\n STEP 2: Connected to Twilio!")
    print(f"   Account: {account.friendly_name}")
    print(f"   Status : {account.status}")
    is_trial = "trial" in account.friendly_name.lower()
    if is_trial:
        print(f"\n TRIAL ACCOUNT — can only SMS verified numbers")
        print(f"   Verify {MY_PHONE} at:")
        print(f"   https://console.twilio.com/us1/develop/phone-numbers/manage/verified")
        print(f"   Then re-run this script")
except Exception as e:
    err = str(e)
    print(f"\n❌ STEP 2 FAILED: {err}")
    if "20003" in err:
        print("\n   FIX: Wrong SID or Auth Token")
        print("        Go to console.twilio.com → Dashboard → copy exact values")
    exit()

# Check 3: send SMS
print(f"\n STEP 3: Sending SMS to {MY_PHONE}...")
try:
    msg = client.messages.create(
        body=" KWM Test: SMS working! Delay alerts are ready.",
        from_=TWILIO_FROM,
        to=MY_PHONE
    )
    print(f"\n SMS SENT!")
    print(f"   SID   : {msg.sid}")
    print(f"   Status: {msg.status}")
    print(f"\n   Check your phone now! ")

except Exception as e:
    err = str(e)
    print(f"\n STEP 3 FAILED: {err}")
    if "21608" in err or "unverified" in err.lower():
        print(f"\n   FIX: Verify {MY_PHONE} first:")
        print(f"        console.twilio.com → Phone Numbers → Verified Caller IDs → Add")
    elif "21211" in err:
        print(f"\n   FIX: Wrong phone format. Use: +918590797057")
    elif "21606" in err:
        print(f"\n   FIX: TWILIO_FROM is wrong. Use your Twilio number e.g. +12015551234")
    elif "20003" in err:
        print(f"\n   FIX: Wrong Auth Token. Copy exact value from console.twilio.com")