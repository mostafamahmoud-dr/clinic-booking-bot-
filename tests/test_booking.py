"""Unit tests. Run with:  python -m unittest discover -s tests -v"""

import os
import sys
import tempfile
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import availability, conversation, nlu  # noqa: E402
from app.store import Store  # noqa: E402

TZ = ZoneInfo("Africa/Cairo")
# Wednesday 9 December 2026, 09:00 in Cairo. A fixed clock keeps the tests stable.
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=TZ)


def fixed_now():
    return NOW


class NluTests(unittest.TestCase):
    def test_arabic_booking_intent(self):
        self.assertIn("book", nlu.detect_intents("عايز أحجز ميعاد"))

    def test_arabic_cancel_and_reschedule(self):
        self.assertIn("cancel", nlu.detect_intents("عايز ألغي الميعاد"))
        self.assertIn("reschedule", nlu.detect_intents("ممكن تأجيل الموعد؟"))

    def test_english_intents(self):
        self.assertIn("book", nlu.detect_intents("I want to book an appointment"))
        self.assertIn("cancel", nlu.detect_intents("please cancel it"))

    def test_weekday_detection(self):
        self.assertEqual(nlu.detect_date("ينفع الخميس؟", NOW.date()).isoformat(), "2026-12-10")
        self.assertEqual(nlu.detect_date("بكرة", NOW.date()).isoformat(), "2026-12-10")
        self.assertEqual(nlu.detect_date("النهاردة", NOW.date()).isoformat(), "2026-12-09")

    def test_time_detection(self):
        self.assertEqual(nlu.detect_time("الساعة 3 العصر"), (15, 0))
        self.assertEqual(nlu.detect_time("10:30"), (10, 30))
        self.assertEqual(nlu.detect_time("5pm"), (17, 0))
        self.assertEqual(nlu.detect_time("الساعة 11 الصبح"), (11, 0))
        self.assertIsNone(nlu.detect_time("ميعاد بكرة"))

    def test_choice(self):
        self.assertEqual(nlu.detect_choice("2", 6), 2)
        self.assertEqual(nlu.detect_choice("التاني", 6), 2)
        self.assertIsNone(nlu.detect_choice("9", 6))

    def test_arabic_digits_are_normalised(self):
        self.assertEqual(nlu.detect_choice("٣", 6), 3)


class AvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_friday_is_closed(self):
        self.assertEqual(availability.slots_for_day(datetime(2026, 12, 11).date()), [])

    def test_break_has_no_slots(self):
        times = [slot.strftime("%H:%M") for slot in availability.slots_for_day(datetime(2026, 12, 9).date())]
        self.assertIn("12:30", times)
        self.assertNotIn("13:00", times)
        self.assertIn("14:00", times)

    def test_booked_slot_is_not_offered(self):
        free = availability.free_slots(self.store, NOW)
        first = availability.to_iso(free[0])
        self.store.book("201000000001", "Mona Adel", first)
        self.assertNotIn(first, [availability.to_iso(slot) for slot in availability.free_slots(self.store, NOW)])


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.chat = conversation.Conversation(self.store, now_provider=fixed_now)

    def tearDown(self):
        self.tmp.cleanup()

    def book(self, wa_id="201000000001", name=""):
        self.chat.handle(wa_id, name, "عايز أحجز ميعاد")
        self.chat.handle(wa_id, name, "1")
        self.chat.handle(wa_id, name, "منى عادل")
        replies = self.chat.handle(wa_id, name, "تمام")
        return replies

    def test_full_booking_without_profile_name(self):
        replies = self.book()
        self.assertIn("تم الحجز", replies[0])
        appointments = self.store.list_appointments()
        self.assertEqual(len(appointments), 1)
        self.assertEqual(appointments[0]["status"], "booked")
        self.assertEqual(appointments[0]["patient_name"], "منى عادل")

    def test_profile_name_skips_the_name_question(self):
        self.chat.handle("201000000002", "Omar Khaled", "I want to book")
        replies = self.chat.handle("201000000002", "Omar Khaled", "1")
        self.assertIn("Shall I confirm", replies[0])
        replies = self.chat.handle("201000000002", "Omar Khaled", "yes")
        self.assertIn("Booked", replies[0])

    def test_reschedule_moves_the_same_appointment(self):
        self.book()
        original = self.store.list_appointments()[0]
        self.chat.handle("201000000001", "", "عايز أأجل")
        replies = self.chat.handle("201000000001", "", "2")
        self.assertIn("تم التأجيل", replies[0])
        appointments = self.store.list_appointments()
        self.assertEqual(len(appointments), 1)
        self.assertNotEqual(appointments[0]["slot_iso"], original["slot_iso"])

    def test_cancel_needs_a_yes(self):
        self.book()
        self.chat.handle("201000000001", "", "إلغاء")
        self.assertEqual(self.store.list_appointments()[0]["status"], "booked")
        self.chat.handle("201000000001", "", "لا")
        self.assertEqual(self.store.list_appointments()[0]["status"], "booked")
        self.chat.handle("201000000001", "", "إلغاء")
        replies = self.chat.handle("201000000001", "", "تمام")
        self.assertIn("تم إلغاء", replies[0])
        self.assertEqual(self.store.list_appointments()[0]["status"], "cancelled")

    def test_cancelled_slot_goes_back_on_sale(self):
        self.book()
        slot = self.store.list_appointments()[0]["slot_iso"]
        self.chat.handle("201000000001", "", "إلغاء")
        self.chat.handle("201000000001", "", "تمام")
        self.assertIn(slot, [availability.to_iso(s) for s in availability.free_slots(self.store, NOW)])

    def test_unknown_message_gets_help(self):
        replies = self.chat.handle("201000000003", "", "الطقس حلو")
        self.assertIn("مفهمتش", replies[0])

    def test_naming_a_day_is_a_booking_request(self):
        replies = self.chat.handle("201000000004", "Omar Khaled",
                                   "Hi, do you have anything tomorrow morning?")
        self.assertIn("Free times on Thursday", replies[0])
        self.assertEqual(self.store.get_conversation("201000000004")["state"], "picking_slot")

    def test_reminder_is_due_twenty_four_hours_before(self):
        self.book()
        appointment = self.store.list_appointments()[0]
        slot = availability.from_iso(appointment["slot_iso"])
        from datetime import timedelta
        too_early = slot - timedelta(hours=30)
        due_now = slot - timedelta(hours=23)
        self.assertEqual(conversation.reminders_due(self.store, too_early), [])
        self.assertEqual(len(conversation.reminders_due(self.store, due_now)), 1)


if __name__ == "__main__":
    unittest.main()
