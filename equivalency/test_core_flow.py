"""The whole core feature, end to end, through the real pages.

A student registers a microcredential and requests equivalency; an evaluator
reviews it, maps every course outcome and approves it; the student sees the result.
"""

import shutil
import tempfile
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from catalog.models import Course, CourseOutcome, CredentialIssuer, Program
from microcredentials.models import Microcredential

from .models import EquivalencyRequest, RequestActivity

PASSWORD = "Str0ng-Passphrase!"
Status = EquivalencyRequest.Status


class CoreFeatureFlowTests(TestCase):
    def setUp(self):
        storage_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, storage_dir, ignore_errors=True)
        patcher = mock.patch.object(
            Microcredential._meta.get_field("evidence"), "storage", FileSystemStorage(location=storage_dir)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        program = Program.objects.create(code="BSIT", name="BS Information Technology")
        self.course = Course.objects.create(program=program, code="IT 221", title="Networking 1")
        self.clo1 = CourseOutcome.objects.create(course=self.course, code="CLO1", description="Explain the OSI model")
        self.clo2 = CourseOutcome.objects.create(course=self.course, code="CLO2", description="Subnet IPv4 networks")
        self.issuer = CredentialIssuer.objects.create(name="Cisco Networking Academy", issuer_type="INDUSTRY")
        self.student = User.objects.create_user("stu", "stu@example.com", PASSWORD, role=User.Role.STUDENT)
        self.evaluator = User.objects.create_user("eva", "eva@example.com", PASSWORD, role=User.Role.EVALUATOR)

    def login(self, username):
        self.assertTrue(self.client.login(username=username, password=PASSWORD))

    def test_student_to_evaluator_to_approved(self):
        # 1. The student registers a microcredential with two learning outcomes.
        self.login("stu")
        response = self.client.post(reverse("microcredentials:create"), {
            "title": "CCNA: Introduction to Networks", "issuer": self.issuer.pk, "credential_number": "",
            "completion_date": "2026-05-20", "expiry_date": "", "learning_hours": "70",
            "verification_url": "", "description": "",
            "evidence": SimpleUploadedFile("cert.pdf", b"%PDF-1.4 evidence", content_type="application/pdf"),
            "outcomes-TOTAL_FORMS": "2", "outcomes-INITIAL_FORMS": "0",
            "outcomes-MIN_NUM_FORMS": "1", "outcomes-MAX_NUM_FORMS": "20",
            "outcomes-0-description": "Describe the OSI layers", "outcomes-1-description": "Design IPv4 subnets",
        }, follow=True)
        self.assertContains(response, "was registered")
        credential = Microcredential.objects.get()
        osi, subnets = credential.outcomes.order_by("description")

        # 2. The student requests equivalency for IT 221.
        response = self.client.post(reverse("equivalency:create"), {
            "microcredential": credential.pk, "course": self.course.pk,
            "justification": "The CCNA ITN course covers the same networking fundamentals as IT 221.",
        }, follow=True)
        self.assertContains(response, "was submitted for evaluation")
        req = EquivalencyRequest.objects.get()
        self.assertEqual(req.status, Status.SUBMITTED)
        self.client.logout()

        # 3. The evaluator claims the request and maps one outcome; approval is refused until all are covered.
        self.login("eva")
        self.assertContains(self.client.get(reverse("accounts:evaluator_dashboard")), req.reference)
        self.client.post(reverse("equivalency:start_review", args=[req.pk]))
        mapping_url = reverse("equivalency:mapping_create", args=[req.pk])
        self.client.post(mapping_url, {"credential_outcome": osi.pk, "course_outcome": self.clo1.pk, "level": "FULL"})
        decide_url = reverse("equivalency:decide", args=[req.pk])
        approve = {"decision": Status.APPROVED, "decision_remarks": "All outcomes are covered.", "recommendation": ""}
        response = self.client.post(decide_url, approve)
        self.assertContains(response, "CLO2 not yet covered")

        # 4. The second mapping completes coverage, so the approval goes through.
        self.client.post(mapping_url, {"credential_outcome": subnets.pk, "course_outcome": self.clo2.pk, "level": "PARTIAL"})
        response = self.client.post(decide_url, approve, follow=True)
        self.assertRedirects(response, req.get_absolute_url())
        req.refresh_from_db()
        self.assertEqual((req.status, req.evaluator), (Status.APPROVED, self.evaluator))
        self.assertIsNotNone(req.decided_at)
        self.client.logout()

        # 5. The student sees the decision, the credential is now locked, and the history is complete.
        self.login("stu")
        response = self.client.get(req.get_absolute_url())
        self.assertContains(response, "All outcomes are covered.")
        self.assertTrue(credential.is_locked)
        self.assertEqual(
            list(req.activities.order_by("id").values_list("action", flat=True)),
            [RequestActivity.Action.SUBMITTED, RequestActivity.Action.REVIEW_STARTED,
             RequestActivity.Action.MAPPING_ADDED, RequestActivity.Action.MAPPING_ADDED,
             RequestActivity.Action.DECIDED],
        )
