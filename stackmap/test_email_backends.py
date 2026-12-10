"""The Brevo backend turns Django email messages into Brevo API calls."""

import json
import urllib.error
from unittest import mock

from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase

from stackmap.email_backends import API_URL, BrevoEmailBackend


def message():
    msg = EmailMultiAlternatives(
        "Reset your STACKMAP password", "Plain text body",
        "STACKMAP <sender@example.com>", ["Sam Student <sam@example.com>"],
    )
    msg.attach_alternative("<p>HTML body</p>", "text/html")
    return msg


class BrevoEmailBackendTests(SimpleTestCase):
    @mock.patch("stackmap.email_backends.urllib.request.urlopen")
    def test_posts_the_message_to_brevo(self, urlopen):
        sent = BrevoEmailBackend(api_key="secret-key").send_messages([message()])

        self.assertEqual(sent, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, API_URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Api-key"), "secret-key")
        self.assertEqual(json.loads(request.data), {
            "sender": {"email": "sender@example.com", "name": "STACKMAP"},
            "to": [{"email": "sam@example.com"}],
            "subject": "Reset your STACKMAP password",
            "textContent": "Plain text body",
            "htmlContent": "<p>HTML body</p>",
        })

    def test_missing_api_key_is_an_error(self):
        with self.assertRaisesMessage(ValueError, "BREVO_API_KEY"):
            BrevoEmailBackend(api_key="").send_messages([message()])

    @mock.patch("stackmap.email_backends.urllib.request.urlopen",
                side_effect=urllib.error.URLError("unreachable"))
    def test_network_errors_raise_unless_fail_silently(self, urlopen):
        with self.assertRaises(urllib.error.URLError):
            BrevoEmailBackend(api_key="k").send_messages([message()])
        with self.assertLogs("stackmap.email_backends", "ERROR"):
            self.assertEqual(BrevoEmailBackend(api_key="k", fail_silently=True).send_messages([message()]), 0)
