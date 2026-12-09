"""The conversation itself: one small state machine per patient.

States
    idle              nothing in progress
    picking_slot      we offered a list of slots for a new booking
    picking_new_slot  we offered a list of slots to move an existing booking to
    asking_name       we have a slot and need the patient's name
    confirming        we are asking "shall I confirm?"
    confirming_cancel we are asking "shall I cancel?"

Each patient's state lives in data/conversations.json, so a restart in the
middle of a conversation does not lose the thread.
"""

from datetime import timedelta

import config
from app import availability, messages, nlu


class Conversation:
    def __init__(self, store, now_provider=None):
        self.store = store
        self.now = now_provider or availability.now_local

    # --- entry point ---------------------------------------------------------
    def handle(self, wa_id, profile_name, text):
        """Take one incoming message and return the replies to send back."""
        text = (text or "").strip()
        conversation = self.store.get_conversation(wa_id)
        state = conversation["state"]
        data = conversation["data"]
        lang = conversation["lang"]

        # the reply language follows the patient; a bare "2" keeps the current one
        if nlu.looks_arabic(text):
            lang = "ar"
        elif any(ch.isascii() and ch.isalpha() for ch in text):
            lang = "en"

        intents = nlu.detect_intents(text)
        self.store.log_event("message_received", wa_id, text)

        replies, state, data = self._route(
            wa_id, profile_name, text, intents, state, data, lang
        )
        self.store.save_conversation(wa_id, state, data, lang)
        return replies

    # --- routing -------------------------------------------------------------
    def _route(self, wa_id, profile_name, text, intents, state, data, lang):
        now = self.now()

        # 1. answering "shall I cancel?"
        if state == "confirming_cancel":
            if "confirm" in intents:
                appointment = self.store.get_appointment(data.get("appointment_id", ""))
                if not appointment:
                    return [messages.no_appointment(lang)], "idle", {}
                slot = availability.from_iso(appointment["slot_iso"])
                self.store.cancel(appointment["id"])
                return [messages.cancelled(appointment, slot, lang)], "idle", {}
            if "deny" in intents:
                return [messages.kept_appointment(lang)], "idle", {}
            appointment = self.store.get_appointment(data.get("appointment_id", ""))
            if not appointment:
                return [messages.no_appointment(lang)], "idle", {}
            slot = availability.from_iso(appointment["slot_iso"])
            return [messages.ask_cancel(appointment, slot, lang)], state, data

        # 2. abandoning a booking that has not been saved yet
        if state == "confirming" and "cancel" in intents:
            return [messages.booking_dropped(lang)], "idle", {}

        # 3. cancel / reschedule / book work from any other state
        if "cancel" in intents:
            return self._start_cancel(wa_id, lang)
        if "reschedule" in intents:
            return self._start_reschedule(wa_id, text, lang, now)

        # 4. answers that only make sense in the current state
        if state == "asking_name" and text:
            name = self._clean_name(text)
            if not name or "book" in intents:
                return [messages.ask_name_again(lang)], "asking_name", data
            slot = availability.from_iso(data["chosen_slot"])
            data = dict(data, name=name)
            return [messages.confirm_booking(name, slot, lang)], "confirming", data

        if state in ("picking_slot", "picking_new_slot"):
            choice = nlu.detect_choice(text, len(data.get("slots", [])))
            if choice:
                slot_iso = data["slots"][choice - 1]
                slot = availability.from_iso(slot_iso)
                if state == "picking_new_slot":
                    appointment = self.store.get_appointment(data.get("appointment_id", ""))
                    if not appointment:
                        return [messages.no_appointment(lang)], "idle", {}
                    self.store.reschedule(appointment["id"], slot_iso)
                    self.store.log_event("reschedule_chosen", wa_id, slot_iso)
                    return [messages.rescheduled(appointment, slot, lang)], "idle", {}
                name = data.get("name") or self._usable_name(profile_name)
                if name:
                    data = dict(data, name=name, chosen_slot=slot_iso)
                    return ([messages.confirm_booking(name, slot, lang)], "confirming", data)
                return ([messages.ask_name(lang)],
                        "asking_name", dict(data, chosen_slot=slot_iso))

        if state == "confirming":
            if "confirm" in intents:
                slot = availability.from_iso(data["chosen_slot"])
                appointment = self.store.book(wa_id, data.get("name", ""), data["chosen_slot"])
                return [messages.booked(appointment, slot, lang)], "idle", {}
            if "deny" in intents:
                return [messages.booking_dropped(lang)], "idle", {}
            slot = availability.from_iso(data["chosen_slot"])
            return ([messages.confirm_booking(data.get("name", ""), slot, lang)],
                    "confirming", data)

        # 5. a fresh request. Naming a day or a time is a booking request even
        # without the word "book": "do you have anything tomorrow morning?"
        if "book" in intents or nlu.detect_date(text, now.date()) or nlu.detect_time(text):
            return self._start_booking(wa_id, profile_name, text, lang, now)

        if "greeting" in intents or "help" in intents:
            return [messages.welcome(lang)], "idle", {}
        if "thanks" in intents:
            return [messages.thanks(lang)], "idle", {}

        if not text:
            return [messages.welcome(lang)], "idle", {}
        return [messages.not_understood(lang)], "idle", {}

    # --- flows ---------------------------------------------------------------
    def _start_booking(self, wa_id, profile_name, text, lang, now):
        wanted_day = nlu.detect_date(text, now.date())
        wanted_time = nlu.detect_time(text)

        if wanted_day:
            day_slots = availability.slots_on(self.store, wanted_day, now=now)
            if wanted_time and day_slots:
                # they named a day and a time: go straight to that slot
                slot = availability.nearest_slot(self.store, wanted_day, wanted_time, now=now)
                name = self._usable_name(profile_name)
                data = {"slots": [availability.to_iso(slot)], "chosen_slot": availability.to_iso(slot)}
                if name:
                    data["name"] = name
                    return ([messages.confirm_booking(name, slot, lang)], "confirming", data)
                return [messages.ask_name(lang)], "asking_name", data
            if day_slots:
                slots = day_slots[:config.SLOTS_PER_MESSAGE]
                return ([messages.slot_list_for_day(wanted_day, slots, lang)],
                        "picking_slot", {"slots": [availability.to_iso(s) for s in slots]})
            next_slots = availability.free_slots(self.store, now)[:config.SLOTS_PER_MESSAGE]
            return ([messages.no_slots_that_day(wanted_day, next_slots, lang)],
                    "picking_slot" if next_slots else "idle",
                    {"slots": [availability.to_iso(s) for s in next_slots]})

        slots = availability.free_slots(self.store, now)[:config.SLOTS_PER_MESSAGE]
        if not slots:
            return [messages.no_slots_that_day(now.date(), [], lang)], "idle", {}
        return ([messages.slot_list(slots, lang)],
                "picking_slot", {"slots": [availability.to_iso(s) for s in slots]})

    def _start_reschedule(self, wa_id, text, lang, now):
        appointment = self.store.find_active_for_patient(wa_id)
        if not appointment:
            return [messages.no_appointment(lang)], "idle", {}
        wanted_day = nlu.detect_date(text, now.date())
        if wanted_day:
            slot = availability.nearest_slot(self.store, wanted_day, nlu.detect_time(text), now=now)
            if slot:
                old_slot = availability.from_iso(appointment["slot_iso"])
                self.store.reschedule(appointment["id"], availability.to_iso(slot))
                return [messages.rescheduled(appointment, slot, lang)], "idle", {}
        slots = availability.free_slots(self.store, now)[:config.SLOTS_PER_MESSAGE]
        if not slots:
            return [messages.no_slots_that_day(now.date(), [], lang)], "idle", {}
        return ([messages.slot_list(slots, lang,
                                    "تحب تأجل لامتى؟ دي المواعيد الفاضية:"
                                    if lang == "ar" else "When would you like to move it to?")],
                "picking_new_slot",
                {"slots": [availability.to_iso(s) for s in slots],
                 "appointment_id": appointment["id"]})

    def _start_cancel(self, wa_id, lang):
        appointment = self.store.find_active_for_patient(wa_id)
        if not appointment:
            return [messages.no_appointment(lang)], "idle", {}
        slot = availability.from_iso(appointment["slot_iso"])
        return ([messages.ask_cancel(appointment, slot, lang)],
                "confirming_cancel", {"appointment_id": appointment["id"]})

    @staticmethod
    def _clean_name(text):
        """A name typed by the patient: letters, not digits, not a stray symbol."""
        name = " ".join((text or "").split())[:60]
        if len(name) < 2 or not any(ch.isalpha() for ch in name):
            return ""
        return name

    @staticmethod
    def _usable_name(profile_name):
        """The WhatsApp profile name, if it looks like a name we can use."""
        name = (profile_name or "").strip()
        if len(name) < 2:
            return ""
        if not any(ch.isalpha() for ch in name):
            return ""
        return name[:60]


def reminders_due(store, now, lead_minutes=None):
    """Booked appointments whose reminder time has arrived."""
    lead = config.REMINDER_LEAD_MINUTES if lead_minutes is None else lead_minutes
    due = []
    for appointment in store.list_appointments():
        if appointment["status"] != "booked" or appointment["reminder_sent_at"]:
            continue
        slot = availability.from_iso(appointment["slot_iso"])
        if slot <= now:
            continue  # too late to remind, the appointment has started
        if slot - timedelta(minutes=lead) <= now:
            due.append((appointment, slot))
    return due
