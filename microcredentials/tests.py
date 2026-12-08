import datetime
import shutil
import tempfile
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from accounts.models import User
from catalog.models import CredentialIssuer

from .models import CredentialOutcome, Microcredential

PASSWORD = "Str0ng-Passphrase!"
PDF = b"%PDF-1.4\n%sample evidence\n"


def make_user(username, role=User.Role.STUDENT):
    return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role)


class MicrocredentialTestCase(TestCase):
    def setUp(self):
        storage_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, storage_dir, ignore_errors=True)
        self.storage = FileSystemStorage(location=storage_dir)
        patcher = mock.patch.object(Microcredential._meta.get_field("evidence"), "storage", self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.issuer = CredentialIssuer.objects.create(name="Cisco Networking Academy", issuer_type="INDUSTRY")
        self.student = make_user("stu")
        self.other_student = make_user("other")
        self.evaluator = make_user("eva", User.Role.EVALUATOR)
        self.admin = make_user("adm", User.Role.ADMIN)

    def evidence(self, name="certificate.pdf", content=PDF):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def form_data(self, outcomes=("Configure VLANs", "Explain the OSI model"), **overrides):
        data = {
            "title": "CCNA: Introduction to Networks",
            "issuer": self.issuer.pk,
            "credential_number": "CISCO-123",
            "completion_date": "2026-05-20",
            "expiry_date": "",
            "learning_hours": "70",
            "verification_url": "https://www.credly.com/badges/abc",
            "description": "",
            "outcomes-TOTAL_FORMS": str(len(outcomes)),
            "outcomes-INITIAL_FORMS": "0",
            "outcomes-MIN_NUM_FORMS": "1",
            "outcomes-MAX_NUM_FORMS": "20",
        }
        for i, text in enumerate(outcomes):
            data[f"outcomes-{i}-description"] = text
        data.update(overrides)
        return data

    def make_credential(self, student=None, title="CCNA"):
        credential = Microcredential.objects.create(
            student=student or self.student, issuer=self.issuer, title=title,
            completion_date=datetime.date(2026, 5, 20),
            evidence=self.evidence(),
        )
        CredentialOutcome.objects.create(microcredential=credential, description="Configure VLANs")
        return credential


class CreateAndValidateTests(MicrocredentialTestCase):
    url = reverse("microcredentials:create")

    def test_student_registers_credential_with_outcomes_and_evidence(self):
        self.client.force_login(self.student)
        response = self.client.post(self.url, {**self.form_data(), "evidence": self.evidence()}, follow=True)
        credential = Microcredential.objects.get()
        self.assertRedirects(response, credential.get_absolute_url())
        self.assertContains(response, "was registered")
        self.assertEqual(credential.student, self.student)
        self.assertEqual(credential.outcomes.count(), 2)
        self.assertTrue(self.storage.exists(credential.evidence.name))

    def test_required_fields_and_outcome_minimum(self):
        self.client.force_login(self.student)
        data = self.form_data(outcomes=("",), title="", issuer="", completion_date="")
        response = self.client.post(self.url, data)
        form, formset = response.context["form"], response.context["formset"]
        self.assertEqual({"title", "issuer", "completion_date", "evidence"} - set(form.errors), set())
        self.assertIn("Add at least one learning outcome.", formset.non_form_errors())
        self.assertContains(response, "Please correct the errors below.")
        self.assertFalse(Microcredential.objects.exists())

    def test_date_rules(self):
        self.client.force_login(self.student)
        future = (timezone.localdate() + datetime.timedelta(days=3)).isoformat()
        response = self.client.post(self.url, {**self.form_data(completion_date=future), "evidence": self.evidence()})
        self.assertIn("completion_date", response.context["form"].errors)

        response = self.client.post(
            self.url, {**self.form_data(expiry_date="2026-01-01"), "evidence": self.evidence()}
        )
        self.assertIn("expiry_date", response.context["form"].errors)

    def test_evidence_type_and_size(self):
        self.client.force_login(self.student)
        response = self.client.post(self.url, {**self.form_data(), "evidence": self.evidence("virus.exe")})
        self.assertIn("evidence", response.context["form"].errors)

        big = self.evidence(content=b"0" * (5 * 1024 * 1024 + 1))
        response = self.client.post(self.url, {**self.form_data(), "evidence": big})
        self.assertIn("5 MB", str(response.context["form"].errors["evidence"]))

    def test_bad_formats(self):
        self.client.force_login(self.student)
        data = {**self.form_data(learning_hours="abc", verification_url="not-a-url"), "evidence": self.evidence()}
        errors = self.client.post(self.url, data).context["form"].errors
        self.assertIn("learning_hours", errors)
        self.assertIn("verification_url", errors)

    def test_inactive_issuer_cannot_be_chosen(self):
        self.issuer.is_active = False
        self.issuer.save()
        self.client.force_login(self.student)
        response = self.client.post(self.url, {**self.form_data(), "evidence": self.evidence()})
        self.assertIn("issuer", response.context["form"].errors)

    def test_only_students_can_register(self):
        for user in (self.evaluator, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)


class OwnershipTests(MicrocredentialTestCase):
    def setUp(self):
        super().setUp()
        self.credential = self.make_credential()

    def test_logged_out_redirects_to_login(self):
        for name in ("list", "create"):
            url = reverse(f"microcredentials:{name}")
            self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")
        url = reverse("microcredentials:evidence", args=[self.credential.pk])
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_students_only_see_their_own(self):
        self.make_credential(student=self.other_student, title="Someone else's badge")
        self.client.force_login(self.student)
        response = self.client.get(reverse("microcredentials:list"))
        self.assertContains(response, "CCNA")
        self.assertNotContains(response, "Someone else")

        self.client.force_login(self.other_student)
        for name in ("detail", "evidence"):
            url = reverse(f"microcredentials:{name}", args=[self.credential.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        for name in ("update", "delete"):
            url = reverse(f"microcredentials:{name}", args=[self.credential.pk])
            # 404, not 403: another student's record looks the same as a missing one.
            self.assertEqual(self.client.get(url).status_code, 404, name)
            self.assertEqual(self.client.post(url).status_code, 404, name)
        self.assertTrue(Microcredential.objects.filter(pk=self.credential.pk).exists())

    def test_evaluators_and_admins_can_view_all_but_not_edit(self):
        for user in (self.evaluator, self.admin):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse("microcredentials:list"), {"q": "stu"}), "CCNA")
            self.assertEqual(self.client.get(self.credential.get_absolute_url()).status_code, 200)
            response = self.client.get(reverse("microcredentials:evidence", args=[self.credential.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), PDF)
            self.assertEqual(
                self.client.get(reverse("microcredentials:update", args=[self.credential.pk])).status_code, 403
            )

    def test_owner_downloads_evidence(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("microcredentials:evidence", args=[self.credential.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("certificate", response["Content-Disposition"])


class UpdateDeleteTests(MicrocredentialTestCase):
    def setUp(self):
        super().setUp()
        self.credential = self.make_credential()
        self.client.force_login(self.student)

    def test_update_details_and_outcomes(self):
        outcome = self.credential.outcomes.get()
        data = self.form_data(outcomes=(), title="CCNA ITN")
        data.update({
            "outcomes-TOTAL_FORMS": "2", "outcomes-INITIAL_FORMS": "1",
            "outcomes-0-id": outcome.pk, "outcomes-0-description": "Configure VLANs and trunks",
            "outcomes-1-description": "Subnet IPv4 networks",
        })
        response = self.client.post(reverse("microcredentials:update", args=[self.credential.pk]), data, follow=True)
        self.assertContains(response, "was updated")
        self.credential.refresh_from_db()
        self.assertEqual(self.credential.title, "CCNA ITN")
        self.assertEqual(
            list(self.credential.outcomes.values_list("description", flat=True)),
            ["Configure VLANs and trunks", "Subnet IPv4 networks"],
        )

    def test_cannot_delete_every_outcome(self):
        outcome = self.credential.outcomes.get()
        data = self.form_data(outcomes=())
        data.update({
            "outcomes-TOTAL_FORMS": "1", "outcomes-INITIAL_FORMS": "1",
            "outcomes-0-id": outcome.pk, "outcomes-0-description": outcome.description, "outcomes-0-DELETE": "on",
        })
        response = self.client.post(reverse("microcredentials:update", args=[self.credential.pk]), data)
        self.assertTrue(response.context["formset"].non_form_errors())
        self.assertTrue(self.credential.outcomes.exists())

    def test_delete_removes_record_and_file(self):
        name = self.credential.evidence.name
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("microcredentials:delete", args=[self.credential.pk]), follow=True)
        self.assertRedirects(response, reverse("microcredentials:list"))
        self.assertContains(response, "was deleted")
        self.assertFalse(Microcredential.objects.exists())
        self.assertFalse(CredentialOutcome.objects.exists())
        self.assertFalse(self.storage.exists(name))

    def update_data(self, **overrides):
        outcome = self.credential.outcomes.get()
        data = self.form_data(outcomes=())
        data.update({
            "outcomes-TOTAL_FORMS": "1", "outcomes-INITIAL_FORMS": "1",
            "outcomes-0-id": outcome.pk, "outcomes-0-description": outcome.description,
        })
        data.update(overrides)
        return data

    def test_replacing_evidence_deletes_old_file(self):
        old_name = self.credential.evidence.name
        url = reverse("microcredentials:update", args=[self.credential.pk])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, self.update_data(evidence=self.evidence("renewed.pdf")))
        self.assertEqual(response.status_code, 302)
        self.credential.refresh_from_db()
        self.assertNotEqual(self.credential.evidence.name, old_name)
        self.assertTrue(self.storage.exists(self.credential.evidence.name))
        self.assertFalse(self.storage.exists(old_name))

    def test_invalid_update_keeps_existing_file(self):
        old_name = self.credential.evidence.name
        url = reverse("microcredentials:update", args=[self.credential.pk])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, self.update_data(title="", evidence=self.evidence("renewed.pdf")))
        self.assertEqual(response.status_code, 200)
        self.credential.refresh_from_db()
        self.assertEqual(self.credential.evidence.name, old_name)
        self.assertTrue(self.storage.exists(old_name))

    def test_deleting_student_account_removes_evidence(self):
        name = self.credential.evidence.name
        with self.captureOnCommitCallbacks(execute=True):
            self.student.delete()
        self.assertFalse(self.storage.exists(name))

    def test_student_dashboard_counts_credentials(self):
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertEqual(response.context["credential_count"], 1)


class InputHardeningTests(MicrocredentialTestCase):
    url = reverse_lazy("microcredentials:create")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)

    def test_renamed_file_with_wrong_content_is_rejected(self):
        fake = self.evidence("certificate.pdf", content=b"MZ\x90\x00 not really a pdf")
        response = self.client.post(self.url, {**self.form_data(), "evidence": fake})
        self.assertIn("does not match", str(response.context["form"].errors["evidence"]))
        self.assertFalse(Microcredential.objects.exists())

    def test_real_png_is_accepted(self):
        png = SimpleUploadedFile("badge.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, content_type="image/png")
        response = self.client.post(self.url, {**self.form_data(), "evidence": png})
        self.assertEqual(response.status_code, 302)

    def test_duplicate_outcomes_are_rejected(self):
        data = self.form_data(outcomes=("Configure VLANs", "  configure   vlans "))
        response = self.client.post(self.url, {**data, "evidence": self.evidence()})
        self.assertEqual(response.status_code, 200)
        self.assertIn("more than once", str(response.context["formset"].errors))
        self.assertFalse(Microcredential.objects.exists())

    def test_overlong_text_is_rejected(self):
        data = self.form_data(description="x" * 2001, outcomes=("y" * 501,))
        response = self.client.post(self.url, {**data, "evidence": self.evidence()})
        self.assertIn("description", response.context["form"].errors)
        self.assertIn("description", response.context["formset"].forms[0].errors)
        self.assertFalse(Microcredential.objects.exists())

    def test_database_rejects_impossible_dates_and_hours(self):
        bad = [
            {"expiry_date": datetime.date(2026, 1, 1)},  # before the 2026-05-20 completion date
            {"learning_hours": 0},
            {"learning_hours": 2001},
        ]
        for fields in bad:
            with self.subTest(**fields), self.assertRaises(IntegrityError), transaction.atomic():
                Microcredential.objects.create(
                    student=self.student, issuer=self.issuer, title="x",
                    completion_date=datetime.date(2026, 5, 20), evidence="evidence/x.pdf", **fields,
                )
