"""Database models for the Campus Lost & Found Portal.

The 8 tables:
    users, categories, campus_locations, items,
    item_images, claims, handover_logs, notifications
"""
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.urls import reverse
from django.utils import timezone


class User(AbstractUser):
    """A portal user. The role decides what they can do."""

    class Role(models.TextChoices):
        MEMBER = "member", "Student / Faculty"
        STAFF = "staff", "Helpdesk Staff"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    university_id = models.CharField("Student / Employee ID", max_length=30, blank=True)
    department = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)

    class Meta:
        db_table = "users"

    @property
    def is_helpdesk(self):
        """Helpdesk staff and admins can review claims and hand items over."""
        return self.role in (self.Role.STAFF, self.Role.ADMIN) or self.is_superuser

    @property
    def is_portal_admin(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    def __str__(self):
        return self.get_full_name() or self.username


class Category(models.Model):
    name = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "categories"
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class CampusLocation(models.Model):
    """A place on campus. Places in the same zone count as 'nearby' for matching."""

    name = models.CharField(max_length=100)
    zone = models.CharField(max_length=60, help_text="e.g. Academic Block, Hostels, Sports Complex")
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "campus_locations"
        ordering = ["zone", "name"]
        unique_together = [("name", "zone")]

    def __str__(self):
        return f"{self.name} ({self.zone})"


class Item(models.Model):
    """A lost or found report."""

    class Kind(models.TextChoices):
        LOST = "lost", "Lost"
        FOUND = "found", "Found"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLAIMED = "claimed", "Claim approved"
        RETURNED = "returned", "Returned to owner"
        CLOSED = "closed", "Closed"

    kind = models.CharField(max_length=5, choices=Kind.choices)
    title = models.CharField(max_length=120)
    description = models.TextField()
    keywords = models.CharField(
        max_length=200, blank=True, help_text="Comma separated, e.g. black, casio, fx-991"
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="items")
    location = models.ForeignKey(CampusLocation, on_delete=models.PROTECT, related_name="items")
    date_occurred = models.DateField("Date lost / found", default=timezone.localdate)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    reported_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="items")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "items"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["kind", "status"], name="item_kind_status_idx"),
            models.Index(fields=["title"], name="item_title_idx"),
            models.Index(fields=["date_occurred"], name="item_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=["lost", "found"]), name="item_kind_valid"
            ),
        ]

    def __str__(self):
        return f"[{self.get_kind_display()}] {self.title}"

    def get_absolute_url(self):
        return reverse("item_detail", args=[self.pk])

    @property
    def is_open(self):
        return self.status == self.Status.OPEN

    @property
    def cover_image(self):
        return self.images.first()


class ItemImage(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="items/%Y/%m/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "item_images"

    def __str__(self):
        return f"Image for {self.item}"


class Claim(models.Model):
    """Someone says a found item belongs to them. Helpdesk approves or rejects."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="claims")
    claimant = models.ForeignKey(User, on_delete=models.CASCADE, related_name="claims")
    proof = models.TextField(
        help_text="Describe something only the owner would know (marks, contents, serial no.)"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_claims"
    )
    review_note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "claims"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["item", "claimant"], name="one_claim_per_user_per_item")
        ]

    def __str__(self):
        return f"Claim #{self.pk} on {self.item.title} by {self.claimant}"


class HandoverLog(models.Model):
    """Record of the physical handover at the helpdesk."""

    claim = models.OneToOneField(Claim, on_delete=models.CASCADE, related_name="handover")
    handed_over_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="handovers_done")
    received_by_name = models.CharField(max_length=120)
    id_checked = models.CharField("ID card number checked", max_length=30)
    notes = models.CharField(max_length=200, blank=True)
    handed_over_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "handover_logs"
        ordering = ["-handed_over_at"]

    def __str__(self):
        return f"Handover of {self.claim.item.title} to {self.received_by_name}"


class Notification(models.Model):
    class Kind(models.TextChoices):
        MATCH = "match", "Possible match"
        CLAIM = "claim", "Claim update"
        SYSTEM = "system", "System"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SYSTEM)
    message = models.CharField(max_length=255)
    item = models.ForeignKey(Item, on_delete=models.CASCADE, null=True, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_read"], name="notif_user_read_idx")]

    def __str__(self):
        return f"To {self.user}: {self.message}"
