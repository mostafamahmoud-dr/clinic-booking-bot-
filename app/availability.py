"""Which appointment slots are free.

Slots come from the clinic's opening hours in config.py, minus the lunch
break, minus anything already booked, minus anything too close to now.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import config


def timezone():
    return ZoneInfo(config.TIMEZONE)


def now_local():
    return datetime.now(timezone()).replace(second=0, microsecond=0)


def to_iso(slot):
    return slot.isoformat(timespec="minutes")


def from_iso(value):
    return datetime.fromisoformat(value)


def slots_for_day(day):
    """Every slot the clinic offers on one day, before checking bookings."""
    hours = config.WORKING_HOURS.get(day.weekday())
    if not hours:
        return []
    opens, closes = hours
    slot = datetime.combine(day, opens, tzinfo=timezone())
    end = datetime.combine(day, closes, tzinfo=timezone())
    step = timedelta(minutes=config.SLOT_MINUTES)
    slots = []
    while slot + step <= end:
        inside_break = config.BREAK_START <= slot.time() < config.BREAK_END
        if not inside_break:
            slots.append(slot)
        slot += step
    return slots


def free_slots(store, now=None, days=None):
    """All bookable slots, soonest first."""
    now = now or now_local()
    days = days or config.BOOKING_WINDOW_DAYS
    earliest = now + timedelta(minutes=config.MIN_LEAD_MINUTES)
    taken = store.booked_slot_isos()
    free = []
    for offset in range(days + 1):
        day = (now + timedelta(days=offset)).date()
        for slot in slots_for_day(day):
            if slot < earliest:
                continue
            if to_iso(slot) in taken:
                continue
            free.append(slot)
    return free


def slots_on(store, day, now=None):
    now = now or now_local()
    earliest = now + timedelta(minutes=config.MIN_LEAD_MINUTES)
    taken = store.booked_slot_isos()
    return [
        slot
        for slot in slots_for_day(day)
        if slot >= earliest and to_iso(slot) not in taken
    ]


def nearest_slot(store, wanted_date, wanted_time, now=None):
    """The slot closest to what the patient asked for, or None."""
    candidates = slots_on(store, wanted_date, now=now)
    if not candidates:
        return None
    if wanted_time is None:
        return candidates[0]
    hour, minute = wanted_time
    wanted = datetime.combine(wanted_date, datetime.min.time(), tzinfo=timezone()).replace(
        hour=hour, minute=minute
    )
    return min(candidates, key=lambda slot: abs((slot - wanted).total_seconds()))
