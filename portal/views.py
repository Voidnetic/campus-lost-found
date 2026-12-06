import csv

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import reports
from .decorators import admin_required, helpdesk_required
from .forms import (CategoryForm, ClaimForm, ClaimReviewForm, HandoverForm, ItemForm,
                    ItemSearchForm, LocationForm, ProfileForm, SignUpForm, UserRoleForm)
from .matching import find_matches, send_match_alerts
from .models import (CampusLocation, Category, Claim, HandoverLog, Item, ItemImage,
                     Notification, User)
from .pdf import handover_slip
from .services import WorkflowError, can_claim, record_handover, review_claim, submit_claim


# ---------------------------------------------------------------- public

def home(request):
    stats = reports.summary()
    open_items = Item.objects.filter(status=Item.Status.OPEN).select_related("category", "location")
    recent_found = open_items.filter(kind=Item.Kind.FOUND).prefetch_related("images")[:6]
    recent_lost = open_items.filter(kind=Item.Kind.LOST)[:4]
    categories = Category.objects.annotate(
        open_count=Count("items", filter=Q(items__status=Item.Status.OPEN))
    ).order_by("-open_count")[:7]
    avg = reports.average_return_time()
    return render(request, "portal/home.html", {
        "stats": stats, "recent_found": recent_found, "recent_lost": recent_lost,
        "categories": categories, "search_form": ItemSearchForm(),
        "avg_return_days": round(avg.total_seconds() / 86400, 1) if avg else None,
        "zone_count": CampusLocation.objects.values("zone").distinct().count(),
        # (left %, duration s, delay s) for the floating sparkles in the hero
        "particles": [(5 + i * 6.3 % 90, 9 + i % 5 * 2, -(i * 1.7)) for i in range(14)],
    })


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome! Your account has been created.")
        return redirect("dashboard")
    return render(request, "registration/signup.html", {"form": form})


def item_list(request):
    form = ItemSearchForm(request.GET or None)
    items = Item.objects.select_related("category", "location").prefetch_related("images")
    if form.is_valid():
        d = form.cleaned_data
        if d["q"]:
            for word in d["q"].split():
                items = items.filter(Q(title__icontains=word) | Q(description__icontains=word)
                                     | Q(keywords__icontains=word))
        if d["kind"]:
            items = items.filter(kind=d["kind"])
        if d["category"]:
            items = items.filter(category=d["category"])
        if d["zone"]:
            items = items.filter(location__zone=d["zone"])
        if d["status"]:
            items = items.filter(status=d["status"])
    page = Paginator(items, 12).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "portal/item_list.html", {
        "form": form, "page": page, "querystring": query.urlencode(),
    })


def item_detail(request, pk):
    item = get_object_or_404(
        Item.objects.select_related("category", "location", "reported_by"), pk=pk
    )
    user = request.user
    ctx = {"item": item, "images": item.images.all()}
    if user.is_authenticated:
        is_owner = item.reported_by_id == user.id
        ctx.update({
            "is_owner": is_owner,
            "can_edit": is_owner or user.is_helpdesk,
            "can_claim": can_claim(user, item),
            "my_claim": item.claims.filter(claimant=user).first(),
        })
        if is_owner or user.is_helpdesk:
            ctx["claims"] = item.claims.select_related("claimant", "reviewed_by")
            if item.is_open:
                ctx["matches"] = find_matches(item)
    return render(request, "portal/item_detail.html", ctx)


# ---------------------------------------------------------------- members

@login_required
def dashboard(request):
    user = request.user
    ctx = {
        "my_items": user.items.select_related("category", "location")[:8],
        "my_claims": user.claims.select_related("item")[:8],
        "notifications": user.notifications.select_related("item")[:5],
    }
    if user.is_helpdesk:
        ctx["pending_claims"] = (Claim.objects.filter(status=Claim.Status.PENDING)
                                 .select_related("item", "claimant")[:10])
        ctx["awaiting_handover"] = (Claim.objects.filter(status=Claim.Status.APPROVED,
                                                         handover__isnull=True)
                                    .select_related("item", "claimant")[:10])
        ctx["stats"] = reports.summary()
    return render(request, "portal/dashboard.html", ctx)


@login_required
def item_create(request):
    form = ItemForm(request.POST or None, request.FILES or None,
                    initial={"kind": request.GET.get("kind", "lost")})
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.reported_by = request.user
        item.save()
        for photo in form.cleaned_data["photos"]:
            ItemImage.objects.create(item=item, image=photo)
        count = send_match_alerts(item)
        if count:
            messages.info(request, f"We found {count} possible match(es)! Check your notifications.")
        messages.success(request, "Your report has been posted.")
        return redirect(item)
    return render(request, "portal/item_form.html", {"form": form, "title": "Report an item"})


def _editable_item(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if not (item.reported_by_id == request.user.id or request.user.is_helpdesk):
        raise PermissionDenied
    return item


@login_required
def item_edit(request, pk):
    item = _editable_item(request, pk)
    form = ItemForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        form.save()
        room = 4 - item.images.count()
        for photo in form.cleaned_data["photos"][:max(room, 0)]:
            ItemImage.objects.create(item=item, image=photo)
        messages.success(request, "Item updated.")
        return redirect(item)
    return render(request, "portal/item_form.html", {"form": form, "title": "Edit item", "item": item})


@login_required
def item_delete(request, pk):
    item = _editable_item(request, pk)
    if request.method == "POST":
        item.delete()
        messages.success(request, "Item deleted.")
        return redirect("dashboard")
    return render(request, "portal/confirm_delete.html", {"object": item, "cancel_url": item.get_absolute_url()})


@login_required
@require_POST
def item_close(request, pk):
    """Owner of a lost report marks it as found/resolved, or helpdesk closes a stale report."""
    item = _editable_item(request, pk)
    item.status = Item.Status.CLOSED
    item.save(update_fields=["status", "updated_at"])
    messages.success(request, "Report closed.")
    return redirect(item)


@login_required
def claim_create(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if not can_claim(request.user, item):
        messages.error(request, "You cannot claim this item.")
        return redirect(item)
    form = ClaimForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            submit_claim(request.user, item, form.cleaned_data["proof"])
        except WorkflowError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "Claim submitted. The helpdesk will review it.")
        return redirect(item)
    return render(request, "portal/claim_form.html", {"form": form, "item": item})


@login_required
def my_claims(request):
    claims = request.user.claims.select_related("item", "item__location", "handover")
    return render(request, "portal/my_claims.html", {"claims": claims})


@login_required
def notifications(request):
    notes = request.user.notifications.select_related("item")
    page = Paginator(notes, 20).get_page(request.GET.get("page"))
    return render(request, "portal/notifications.html", {"page": page})


@login_required
def notification_open(request, pk):
    note = get_object_or_404(Notification, pk=pk, user=request.user)
    note.is_read = True
    note.save(update_fields=["is_read"])
    return redirect(note.item if note.item else "notifications")


@login_required
@require_POST
def notifications_read_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect("notifications")


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("profile")
    return render(request, "portal/profile.html", {"form": form})


# ---------------------------------------------------------------- helpdesk

@helpdesk_required
def claim_queue(request):
    status = request.GET.get("status", Claim.Status.PENDING)
    claims = Claim.objects.select_related("item", "claimant", "reviewed_by")
    if status:
        claims = claims.filter(status=status)
    page = Paginator(claims, 20).get_page(request.GET.get("page"))
    return render(request, "portal/claim_queue.html", {
        "page": page, "status": status, "statuses": Claim.Status.choices,
    })


@helpdesk_required
def claim_review(request, pk):
    claim = get_object_or_404(Claim.objects.select_related("item", "claimant"), pk=pk)
    review_form = ClaimReviewForm(request.POST or None)
    if request.method == "POST" and review_form.is_valid():
        try:
            review_claim(claim, request.user, review_form.cleaned_data["decision"],
                         review_form.cleaned_data["note"])
        except WorkflowError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "Claim reviewed.")
        return redirect("claim_review", pk=claim.pk)
    handover = getattr(claim, "handover", None)  # None until the item is handed over
    return render(request, "portal/claim_review.html", {
        "claim": claim, "review_form": review_form,
        "handover_form": HandoverForm(initial={
            "received_by_name": claim.claimant.get_full_name(),
            "id_checked": claim.claimant.university_id,
        }),
        "handover": handover,
    })


@helpdesk_required
@require_POST
def handover_create(request, pk):
    claim = get_object_or_404(Claim, pk=pk)
    form = HandoverForm(request.POST)
    if form.is_valid():
        try:
            record_handover(claim, request.user, **form.cleaned_data)
        except WorkflowError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "Handover recorded. You can print the slip now.")
    else:
        messages.error(request, "Please fill in the receiver's name and ID number.")
    return redirect("claim_review", pk=claim.pk)


@login_required
def handover_pdf(request, pk):
    log = get_object_or_404(HandoverLog.objects.select_related(
        "claim__item__category", "claim__item__location", "claim__claimant", "handed_over_by"), pk=pk)
    if not (request.user.is_helpdesk or log.claim.claimant_id == request.user.id):
        raise PermissionDenied
    response = HttpResponse(handover_slip(log), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="handover-HO-{log.pk:05d}.pdf"'
    return response


@helpdesk_required
def handover_list(request):
    logs = HandoverLog.objects.select_related("claim__item", "claim__claimant", "handed_over_by")
    page = Paginator(logs, 20).get_page(request.GET.get("page"))
    return render(request, "portal/handover_list.html", {"page": page})


@helpdesk_required
def report_dashboard(request):
    by_category = list(reports.items_by_category())
    by_zone = list(reports.items_by_zone())
    trend = list(reports.monthly_trend())
    avg = reports.average_return_time()
    return render(request, "portal/reports.html", {
        "stats": reports.summary(),
        "by_category": by_category,
        "by_zone": by_zone,
        "avg_return_days": round(avg.total_seconds() / 86400, 1) if avg else None,
        "stale": reports.stale_found_items()[:10],
        "staff": reports.staff_performance(),
        "top_reporters": reports.top_reporters(),
        "chart": {
            "cat_labels": [c.name for c in by_category],
            "cat_lost": [c.lost for c in by_category],
            "cat_found": [c.found for c in by_category],
            "zone_labels": [z["zone"] for z in by_zone],
            "zone_total": [z["total"] for z in by_zone],
            "month_labels": [t["month"].strftime("%b %Y") for t in trend],
            "month_lost": [t["lost"] for t in trend],
            "month_found": [t["found"] for t in trend],
        },
    })


@helpdesk_required
def export_items_csv(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="lost-found-items.csv"'
    writer = csv.writer(response)
    writer.writerow(["ID", "Type", "Title", "Category", "Location", "Zone", "Date",
                     "Status", "Reported by", "Reported on"])
    for i in Item.objects.select_related("category", "location", "reported_by"):
        writer.writerow([i.pk, i.get_kind_display(), i.title, i.category.name, i.location.name,
                         i.location.zone, i.date_occurred, i.get_status_display(),
                         i.reported_by.username, i.created_at.strftime("%Y-%m-%d %H:%M")])
    return response


# ---------------------------------------------------------------- admin

MANAGED = {
    "categories": (Category, CategoryForm, "Categories"),
    "locations": (CampusLocation, LocationForm, "Campus locations"),
}


@admin_required
def manage_list(request, kind):
    model, _, label = MANAGED.get(kind) or (None, None, None)
    if model is None:
        raise Http404
    return render(request, "portal/manage_list.html", {
        "objects": model.objects.all(), "kind": kind, "label": label,
    })


@admin_required
def manage_edit(request, kind, pk=None):
    model, form_class, label = MANAGED.get(kind) or (None, None, None)
    if model is None:
        raise Http404
    obj = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Saved.")
        return redirect("manage_list", kind=kind)
    return render(request, "portal/manage_form.html", {"form": form, "label": label, "kind": kind, "obj": obj})


@admin_required
def manage_delete(request, kind, pk):
    model, _, label = MANAGED.get(kind) or (None, None, None)
    if model is None:
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    if request.method == "POST":
        if obj.items.exists():
            messages.error(request, f"Cannot delete: {obj.items.count()} item(s) still use it.")
        else:
            obj.delete()
            messages.success(request, "Deleted.")
        return redirect("manage_list", kind=kind)
    return render(request, "portal/confirm_delete.html", {
        "object": obj, "cancel_url": reverse("manage_list", args=[kind]),
    })


@admin_required
def user_list(request):
    users = User.objects.order_by("role", "username")
    q = request.GET.get("q", "").strip()
    if q:
        users = users.filter(Q(username__icontains=q) | Q(first_name__icontains=q)
                             | Q(last_name__icontains=q) | Q(university_id__icontains=q))
    page = Paginator(users, 25).get_page(request.GET.get("page"))
    return render(request, "portal/user_list.html", {"page": page, "q": q})


@admin_required
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = UserRoleForm(request.POST or None, instance=target)
    if request.method == "POST" and form.is_valid():
        if target == request.user and (form.cleaned_data["role"] != User.Role.ADMIN
                                       or not form.cleaned_data["is_active"]):
            messages.error(request, "You cannot remove your own admin access.")
        else:
            form.save()
            messages.success(request, f"{target} updated.")
            return redirect("user_list")
    return render(request, "portal/user_form.html", {"form": form, "target": target})
