"""Forgotten password: request a link by email, set a new password, log in."""

import re

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

OLD, NEW = "Old-Passphrase-123", "New-Passphrase-456"


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "sam", "sam@example.com", OLD, first_name="Sam", role=User.Role.STUDENT
        )

    def request_link(self, email="sam@example.com"):
        return self.client.post(reverse("accounts:password_reset"), {"email": email})

    def link_from_email(self):
        return re.search(r"https?://testserver(/reset/\S+/)", mail.outbox[0].body).group(1)

    def test_login_page_links_to_reset(self):
        self.assertContains(self.client.get(reverse("accounts:login")), reverse("accounts:password_reset"))

    def test_known_email_gets_a_link(self):
        response = self.request_link("SAM@example.com")  # case does not matter

        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["sam@example.com"])
        self.assertEqual(email.subject, "Reset your STACKMAP password")
        self.assertIn("Hello Sam", email.body)
        self.assertIn("/reset/", email.body)
        self.assertIn("/reset/", email.alternatives[0][0])

    def test_unknown_and_inactive_accounts_get_the_same_page_and_no_email(self):
        inactive = User.objects.create_user("gone", "gone@example.com", OLD, is_active=False)
        for email in ("nobody@example.com", inactive.email):
            with self.subTest(email=email):
                self.assertRedirects(self.request_link(email), reverse("accounts:password_reset_done"))
        self.assertEqual(mail.outbox, [])

    def test_invalid_email_shows_an_error(self):
        response = self.request_link("not-an-email")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid email address")

    def test_full_reset_flow(self):
        self.request_link()
        link = self.link_from_email()

        # Django swaps the token in the URL for one kept in the session, then shows the form.
        response = self.client.get(link, follow=True)
        self.assertContains(response, "Choose a new password")
        form_url = response.redirect_chain[-1][0]

        response = self.client.post(form_url, {"new_password1": NEW, "new_password2": NEW})
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))

        self.assertTrue(self.client.login(username="sam", password=NEW))
        self.client.logout()
        self.assertFalse(self.client.login(username="sam", password=OLD))

        # The link works only once.
        self.assertContains(self.client.get(link, follow=True), "This link no longer works")

    def test_weak_or_mismatched_passwords_are_rejected(self):
        self.request_link()
        form_url = self.client.get(self.link_from_email(), follow=True).redirect_chain[-1][0]
        for new1, new2 in (("12345678", "12345678"), (NEW, NEW + "x")):
            with self.subTest(new1=new1, new2=new2):
                response = self.client.post(form_url, {"new_password1": new1, "new_password2": new2})
                self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_tampered_link_is_refused(self):
        self.request_link()
        bad = self.link_from_email().rstrip("/")[:-3] + "xyz/"
        self.assertContains(self.client.get(bad, follow=True), "This link no longer works")
