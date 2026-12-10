"""Send email through Brevo's HTTP API.

Render's free plan blocks outbound SMTP ports (25, 465, 587), so production
sends mail over HTTPS instead. Uses only the standard library.
"""

import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

API_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoEmailBackend(BaseEmailBackend):
    def __init__(self, *, api_key="", timeout=10, **kwargs):
        super().__init__(**kwargs)
        self.api_key = api_key
        self.timeout = timeout

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                self._post(self.payload(message))
            except (urllib.error.URLError, OSError, ValueError):
                if not self._fail_silently:
                    raise
                logger.exception("Brevo could not send the email %r", message.subject)
            else:
                sent += 1
        return sent

    def payload(self, message):
        name, address = parseaddr(message.from_email)
        data = {
            "sender": {"email": address, **({"name": name} if name else {})},
            "to": [{"email": parseaddr(to)[1]} for to in message.to],
            "subject": message.subject,
            "textContent": message.body,
        }
        for content, mimetype in getattr(message, "alternatives", []):
            if mimetype == "text/html":
                data["htmlContent"] = content
        if message.cc:
            data["cc"] = [{"email": parseaddr(cc)[1]} for cc in message.cc]
        if message.bcc:
            data["bcc"] = [{"email": parseaddr(bcc)[1]} for bcc in message.bcc]
        if message.reply_to:
            data["replyTo"] = {"email": parseaddr(message.reply_to[0])[1]}
        return data

    def _post(self, data):
        if not self.api_key:
            raise ValueError("BREVO_API_KEY is not set.")
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(data).encode(),
            headers={
                "api-key": self.api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            response.read()
