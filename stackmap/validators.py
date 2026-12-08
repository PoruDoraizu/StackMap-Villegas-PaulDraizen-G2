"""Shared validators for uploaded files."""

from django.core.exceptions import ValidationError

# The first bytes of each allowed file type. A renamed file (e.g. a program
# saved as "certificate.pdf") does not start with these and is rejected.
SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
}


def validate_file_content(upload):
    """Check that an uploaded file's content matches its extension."""
    extension = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    signatures = SIGNATURES.get(extension)
    if signatures is None:
        return
    position = upload.tell() if hasattr(upload, "tell") else 0
    upload.seek(0)
    head = upload.read(16)
    upload.seek(position)
    if not head.startswith(signatures):
        raise ValidationError(
            "The file content does not match its .%(ext)s extension. Upload the original file.",
            code="invalid_content",
            params={"ext": extension},
        )
