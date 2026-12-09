"""Reminder pass, for a Vercel Cron Job.

vercel.json schedules this path once an hour. Each call runs one pass of the
same reminder logic the local server runs in its background loop, and returns
which appointments were reminded.

It only sees the appointments written to the same /tmp as this instance, so on
Vercel it will usually find none. A real deployment needs a shared store
(Postgres, KV, Redis) before this cron is useful; the README says so.
"""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("CLINIC_DATA_DIR", "/tmp/clinic-data")

from app.server import ClinicApp  # noqa: E402


def run_reminders_once():
    """One reminder pass. Returns the appointment ids that were reminded."""
    lead = os.environ.get("CLINIC_REMINDER_LEAD_MINUTES")
    app = ClinicApp(reminder_lead_minutes=int(lead) if lead else None)
    return app.run_reminders()


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            sent = run_reminders_once()
            body = json.dumps({"reminders_sent": sent}).encode("utf-8")
            status = 200
        except Exception as error:  # the cron should report, not crash silently
            body = json.dumps({"error": str(error)}).encode("utf-8")
            status = 500
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
