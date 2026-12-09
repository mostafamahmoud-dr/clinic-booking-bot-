"""Storage for appointments, conversations and the event log.

Everything is a plain file on disk so a small clinic can open the result in
Excel or Google Sheets and see it without any database to install:

    data/appointments.csv   one row per appointment, current state
    data/events.csv         append-only log of what happened, for auditing
    data/conversations.json where each patient is in the conversation
    data/outbox.jsonl       replies written when no WhatsApp number is set
"""

import csv
import json
import os
import threading
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import config

APPOINTMENT_FIELDS = [
    "id",
    "patient_wa_id",
    "patient_name",
    "slot_iso",
    "status",           # booked | cancelled
    "created_at",
    "updated_at",
    "reminder_sent_at",
]

EVENT_FIELDS = ["at", "kind", "wa_id", "detail"]


def _now_iso():
    """Timestamps are written in the clinic's local time, so the log reads
    the way a receptionist would read it."""
    return datetime.now(ZoneInfo(config.TIMEZONE)).isoformat(timespec="seconds")


class Store:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        os.makedirs(self.data_dir, exist_ok=True)
        self.appointments_path = os.path.join(self.data_dir, "appointments.csv")
        self.events_path = os.path.join(self.data_dir, "events.csv")
        self.conversations_path = os.path.join(self.data_dir, "conversations.json")
        self.outbox_path = os.path.join(self.data_dir, "outbox.jsonl")
        self._lock = threading.RLock()
        self._ensure_files()

    # --- low level -----------------------------------------------------------
    def _ensure_files(self):
        with self._lock:
            if not os.path.exists(self.appointments_path):
                self._write_csv(self.appointments_path, APPOINTMENT_FIELDS, [])
            if not os.path.exists(self.events_path):
                self._write_csv(self.events_path, EVENT_FIELDS, [])
            if not os.path.exists(self.conversations_path):
                self._write_json(self.conversations_path, {})
            if not os.path.exists(self.outbox_path):
                open(self.outbox_path, "a", encoding="utf-8").close()

    @staticmethod
    def _read_csv(path, fields):
        if not os.path.exists(path):
            return []
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = []
            for row in reader:
                rows.append({field: row.get(field, "") for field in fields})
            return rows

    @staticmethod
    def _write_csv(path, fields, rows):
        tmp = path + ".tmp"
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") for field in fields})
        os.replace(tmp, path)

    @staticmethod
    def _read_json(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _write_json(path, data):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    # --- appointments --------------------------------------------------------
    def list_appointments(self):
        with self._lock:
            return self._read_csv(self.appointments_path, APPOINTMENT_FIELDS)

    def get_appointment(self, appointment_id):
        for row in self.list_appointments():
            if row["id"] == appointment_id:
                return row
        return None

    def booked_slot_isos(self):
        return {
            row["slot_iso"]
            for row in self.list_appointments()
            if row["status"] == "booked"
        }

    def find_active_for_patient(self, wa_id):
        """The patient's next booked appointment, if any."""
        booked = [
            row
            for row in self.list_appointments()
            if row["patient_wa_id"] == wa_id and row["status"] == "booked"
        ]
        booked.sort(key=lambda row: row["slot_iso"])
        return booked[0] if booked else None

    def book(self, wa_id, patient_name, slot_iso):
        with self._lock:
            rows = self.list_appointments()
            now = _now_iso()
            appointment = {
                "id": "A" + uuid.uuid4().hex[:6].upper(),
                "patient_wa_id": wa_id,
                "patient_name": patient_name,
                "slot_iso": slot_iso,
                "status": "booked",
                "created_at": now,
                "updated_at": now,
                "reminder_sent_at": "",
            }
            rows.append(appointment)
            self._write_csv(self.appointments_path, APPOINTMENT_FIELDS, rows)
            self.log_event("appointment_booked", wa_id, "%s %s" % (appointment["id"], slot_iso))
            return appointment

    def reschedule(self, appointment_id, new_slot_iso):
        with self._lock:
            rows = self.list_appointments()
            old_slot = ""
            for row in rows:
                if row["id"] == appointment_id:
                    old_slot = row["slot_iso"]
                    row["slot_iso"] = new_slot_iso
                    row["updated_at"] = _now_iso()
                    row["reminder_sent_at"] = ""
                    break
            self._write_csv(self.appointments_path, APPOINTMENT_FIELDS, rows)
            self.log_event(
                "appointment_rescheduled",
                "",
                "%s from %s to %s" % (appointment_id, old_slot, new_slot_iso),
            )
            return self.get_appointment(appointment_id)

    def cancel(self, appointment_id):
        with self._lock:
            rows = self.list_appointments()
            for row in rows:
                if row["id"] == appointment_id:
                    row["status"] = "cancelled"
                    row["updated_at"] = _now_iso()
                    break
            self._write_csv(self.appointments_path, APPOINTMENT_FIELDS, rows)
            self.log_event("appointment_cancelled", "", appointment_id)
            return self.get_appointment(appointment_id)

    def mark_reminder_sent(self, appointment_id, when=None):
        with self._lock:
            rows = self.list_appointments()
            for row in rows:
                if row["id"] == appointment_id:
                    row["reminder_sent_at"] = when or _now_iso()
                    break
            self._write_csv(self.appointments_path, APPOINTMENT_FIELDS, rows)
            self.log_event("reminder_sent", "", appointment_id)

    # --- conversations -------------------------------------------------------
    def get_conversation(self, wa_id):
        with self._lock:
            conversations = self._read_json(self.conversations_path)
        return conversations.get(wa_id, {"state": "idle", "data": {}, "lang": "ar"})

    def save_conversation(self, wa_id, state, data, lang="ar"):
        with self._lock:
            conversations = self._read_json(self.conversations_path)
            conversations[wa_id] = {
                "state": state,
                "data": data,
                "lang": lang,
                "updated_at": _now_iso(),
            }
            self._write_json(self.conversations_path, conversations)

    # --- log and outbox ------------------------------------------------------
    def log_event(self, kind, wa_id, detail):
        with self._lock:
            with open(self.events_path, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=EVENT_FIELDS)
                writer.writerow({"at": _now_iso(), "kind": kind, "wa_id": wa_id, "detail": detail})

    def list_events(self, limit=200):
        rows = self._read_csv(self.events_path, EVENT_FIELDS)
        return rows[-limit:]

    def append_outbox(self, wa_id, body):
        with self._lock:
            with open(self.outbox_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"to": wa_id, "body": body, "at": _now_iso()}, ensure_ascii=False) + "\n")

    def outbox_since(self, index):
        with self._lock:
            if not os.path.exists(self.outbox_path):
                return []
            entries = []
            with open(self.outbox_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        entries.append(json.loads(line))
        return entries[index:]
