"""Checks the serverless entry point the way Vercel uses it.

Vercel imports `api/index.py` and calls its `handler` for every request. This
test does the same thing locally: it imports the module, serves that handler
with a plain HTTP server, and drives a real booking through /webhook.

    python3 -m unittest tests.test_serverless -v
"""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# point the store somewhere writable before the module is imported, the way
# Vercel's /tmp does
DATA_DIR = tempfile.mkdtemp(prefix="clinic-serverless-")
os.environ["CLINIC_DATA_DIR"] = DATA_DIR
os.environ["CLINIC_REMINDER_LEAD_MINUTES"] = "100000"

# config may already have been imported by the other test module, with the
# repository's data directory, so point it at this run's directory as well
import config  # noqa: E402

config.DATA_DIR = DATA_DIR

import api.index as serverless  # noqa: E402
import api.reminders as reminders  # noqa: E402
from app import whatsapp  # noqa: E402


class ServerlessEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), serverless.handler)
        cls.port = cls.server.server_address[1]
        cls.base = "http://127.0.0.1:%d" % cls.port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as response:
            return response.status, response.read().decode("utf-8")

    def post_json(self, path, payload):
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(path if path.startswith("http") else self.base + path,
                                         data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_1_health_and_simulator_page(self):
        status, body = self.get("/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")

        status, html = self.get("/simulator")
        self.assertEqual(status, 200)
        self.assertIn("Al Nour Clinic", html)

    def test_2_booking_through_the_webhook(self):
        patient = "201000000009"
        for text in ("عايز أحجز ميعاد", "1", "هدى سامي", "تمام"):
            payload = whatsapp.build_webhook_payload(patient, text, name="")
            status, body = self.post_json("/webhook", payload)
            self.assertEqual(status, 200)
            self.assertEqual(body["status"], "received")
            self.assertGreaterEqual(body["replies"], 1)

        status, body = self.get("/api/appointments")
        appointments = json.loads(body)["appointments"]
        booked = [a for a in appointments if a["patient_wa_id"] == patient]
        self.assertEqual(len(booked), 1)
        self.assertEqual(booked[0]["status"], "booked")
        self.assertEqual(booked[0]["patient_name"], "هدى سامي")

        status, sheet = self.get("/simulator/sheet")
        self.assertEqual(status, 200)
        self.assertIn("appointments.csv", sheet)

        status, history = self.get("/simulator/history?wa_id=" + patient)
        self.assertTrue(any(entry["role"] == "bot" for entry in json.loads(history)))

    def test_3_reminder_pass_runs(self):
        sent = reminders.run_reminders_once()
        self.assertGreaterEqual(len(sent), 1)

    def test_4_unknown_route(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/nope")
        self.assertEqual(caught.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
