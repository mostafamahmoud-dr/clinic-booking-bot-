"""Vercel entry point.

Vercel's Python runtime imports this module and calls `handler`, a
BaseHTTPRequestHandler subclass, for every request routed here. Everything
below the handler is the same code the local server runs, so /webhook and the
simulator page behave the same way.

Two things are different on Vercel, and the README says so plainly:

  * the filesystem is read-only apart from /tmp, so the store writes there;
  * /tmp belongs to one instance and is thrown away when that instance is
    recycled, so two requests can see different data.

Read "Deploying on Vercel" in the README before treating this as production.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Vercel's only writable path. Set CLINIC_DATA_DIR yourself to point the store
# somewhere shared instead, once the store can reach it.
os.environ.setdefault("CLINIC_DATA_DIR", "/tmp/clinic-data")

from app.server import ClinicApp, Handler  # noqa: E402

app = ClinicApp()
Handler.app = app
handler = Handler
