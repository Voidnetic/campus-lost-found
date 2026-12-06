"""Business rules for claims and handovers.

Each step runs inside transaction.atomic(): either every change is saved
(claim status, item status, notifications) or none of them are.
"""
from django.db import transaction
from django.utils import timezone

from .models import Claim, HandoverLog, Item, Notification


class WorkflowError(Exception):
    """Raised when an action is not allowed in the current state."""


def can_claim(user, item):
    if item.kind != Item.Kind.FOUND or not item.is_open:
        return False
    if item.reported_by_id == user.id:
        return False
    return not item.claims.filter(claimant=user).exists()


@transaction.atomic
def submit_claim(user, item, proof):
    item = Item.objects.select_for_update().get(pk=item.pk)
    if not can_claim(user, item):
        raise WorkflowError("You cannot claim this item.")
    claim = Claim.objects.create(item=item, claimant=user, proof=proof)
    Notification.objects.create(
        user=item.reported_by, kind=Notification.Kind.CLAIM, item=item,
        message=f'{user} has claimed "{item.title}". The helpdesk will verify it.',
    )
    return claim


@transaction.atomic
def review_claim(claim, reviewer, decision, note=""):
    claim = Claim.objects.select_for_update().select_related("item").get(pk=claim.pk)
    if claim.status != Claim.Status.PENDING:
        raise WorkflowError("This claim has already been reviewed.")
    item = claim.item
    if decision == Claim.Status.APPROVED and not item.is_open:
        raise WorkflowError("This item already has an approved claim.")

    claim.status = decision
    claim.reviewed_by = reviewer
    claim.reviewed_at = timezone.now()
    claim.review_note = note
    claim.save()

    if decision == Claim.Status.APPROVED:
        item.status = Item.Status.CLAIMED
        item.save(update_fields=["status", "updated_at"])
        Notification.objects.create(
            user=claim.claimant, kind=Notification.Kind.CLAIM, item=item,
            message=f'Your claim for "{item.title}" was approved. '
                    f"Collect it from the helpdesk with your university ID card.",
        )
        # Only one person can own the item: reject the other pending claims.
        for other in item.claims.filter(status=Claim.Status.PENDING).exclude(pk=claim.pk):
            other.status = Claim.Status.REJECTED
            other.reviewed_by = reviewer
            other.reviewed_at = timezone.now()
            other.review_note = "Another claim for this item was verified."
            other.save()
            Notification.objects.create(
                user=other.claimant, kind=Notification.Kind.CLAIM, item=item,
                message=f'Your claim for "{item.title}" was not approved.',
            )
    else:
        Notification.objects.create(
            user=claim.claimant, kind=Notification.Kind.CLAIM, item=item,
            message=f'Your claim for "{item.title}" was rejected.'
                    + (f" Note: {note}" if note else ""),
        )
    return claim


@transaction.atomic
def record_handover(claim, staff, received_by_name, id_checked, notes=""):
    claim = Claim.objects.select_for_update().select_related("item").get(pk=claim.pk)
    if claim.status != Claim.Status.APPROVED:
        raise WorkflowError("Only approved claims can be handed over.")
    if HandoverLog.objects.filter(claim=claim).exists():
        raise WorkflowError("This item has already been handed over.")
    log = HandoverLog.objects.create(
        claim=claim, handed_over_by=staff, received_by_name=received_by_name,
        id_checked=id_checked, notes=notes,
    )
    item = claim.item
    item.status = Item.Status.RETURNED
    item.save(update_fields=["status", "updated_at"])
    Notification.objects.create(
        user=claim.claimant, kind=Notification.Kind.CLAIM, item=item,
        message=f'"{item.title}" has been handed over to you. You can download the handover slip.',
    )
    if item.reported_by_id != claim.claimant_id:
        Notification.objects.create(
            user=item.reported_by, kind=Notification.Kind.SYSTEM, item=item,
            message=f'Thank you! "{item.title}", which you found, was returned to its owner.',
        )
    return log
