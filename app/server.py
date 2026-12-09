"""The web server.

It exposes the two things WhatsApp needs:

    GET  /webhook    Meta's verification handshake
    POST /webhook    where Meta delivers incoming messages

and a small local simulator so the whole flow can be run without a Meta
account: /simulator shows a phone-shaped chat, /simulator/sheet shows the
spreadsheet the bot writes to.

    python -m app.server                # http://127.0.0.1:8000/simulator
    python -m app.server --port 9000 --reset
"""

import argparse
import json
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import config
from app import availability, conversation as conversation_module, messages, whatsapp
from app.store import Store

HERE = os.path.dirname(os.path.abspath(__file__))


class ClinicApp:
    def __init__(self, data_dir=None, reminder_lead_minutes=None, now_provider=None):
        self.data_dir = data_dir or config.DATA_DIR
        self.store = Store(self.data_dir)
        self.sender = whatsapp.Sender(self.store)
        self.conversation = conversation_module.Conversation(self.store, now_provider=now_provider)
        self.reminder_lead_minutes = reminder_lead_minutes
        self.transcript = []  # what the simulator shows
        self._lock = threading.Lock()

    # --- messages in ---------------------------------------------------------
    def handle_webhook(self, payload):
        """The real entry point: a Cloud API webhook in, replies out."""
        replies = []
        for message in whatsapp.parse_webhook(payload):
            if not message["wa_id"]:
                continue
            for body in self.conversation.handle(message["wa_id"], message["name"], message["text"]):
                self.sender.send_text(message["wa_id"], body)
                self._record("bot", message["wa_id"], body)
                replies.append(body)
        return replies

    def receive(self, wa_id, text, name=""):
        """Feed one message in as if Meta had delivered it (simulator and demo)."""
        self._record("patient", wa_id, text)
        payload = whatsapp.build_webhook_payload(wa_id, text, name=name)
        return self.handle_webhook(payload)

    # --- reminders -----------------------------------------------------------
    def run_reminders(self, now=None):
        now = now or availability.now_local()
        sent = []
        for appointment, slot in conversation_module.reminders_due(
                self.store, now, self.reminder_lead_minutes):
            patient = appointment["patient_wa_id"]
            lang = self.store.get_conversation(patient)["lang"]
            body = messages.reminder(appointment, slot, lang)
            self.sender.send_text(patient, body)
            self.store.mark_reminder_sent(appointment["id"])
            self._record("bot", patient, body)
            sent.append(appointment["id"])
        return sent

    def reminder_loop(self, every_seconds=30, stop_event=None):
        while not (stop_event and stop_event.is_set()):
            try:
                self.run_reminders()
            except Exception as error:  # a reminder must never kill the server
                self.store.log_event("reminder_error", "", str(error))
            if stop_event:
                if stop_event.wait(every_seconds):
                    return
            else:
                threading.Event().wait(every_seconds)

    # --- simulator transcript ------------------------------------------------
    def _record(self, role, wa_id, text):
        with self._lock:
            self.transcript.append({
                "role": role,
                "wa_id": wa_id,
                "text": text,
                "at": availability.now_local().strftime("%H:%M"),
            })

    def history(self, wa_id=None):
        with self._lock:
            entries = list(self.transcript)
        if wa_id:
            entries = [entry for entry in entries if entry["wa_id"] == wa_id]
        return entries


class Handler(BaseHTTPRequestHandler):
    app = None
    server_version = "ClinicBookingBot/1.0"

    # --- helpers -------------------------------------------------------------
    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def log_message(self, fmt, *args):  # quieter console
        return

    # --- routes --------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        path = parsed.path

        if path == "/webhook":
            mode = query.get("hub.mode", [""])[0]
            token = query.get("hub.verify_token", [""])[0]
            challenge = query.get("hub.challenge", [""])[0]
            if mode == "subscribe" and token == config.WHATSAPP_VERIFY_TOKEN:
                return self._send(200, challenge, "text/plain; charset=utf-8")
            return self._send(403, "verification failed", "text/plain; charset=utf-8")

        if path in ("/", "/simulator"):
            with open(os.path.join(HERE, "simulator.html"), encoding="utf-8") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")

        if path == "/simulator/history":
            wa_id = query.get("wa_id", [""])[0]
            return self._send(200, self.app.history(wa_id))

        if path == "/simulator/sheet":
            return self._send(200, self._sheet_html(), "text/html; charset=utf-8")

        if path == "/api/appointments":
            return self._send(200, {"appointments": self.app.store.list_appointments()})

        if path == "/api/events":
            return self._send(200, {"events": self.app.store.list_events()})

        if path == "/health":
            return self._send(200, {"status": "ok", "live_whatsapp": self.app.sender.live})

        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path

        if path == "/webhook":
            payload = self._read_json()
            replies = self.app.handle_webhook(payload)
            # WhatsApp expects a fast 200; the replies go out through the API
            return self._send(200, {"status": "received", "replies": len(replies)})

        if path == "/simulator/send":
            body = self._read_json()
            text = (body.get("text") or "").strip()
            wa_id = body.get("wa_id") or "201000000001"
            name = body.get("name") or ""
            if not text:
                return self._send(400, {"error": "empty message"})
            replies = self.app.receive(wa_id, text, name=name)
            return self._send(200, {"replies": replies})

        if path == "/simulator/reminders":
            return self._send(200, {"sent": self.app.run_reminders()})

        return self._send(404, {"error": "not found"})

    # --- the spreadsheet view ------------------------------------------------
    def _sheet_html(self):
        appointments = self.app.store.list_appointments()
        columns = ["id", "patient_name", "patient_wa_id", "slot_iso", "status", "reminder_sent_at"]
        rows = []
        for appointment in appointments:
            cells = "".join("<td>%s</td>" % (appointment.get(column, "") or "—") for column in columns)
            rows.append("<tr>%s</tr>" % cells)
        head = "".join("<th>%s</th>" % column for column in columns)
        table = ("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
                 % (head, "".join(rows) or "<tr><td colspan='6'>no appointments yet</td></tr>"))
        return SHEET_TEMPLATE.replace("{{TABLE}}", table).replace(
            "{{PATH}}", "appointments.csv, written by the bot")


SHEET_TEMPLATE = """<!doctype html>
<html><head><meta charset="utf-8"><title>appointments.csv</title>
<style>
  body { margin:0; font-family: "DejaVu Sans", Arial, sans-serif; background:#f1f3f4; color:#202124; }
  .bar { background:#0f9d58; color:#fff; padding:12px 18px; font-size:15px; }
  .bar small { opacity:.9; margin-left:10px; }
  .wrap { padding:18px; }
  table { border-collapse:collapse; background:#fff; font-size:13px; box-shadow:0 1px 3px rgba(0,0,0,.2); }
  th { background:#e8f0fe; text-align:left; font-weight:600; }
  th, td { border:1px solid #dadce0; padding:8px 12px; white-space:nowrap; }
  tr:nth-child(even) td { background:#fafafa; }
</style></head><body>
<div class="bar">appointments.csv<small>{{PATH}}</small></div>
<div class="wrap">{{TABLE}}</div>
</body></html>
"""


def main():
    parser = argparse.ArgumentParser(description="Clinic WhatsApp booking bot")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--reset", action="store_true", help="delete existing data first")
    parser.add_argument("--with-reminders", action="store_true", help="run the reminder loop")
    parser.add_argument("--reminder-every", type=int, default=30, help="seconds between reminder checks")
    parser.add_argument("--reminder-lead-minutes", type=int, default=None)
    args = parser.parse_args()

    if args.reset and args.data_dir:
        for name in ("appointments.csv", "events.csv", "conversations.json", "outbox.jsonl"):
            path = os.path.join(args.data_dir, name)
            if os.path.exists(path):
                os.remove(path)

    app = ClinicApp(data_dir=args.data_dir, reminder_lead_minutes=args.reminder_lead_minutes)
    Handler.app = app

    if args.with_reminders:
        stop_event = threading.Event()
        thread = threading.Thread(target=app.reminder_loop,
                                  args=(args.reminder_every, stop_event), daemon=True)
        thread.start()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("clinic bot listening on http://%s:%d/simulator" % (args.host, args.port))
    print("whatsapp live mode: %s" % ("on" if app.sender.live else "off (writing to data/outbox.jsonl)"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
