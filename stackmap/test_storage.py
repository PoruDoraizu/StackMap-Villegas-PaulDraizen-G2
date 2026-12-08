from pathlib import Path

from django.test import SimpleTestCase
from storages.backends.s3 import S3Storage

from .storage_settings import LOCAL, S3, build_storages

PRIVATE = Path("private_media")
CONFIGURED = {
    "USE_SUPABASE_STORAGE": "True",
    "SUPABASE_PROJECT_URL": "https://abcdefgh.supabase.co/",
    "SUPABASE_STORAGE_ENDPOINT": "https://abcdefgh.storage.supabase.co/storage/v1/s3",
    "SUPABASE_STORAGE_REGION": "ap-south-1",
    "SUPABASE_STORAGE_ACCESS_KEY_ID": "test-access-key",
    "SUPABASE_STORAGE_SECRET_ACCESS_KEY": "test-secret-key",
    "SUPABASE_PUBLIC_BUCKET": "profile-photos",
    "SUPABASE_PRIVATE_BUCKET": "evidence",
}


class StorageSelectionTests(SimpleTestCase):
    def test_local_disk_without_keys(self):
        for env in ({}, {**CONFIGURED, "SUPABASE_STORAGE_SECRET_ACCESS_KEY": ""}, {**CONFIGURED, "USE_SUPABASE_STORAGE": "False"}):
            with self.subTest(env=env):
                storages = build_storages(env, PRIVATE)
                self.assertEqual(storages["default"]["BACKEND"], LOCAL)
                self.assertEqual(storages["evidence"]["BACKEND"], LOCAL)
                self.assertEqual(storages["evidence"]["OPTIONS"]["location"], PRIVATE)

    def test_tests_never_use_supabase(self):
        storages = build_storages(CONFIGURED, PRIVATE, running_tests=True)
        self.assertEqual(storages["evidence"]["BACKEND"], LOCAL)

    def test_supabase_buckets_when_configured(self):
        storages = build_storages(CONFIGURED, PRIVATE)
        public, private = storages["default"], storages["evidence"]
        self.assertEqual((public["BACKEND"], private["BACKEND"]), (S3, S3))
        self.assertEqual(public["OPTIONS"]["bucket_name"], "profile-photos")
        self.assertEqual(private["OPTIONS"]["bucket_name"], "evidence")
        self.assertFalse(public["OPTIONS"]["querystring_auth"])
        self.assertTrue(private["OPTIONS"]["querystring_auth"])
        self.assertNotIn("custom_domain", private["OPTIONS"])

    def test_public_photo_url_and_private_evidence_url(self):
        """Builds URLs only; no request is sent to Supabase."""
        storages = build_storages(CONFIGURED, PRIVATE)
        photos = S3Storage(**storages["default"]["OPTIONS"])
        self.assertEqual(
            photos.url("profile_photos/me.png"),
            "https://abcdefgh.supabase.co/storage/v1/object/public/profile-photos/profile_photos/me.png",
        )
        evidence = S3Storage(**storages["evidence"]["OPTIONS"])
        url = evidence.url("evidence/user_1/cert.pdf")
        self.assertTrue(url.startswith("https://abcdefgh.storage.supabase.co/storage/v1/s3/evidence/"))
        self.assertIn("X-Amz-Signature=", url)  # private objects need a signed, expiring link
