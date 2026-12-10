import shutil
import tempfile
from io import StringIO
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.management import call_command
from django.test import TestCase

from microcredentials.models import Microcredential
from stackmap.validators import validate_file_content

from .models import EquivalencyRequest

Status = EquivalencyRequest.Status


class SeedDemoRequestsTests(TestCase):
    def setUp(self):
        storage_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, storage_dir, ignore_errors=True)
        patcher = mock.patch.object(
            Microcredential._meta.get_field("evidence"), "storage", FileSystemStorage(location=storage_dir)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        call_command("seed_catalog", stdout=StringIO())
        call_command("seed_demo_users", password="Str0ng-Passphrase!", stdout=StringIO())

    def test_creates_one_request_per_status_and_is_repeatable(self):
        call_command("seed_demo_requests", stdout=StringIO())
        call_command("seed_demo_requests", stdout=StringIO())  # second run skips existing samples
        statuses = sorted(EquivalencyRequest.objects.values_list("status", flat=True))
        self.assertEqual(statuses, sorted([Status.APPROVED, Status.UNDER_REVIEW, Status.SUBMITTED, Status.DENIED]))
        approved = EquivalencyRequest.objects.get(status=Status.APPROVED)
        self.assertEqual(approved.uncovered_outcomes(), [])
        self.assertTrue(EquivalencyRequest.objects.get(status=Status.UNDER_REVIEW).uncovered_outcomes())
        for credential in Microcredential.objects.all():
            with credential.evidence.open("rb") as handle:
                validate_file_content(handle)  # sample evidence is a real PDF
