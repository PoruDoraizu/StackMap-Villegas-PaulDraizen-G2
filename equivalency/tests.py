import datetime
import shutil
import tempfile
from unittest import mock

from django import forms
from django.core.files.storage import FileSystemStorage
from django.db import IntegrityError, transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from catalog.models import Course, CourseOutcome, CredentialIssuer, Program
from microcredentials.models import CredentialOutcome, Microcredential

from .forms import OutcomeMappingForm
from .models import EquivalencyRequest, OutcomeMapping, RequestActivity

PASSWORD = "Str0ng-Passphrase!"
JUSTIFICATION = "The CCNA ITN course covers the same networking fundamentals as IT 221."
Status = EquivalencyRequest.Status
Action = RequestActivity.Action


def status_fields(status):
    """The timestamps and remarks a request must carry to be in ``status`` (see the model's constraints)."""
    now = timezone.now()
    fields = {"status": status}
    if status != Status.SUBMITTED:
        fields["review_started_at"] = now
    if status in (Status.APPROVED, Status.DENIED):
        fields.update(decided_at=now, decision_remarks="Decided in test setup.")
    return fields


def make_user(username, role=User.Role.STUDENT, **extra):
    return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role, **extra)


class EquivalencyTestCase(TestCase):
    def setUp(self):
        storage_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, storage_dir, ignore_errors=True)
        patcher = mock.patch.object(
            Microcredential._meta.get_field("evidence"), "storage", FileSystemStorage(location=storage_dir)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.program = Program.objects.create(code="BSIT", name="BS Information Technology")
        self.course = Course.objects.create(program=self.program, code="IT 221", title="Networking 1")
        self.clo1 = CourseOutcome.objects.create(course=self.course, code="CLO1", description="Explain the OSI model")
        self.clo2 = CourseOutcome.objects.create(course=self.course, code="CLO2", description="Subnet IPv4 networks")
        self.other_course = Course.objects.create(program=self.program, code="IT 314", title="Cloud Computing")
        CourseOutcome.objects.create(course=self.other_course, code="CLO1", description="Describe IaaS")
        self.issuer = CredentialIssuer.objects.create(name="Cisco Networking Academy", issuer_type="INDUSTRY")

        self.student = make_user("stu", first_name="Sam", last_name="Santos")
        self.other_student = make_user("other", first_name="Olga", last_name="Ortiz")
        self.evaluator = make_user("eva", User.Role.EVALUATOR, first_name="Evan")
        self.evaluator2 = make_user("eva2", User.Role.EVALUATOR)
        self.admin = make_user("adm", User.Role.ADMIN)

        self.credential = self.make_credential(self.student)
        self.cred_out1, self.cred_out2 = self.credential.outcomes.all()

    def make_credential(self, student, title="CCNA: Introduction to Networks", **extra):
        credential = Microcredential.objects.create(
            student=student, issuer=self.issuer, title=title,
            completion_date=datetime.date(2026, 5, 20),
            evidence=SimpleUploadedFile("cert.pdf", b"%PDF-1.4", content_type="application/pdf"),
            **extra,
        )
        CredentialOutcome.objects.create(microcredential=credential, description="Describe the OSI layers")
        CredentialOutcome.objects.create(microcredential=credential, description="Design IPv4 subnets")
        return credential

    def submit(self, **overrides):
        data = {"microcredential": self.credential.pk, "course": self.course.pk, "justification": JUSTIFICATION}
        data.update(overrides)
        self.client.force_login(self.student)
        return self.client.post(reverse("equivalency:create"), data, follow=True)

    def make_request(self, status=Status.SUBMITTED, evaluator=None):
        return EquivalencyRequest.objects.create(
            student=self.student, microcredential=self.credential, course=self.course,
            justification=JUSTIFICATION, evaluator=evaluator, **status_fields(status),
        )


class SubmitRequestTests(EquivalencyTestCase):
    def test_student_submits_request(self):
        response = self.submit()
        req = EquivalencyRequest.objects.get()
        self.assertRedirects(response, req.get_absolute_url())
        self.assertContains(response, f"Request {req.reference} was submitted")
        self.assertEqual(req.student, self.student)
        self.assertEqual(req.status, Status.SUBMITTED)
        self.assertEqual(req.activities.get().action, Action.SUBMITTED)

    def test_required_fields_and_short_justification(self):
        response = self.submit(microcredential="", course="", justification="too short")
        errors = response.context["form"].errors
        self.assertEqual(set(errors), {"microcredential", "course", "justification"})
        self.assertContains(response, "Please correct the errors below.")

    def test_cannot_use_another_students_credential(self):
        theirs = self.make_credential(self.other_student)
        response = self.submit(microcredential=theirs.pk)
        self.assertIn("microcredential", response.context["form"].errors)
        self.assertFalse(EquivalencyRequest.objects.exists())

    def test_course_must_be_open_and_have_outcomes(self):
        closed = Course.objects.create(program=self.program, code="IT 999", title="Closed", accepts_equivalency=False)
        CourseOutcome.objects.create(course=closed, code="CLO1", description="x")
        no_outcomes = Course.objects.create(program=self.program, code="IT 998", title="No outcomes")
        for course in (closed, no_outcomes):
            response = self.submit(course=course.pk)
            self.assertIn("course", response.context["form"].errors, course.code)

    def test_expired_credential_rejected(self):
        self.credential.expiry_date = datetime.date(2026, 6, 1)
        self.credential.completion_date = datetime.date(2024, 1, 1)
        self.credential.save()
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2026, 12, 9)):
            response = self.submit()
        self.assertIn("microcredential", response.context["form"].errors)

    def test_one_active_request_per_course(self):
        self.make_request()
        response = self.submit()
        self.assertIn("course", response.context["form"].errors)
        self.assertEqual(EquivalencyRequest.objects.count(), 1)

    def test_can_resubmit_after_denial(self):
        self.make_request(status=Status.DENIED)
        self.submit()
        self.assertEqual(EquivalencyRequest.objects.filter(status=Status.SUBMITTED).count(), 1)

    def test_only_students_can_submit(self):
        for user in (self.evaluator, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("equivalency:create")).status_code, 403)

    def test_prefills_own_credential_from_query_string(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("equivalency:create"), {"microcredential": self.credential.pk})
        self.assertEqual(response.context["form"].initial["microcredential"], str(self.credential.pk))


class StudentOwnershipTests(EquivalencyTestCase):
    def setUp(self):
        super().setUp()
        self.req = self.make_request()

    def test_logged_out_users_redirected(self):
        for url in (reverse("equivalency:list"), reverse("equivalency:create"), self.req.get_absolute_url()):
            self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_student_edits_and_deletes_while_submitted(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("equivalency:update", args=[self.req.pk]), {
            "microcredential": self.credential.pk, "course": self.other_course.pk, "justification": JUSTIFICATION,
        }, follow=True)
        self.assertContains(response, "was updated")
        self.req.refresh_from_db()
        self.assertEqual(self.req.course, self.other_course)
        self.assertTrue(self.req.activities.filter(action=Action.UPDATED).exists())

        response = self.client.post(reverse("equivalency:delete", args=[self.req.pk]), follow=True)
        self.assertRedirects(response, reverse("equivalency:list"))
        self.assertFalse(EquivalencyRequest.objects.exists())

    def test_other_students_cannot_see_or_change(self):
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(self.req.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse("equivalency:list")), self.req.reference)
        for name in ("update", "delete"):
            self.assertEqual(self.client.post(reverse(f"equivalency:{name}", args=[self.req.pk])).status_code, 403)
        self.assertTrue(EquivalencyRequest.objects.filter(pk=self.req.pk).exists())

    def test_locked_once_review_starts(self):
        self.req.status = Status.UNDER_REVIEW
        self.req.review_started_at = timezone.now()
        self.req.evaluator = self.evaluator
        self.req.save()
        self.client.force_login(self.student)
        response = self.client.post(reverse("equivalency:delete", args=[self.req.pk]), follow=True)
        self.assertContains(response, "can no longer be deleted")
        self.assertTrue(EquivalencyRequest.objects.filter(pk=self.req.pk).exists())
        response = self.client.get(reverse("equivalency:update", args=[self.req.pk]), follow=True)
        self.assertContains(response, "can no longer be edited")
        # The microcredential under review is locked too.
        response = self.client.get(reverse("microcredentials:update", args=[self.credential.pk]), follow=True)
        self.assertContains(response, "can no longer be edited")


class ReviewWorkflowTests(EquivalencyTestCase):
    def setUp(self):
        super().setUp()
        self.req = self.make_request()

    def start(self, user=None):
        self.client.force_login(user or self.evaluator)
        return self.client.post(reverse("equivalency:start_review", args=[self.req.pk]), follow=True)

    def map(self, credential_outcome, course_outcome, level="FULL"):
        return self.client.post(reverse("equivalency:mapping_create", args=[self.req.pk]), {
            "credential_outcome": credential_outcome.pk, "course_outcome": course_outcome.pk,
            "level": level, "remarks": "",
        }, follow=True)

    def decide(self, decision, remarks="Outcomes match the course."):
        return self.client.post(reverse("equivalency:decide", args=[self.req.pk]), {
            "decision": decision, "decision_remarks": remarks, "recommendation": "",
        }, follow=True)

    def test_full_approval_flow(self):
        response = self.start()
        self.assertContains(response, "You are now reviewing")
        self.req.refresh_from_db()
        self.assertEqual((self.req.status, self.req.evaluator), (Status.UNDER_REVIEW, self.evaluator))

        self.map(self.cred_out1, self.clo1, "FULL")
        response = self.decide(Status.APPROVED)
        self.assertContains(response, "CLO2 not yet covered")  # business rule: every CLO must be covered

        self.map(self.cred_out2, self.clo2, "PARTIAL")
        response = self.decide(Status.APPROVED)
        self.assertContains(response, "was approved")
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, Status.APPROVED)
        self.assertIsNotNone(self.req.decided_at)
        self.assertEqual(
            list(self.req.activities.order_by("id").values_list("action", flat=True)),
            [Action.REVIEW_STARTED, Action.MAPPING_ADDED, Action.MAPPING_ADDED, Action.DECIDED],
        )

        # The student sees the decision.
        self.client.force_login(self.student)
        self.assertContains(self.client.get(self.req.get_absolute_url()), "Outcomes match the course.")

    def test_minimal_mappings_do_not_count_as_coverage(self):
        self.start()
        self.map(self.cred_out1, self.clo1, "MINIMAL")
        self.map(self.cred_out2, self.clo2, "FULL")
        response = self.decide(Status.APPROVED)
        self.assertContains(response, "CLO1 not yet covered")

    def test_deny_requires_remarks_but_not_mappings(self):
        self.start()
        response = self.decide(Status.DENIED, remarks="")
        self.assertIn("decision_remarks", response.context["form"].errors)
        response = self.decide(Status.DENIED, remarks="Evidence does not show hands-on configuration.")
        self.assertContains(response, "was denied")

    def test_only_one_evaluator_can_claim(self):
        self.start()
        response = self.start(self.evaluator2)
        self.assertContains(response, "no longer waiting for review")
        self.req.refresh_from_db()
        self.assertEqual(self.req.evaluator, self.evaluator)
        # The second evaluator can view but not map or decide.
        self.assertEqual(self.client.get(reverse("equivalency:mapping_create", args=[self.req.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("equivalency:decide", args=[self.req.pk])).status_code, 403)

    def test_students_and_admins_cannot_review(self):
        for user in (self.student, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.post(reverse("equivalency:start_review", args=[self.req.pk])).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.req.get_absolute_url()).status_code, 200)  # admins can still view

    def test_mapping_validation(self):
        self.start()
        foreign = self.make_credential(self.other_student).outcomes.first()
        response = self.map(foreign, self.clo1)
        self.assertIn("credential_outcome", response.context["form"].errors)
        other_clo = self.other_course.outcomes.get()
        response = self.map(self.cred_out1, other_clo)
        self.assertIn("course_outcome", response.context["form"].errors)

        self.map(self.cred_out1, self.clo1)
        response = self.map(self.cred_out1, self.clo1, "PARTIAL")
        self.assertContains(response, "already mapped")
        self.assertEqual(OutcomeMapping.objects.count(), 1)

    def test_mapping_update_and_delete(self):
        self.start()
        self.map(self.cred_out1, self.clo1, "PARTIAL")
        mapping = OutcomeMapping.objects.get()
        self.client.post(reverse("equivalency:mapping_update", args=[mapping.pk]), {
            "credential_outcome": self.cred_out1.pk, "course_outcome": self.clo1.pk,
            "level": "FULL", "remarks": "Hands-on labs confirmed.",
        })
        mapping.refresh_from_db()
        self.assertEqual(mapping.level, "FULL")
        self.client.post(reverse("equivalency:mapping_delete", args=[mapping.pk]))
        self.assertFalse(OutcomeMapping.objects.exists())
        actions = set(self.req.activities.values_list("action", flat=True))
        self.assertTrue({Action.MAPPING_UPDATED, Action.MAPPING_REMOVED} <= actions)

    def test_decided_requests_are_final(self):
        self.start()
        self.decide(Status.DENIED)
        self.assertEqual(self.client.get(reverse("equivalency:decide", args=[self.req.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("equivalency:mapping_create", args=[self.req.pk])).status_code, 403)

    def test_evaluator_dashboard_and_queue(self):
        self.client.force_login(self.evaluator)
        response = self.client.get(reverse("accounts:evaluator_dashboard"))
        self.assertEqual(response.context["pending_count"], 1)
        self.assertContains(response, self.req.reference)
        self.start()
        response = self.client.get(reverse("accounts:evaluator_dashboard"))
        self.assertEqual((response.context["pending_count"], response.context["my_review_count"]), (0, 1))


class InputHardeningTests(ReviewWorkflowTests):
    def test_overlong_justification_rejected(self):
        self.req.delete()
        response = self.submit(justification="x" * 2001)
        self.assertIn("justification", response.context["form"].errors)
        self.assertFalse(EquivalencyRequest.objects.exists())

    def test_simultaneous_duplicate_mapping_shows_error_not_500(self):
        self.start()
        self.map(self.cred_out1, self.clo1)
        # Simulate a second evaluator tab that passed the duplicate check before the first save.
        with mock.patch.object(OutcomeMappingForm, "clean", forms.ModelForm.clean):
            response = self.map(self.cred_out1, self.clo1)
        self.assertEqual(response.status_code, 200)
        self.assertIn("already mapped", str(response.context["form"].non_field_errors()))
        self.assertEqual(OutcomeMapping.objects.count(), 1)


class DatabaseConstraintTests(EquivalencyTestCase):
    """The database itself rejects impossible request states, even if code bypasses the services."""

    def assert_rejected(self, **fields):
        with self.assertRaises(IntegrityError), transaction.atomic():
            EquivalencyRequest.objects.create(
                student=self.student, microcredential=self.credential, course=self.course,
                justification=JUSTIFICATION, **fields,
            )

    def test_decided_request_needs_date_and_remarks(self):
        now = timezone.now()
        self.assert_rejected(status=Status.APPROVED, review_started_at=now, decision_remarks="ok")
        self.assert_rejected(status=Status.DENIED, review_started_at=now, decided_at=now)

    def test_open_request_cannot_have_decision_date(self):
        self.assert_rejected(status=Status.SUBMITTED, decided_at=timezone.now())

    def test_reviewed_request_needs_review_start(self):
        self.assert_rejected(status=Status.UNDER_REVIEW)

    def test_services_produce_valid_states(self):
        self.make_request(status=Status.APPROVED)
        self.assertEqual(EquivalencyRequest.objects.count(), 1)


class ListFilterTests(EquivalencyTestCase):
    def setUp(self):
        super().setUp()
        self.mine = self.make_request()
        other_credential = self.make_credential(self.other_student, title="AWS Cloud Practitioner")
        self.theirs = EquivalencyRequest.objects.create(
            student=self.other_student, microcredential=other_credential, course=self.other_course,
            justification=JUSTIFICATION, **status_fields(Status.APPROVED),
        )

    def test_student_sees_only_own(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("equivalency:list"))
        self.assertEqual(list(response.context["requests"]), [self.mine])

    def test_evaluator_filters(self):
        self.client.force_login(self.evaluator)
        url = reverse("equivalency:list")
        self.assertEqual(len(self.client.get(url).context["requests"]), 2)
        self.assertEqual(list(self.client.get(url, {"status": "APPROVED"}).context["requests"]), [self.theirs])
        self.assertEqual(list(self.client.get(url, {"status": "open"}).context["requests"]), [self.mine])
        self.assertEqual(list(self.client.get(url, {"q": "Ortiz"}).context["requests"]), [self.theirs])
        self.assertEqual(list(self.client.get(url, {"course": self.course.pk}).context["requests"]), [self.mine])
        self.assertEqual(list(self.client.get(url, {"program": self.program.pk}).context["requests"]), [self.mine, self.theirs][::-1])

    def test_student_dashboard_counts(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertEqual(response.context["counts"]["submitted"], 1)
        self.assertEqual(response.context["request_count"], 1)

    def test_admin_dashboard_counts(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertEqual(response.context["request_total"], 2)
        self.assertEqual(response.context["request_counts"]["approved"], 1)
