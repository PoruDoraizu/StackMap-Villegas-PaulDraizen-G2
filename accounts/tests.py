import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User

PASSWORD = "Str0ng-Passphrase!"

# Smallest valid GIF, used to test profile photo uploads.
TINY_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00"
    b"\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def make_user(username, role=User.Role.STUDENT, **extra):
    extra.setdefault("email", f"{username}@example.com")
    return User.objects.create_user(username=username, password=PASSWORD, role=role, **extra)


class RegistrationTests(TestCase):
    url = reverse("accounts:register")

    def valid_data(self, **overrides):
        data = {
            "first_name": "Juan",
            "last_name": "Dela Cruz",
            "username": "juan",
            "email": "juan@example.com",
            "student_number": "2026-00123",
            "contact_number": "09171234567",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return data

    def test_register_creates_student_with_hashed_password(self):
        response = self.client.post(self.url, self.valid_data(), follow=True)
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertContains(response, "Account created for juan")
        user = User.objects.get(username="juan")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        self.assertTrue(user.check_password(PASSWORD))

    def test_required_fields(self):
        response = self.client.post(self.url, {})
        form = response.context["form"]
        for field in ("first_name", "last_name", "username", "email", "student_number", "password1", "password2"):
            self.assertIn(field, form.errors)
        self.assertContains(response, "Please correct the errors below.")

    def test_invalid_email_format(self):
        response = self.client.post(self.url, self.valid_data(email="not-an-email"))
        self.assertIn("email", response.context["form"].errors)

    def test_duplicate_username_and_email_rejected(self):
        make_user("juan", email="juan@example.com")
        response = self.client.post(self.url, self.valid_data(email="JUAN@example.com"))
        errors = response.context["form"].errors
        self.assertIn("username", errors)
        self.assertIn("email", errors)
        self.assertEqual(User.objects.count(), 1)

    def test_password_confirmation_must_match(self):
        response = self.client.post(self.url, self.valid_data(password2="Different-Pass123"))
        self.assertIn("password2", response.context["form"].errors)
        self.assertFalse(User.objects.filter(username="juan").exists())

    def test_cannot_self_register_as_admin(self):
        self.client.post(self.url, self.valid_data(role=User.Role.ADMIN))
        self.assertEqual(User.objects.get(username="juan").role, User.Role.STUDENT)


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_user("maria", first_name="Maria")

    def test_login_with_username_or_email(self):
        for identifier in ("maria", "MARIA@example.com"):
            response = self.client.post(
                reverse("accounts:login"), {"username": identifier, "password": PASSWORD}, follow=True
            )
            self.assertRedirects(response, reverse("accounts:student_dashboard"))
            self.assertContains(response, "Welcome back, Maria")
            self.client.post(reverse("accounts:logout"))

    def test_invalid_credentials_show_error(self):
        response = self.client.post(reverse("accounts:login"), {"username": "maria", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid username/email or password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_ends_session(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:logout"), follow=True)
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertContains(response, "You have been logged out.")
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:student_dashboard')}")

    def test_protected_pages_redirect_to_login(self):
        for name in ("dashboard", "student_dashboard", "evaluator_dashboard", "admin_dashboard",
                     "user_list", "profile", "profile_edit", "password_change"):
            url = reverse(f"accounts:{name}")
            response = self.client.get(url)
            self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}", msg_prefix=name)


class RoleDashboardTests(TestCase):
    def setUp(self):
        self.student = make_user("stu", User.Role.STUDENT)
        self.evaluator = make_user("eva", User.Role.EVALUATOR)
        self.admin = make_user("adm", User.Role.ADMIN)
        self.dashboards = {
            self.student: "accounts:student_dashboard",
            self.evaluator: "accounts:evaluator_dashboard",
            self.admin: "accounts:admin_dashboard",
        }

    def test_dashboard_redirects_to_own_role(self):
        for user, url_name in self.dashboards.items():
            self.client.force_login(user)
            response = self.client.get(reverse("accounts:dashboard"))
            self.assertRedirects(response, reverse(url_name))

    def test_cannot_open_other_roles_dashboards_by_url(self):
        for user, own in self.dashboards.items():
            self.client.force_login(user)
            for other in self.dashboards.values():
                status = self.client.get(reverse(other)).status_code
                self.assertEqual(status, 200 if other == own else 403, f"{user.username} -> {other}")

    def test_only_admin_can_manage_users(self):
        for user in (self.student, self.evaluator):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 403)
            response = self.client.post(
                reverse("accounts:user_edit_role", args=[self.student.pk]),
                {"role": User.Role.ADMIN, "is_active": "on"},
            )
            self.assertEqual(response.status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.STUDENT)

    def test_admin_changes_role(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("accounts:user_edit_role", args=[self.student.pk]),
            {"role": User.Role.EVALUATOR, "is_active": "on"},
        )
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.EVALUATOR)

    def test_admin_cannot_change_own_role(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("accounts:user_edit_role", args=[self.admin.pk]),
            {"role": User.Role.STUDENT, "is_active": "on"},
        )
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.ADMIN)

    def test_superuser_is_admin_role(self):
        su = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        self.assertEqual(su.role, User.Role.ADMIN)


class ProfileTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.user = make_user("ana", first_name="Ana", last_name="Reyes", student_number="2026-1")
        self.other = make_user("ben", first_name="Ben", last_name="Cruz", student_number="2026-2")
        self.client.force_login(self.user)

    def edit_data(self, **overrides):
        data = {
            "first_name": "Ana Marie",
            "last_name": "Reyes",
            "email": "ana.new@example.com",
            "student_number": "2026-1",
            "contact_number": "+63 917 123 4567",
        }
        data.update(overrides)
        return data

    def test_profile_shows_only_own_information(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertContains(response, "ana@example.com")
        self.assertNotContains(response, "ben@example.com")

    def test_update_profile_with_photo(self):
        with override_settings(MEDIA_ROOT=self.media):
            photo = SimpleUploadedFile("me.gif", TINY_GIF, content_type="image/gif")
            response = self.client.post(
                reverse("accounts:profile_edit"), {**self.edit_data(), "profile_photo": photo}, follow=True
            )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertContains(response, "Your profile has been updated.")
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Ana Marie")
        self.assertEqual(self.user.email, "ana.new@example.com")
        self.assertTrue(self.user.profile_photo.name.startswith("profile_photos/"))
        self.other.refresh_from_db()
        self.assertEqual(self.other.first_name, "Ben")

    def post_profile(self, **extra):
        """Post the profile form and run the after-commit file cleanup."""
        with override_settings(MEDIA_ROOT=self.media), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:profile_edit"), {**self.edit_data(), **extra})
        self.user.refresh_from_db()
        return self.user.profile_photo

    def test_replacing_photo_deletes_old_file(self):
        first = self.post_profile(profile_photo=SimpleUploadedFile("a.gif", TINY_GIF)).name
        photo = self.post_profile(profile_photo=SimpleUploadedFile("b.gif", TINY_GIF))
        with override_settings(MEDIA_ROOT=self.media):
            self.assertTrue(photo.storage.exists(photo.name))
            self.assertFalse(photo.storage.exists(first))

    def test_clearing_photo_deletes_file(self):
        first = self.post_profile(profile_photo=SimpleUploadedFile("a.gif", TINY_GIF)).name
        photo = self.post_profile(**{"profile_photo-clear": "on"})
        self.assertEqual(photo.name, "")
        with override_settings(MEDIA_ROOT=self.media):
            self.assertFalse(photo.storage.exists(first))

    def test_email_must_stay_unique(self):
        response = self.client.post(reverse("accounts:profile_edit"), self.edit_data(email="ben@example.com"))
        self.assertIn("email", response.context["form"].errors)

    def test_cannot_change_role_through_profile(self):
        self.client.post(reverse("accounts:profile_edit"), self.edit_data(role=User.Role.ADMIN))
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, User.Role.STUDENT)

    def test_invalid_contact_number(self):
        response = self.client.post(reverse("accounts:profile_edit"), self.edit_data(contact_number="call me"))
        self.assertIn("contact_number", response.context["form"].errors)

    def test_change_password(self):
        new = "An0ther-Passphrase!"
        response = self.client.post(
            reverse("accounts:password_change"),
            {"old_password": PASSWORD, "new_password1": new, "new_password2": new},
            follow=True,
        )
        self.assertContains(response, "Your password has been changed.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new))
