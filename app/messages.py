"""Everything the bot says, in Egyptian Arabic and English.

Keeping the wording in one file makes it easy to change the tone without
touching the logic.
"""

import config

AR_DAYS = ["الاتنين", "التلات", "الاربع", "الخميس", "الجمعه", "السبت", "الاحد"]
EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "ابريل", "مايو", "يونيو", "يوليو",
             "اغسطس", "سبتمبر", "اكتوبر", "نوفمبر", "ديسمبر"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]


def clock_ar(moment):
    hour = moment.hour % 12 or 12
    suffix = "ص" if moment.hour < 12 else "م"
    return "%d:%02d %s" % (hour, moment.minute, suffix)


def clock_en(moment):
    return moment.strftime("%I:%M %p").lstrip("0")


def when_ar(moment):
    return "%s %d %s، %s" % (AR_DAYS[moment.weekday()], moment.day,
                             AR_MONTHS[moment.month - 1], clock_ar(moment))


def when_en(moment):
    return "%s %d %s, %s" % (EN_DAYS[moment.weekday()], moment.day,
                             EN_MONTHS[moment.month - 1], clock_en(moment))


def when(moment, lang):
    return when_ar(moment) if lang == "ar" else when_en(moment)


def welcome(lang):
    if lang == "ar":
        return ("السلام عليكم\nأهلاً بيك في %s.\n"
                "أقدر أساعدك تحجز ميعاد، تأجل ميعاد، أو تلغي ميعاد.\n"
                "اكتب مثلاً: عايز أحجز يوم الأحد" % config.CLINIC_NAME_AR)
    return ("Hello\nWelcome to %s.\n"
            "I can book an appointment, move one, or cancel one.\n"
            "For example: I would like to book on Sunday" % config.CLINIC_NAME_EN)


def slot_list(slots, lang, intro=None):
    """A numbered list of slots, the way a receptionist reads them out."""
    lines = []
    if lang == "ar":
        lines.append(intro or "دي أقرب المواعيد المتاحة:")
    else:
        lines.append(intro or "These are the nearest free times:")
    for index, slot in enumerate(slots, start=1):
        lines.append("%d. %s" % (index, when(slot, lang)))
    if lang == "ar":
        lines.append("\nرد برقم الميعاد اللي يناسبك.")
    else:
        lines.append("\nReply with the number that suits you.")
    return "\n".join(lines)


def slot_list_for_day(day, slots, lang):
    if lang == "ar":
        return slot_list(slots, lang, "مواعيد يوم %s الفاضية:" % day_ar(day))
    return slot_list(slots, lang, "Free times on %s:" % day_en(day))


def ask_name(lang):
    if lang == "ar":
        return "تمام. أكتبلي اسم حضرتك اللي أحطه في الحجز."
    return "Great. What name should I put on the appointment?"


def ask_name_again(lang):
    if lang == "ar":
        return "محتاج اسم حضرتك عشان أكتبه في الحجز، من فضلك."
    return "I need your name for the booking, please."


def confirm_booking(name, slot, lang):
    if lang == "ar":
        return ("أأكد الحجز؟\n\nالاسم: %s\nالميعاد: %s\nمع %s في %s\n\n"
                "رد بـ«تمام» للتأكيد، أو «لا» لو عايز تغيّر."
                % (name, when(slot, lang), config.DOCTOR_NAME_AR, config.CLINIC_NAME_AR))
    return ("Shall I confirm?\n\nName: %s\nTime: %s\nWith %s at %s\n\n"
            "Reply \"yes\" to confirm, or \"no\" to change it."
            % (name, when(slot, lang), config.DOCTOR_NAME_EN, config.CLINIC_NAME_EN))


def booked(appointment, slot, lang):
    if lang == "ar":
        return ("تم الحجز\n\nرقم الحجز: %s\nالاسم: %s\nالميعاد: %s\n\n"
                "هبعتلك تذكير قبل الميعاد بـ ٢٤ ساعة.\n"
                "لو محتاج تأجل أو تلغي، اكتب «تأجيل» أو «إلغاء»."
                % (appointment["id"], appointment["patient_name"], when(slot, lang)))
    return ("Booked\n\nBooking number: %s\nName: %s\nTime: %s\n\n"
            "I will send you a reminder 24 hours before.\n"
            "If you need to move or cancel it, write \"reschedule\" or \"cancel\"."
            % (appointment["id"], appointment["patient_name"], when(slot, lang)))


def reminder(appointment, slot, lang):
    if lang == "ar":
        return ("تذكير بموعدك في %s\n\n%s\nمع %s\nرقم الحجز: %s\n\n"
                "لو محتاج تأجل أو تلغي، رد علينا هنا."
                % (config.CLINIC_NAME_AR, when(slot, lang), config.DOCTOR_NAME_AR,
                   appointment["id"]))
    return ("Reminder for your appointment at %s\n\n%s\nWith %s\nBooking number: %s\n\n"
            "Reply here if you need to move or cancel it."
            % (config.CLINIC_NAME_EN, when(slot, lang), config.DOCTOR_NAME_EN,
               appointment["id"]))


def ask_cancel(appointment, slot, lang):
    if lang == "ar":
        return ("عندك ميعاد %s مع %s، رقم %s.\nأألغيه؟\n\n"
                "رد بـ«تمام» للإلغاء، أو «لا» لو هتحضر."
                % (when(slot, lang), config.DOCTOR_NAME_AR, appointment["id"]))
    return ("Your appointment is %s with %s, number %s.\nShall I cancel it?\n\n"
            "Reply \"yes\" to cancel, or \"no\" to keep it."
            % (when(slot, lang), config.DOCTOR_NAME_EN, appointment["id"]))


def cancelled(appointment, slot, lang):
    if lang == "ar":
        return ("تم إلغاء الميعاد %s اللي كان %s.\nلو عايز تحجز تاني في أي وقت، أنا هنا."
                % (appointment["id"], when(slot, lang)))
    return ("Appointment %s on %s is cancelled.\nYou can book again any time."
            % (appointment["id"], when(slot, lang)))


def rescheduled(appointment, slot, lang):
    if lang == "ar":
        return ("تم التأجيل\n\nرقم الحجز: %s\nالميعاد الجديد: %s\nمع %s"
                % (appointment["id"], when(slot, lang), config.DOCTOR_NAME_AR))
    return ("Moved\n\nBooking number: %s\nNew time: %s\nWith %s"
            % (appointment["id"], when(slot, lang), config.DOCTOR_NAME_EN))


def kept_appointment(lang):
    if lang == "ar":
        return "تمام، سيبنا الميعاد زي ما هو. نشوفك في العيادة."
    return "No problem, the appointment stays as it is. See you at the clinic."


def no_appointment(lang):
    if lang == "ar":
        return "مفيش عندي ميعاد محجوز برقمك ده. تحب أحجزلك واحد جديد؟"
    return "I cannot find a booked appointment for this number. Would you like to book one?"


def day_ar(day):
    return "%s %d %s" % (AR_DAYS[day.weekday()], day.day, AR_MONTHS[day.month - 1])


def day_en(day):
    return "%s %d %s" % (EN_DAYS[day.weekday()], day.day, EN_MONTHS[day.month - 1])


def no_slots_that_day(day, next_slots, lang):
    if lang == "ar":
        text = "مفيش مواعيد فاضية يوم %s." % day_ar(day)
        if next_slots:
            return text + "\n\n" + slot_list(next_slots, lang, "بس دي أقرب مواعيد عندنا:")
        return text
    text = "There are no free slots on %s." % day_en(day)
    if next_slots:
        return text + "\n\n" + slot_list(next_slots, lang, "These are the nearest free times:")
    return text


def booking_dropped(lang):
    if lang == "ar":
        return "تمام، مفيش حجز اتعمل. لو حبيت تحجز في أي وقت، اكتب «حجز»."
    return "No problem, nothing was booked. Write \"book\" whenever you want to."


def not_understood(lang):
    if lang == "ar":
        return ("معلش، مفهمتش قصدك. أقدر أساعدك في:\n"
                "• حجز ميعاد: اكتب «عايز أحجز»\n"
                "• تأجيل ميعاد: اكتب «تأجيل»\n"
                "• إلغاء ميعاد: اكتب «إلغاء»")
    return ("Sorry, I did not get that. I can help you with:\n"
            "• Book: write \"book\"\n"
            "• Move an appointment: write \"reschedule\"\n"
            "• Cancel: write \"cancel\"")


def thanks(lang):
    if lang == "ar":
        return "العفو، لو محتاج أي حاجة تانية أنا هنا."
    return "You are welcome. I am here if you need anything else."
