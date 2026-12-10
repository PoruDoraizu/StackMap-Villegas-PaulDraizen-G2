"""Production settings pass Django's deployment checks."""

import os
import subprocess
import sys
from pathlib import Path

from django.core.management.utils import get_random_secret_key
from django.test import SimpleTestCase

BASE_DIR = Path(__file__).resolve().parent.parent


def run_with(env, *args):
    full_env = {**os.environ, **env}
    return subprocess.run(
        [sys.executable, "manage.py", *args], cwd=BASE_DIR, env=full_env,
        capture_output=True, text=True, timeout=120,
    )


PRODUCTION = {
    "DEBUG": "False",
    "HTTPS": "True",
    "COMPRESS_STATIC": "True",
    "SECRET_KEY": get_random_secret_key(),
    "DATABASE_URL": "sqlite:///deploy-check.sqlite3",
    "ALLOWED_HOSTS": "",
    "RENDER_EXTERNAL_HOSTNAME": "stackmap-example.onrender.com",
    "USE_SUPABASE_STORAGE": "False",
}


class DeploymentSettingsTests(SimpleTestCase):
    def test_check_deploy_passes(self):
        result = run_with(PRODUCTION, "check", "--deploy", "--fail-level", "WARNING")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_render_hostname_is_allowed_and_trusted(self):
        result = run_with(PRODUCTION, "shell", "-c", (
            "from django.conf import settings as s; "
            "print(s.DEBUG, s.ALLOWED_HOSTS, s.CSRF_TRUSTED_ORIGINS, s.SECURE_SSL_REDIRECT, "
            "s.SESSION_COOKIE_SECURE, s.STORAGES['staticfiles']['BACKEND'])"
        ))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "False ['stackmap-example.onrender.com'] ['https://stackmap-example.onrender.com'] True True "
            "whitenoise.storage.CompressedManifestStaticFilesStorage",
            result.stdout,
        )

    def test_brevo_key_selects_the_http_email_backend(self):
        env = {**PRODUCTION, "BREVO_API_KEY": "test-key", "DEFAULT_FROM_EMAIL": "STACKMAP <sender@example.com>"}
        result = run_with(env, "shell", "-c", (
            "from django.conf import settings as s; "
            "print(s.MAILERS['default']['BACKEND'], s.DEFAULT_FROM_EMAIL, s.PASSWORD_RESET_TIMEOUT)"
        ))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "stackmap.email_backends.BrevoEmailBackend STACKMAP <sender@example.com> 3600", result.stdout
        )
        check = run_with(env, "check", "--deploy", "--fail-level", "WARNING")
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
