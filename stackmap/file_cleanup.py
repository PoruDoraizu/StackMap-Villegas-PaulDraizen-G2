"""Remove uploaded files from storage when they stop being used.

Django never deletes a stored file on its own, so replacing a profile photo or
an evidence file, clearing it, or deleting the record (directly or through a
cascade) used to leave the old file behind. These signal handlers delete the
old file, but only after the database transaction commits: if the save is
rolled back, the record still points at the old file and it is kept.
"""

import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save

logger = logging.getLogger(__name__)


def _delete_file(storage, name):
    if not name:
        return

    def remove():
        try:
            storage.delete(name)
        except Exception:  # Storage outage must not break the user's request.
            logger.exception("Could not delete unused file %s", name)

    transaction.on_commit(remove)


def track_file_field(model, field_name):
    """Delete the file in ``model.field_name`` once it is replaced, cleared or its record is deleted."""
    uid = f"{model._meta.label}.{field_name}"

    def remember_old_file(sender, instance, raw=False, **kwargs):
        if raw or instance._state.adding or not instance.pk:
            return
        old = sender._default_manager.filter(pk=instance.pk).values_list(field_name, flat=True).first()
        instance.__dict__[f"_old_{field_name}"] = old or ""

    def delete_replaced_file(sender, instance, raw=False, **kwargs):
        old = instance.__dict__.pop(f"_old_{field_name}", "")
        new = getattr(instance, field_name)
        if old and old != (new.name or ""):
            _delete_file(new.storage, old)

    def delete_file_with_record(sender, instance, **kwargs):
        field_file = getattr(instance, field_name)
        if field_file:
            _delete_file(field_file.storage, field_file.name)

    pre_save.connect(remember_old_file, sender=model, weak=False, dispatch_uid=f"{uid}.pre_save")
    post_save.connect(delete_replaced_file, sender=model, weak=False, dispatch_uid=f"{uid}.post_save")
    post_delete.connect(delete_file_with_record, sender=model, weak=False, dispatch_uid=f"{uid}.post_delete")
