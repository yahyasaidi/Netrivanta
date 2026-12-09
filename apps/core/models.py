import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class TimeStampedModel(models.Model):
    """Abstract base that stamps every row with when it was created and last updated."""

    created_at = models.DateTimeField(default=timezone.now, editable=False)
    # auto_now writes the current time on every save automatically,
    # so we never have to remember to update it manually.
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ReferencedModel(TimeStampedModel):
    """Abstract base that gives each row a human-readable reference like INC-2026-000042.

    The reference is built from the primary key, which we don't know until after
    the first INSERT. So we write a temporary UUID placeholder first (to satisfy
    the unique constraint immediately), get a pk back from the database, then
    overwrite the placeholder with the real reference.

    Subclasses just need to set REFERENCE_PREFIX — e.g. "INC", "MNT", "INT".
    """

    REFERENCE_PREFIX = "REF"
    reference = models.CharField(max_length=24, unique=True, editable=False)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.reference:
            # Already has a reference — this is an update, nothing to do.
            return super().save(*args, **kwargs)

        # First save: write a unique placeholder so the INSERT succeeds.
        self.reference = f"tmp-{uuid.uuid4().hex[:16]}"
        super().save(*args, **kwargs)

        # Now we have a pk — build the real reference and patch it in.
        # Using .update() avoids triggering a full model save and any signals.
        year = timezone.localtime(self.created_at).year
        self.reference = f"{self.REFERENCE_PREFIX}-{year}-{self.pk:06d}"
        type(self).objects.filter(pk=self.pk).update(reference=self.reference)


class ActivityLog(models.Model):
    """An append-only record of important things that happened in the system.

    Every service function that changes significant state writes one row here.
    actor is None when the action came from the monitoring engine rather than
    a human — for example when an incident is resolved automatically on recovery.
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    action = models.CharField(max_length=60)       # e.g. "incident.created"
    target_type = models.CharField(max_length=40, blank=True)   # the model name
    target_id = models.BigIntegerField(null=True, blank=True)
    description = models.CharField(max_length=300)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["-created_at"], name="activity_created_idx")]
