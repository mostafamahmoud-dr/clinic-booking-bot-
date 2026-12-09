"""Talking to WhatsApp.

Two directions:

  in   Meta posts a webhook, parse_webhook() turns it into plain messages
  out  Sender.send_text() posts to the WhatsApp Cloud API

Every outbound message is also appended to data/outbox.jsonl. That is the
local transcript the simulator reads, and it means the demo works with no
Meta account at all. With WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID set,
the same message is also sent for real through the Graph API.
"""

import json
import urllib.error
import urllib.request

import config


def parse_webhook(payload):
    """Cloud API webhook JSON -> a list of simple inbound messages."""
    inbound = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {}
            for contact in value.get("contacts", []):
                names[contact.get("wa_id", "")] = contact.get("profile", {}).get("name", "")
            for message in value.get("messages", []):
                if message.get("type") != "text":
                    continue  # images, audio and stickers are not handled yet
                wa_id = message.get("from", "")
                inbound.append({
                    "wa_id": wa_id,
                    "name": names.get(wa_id, ""),
                    "text": message.get("text", {}).get("body", ""),
                    "message_id": message.get("id", ""),
                    "timestamp": message.get("timestamp", ""),
                })
    return inbound


def build_webhook_payload(wa_id, text, name="", message_id=None, timestamp=None):
    """Build the exact JSON shape Meta posts, for the simulator and the tests."""
    import time
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "SIMULATED_WABA",
            "changes": [{
                "field": "messages",
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {
                        "display_phone_number": "201000000000",
                        "phone_number_id": config.WHATSAPP_PHONE_NUMBER_ID or "SIMULATED_PHONE_ID",
                    },
                    "contacts": [{
                        "profile": {"name": name or ""},
                        "wa_id": wa_id,
                    }],
                    "messages": [{
                        "from": wa_id,
                        "id": message_id or ("wamid.sim.%d" % int(time.time() * 1000)),
                        "timestamp": timestamp or str(int(time.time())),
                        "type": "text",
                        "text": {"body": text},
                    }],
                },
            }],
        }],
    }


class Sender:
    def __init__(self, store):
        self.store = store
        self.token = config.WHATSAPP_TOKEN
        self.phone_number_id = config.WHATSAPP_PHONE_NUMBER_ID

    @property
    def live(self):
        return bool(self.token and self.phone_number_id)

    def send_text(self, wa_id, body):
        """Send one message. Always recorded locally; posted to Meta when configured."""
        self.store.append_outbox(wa_id, body)
        if self.live:
            self._post_to_graph(wa_id, body)
        return body

    def _post_to_graph(self, wa_id, body):
        url = "https://graph.facebook.com/%s/%s/messages" % (
            config.GRAPH_API_VERSION, self.phone_number_id)
        payload = json.dumps({
            "messaging_product": "whatsapp",
            "to": wa_id,
            "type": "text",
            "text": {"body": body},
        }).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": "Bearer %s" % self.token,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            self.store.log_event("send_failed", wa_id, "%s %s" % (error.code, detail[:300]))
            raise
