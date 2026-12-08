"""Choose where uploaded files are stored: Supabase Storage or the local disk."""

LOCAL = "django.core.files.storage.FileSystemStorage"
S3 = "storages.backends.s3.S3Storage"


def env_true(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def build_storages(env, private_root, running_tests=False):
    """Return Django's STORAGES setting.

    Supabase Storage is used only when USE_SUPABASE_STORAGE is true, the project URL
    and both S3 keys are set, and the tests are not running. Otherwise profile photos
    go to MEDIA_ROOT and evidence to ``private_root``, outside the public media folder.
    """
    project_url = env.get("SUPABASE_PROJECT_URL", "").rstrip("/")
    keys = {
        "access_key": env.get("SUPABASE_STORAGE_ACCESS_KEY_ID", ""),
        "secret_key": env.get("SUPABASE_STORAGE_SECRET_ACCESS_KEY", ""),
    }
    storages = {
        "default": {"BACKEND": LOCAL},
        "evidence": {"BACKEND": LOCAL, "OPTIONS": {"location": private_root, "base_url": None}},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    use_supabase = (
        env_true(env.get("USE_SUPABASE_STORAGE", ""))
        and project_url
        and all(keys.values())
        and not running_tests
    )
    if not use_supabase:
        return storages

    public_bucket = env.get("SUPABASE_PUBLIC_BUCKET") or "profile-photos"
    common = {
        **keys,
        "endpoint_url": env.get("SUPABASE_STORAGE_ENDPOINT") or f"{project_url}/storage/v1/s3",
        "region_name": env.get("SUPABASE_STORAGE_REGION", ""),
        "addressing_style": "path",
        "signature_version": "s3v4",
        "file_overwrite": False,  # a new upload with a taken name gets a unique name
        "default_acl": None,
    }
    storages["default"] = {
        "BACKEND": S3,
        "OPTIONS": {
            **common,
            "bucket_name": public_bucket,
            # Profile photos are public: link straight to Supabase's public object URL.
            "querystring_auth": False,
            "custom_domain": f"{project_url.split('://', 1)[-1]}/storage/v1/object/public/{public_bucket}",
        },
    }
    storages["evidence"] = {
        "BACKEND": S3,
        "OPTIONS": {
            **common,
            # Private bucket: only the server reads it, inside the permission-checked view.
            "bucket_name": env.get("SUPABASE_PRIVATE_BUCKET") or "evidence",
            "querystring_auth": True,
        },
    }
    return storages
