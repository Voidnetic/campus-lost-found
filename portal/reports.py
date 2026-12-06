"""Report queries for the admin/helpdesk reports page.

Each report is a class with one 'complex query' (joins, GROUP BY,
conditional aggregates or subqueries) written with the Django ORM.
Print the SQL a report produces with:

    from portal.reports import Report
    print(Report.get("by-zone").sql())

OOP: ABSTRACTION (Report is an abstract base class), INHERITANCE (every
report and ChartReport extend it), POLYMORPHISM (the page and the shell call
run()/sql()/chart() on any report the same way), CLASS REGISTRY via
__init_subclass__ (each subclass registers itself by its slug).
"""
from abc import ABC, abstractmethod
from datetime import timedelta

from django.db.models import (Avg, Count, DurationField, Exists, ExpressionWrapper, F,
                              OuterRef, Q)
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .models import Category, Claim, HandoverLog, Item, User


class Report(ABC):
    """One report on the reports page.

    Subclasses set `slug` and `title` and implement query(). run() returns the
    rows; a subclass that returns a single value (a total, an average)
    overrides run() instead.
    """

    slug = ""
    title = ""
    _registry = {}

    def __init_subclass__(cls, **kwargs):
        # Called automatically whenever a subclass is defined.
        super().__init_subclass__(**kwargs)
        if cls.slug:
            Report._registry[cls.slug] = cls

    @classmethod
    def get(cls, slug, **options):
        """Make a report by its slug, e.g. Report.get("stale", days=7)."""
        return cls._registry[slug](**options)

    @classmethod
    def all(cls):
        return [report_class() for report_class in cls._registry.values()]

    @abstractmethod
    def query(self):
        """The Django queryset for this report."""

    def run(self):
        return list(self.query())

    def sql(self):
        """The SQL the ORM sends to the database (for the report and viva)."""
        return str(self.query().query)

    def __str__(self):
        return self.title

    def __repr__(self):
        return f"<{type(self).__name__} '{self.slug}'>"


class ChartReport(Report):
    """A report that is also drawn as a Chart.js chart.

    OOP: MULTILEVEL INHERITANCE (Report -> ChartReport -> ItemsByCategory).
    Subclasses say which field gives the labels and which give the bars/lines.
    """

    label_field = ""
    series = {}  # chart series name -> field name

    @staticmethod
    def _value(row, name):
        return row[name] if isinstance(row, dict) else getattr(row, name)

    def format_label(self, value):
        """Overridden by reports whose labels need formatting (e.g. dates)."""
        return value

    def chart(self, rows=None):
        rows = self.run() if rows is None else rows
        data = {"labels": [self.format_label(self._value(r, self.label_field)) for r in rows]}
        for name, field_name in self.series.items():
            data[name] = [self._value(r, field_name) for r in rows]
        return data


# ---------------------------------------------------------------- KPIs

class Summary(Report):
    """KPI cards: totals by kind and status (one aggregate query)."""

    slug, title = "summary", "Summary"

    def query(self):
        return Item.objects.all()

    def run(self):
        return self.query().aggregate(
            total=Count("id"),
            lost=Count("id", filter=Q(kind=Item.Kind.LOST)),
            found=Count("id", filter=Q(kind=Item.Kind.FOUND)),
            open=Count("id", filter=Q(status=Item.Status.OPEN)),
            returned=Count("id", filter=Q(status=Item.Status.RETURNED)),
            pending_claims=Count("claims", filter=Q(claims__status=Claim.Status.PENDING)),
        )


# ---------------------------------------------------------------- the 7 queries

class ItemsByCategory(ChartReport):
    """Query 1: lost vs found per category, with how many were returned (JOIN + GROUP BY)."""

    slug, title = "by-category", "Items by category"
    label_field = "name"
    series = {"lost": "lost", "found": "found"}

    def query(self):
        return (
            Category.objects.annotate(
                lost=Count("items", filter=Q(items__kind=Item.Kind.LOST)),
                found=Count("items", filter=Q(items__kind=Item.Kind.FOUND)),
                returned=Count("items", filter=Q(items__status=Item.Status.RETURNED)),
            )
            .filter(Q(lost__gt=0) | Q(found__gt=0))
            .order_by("-lost", "-found")
        )


class ItemsByZone(ChartReport):
    """Query 2: hotspots, i.e. where things get lost and found (GROUP BY a joined column)."""

    slug, title = "by-zone", "Hotspots by campus zone"
    label_field = "zone"
    series = {"total": "total"}

    def query(self):
        return (
            Item.objects.values(zone=F("location__zone"))
            .annotate(
                lost=Count("id", filter=Q(kind=Item.Kind.LOST)),
                found=Count("id", filter=Q(kind=Item.Kind.FOUND)),
                total=Count("id"),
            )
            .order_by("-total")
        )


class MonthlyTrend(ChartReport):
    """Query 3: reports per month for the last N months (date truncation + GROUP BY)."""

    slug, title = "monthly", "Monthly trend"
    label_field = "month"
    series = {"lost": "lost", "found": "found"}

    def __init__(self, months=6):
        self.months = months

    def format_label(self, value):  # OOP: METHOD OVERRIDING
        return value.strftime("%b %Y")

    def query(self):
        since = timezone.localdate().replace(day=1) - timedelta(days=31 * (self.months - 1))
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


class AverageReturnTime(Report):
    """Query 4: average time from a found report to the handover (JOIN across 3 tables)."""

    slug, title = "return-time", "Average return time"

    def query(self):
        return HandoverLog.objects.annotate(
            duration=ExpressionWrapper(
                F("handed_over_at") - F("claim__item__created_at"), output_field=DurationField()
            )
        )

    def run(self):
        return self.query().aggregate(avg=Avg("duration"))["avg"]

    def days(self):
        """The average in days, rounded, or None when nothing was handed over yet."""
        avg = self.run()
        return round(avg.total_seconds() / 86400, 1) if avg else None


class StaleFoundItems(Report):
    """Query 5: found items still open after N days with NO claims at all (NOT EXISTS subquery)."""

    slug, title = "stale", "Unclaimed found items"

    def __init__(self, days=14):
        self.days = days

    def query(self):
        cutoff = timezone.now() - timedelta(days=self.days)
        has_claim = Claim.objects.filter(item=OuterRef("pk"))
        return (
            Item.objects.filter(kind=Item.Kind.FOUND, status=Item.Status.OPEN, created_at__lt=cutoff)
            .annotate(has_claim=Exists(has_claim))
            .filter(has_claim=False)
            .select_related("category", "location")
            .order_by("created_at")
        )


class StaffPerformance(Report):
    """Query 6: claims reviewed and handovers done per helpdesk member."""

    slug, title = "staff", "Helpdesk activity"

    def query(self):
        return (
            User.objects.filter(role__in=[User.Role.STAFF, User.Role.ADMIN])
            .annotate(
                reviewed=Count("reviewed_claims", distinct=True),
                handovers=Count("handovers_done", distinct=True),
            )
            .order_by("-handovers", "-reviewed")
        )


class TopReporters(Report):
    """Query 7: users who handed in the most found items (good samaritans)."""

    slug, title = "top-finders", "Top finders"

    def __init__(self, limit=5):
        self.limit = limit

    def query(self):
        return (
            User.objects.annotate(found_count=Count("items", filter=Q(items__kind=Item.Kind.FOUND)))
            .filter(found_count__gt=0)
            .order_by("-found_count")[:self.limit]
        )
