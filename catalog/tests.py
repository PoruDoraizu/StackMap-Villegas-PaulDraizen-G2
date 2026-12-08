from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .forms import CourseOutcomeForm
from .models import Course, CourseOutcome, CredentialIssuer, Program

PASSWORD = "Str0ng-Passphrase!"


def make_user(username, role):
    return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role)


class CatalogAccessTests(TestCase):
    def setUp(self):
        self.program = Program.objects.create(code="BSIT", name="BS Information Technology")
        self.course = Course.objects.create(program=self.program, code="IT 221", title="Networking 1")
        self.outcome = CourseOutcome.objects.create(course=self.course, code="CLO1", description="Explain OSI.")
        self.issuer = CredentialIssuer.objects.create(name="Cisco", issuer_type="INDUSTRY")

    def urls(self):
        return [
            reverse("catalog:program_list"), reverse("catalog:program_create"),
            reverse("catalog:program_update", args=[self.program.pk]),
            reverse("catalog:program_delete", args=[self.program.pk]),
            reverse("catalog:course_list"), reverse("catalog:course_create"),
            reverse("catalog:course_detail", args=[self.course.pk]),
            reverse("catalog:course_update", args=[self.course.pk]),
            reverse("catalog:outcome_create", args=[self.course.pk]),
            reverse("catalog:outcome_update", args=[self.outcome.pk]),
            reverse("catalog:issuer_list"), reverse("catalog:issuer_create"),
            reverse("catalog:issuer_update", args=[self.issuer.pk]),
        ]

    def test_logged_out_users_go_to_login(self):
        for url in self.urls():
            self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_students_and_evaluators_are_denied(self):
        for role in (User.Role.STUDENT, User.Role.EVALUATOR):
            self.client.force_login(make_user(role.lower(), role))
            for url in self.urls():
                self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_admin_can_open_every_page(self):
        self.client.force_login(make_user("admin", User.Role.ADMIN))
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 200, url)


class CatalogCrudTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user("admin", User.Role.ADMIN))
        self.program = Program.objects.create(code="BSIT", name="BS Information Technology")

    def test_program_create_update_delete(self):
        response = self.client.post(
            reverse("catalog:program_create"), {"code": "bscs", "name": "BS Computer Science", "is_active": "on"},
            follow=True,
        )
        self.assertContains(response, "was added")
        program = Program.objects.get(code="BSCS")  # code is normalized to upper case

        self.client.post(reverse("catalog:program_update", args=[program.pk]),
                         {"code": "BSCS", "name": "Computer Science", "is_active": ""})
        program.refresh_from_db()
        self.assertEqual(program.name, "Computer Science")
        self.assertFalse(program.is_active)

        response = self.client.post(reverse("catalog:program_delete", args=[program.pk]), follow=True)
        self.assertContains(response, "was deleted")
        self.assertFalse(Program.objects.filter(pk=program.pk).exists())

    def test_duplicate_program_code_rejected(self):
        response = self.client.post(reverse("catalog:program_create"), {"code": "bsit", "name": "Duplicate"})
        self.assertIn("code", response.context["form"].errors)
        self.assertContains(response, "Please correct the errors below.")

    def test_program_with_courses_cannot_be_deleted(self):
        Course.objects.create(program=self.program, code="IT 221", title="Networking 1")
        response = self.client.post(reverse("catalog:program_delete", args=[self.program.pk]), follow=True)
        self.assertContains(response, "cannot be deleted")
        self.assertTrue(Program.objects.filter(pk=self.program.pk).exists())

    def test_course_and_outcome_crud(self):
        response = self.client.post(reverse("catalog:course_create"), {
            "program": self.program.pk, "code": "it 314", "title": "Cloud Computing", "units": 3,
            "accepts_equivalency": "on", "is_active": "on",
        })
        course = Course.objects.get(code="IT 314")
        self.assertRedirects(response, reverse("catalog:course_detail", args=[course.pk]))

        self.client.post(reverse("catalog:outcome_create", args=[course.pk]),
                         {"code": "clo1", "description": "Describe cloud service models."})
        outcome = course.outcomes.get()
        self.assertEqual(outcome.code, "CLO1")

        self.client.post(reverse("catalog:outcome_update", args=[outcome.pk]),
                         {"code": "CLO1", "description": "Describe IaaS, PaaS and SaaS."})
        outcome.refresh_from_db()
        self.assertEqual(outcome.description, "Describe IaaS, PaaS and SaaS.")

        self.client.post(reverse("catalog:outcome_delete", args=[outcome.pk]))
        self.assertFalse(course.outcomes.exists())

    def test_course_validation(self):
        Course.objects.create(program=self.program, code="IT 221", title="Networking 1")
        response = self.client.post(reverse("catalog:course_create"), {
            "program": self.program.pk, "code": "it 221", "title": "", "units": 9,
        })
        errors = response.context["form"].errors
        self.assertIn("code", errors)   # duplicate within the program
        self.assertIn("title", errors)  # required
        self.assertIn("units", errors)  # 1 to 6 only

    def test_duplicate_outcome_code_rejected(self):
        course = Course.objects.create(program=self.program, code="IT 221", title="Networking 1")
        CourseOutcome.objects.create(course=course, code="CLO1", description="x")
        response = self.client.post(reverse("catalog:outcome_create", args=[course.pk]),
                                    {"code": "clo1", "description": "y"})
        self.assertIn("code", response.context["form"].errors)

    def test_issuer_crud_and_validation(self):
        self.client.post(reverse("catalog:issuer_create"), {
            "name": "Cisco  Networking Academy", "issuer_type": "INDUSTRY",
            "website": "https://www.netacad.com/", "is_active": "on",
        })
        issuer = CredentialIssuer.objects.get()
        self.assertEqual(issuer.name, "Cisco Networking Academy")

        response = self.client.post(reverse("catalog:issuer_create"), {
            "name": "cisco networking academy", "issuer_type": "BAD", "website": "not a url",
        })
        errors = response.context["form"].errors
        self.assertEqual(set(errors), {"name", "issuer_type", "website"})

        self.client.post(reverse("catalog:issuer_delete", args=[issuer.pk]))
        self.assertFalse(CredentialIssuer.objects.exists())

    def test_list_filters(self):
        Course.objects.create(program=self.program, code="IT 221", title="Networking 1")
        other = Program.objects.create(code="BSCS", name="CS")
        Course.objects.create(program=other, code="CS 101", title="Intro")
        response = self.client.get(reverse("catalog:course_list"), {"program": self.program.pk})
        self.assertContains(response, "IT 221")
        self.assertNotContains(response, "CS 101")
        response = self.client.get(reverse("catalog:course_list"), {"q": "intro"})
        self.assertContains(response, "CS 101")
        self.assertNotContains(response, "IT 221")

    def test_seed_catalog_command(self):
        call_command("seed_catalog", stdout=StringIO())
        self.assertTrue(Course.objects.filter(code="IT 221", outcomes__code="CLO3").exists())
        self.assertGreaterEqual(CredentialIssuer.objects.count(), 5)


class CatalogInputHardeningTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user("admin", User.Role.ADMIN))
        self.program = Program.objects.create(code="BSIT", name="BS Information Technology")
        self.course = Course.objects.create(program=self.program, code="IT 221", title="Networking 1")

    def test_simultaneous_duplicate_outcome_shows_error_not_500(self):
        CourseOutcome.objects.create(course=self.course, code="CLO1", description="x")
        # Simulate a second admin whose duplicate check ran before the first save.
        with mock.patch.object(CourseOutcomeForm, "clean_code", lambda form: form.cleaned_data["code"].upper()):
            response = self.client.post(reverse("catalog:outcome_create", args=[self.course.pk]),
                                        {"code": "CLO1", "description": "y"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("saved just now", str(response.context["form"].non_field_errors()))
        self.assertEqual(self.course.outcomes.count(), 1)

    def test_overlong_outcome_description_rejected(self):
        response = self.client.post(reverse("catalog:outcome_create", args=[self.course.pk]),
                                    {"code": "CLO1", "description": "x" * 501})
        self.assertIn("description", response.context["form"].errors)
        self.assertFalse(self.course.outcomes.exists())

    def test_database_rejects_invalid_units(self):
        for units in (0, 7):
            with self.subTest(units=units), self.assertRaises(IntegrityError), transaction.atomic():
                Course.objects.create(program=self.program, code=f"X {units}", title="x", units=units)
