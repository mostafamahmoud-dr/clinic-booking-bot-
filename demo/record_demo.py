"""Record a real demo session.

This script starts the bot for real, sends a scripted patient conversation
through the same /webhook path the WhatsApp Cloud API uses, screenshots the
simulator after every message, and stitches the screenshots into demo.mp4.

Nothing here fakes a reply: every message on screen came out of the running
bot, and demo/appointments.csv is the file the bot wrote during the run.

    python3 demo/record_demo.py

Requires google-chrome and ffmpeg on the PATH (only for the screenshots and
the video; the bot itself needs neither).
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT, "demo")
SHOTS_DIR = os.path.join(DEMO_DIR, "screenshots")
DATA_DIR = os.path.join("/tmp", "clinic-demo-data")
PORT = 8123
BASE = "http://127.0.0.1:%d" % PORT

PATIENT_AR = "201000000001"
PATIENT_EN = "201000000002"

# key: a copy of that frame is kept under demo/screenshots/key-<key>.png, so
# the README and other pages can point at a stable file name
SCRIPT = [
    {"wa": PATIENT_AR, "name": "", "text": "السلام عليكم", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "عايز أحجز ميعاد يوم الخميس الصبح", "key": "slots"},
    {"wa": PATIENT_AR, "name": "", "text": "1", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "منى عادل", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "تمام", "key": "booked"},
    {"wa": "__reminder__", "name": "", "text": "", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "عايز أأجل الميعاد", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "2", "key": None},
    {"wa": "__reminder__", "name": "", "text": "", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "إلغاء", "key": None},
    {"wa": PATIENT_AR, "name": "", "text": "تمام", "key": None},
    {"wa": PATIENT_EN, "name": "Omar Khaled", "text": "Hi, do you have anything tomorrow morning?", "key": None},
    {"wa": PATIENT_EN, "name": "Omar Khaled", "text": "1", "key": "english"},
    {"wa": PATIENT_EN, "name": "Omar Khaled", "text": "yes", "key": None},
]


def http_json(path, payload=None):
    url = BASE + path
    if payload is None:
        with urllib.request.urlopen(url, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data,
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_server(timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            http_json("/health")
            return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("server did not start")


def shoot(url, path, size="520,900"):
    subprocess.run([
        "google-chrome", "--headless=new", "--disable-gpu", "--no-sandbox",
        "--hide-scrollbars", "--force-device-scale-factor=2",
        "--user-data-dir=/tmp/chrome-demo-profile",
        "--window-size=" + size, "--virtual-time-budget=4000",
        "--screenshot=" + path, url,
    ], check=True, capture_output=True)
    if not os.path.exists(path):
        raise RuntimeError("screenshot failed: " + path)


def wait_for_bot_message(wa_id, count_before, timeout=20, needle=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = http_json("/simulator/history?wa_id=" + wa_id)
        bot_messages = [entry for entry in history if entry["role"] == "bot"]
        if len(bot_messages) > count_before:
            if needle is None or needle in bot_messages[-1]["text"]:
                return bot_messages[-1]["text"]
        time.sleep(0.4)
    return None


def main():
    if os.path.exists(DATA_DIR):
        shutil.rmtree(DATA_DIR)
    os.makedirs(SHOTS_DIR, exist_ok=True)
    for name in os.listdir(SHOTS_DIR):
        os.remove(os.path.join(SHOTS_DIR, name))

    server = subprocess.Popen(
        [sys.executable, "-m", "app.server",
         "--port", str(PORT), "--data-dir", DATA_DIR,
         "--with-reminders", "--reminder-every", "6",
         # the demo compresses time: a very long lead means the reminder for a
         # future appointment is due immediately instead of a day later
         "--reminder-lead-minutes", "100000"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    transcript = []
    frames = []
    try:
        wait_for_server()

        def snap(wa_id, size="520,900"):
            path = os.path.join(SHOTS_DIR, "frame_%02d.png" % (len(frames) + 1))
            shoot(BASE + "/simulator?wa_id=" + wa_id, path, size=size)
            frames.append(path)
            return path

        snap(PATIENT_AR)

        for step in SCRIPT:
            if step["wa"] == "__reminder__":
                reminder = wait_for_bot_message(PATIENT_AR, 0, timeout=20, needle="تذكير")
                if reminder is None:
                    raise RuntimeError("no reminder arrived")
                time.sleep(1)
                snap(PATIENT_AR)
                transcript.append(("bot", PATIENT_AR, reminder))
                continue

            before = http_json("/simulator/history?wa_id=" + step["wa"])
            bot_before = len([e for e in before if e["role"] == "bot"])
            http_json("/simulator/send", {"wa_id": step["wa"], "text": step["text"], "name": step["name"]})
            reply = wait_for_bot_message(step["wa"], bot_before)
            if reply is None:
                raise RuntimeError("no reply to: " + step["text"])
            time.sleep(0.8)
            path = snap(step["wa"])
            if step["key"]:
                shutil.copy(path, os.path.join(SHOTS_DIR, "key-%s.png" % step["key"]))
            transcript.append(("patient", step["wa"], step["text"]))
            transcript.append(("bot", step["wa"], reply))
            print("ok  %-42s -> %s" % (step["text"][:40], reply.splitlines()[0][:50]))

        # a short window, so the spreadsheet shot holds only the table
        sheet_path = os.path.join(SHOTS_DIR, "key-sheet.png")
        shoot(BASE + "/simulator/sheet", sheet_path, size="1180,300")

        for name in ("appointments.csv", "events.csv"):
            source = os.path.join(DATA_DIR, name)
            if os.path.exists(source):
                shutil.copy(source, os.path.join(DEMO_DIR, name))

        with open(os.path.join(DEMO_DIR, "transcript.md"), "w", encoding="utf-8") as f:
            f.write("# Demo transcript\n\nRecorded by `demo/record_demo.py` against the running bot.\n\n")
            for role, wa_id, text in transcript:
                who = {"patient": "Patient", "bot": "Bot"}.get(role, role)
                f.write("**%s%s:**\n\n%s\n\n" % (who, " (%s)" % wa_id if wa_id else "", text))

        # drop frames that look exactly like the one before, so the video has no dead time
        keep = []
        previous = None
        for path in frames:
            digest = hash(open(path, "rb").read())
            if digest == previous:
                os.remove(path)
                continue
            previous = digest
            keep.append(path)

        # renumber, so the folder has no gaps
        for index, path in enumerate(keep, start=1):
            new_path = os.path.join(SHOTS_DIR, "frame_%02d.png" % index)
            if path != new_path:
                os.rename(path, new_path)
            keep[index - 1] = new_path

        concat_file = os.path.join("/tmp", "clinic-demo-frames.txt")
        with open(concat_file, "w", encoding="utf-8") as f:
            for path in keep:
                f.write("file '%s'\nduration 2\n" % path)
            f.write("file '%s'\n" % keep[-1])
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_file,
            "-vf", "scale=1040:-2:flags=lanczos,format=yuv420p",
            "-r", "30", os.path.join(DEMO_DIR, "demo.mp4"),
        ], check=True, capture_output=True)
        print("\n%d frames kept, %d transcript entries, demo.mp4 written" % (len(keep), len(transcript)))
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
