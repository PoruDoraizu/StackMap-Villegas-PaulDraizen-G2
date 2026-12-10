"""Access-control sweeps over every URL in the project.

ACCESS lists who may open each named URL. The first test fails when a URL is
added without an entry here, so a new page cannot skip the access review.
"""

import datetime
import shutil
import tempfile
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from accounts.models import User
from catalog.models import Course, CourseOutcome, CredentialIssuer, Program
from equivalency.models import EquivalencyRequest
from microcredentials.models import CredentialOutcome, Microcredential

PASSWORD = "Str0ng-Passphrase!"
STUDENT, EVALUATOR, ADMIN = User.Role.STUDENT, User.Role.EVALUATOR, User.Role.ADMIN
PUBLIC = "public"
ANY_ROLE = (STUDENT, EVALUATOR, ADMIN)

ACCESS = {
    "accounts:home": PUBLIC,
    "accounts:register": PUBLIC,
    "accounts:login": PUBLIC,
    "accounts:logout": PUBLIC,
    "accounts:password_reset": PUBLIC,
    "accounts:password_reset_done": PUBLIC,
    "accounts:password_reset_confirm": PUBLIC,
    "accounts:password_reset_complete": PUBLIC,
    "accounts:dashboard": ANY_ROLE,
    "accounts:profile": ANY_ROLE,
    "accounts:profile_edit": ANY_ROLE,
    "accounts:password_change": ANY_ROLE,
    "accounts:student_dashboard": (STUDENT,),
    "accounts:evaluator_dashboard": (EVALUATOR,),
    "accounts:admin_dashboard": (ADMIN,),
    "accounts:user_list": (ADMIN,),
    "accounts:user_edit_role": (ADMIN,),
    "microcredentials:list": ANY_ROLE,
    "microcredentials:detail": ANY_ROLE,
    "microcredentials:evidence": ANY_ROLE,
    "microcredentials:create": (STUDENT,),
    "microcredentials:update": (STUDENT,),
    "microcredentials:delete": (STUDENT,),
    "equivalency:list": ANY_ROLE,
    "equivalency:detail": ANY_ROLE,
    "equivalency:create": (STUDENT,),
    "equivalency:update": (STUDENT,),
    "equivalency:delete": (STUDENT,),
    "equivalency:start_review": (EVALUATOR,),
    "equivalency:mapping_create": (EVALUATOR,),
    "equivalency:mapping_update": (EVALUATOR,),
    "equivalency:mapping_delete": (EVALUATOR,),
    "equivalency:decide": (EVALUATOR,),
    **{
        f"catalog:{name}": (ADMIN,)
        for name in (
            "program_list", "program_create", "program_update", "program_delete",
            "course_list", "course_create", "course_detail", "course_update", "course_delete",
            "outcome_create", "outcome_update", "outcome_delete",
            "issuer_list", "issuer_create", "issuer_update", "issuer_delete",
        )
    },
}

# Views that change data only through POST; a GET must not reach them.
POST_ONLY = ("accounts:logout", "equivalency:start_review", "equivalency:mapping_delete")


def named_urls(patterns=None, namespace=""):
    """Yield (name, URLPattern) for every named URL, skipping the Django admin site."""
    for entry in get_resolver().url_patterns if patterns is None else patterns:
        if isinstance(entry, URLResolver):
            if entry.app_name == "admin":
                continue
            prefix = f"{entry.namespace}:" if entry.namespace else namespace
            yield from named_urls(entry.url_patterns, prefix)
        elif isinstance(entry, URLPattern) and entry.name:
            yield f"{namespace}{entry.name}", entry


def url_for(name, pattern, pk=999999):
    kwargs = {key: pk for key in pattern.pattern.converters}
    return reverse(name, kwargs=kwargs)


def make_user(username, role):
    return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role)


class UrlAccessSweepTests(TestCase):
    def setUp(self):
        self.urls = {name: url_for(name, pattern) for name, pattern in named_urls()}
        self.users = {role: make_user(role.lower(), role) for role in ANY_ROLE}

    def test_every_url_has_an_access_rule(self):
        self.assertEqual(set(self.urls) - set(ACCESS), set(), "Add the new URL to ACCESS.")
        self.assertEqual(set(ACCESS) - set(self.urls), set(), "ACCESS names a URL that no longer exists.")

    def test_logged_out_users_are_sent_to_login(self):
        login = reverse("accounts:login")
        for name, url in self.urls.items():
            if ACCESS[name] == PUBLIC:
                continue
            for method in ("get", "post"):
                with self.subTest(name=name, method=method):
                    response = getattr(self.client, method)(url)
                    if response.status_code == 405:  # POST-only view refusing a GET
                        continue
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response["Location"].startswith(f"{login}?next="))

    def test_other_roles_are_forbidden(self):
        """The role check runs in each view, before any record is looked up."""
        for role, user in self.users.items():
            self.client.force_login(user)
            for name, url in self.urls.items():
                allowed = ACCESS[name]
                if allowed == PUBLIC or role in allowed:
                    continue
                with self.subTest(role=role, name=name):
                    self.assertIn(self.client.get(url).status_code, (403, 405))
                    self.assertEqual(self.client.post(url).status_code, 403)

    def test_state_changing_views_refuse_get(self):
        self.client.force_login(self.users[EVALUATOR])
        for name in POST_ONLY:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(self.urls[name]).status_code, 405)


class RecordOwnershipTests(TestCase):
    """Changing the id in the URL never reaches another student's records."""

    def setUp(self):
        storage_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, storage_dir, ignore_errors=True)
        patcher = mock.patch.object(
            Microcredential._meta.get_field("evidence"), "storage", FileSystemStorage(location=storage_dir)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        program = Program.objects.create(code="BSIT", name="BS Information Technology")
        course = Course.objects.create(program=program, code="IT 221", title="Networking 1")
        CourseOutcome.objects.create(course=course, code="CLO1", description="Explain the OSI model")
        issuer = CredentialIssuer.objects.create(name="Cisco", issuer_type="INDUSTRY")
        self.owner = make_user("owner", STUDENT)
        self.intruder = make_user("intruder", STUDENT)
        self.credential = Microcredential.objects.create(
            student=self.owner, issuer=issuer, title="CCNA", completion_date=datetime.date(2026, 5, 20),
            evidence=SimpleUploadedFile("cert.pdf", b"%PDF-1.4", content_type="application/pdf"),
        )
        CredentialOutcome.objects.create(microcredential=self.credential, description="Describe the OSI layers")
        self.req = EquivalencyRequest.objects.create(
            student=self.owner, microcredential=self.credential, course=course,
            justification="The CCNA course covers the same networking fundamentals as IT 221.",
        )
        self.client.force_login(self.intruder)

    def test_other_students_records_answer_404(self):
        urls = [
            reverse(f"microcredentials:{name}", args=[self.credential.pk])
            for name in ("detail", "evidence", "update", "delete")
        ] + [reverse(f"equivalency:{name}", args=[self.req.pk]) for name in ("detail", "update", "delete")]
        for url in urls:
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 404)
        self.assertTrue(Microcredential.objects.filter(pk=self.credential.pk).exists())
        self.assertTrue(EquivalencyRequest.objects.filter(pk=self.req.pk).exists())

    def test_cannot_submit_request_with_someone_elses_credential(self):
        response = self.client.post(reverse("equivalency:create"), {
            "microcredential": self.credential.pk, "course": self.req.course_id,
            "justification": "Trying to use a credential that belongs to another student.",
        })
        self.assertIn("microcredential", response.context["form"].errors)
        self.assertEqual(EquivalencyRequest.objects.count(), 1)

    def test_evidence_download_is_never_cached(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("microcredentials:evidence", args=[self.credential.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])


class CsrfTests(TestCase):
    """Every POST form is protected: a request without the CSRF token is refused."""

    def test_posts_without_token_are_refused(self):
        student = make_user("stu", STUDENT)
        admin = make_user("adm", ADMIN)
        program = Program.objects.create(code="BSIT", name="BS Information Technology")
        client = Client(enforce_csrf_checks=True)
        cases = [
            (student, reverse("accounts:profile_edit")),
            (student, reverse("equivalency:create")),
            (student, reverse("microcredentials:create")),
            (admin, reverse("catalog:program_delete", args=[program.pk])),
            (admin, reverse("accounts:user_edit_role", args=[student.pk])),
        ]
        for user, url in cases:
            client.force_login(user)
            with self.subTest(url=url):
                self.assertEqual(client.post(url, {}).status_code, 403)
        self.assertTrue(Program.objects.filter(pk=program.pk).exists())
