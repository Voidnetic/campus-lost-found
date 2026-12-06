"""Report queries for the admin/helpdesk reports page.

Each function is one 'complex query' (joins, GROUP BY, conditional
aggregates or subqueries) done through the Django ORM. The SQL each one
produces can be printed with str(queryset.query) for the report/viva.
"""
from datetime import timedelta

from django.db.models import (Avg, Count, DurationField, Exists, ExpressionWrapper, F,
                              OuterRef, Q)
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .models import Category, Claim, HandoverLog, Item, User


def summary():
    """KPI cards: totals by kind and status."""
    return Item.objects.aggregate(
        total=Count("id"),
        lost=Count("id", filter=Q(kind=Item.Kind.LOST)),
        found=Count("id", filter=Q(kind=Item.Kind.FOUND)),
        open=Count("id", filter=Q(status=Item.Status.OPEN)),
        returned=Count("id", filter=Q(status=Item.Status.RETURNED)),
        pending_claims=Count("claims", filter=Q(claims__status=Claim.Status.PENDING)),
    )


def items_by_category():
    """Query 1: lost vs found per category, with how many were returned (JOIN + GROUP BY)."""
    return (
        Category.objects.annotate(
            lost=Count("items", filter=Q(items__kind=Item.Kind.LOST)),
            found=Count("items", filter=Q(items__kind=Item.Kind.FOUND)),
            returned=Count("items", filter=Q(items__status=Item.Status.RETURNED)),
        )
        .filter(Q(lost__gt=0) | Q(found__gt=0))
        .order_by("-lost", "-found")
    )


def items_by_zone():
    """Query 2: hotspots, i.e. where things get lost and found (GROUP BY a joined column)."""
    return (
        Item.objects.values(zone=F("location__zone"))
        .annotate(
            lost=Count("id", filter=Q(kind=Item.Kind.LOST)),
            found=Count("id", filter=Q(kind=Item.Kind.FOUND)),
            total=Count("id"),
        )
        .order_by("-total")
    )


def monthly_trend(months=6):
    """Query 3: reports per month for the last N months (date truncation + GROUP BY)."""
    since = timezone.localdate().replace(day=1) - timedelta(days=31 * (months - 1))
    return (
        Item.objects.filter(created_at__date__gte=since)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(
            lost=Count("id", filter=Q(kind=Item.Kind.LOST)),
            found=Count("id", filter=Q(kind=Item.Kind.FOUND)),
        )
        .order_by("month")
    )


def average_return_time():
    """Query 4: average time from a found report to the handover (JOIN across 3 tables)."""
    result = HandoverLog.objects.annotate(
        duration=ExpressionWrapper(
            F("handed_over_at") - F("claim__item__created_at"), output_field=DurationField()
        )
    ).aggregate(avg=Avg("duration"))
    return result["avg"]


def stale_found_items(days=14):
    """Query 5: found items still open after N days with NO claims at all (NOT EXISTS subquery)."""
    cutoff = timezone.now() - timedelta(days=days)
    has_claim = Claim.objects.filter(item=OuterRef("pk"))
    return (
        Item.objects.filter(kind=Item.Kind.FOUND, status=Item.Status.OPEN, created_at__lt=cutoff)
        .annotate(has_claim=Exists(has_claim))
        .filter(has_claim=False)
        .select_related("category", "location")
        .order_by("created_at")
    )


def staff_performance():
    """Query 6: claims reviewed and handovers done per helpdesk member."""
    return (
        User.objects.filter(role__in=[User.Role.STAFF, User.Role.ADMIN])
        .annotate(
            reviewed=Count("reviewed_claims", distinct=True),
            handovers=Count("handovers_done", distinct=True),
        )
        .order_by("-handovers", "-reviewed")
    )


def top_reporters(limit=5):
    """Query 7: users who handed in the most found items (good samaritans)."""
    return (
        User.objects.annotate(found_count=Count("items", filter=Q(items__kind=Item.Kind.FOUND)))
        .filter(found_count__gt=0)
        .order_by("-found_count")[:limit]
    )
