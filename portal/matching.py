"""Smart feature: automatic keyword and campus-zone match alerts.

When someone reports a LOST item, we look through open FOUND items (and the
other way round) and give each one a score:

    +1 per shared keyword (from title, description and keyword fields)
    +2 extra per shared word from the explicit "keywords" field
    +3 if both items are in the same category
    +2 if both are in the same campus zone (+1 more if it is the exact same place)
    -  items reported more than 30 days apart are skipped
    -  at least one shared word that is not a colour is required,
       and two of them if the items are in different categories

A score at or above settings.MATCH_SCORE_THRESHOLD sends a notification to
the people involved.
"""
import re
from datetime import timedelta

from django.conf import settings

from .models import Item, Notification

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "with",
    "my", "it", "is", "was", "i", "me", "near", "lost", "found", "item", "this",
    "that", "has", "have", "from", "by", "some", "one", "inside", "left", "be",
    "please", "contact", "if", "anyone", "its", "are", "were", "very", "small",
    "two", "kept", "somewhere", "around", "handed", "helpdesk", "student",
}

# Colours help the score but are not enough on their own ("black" earbuds vs a black cap).
COLOURS = {
    "black", "white", "blue", "red", "green", "grey", "gray", "silver", "gold", "pink",
    "brown", "navy", "yellow", "orange", "purple",
}

MAX_DAYS_APART = 30


def tokenize(text):
    """Lowercase words of 2+ characters, minus filler words."""
    words = re.findall(r"[a-z0-9][a-z0-9\-]+", (text or "").lower())
    return {w for w in words if w not in STOPWORDS}


def item_tokens(item):
    return tokenize(f"{item.title} {item.description} {item.keywords}")


def score_pair(a, b):
    """Return (score, shared_words) for two items of opposite kinds."""
    # Words from place names ("juice", "corner", "lab") are scored by the zone
    # bonus below, so they must not also count as shared description words.
    place_words = tokenize(f"{a.location.name} {a.location.zone} {b.location.name} {b.location.zone}")
    shared = (item_tokens(a) & item_tokens(b)) - place_words
    score = len(shared)

    strong = tokenize(a.keywords.replace(",", " ")) & tokenize(b.keywords.replace(",", " "))
    score += 2 * len(strong)

    if a.category_id == b.category_id:
        score += 3
    if a.location.zone.lower() == b.location.zone.lower():
        score += 2
        if a.location_id == b.location_id:
            score += 1
    return score, shared


def find_matches(item, limit=5):
    """Open items of the opposite kind that probably match this one, best first."""
    if item.kind == Item.Kind.LOST:
        opposite = Item.Kind.FOUND
    else:
        opposite = Item.Kind.LOST

    window = timedelta(days=MAX_DAYS_APART)
    candidates = (
        Item.objects.filter(
            kind=opposite,
            status=Item.Status.OPEN,
            date_occurred__gte=item.date_occurred - window,
            date_occurred__lte=item.date_occurred + window,
        )
        .exclude(reported_by=item.reported_by)
        .select_related("category", "location", "reported_by")
    )

    threshold = settings.MATCH_SCORE_THRESHOLD
    results = []
    for other in candidates:
        score, shared = score_pair(item, other)
        needed_words = 1 if other.category_id == item.category_id else 2
        if score >= threshold and len(shared - COLOURS) >= needed_words:
            results.append((other, score, sorted(shared)))
    results.sort(key=lambda r: r[1], reverse=True)
    return results[:limit]


def send_match_alerts(item):
    """Notify both reporters about each match. Returns how many matches were found."""
    matches = find_matches(item)
    for other, score, shared in matches:
        lost, found = (item, other) if item.kind == Item.Kind.LOST else (other, item)
        words = ", ".join(shared[:4]) or "same category and zone"
        Notification.objects.create(
            user=lost.reported_by,
            kind=Notification.Kind.MATCH,
            item=found,
            message=f'A found item "{found.title}" at {found.location.name} may be yours '
                    f"(matched on: {words}).",
        )
        Notification.objects.create(
            user=found.reported_by,
            kind=Notification.Kind.MATCH,
            item=lost,
            message=f'Someone lost "{lost.title}" near {lost.location.zone}. '
                    f"It may be the item you found.",
        )
    return len(matches)
