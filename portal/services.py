"""Business rules for claims and handovers.

Each step runs inside transaction.atomic(): either every change is saved
(claim status, item status, notifications) or none of them are.

    ClaimWorkflow   submit -> review (Approval or Rejection) -> hand_over
    ClaimDecision   abstract "what happens when a claim is reviewed"
      Approval        marks the item claimed and rejects the other pending claims
      Rejection       tells the claimant why

OOP: ENCAPSULATION (ClaimWorkflow keeps its rules in private methods and
exposes four public actions), ABSTRACTION + POLYMORPHISM (ClaimDecision),
INHERITANCE + MIXIN (NotifyMixin), CUSTOM EXCEPTION (WorkflowError).
"""
from abc import ABC, abstractmethod

from django.db import transaction
from django.utils import timezone

from .models import Claim, HandoverLog, Item, Notification
from .notifications import Notifier


class WorkflowError(Exception):
    """Raised when an action is not allowed in the current state.

    OOP: INHERITANCE from Exception, so views can catch exactly this error.
    """


class NotifyMixin:
    """Gives any class a short way to send a notification (on the site and by email).

    OOP: MIXIN (multiple inheritance). Added to classes that also have another
    parent, e.g. `class ClaimDecision(NotifyMixin, ABC)`.
    """

    notifier = Notifier()

    def _notify(self, user, item, message, kind=Notification.Kind.CLAIM):
        self.notifier.send(user, message, kind=kind, item=item)


# ---------------------------------------------------------------- review decisions

class ClaimDecision(NotifyMixin, ABC):
    """What happens when the helpdesk reviews a claim.

    OOP: ABSTRACTION. apply() is the shared template (save the review), and
    each subclass fills in after_review() with its own consequences.
    """

    status = None  # set by each subclass

    def apply(self, claim, reviewer, note=""):
        self.check(claim)
        claim.status = self.status
        claim.reviewed_by = reviewer
        claim.reviewed_at = timezone.now()
        claim.review_note = note
        claim.save()
        self.after_review(claim, reviewer, note)
        return claim

    def check(self, claim):
        """Raise WorkflowError if this decision is not allowed. Subclasses may override."""

    @abstractmethod
    def after_review(self, claim, reviewer, note):
        """Item changes and notifications for this kind of decision."""

    @classmethod
    def for_status(cls, status):
        """Pick the right subclass for a form value ('approved' / 'rejected').

        OOP: POLYMORPHISM. The caller gets back an object and calls apply()
        on it without caring which decision it is.
        """
        for decision in cls.__subclasses__():
            if decision.status == status:
                return decision()
        raise WorkflowError(f"Unknown decision: {status}")


class Approval(ClaimDecision):
    """Approve: the item is claimed, and every other pending claim is rejected."""

    status = Claim.Status.APPROVED

    def check(self, claim):
        if not claim.item.is_open:
            raise WorkflowError("This item already has an approved claim.")

    def after_review(self, claim, reviewer, note):
        item = claim.item
        item.status = Item.Status.CLAIMED
        item.save(update_fields=["status", "updated_at"])
        self._notify(claim.claimant, item,
                     f'Your claim for "{item.title}" was approved. '
                     f"Collect it from the helpdesk with your university ID card.")
        # Only one person can own the item: reject the other pending claims.
        others = item.claims.filter(status=Claim.Status.PENDING).exclude(pk=claim.pk)
        for other in others:
            other.status = Claim.Status.REJECTED
            other.reviewed_by = reviewer
            other.reviewed_at = timezone.now()
            other.review_note = "Another claim for this item was verified."
            other.save()
            self._notify(other.claimant, item, f'Your claim for "{item.title}" was not approved.')


class Rejection(ClaimDecision):
    """Reject: only the claimant is told, with the staff note if there is one."""

    status = Claim.Status.REJECTED

    def after_review(self, claim, reviewer, note):
        self._notify(claim.claimant, claim.item,
                     f'Your claim for "{claim.item.title}" was rejected.'
                     + (f" Note: {note}" if note else ""))


# ---------------------------------------------------------------- the workflow

class ClaimWorkflow(NotifyMixin):
    """The full life of a claim: submit, review, hand over.

    OOP: ENCAPSULATION. Views call the four public methods; the checks
    (_lock_item, _lock_claim, _require) are private helpers, so no view can
    change a claim's status without going through the rules.
    """

    # ---- checks (private)

    @staticmethod
    def _lock_item(item):
        return Item.objects.select_for_update().get(pk=item.pk)

    @staticmethod
    def _lock_claim(claim):
        return Claim.objects.select_for_update().select_related("item").get(pk=claim.pk)

    @staticmethod
    def _require(condition, message):
        if not condition:
            raise WorkflowError(message)

    # ---- public actions

    @staticmethod
    def can_claim(user, item):
        if item.kind != Item.Kind.FOUND or not item.is_open:
            return False
        if item.reported_by_id == user.id:
            return False
        return not item.claims.filter(claimant=user).exists()

    @transaction.atomic
    def submit(self, user, item, proof):
        item = self._lock_item(item)
        self._require(self.can_claim(user, item), "You cannot claim this item.")
        claim = Claim.objects.create(item=item, claimant=user, proof=proof)
        self._notify(item.reported_by, item,
                     f'{user} has claimed "{item.title}". The helpdesk will verify it.')
        return claim

    @transaction.atomic
    def review(self, claim, reviewer, decision, note=""):
        claim = self._lock_claim(claim)
        self._require(claim.status == Claim.Status.PENDING, "This claim has already been reviewed.")
        return ClaimDecision.for_status(decision).apply(claim, reviewer, note)

    @transaction.atomic
    def hand_over(self, claim, staff, received_by_name, id_checked, notes=""):
        claim = self._lock_claim(claim)
        self._require(claim.status == Claim.Status.APPROVED, "Only approved claims can be handed over.")
        self._require(not HandoverLog.objects.filter(claim=claim).exists(),
                      "This item has already been handed over.")
        log = HandoverLog.objects.create(
            claim=claim, handed_over_by=staff, received_by_name=received_by_name,
            id_checked=id_checked, notes=notes,
        )
        item = claim.item
        item.status = Item.Status.RETURNED
        item.save(update_fields=["status", "updated_at"])
        self._notify(claim.claimant, item,
                     f'"{item.title}" has been handed over to you. You can download the handover slip.')
        if item.reported_by_id != claim.claimant_id:
            self._notify(item.reported_by, item,
                         f'Thank you! "{item.title}", which you found, was returned to its owner.',
                         kind=Notification.Kind.SYSTEM)
        return log


# Short names used by the seed command and the tests.
workflow = ClaimWorkflow()
can_claim = ClaimWorkflow.can_claim
submit_claim = workflow.submit
review_claim = workflow.review
record_handover = workflow.hand_over
