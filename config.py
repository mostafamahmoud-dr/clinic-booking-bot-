"""Settings for the clinic booking bot.

Everything a clinic manager might want to change lives here, so the rest of
the code can stay the same.
"""

import os
from datetime import time

# --- who the clinic is -------------------------------------------------------
CLINIC_NAME_AR = "عيادة النور"
CLINIC_NAME_EN = "Al Nour Clinic"
DOCTOR_NAME_AR = "د. سارة"
DOCTOR_NAME_EN = "Dr. Sara"
TIMEZONE = "Africa/Cairo"

# --- opening hours -----------------------------------------------------------
# Python weekday numbers: Monday = 0 ... Sunday = 6
SLOT_MINUTES = 30

# day -> (open, close)
WORKING_HOURS = {
    6: (time(10, 0), time(17, 0)),  # Sunday
    0: (time(10, 0), time(17, 0)),  # Monday
    1: (time(10, 0), time(17, 0)),  # Tuesday
    2: (time(10, 0), time(17, 0)),  # Wednesday
    3: (time(10, 0), time(17, 0)),  # Thursday
    # Friday is closed
    5: (time(10, 0), time(14, 0)),  # Saturday, short day
}

# lunch break, no slots inside it
BREAK_START = time(13, 0)
BREAK_END = time(14, 0)

# do not offer a slot that starts sooner than this
MIN_LEAD_MINUTES = 120

# how far ahead patients can book
BOOKING_WINDOW_DAYS = 14

# how many slots to show in one message
SLOTS_PER_MESSAGE = 6

# --- reminders ---------------------------------------------------------------
# send the reminder this long before the appointment
REMINDER_LEAD_MINUTES = 24 * 60

# --- WhatsApp Cloud API ------------------------------------------------------
# Set these two environment variables to talk to the real WhatsApp Cloud API.
# Without them the bot writes replies to data/outbox.jsonl, which is what the
# local simulator reads, so the whole flow can be tested without a Meta number.
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "clinic-demo-verify-token")
GRAPH_API_VERSION = os.environ.get("WHATSAPP_GRAPH_VERSION", "v21.0")

# --- files -------------------------------------------------------------------
DATA_DIR = os.environ.get("CLINIC_DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
