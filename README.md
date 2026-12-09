# WhatsApp appointment booking bot for a small clinic

A patient messages the clinic on WhatsApp, the bot understands the request in
Egyptian Arabic or English, offers free slots, books one, writes it to a
spreadsheet, and sends a reminder before the appointment. Patients can move or
cancel an appointment in the same chat. Every message and every change is
logged.

Built as a portfolio project. It runs end to end on a laptop with no accounts
and no paid services.

This is an AI-assisted prototype: I built it with Claude as a pair, reviewing
each part. The demo runs on a simulated WhatsApp, not a real number, so real
WhatsApp sending was not exercised. The 22 tests run locally.

![the bot booking an appointment](demo/screenshots/key-booked.png)

## What it does

```
patient: عايز أحجز ميعاد يوم الخميس الصبح
bot:     دي أقرب المواعيد المتاحة:
         1. الخميس 10 ديسمبر، 10:00 ص
         2. الخميس 10 ديسمبر، 10:30 ص
         ...
patient: 1
bot:     تمام. أكتبلي اسم حضرتك اللي أحطه في الحجز.
patient: منى عادل
bot:     أأكد الحجز؟ الاسم: منى عادل، الميعاد: الخميس 10 ديسمبر، 10:00 ص
patient: تمام
bot:     تم الحجز ✅ رقم الحجز: A1B2C3 ...
```

- **book**: shows real free slots from the clinic's opening hours, minus the
  lunch break, minus anything already booked, minus anything less than two
  hours away
- **reminder**: a background loop sends a message before the appointment
- **reschedule**: offers the free slots again and updates the same row
- **cancel**: asks for a yes first, then marks the row cancelled and the slot
  goes back on sale
- **log**: `data/events.csv` records every message in, every message out, and
  every change, with a timestamp

## Run it

Python 3.9 or newer. No packages to install.

```bash
python3 -m app.server --with-reminders
```

Then open <http://127.0.0.1:8000/simulator> and type to it like a patient.
<http://127.0.0.1:8000/simulator/sheet> shows the spreadsheet it is writing.

Run the tests (22 of them):

```bash
python3 -m unittest discover -s tests -v
```

Record a demo (needs `google-chrome` and `ffmpeg`; the bot itself needs
neither):

```bash
python3 demo/record_demo.py
```

That writes `demo/transcript.md`, `demo/screenshots/*.png`, `demo/demo.mp4`,
and copies the `appointments.csv` the run produced.

## How it fits together

```
WhatsApp Cloud API ──POST /webhook──► app/server.py
                                          │  parse the payload   app/whatsapp.py
                                          ▼
                                    app/conversation.py   (state machine per patient)
                                     │        │        │
                        app/nlu.py   │        │        └── app/messages.py  (what to say)
                     (Arabic/English │        └─────────── app/availability.py (free slots)
                      text -> intent)▼
                                    app/store.py ──► data/appointments.csv
                                                     data/conversations.json
                                                     data/events.csv
                                                     data/outbox.jsonl
```

The state machine is the centre of it. Each patient has one of six states
(`idle`, `picking_slot`, `picking_new_slot`, `asking_name`, `confirming`,
`confirming_cancel`), saved in `data/conversations.json`, so a restart in the
middle of a conversation does not lose the thread.

| file | what it is |
| --- | --- |
| `config.py` | clinic name, opening hours, slot length, reminder lead time, WhatsApp credentials |
| `app/server.py` | the webhook, the simulator, and the reminder loop |
| `app/whatsapp.py` | turns a Cloud API webhook into plain messages, and sends replies back |
| `app/conversation.py` | the state machine: what happens for each message |
| `app/nlu.py` | pulls the intent, the day and the time out of Arabic and English text |
| `app/availability.py` | builds the slots and removes the taken ones |
| `app/messages.py` | every sentence the bot says, in both languages |
| `app/store.py` | CSV and JSON files, no database to install |
| `app/simulator.html` | the phone-shaped page used for local testing |
| `tests/test_booking.py` | 18 tests over the language parsing and the whole booking flow |
| `tests/test_serverless.py` | 4 tests that drive `api/index.py` the way Vercel calls it |
| `api/index.py` | the Vercel entry point: the same handler, on `/tmp` |
| `api/reminders.py` | the cron target for one reminder pass |
| `vercel.json` | routes, bundled files and the hourly cron |

## Connecting a real WhatsApp number

1. Create a WhatsApp Business app in Meta's developer console and get a test
   number and a permanent token.
2. Set the environment variables and start the server:

```bash
export WHATSAPP_TOKEN=...            # permanent token
export WHATSAPP_PHONE_NUMBER_ID=...  # the phone number id, not the number
export WHATSAPP_VERIFY_TOKEN=...     # any string, must match the console
python3 -m app.server --with-reminders
```

3. Point the webhook in the console at `https://<your-host>/webhook` and type
   the same verify token. Meta calls `GET /webhook` once to check it, then
   posts every message to `POST /webhook`.

With those variables set, `app/whatsapp.py` posts each reply to
`https://graph.facebook.com/v21.0/<phone-number-id>/messages`. Without them it
writes the reply to `data/outbox.jsonl` instead, which is what the simulator
reads. The decision is one `if` in `Sender.send_text`.

## What is real and what is simulated

This matters for anyone reviewing the project, so plainly:

- **Real**: the webhook parsing, the Cloud API payload shape, the whole
  conversation logic, the slot maths, the CSV writes, the event log, the
  reminder loop, the tests.
- **Real, but not exercised here**: the Graph API send call. It is written and
  is what runs when the token is set, but this demo has no Meta number, so the
  messages in the recording went to `data/outbox.jsonl` and the simulator.
- **Simulated**: the WhatsApp app itself. The simulator page is a local web
  page shaped like a chat; each message it sends is wrapped in the exact JSON
  body Meta posts, and handed to the same `handle_webhook` function, so the
  path is identical from that point on. The page says so at the bottom.
- **Compressed for the demo**: `demo/record_demo.py` starts the server with a
  long reminder lead so the reminder appears seconds after booking instead of
  a day later. In real use it is 24 hours (`REMINDER_LEAD_MINUTES`).
- **Test data**: the patients in the demo are made up (`201000000001`,
  "منى عادل"). No real patient data is in the repository.

## Deploying on Vercel

The repository is shaped to import into Vercel: `api/index.py` is the entry
point for the webhook and the simulator, `api/reminders.py` is a cron target,
and `vercel.json` carries the routes, the bundled `app/` directory and the
schedule.

What works there: the webhook, the whole booking flow, the simulator page and
the spreadsheet view, all served by `api/index.py`.

What does not, and why:

- Vercel's filesystem is read-only apart from `/tmp`, and `/tmp` belongs to one
  instance and is thrown away when that instance recycles. So the entry point
  sets `CLINIC_DATA_DIR=/tmp/clinic-data`: a booking survives while that
  instance stays warm, and a cold start, or a second instance, sees an empty
  clinic. Two patients in a row can see different data.
- The reminder loop cannot run inside a serverless function. `vercel.json`
  schedules `api/reminders.py` hourly, but that function runs in its own
  instance with its own `/tmp`, so it cannot see the bookings the webhook
  wrote. The cron is wired up, not useful.
- A real deployment needs a shared store: Postgres (Vercel Postgres, Neon,
  Supabase) or KV/Redis, plus the same cron. `app/store.py` is the only file
  that would change; the rest of the code calls five methods on it
  (`list_appointments`, `book`, `reschedule`, `cancel`, `mark_reminder_sent`)
  and two for conversation state.

Tested locally in that shape, not on Vercel:

```bash
python3 -m unittest tests.test_serverless -v
```

That imports `api/index.py` the way Vercel does, serves the handler over HTTP,
and books an appointment through `/webhook`. I have not deployed it, so nothing
here says the deployment works.

## Known limits, and what I would change if I rebuilt it

1. **Reminders need a template message.** WhatsApp only allows free-form
   messages within 24 hours of the patient's last message. A reminder sent the
   day before the appointment is outside that window, so it has to be a
   pre-approved template. This code sends plain text, which is fine for the
   demo and would be rejected by Meta in production. Fix: create a template
   with the date and time as variables and send `type: "template"`.
2. **The CSV is fine for one clinic, not for two receptionists at once.** Two
   processes writing the same file would race. Fix: SQLite (still one file, no
   server) with a unique constraint on the slot, or Postgres.
3. **The language rules are hand-written.** They cover the ways patients
   actually phrase a booking, and they never invent a slot, but a message like
   "ممكن يوم تلات بعد الضهر؟" only works if the words are in the lists. Fix:
   keep the rules for the numeric and confirmation steps, and put a small
   language model in front of them to map free text onto the same intents.
4. **No retry if Meta is down.** The webhook answers 200 immediately and
   sends inline. Fix: push the reply onto a queue and let a worker send it with
   retries, so a slow Graph API call never makes Meta retry the whole message.
5. **One doctor, one room.** Multi-doctor support means slots become
   (doctor, time) pairs and the sheet gets a doctor column.

## Privacy

Patient names, phone numbers and appointment times are personal data. This
project keeps them in plain files on the machine it runs on, with no
encryption. Anything real would need a database with access control, and a
retention rule for how long a clinic keeps a patient's history.
