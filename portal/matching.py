"""Smart feature: automatic keyword and campus-zone match alerts.

When someone reports a LOST item, we look through open FOUND items (and the
other way round) and give each one a score. Each scoring signal is its own
class (a MatchRule), and the Matcher adds them up:

    SharedWordsRule     +1 per shared word (title, description and keywords)
    KeywordRule         +2 extra per shared word from the explicit "keywords" field
    SameCategoryRule    +3 if both items are in the same category
    SameZoneRule        +2 if both are in the same campus zone
    SameLocationRule    +1 more if it is the exact same place

Items reported more than 30 days apart are skipped, and a pair needs at
least one shared word that is not a colour (two if the categories differ).
A score at or above settings.MATCH_SCORE_THRESHOLD sends a notification to
the people involved (MatchNotifier).

OOP: ABSTRACTION + INHERITANCE + POLYMORPHISM (MatchRule and its subclasses),
ENCAPSULATION (ItemPair, Matcher), COMPOSITION (Matcher has a list of rules,
MatchNotifier has a Matcher and a Notifier), DUNDER METHODS / OPERATOR OVERLOADING (Match).
"""
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import timedelta
from functools import cached_property

from django.conf import settings

from .models import Item, Notification
from .notifications import Notifier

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


class Tokenizer:
    """Turns free text into a set of meaningful lowercase words.

    OOP: CLASS ATTRIBUTES + CLASS METHODS. The word list belongs to the class,
    so a subclass could use different stop words without touching the rest.
    """

    stopwords = STOPWORDS
    pattern = re.compile(r"[a-z0-9][a-z0-9\-]+")

    @classmethod
    def words(cls, text):
        """Lowercase words of 2+ characters, minus filler words."""
        return {w for w in cls.pattern.findall((text or "").lower()) if w not in cls.stopwords}


class ItemPair:
    """A lost item and a found item being compared.

    OOP: ENCAPSULATION. The word sets are worked out once, inside the object,
    and every rule reads them through properties instead of recomputing them.
    """

    def __init__(self, a, b):
        self.a = a
        self.b = b

    @staticmethod
    def _text(item):
        return f"{item.title} {item.description} {item.keywords}"

    @cached_property
    def place_words(self):
        # Words from place names ("juice", "corner", "lab") are scored by the zone
        # rule, so they must not also count as shared description words.
        a, b = self.a.location, self.b.location
        return Tokenizer.words(f"{a.name} {a.zone} {b.name} {b.zone}")

    @cached_property
    def shared_words(self):
        common = Tokenizer.words(self._text(self.a)) & Tokenizer.words(self._text(self.b))
        return common - self.place_words

    @cached_property
    def shared_keywords(self):
        return (Tokenizer.words(self.a.keywords.replace(",", " "))
                & Tokenizer.words(self.b.keywords.replace(",", " ")))

    @property
    def same_category(self):
        return self.a.category_id == self.b.category_id

    @property
    def same_zone(self):
        return self.a.location.zone.lower() == self.b.location.zone.lower()

    @property
    def same_location(self):
        return self.a.location_id == self.b.location_id


# ---------------------------------------------------------------- scoring rules

class MatchRule(ABC):
    """One scoring signal. Every rule answers the same question: how many points?

    OOP: ABSTRACTION. MatchRule cannot be created on its own; each subclass
    must implement points(). The Matcher only ever talks to this interface.
    """

    label = "rule"

    @abstractmethod
    def points(self, pair: ItemPair) -> int:
        """Points this rule gives the pair (0 if it does not apply)."""

    def __repr__(self):
        return f"<{type(self).__name__}: {self.label}>"


class SharedWordsRule(MatchRule):
    """+1 per word the two reports have in common. OOP: INHERITANCE + POLYMORPHISM."""

    label = "shared words"

    def points(self, pair):
        return len(pair.shared_words)


class KeywordRule(MatchRule):
    """+2 extra per word shared in the explicit keywords field."""

    label = "shared keywords"
    weight = 2

    def points(self, pair):
        return self.weight * len(pair.shared_keywords)


class SameCategoryRule(MatchRule):
    """+3 when both items are in the same category."""

    label = "same category"
    bonus = 3

    def points(self, pair):
        return self.bonus if pair.same_category else 0


class SameZoneRule(MatchRule):
    """+2 when both items are in the same campus zone."""

    label = "same campus zone"
    bonus = 2

    def points(self, pair):
        return self.bonus if pair.same_zone else 0


class SameLocationRule(SameZoneRule):
    """+1 more for the exact same place. OOP: MULTILEVEL INHERITANCE + super().

    It extends SameZoneRule and reuses its zone check through super(): an exact
    location only counts when the zone matched too.
    """

    label = "exact same location"
    bonus = 1

    def points(self, pair):
        return self.bonus if super().points(pair) and pair.same_location else 0


DEFAULT_RULES = (SharedWordsRule(), KeywordRule(), SameCategoryRule(), SameZoneRule(), SameLocationRule())


# ---------------------------------------------------------------- results

@dataclass(order=True)
class Match:
    """One likely match.

    OOP: DUNDER METHODS / OPERATOR OVERLOADING. order=True makes matches
    comparable by score (so sorted() works on them), and __iter__, __len__ and
    __getitem__ let a Match be unpacked like a tuple, in Python and in templates:
    `for other, score, shared in matches`.
    """

    score: int
    item: Item = field(compare=False)
    shared: list = field(compare=False, default_factory=list)

    def _as_tuple(self):
        return (self.item, self.score, self.shared)

    def __iter__(self):
        return iter(self._as_tuple())

    def __len__(self):
        return 3

    def __getitem__(self, index):
        return self._as_tuple()[index]

    def __str__(self):
        return f"{self.item.title} (score {self.score})"


class Matcher:
    """Finds open items of the opposite kind that probably match an item.

    OOP: COMPOSITION + POLYMORPHISM. A Matcher is built from a list of
    MatchRule objects and calls points() on each one without knowing which
    rule it is. Adding a new signal means writing one new MatchRule subclass.
    """

    def __init__(self, rules=DEFAULT_RULES, threshold=None, max_days_apart=MAX_DAYS_APART):
        self._rules = list(rules)
        self._threshold = threshold if threshold is not None else settings.MATCH_SCORE_THRESHOLD
        self._window = timedelta(days=max_days_apart)

    @property
    def rules(self):
        return tuple(self._rules)  # read-only view; the list itself stays private

    def score(self, a, b):
        """Return (score, shared_words) for two items of opposite kinds."""
        pair = ItemPair(a, b)
        return sum(rule.points(pair) for rule in self._rules), pair.shared_words

    def breakdown(self, a, b):
        """Points per rule, e.g. {'same category': 3, ...}. Handy to show in the shell."""
        pair = ItemPair(a, b)
        return {rule.label: rule.points(pair) for rule in self._rules}

    def _candidates(self, item):
        opposite = Item.Kind.FOUND if item.kind == Item.Kind.LOST else Item.Kind.LOST
        return (
            Item.objects.filter(
                kind=opposite,
                status=Item.Status.OPEN,
                date_occurred__gte=item.date_occurred - self._window,
                date_occurred__lte=item.date_occurred + self._window,
            )
            .exclude(reported_by=item.reported_by)
            .select_related("category", "location", "reported_by")
        )

    @staticmethod
    def _has_enough_words(item, other, shared):
        needed = 1 if other.category_id == item.category_id else 2
        return len(shared - COLOURS) >= needed

    def find(self, item, limit=5):
        """Likely matches for this item, best first."""
        results = []
        for other in self._candidates(item):
            score, shared = self.score(item, other)
            if score >= self._threshold and self._has_enough_words(item, other, shared):
                results.append(Match(score, other, sorted(shared)))
        return sorted(results, reverse=True)[:limit]


class MatchNotifier:
    """Sends match alerts to both people. OOP: COMPOSITION (it has a Matcher)."""

    def __init__(self, matcher=None, notifier=None):
        self.matcher = matcher or Matcher()
        self.notifier = notifier or Notifier()

    def notify(self, item):
        """Notify both reporters about each match. Returns how many matches were found."""
        matches = self.matcher.find(item)
        for match in matches:
            lost, found = (item, match.item) if item.kind == Item.Kind.LOST else (match.item, item)
            self._send(lost, found, match.shared)
        return len(matches)

    def _send(self, lost, found, shared):
        words = ", ".join(shared[:4]) or "same category and zone"
        self.notifier.send(
            lost.reported_by,
            f'A found item "{found.title}" at {found.location.name} may be yours '
            f"(matched on: {words}).",
            kind=Notification.Kind.MATCH, item=found,
        )
        self.notifier.send(
            found.reported_by,
            f'Someone lost "{lost.title}" near {lost.location.zone}. '
            f"It may be the item you found.",
            kind=Notification.Kind.MATCH, item=lost,
        )


# Short names used by the tests and handy in `python manage.py shell`.
def tokenize(text):
    return Tokenizer.words(text)


def score_pair(a, b):
    return Matcher().score(a, b)


def find_matches(item, limit=5):
    return Matcher().find(item, limit)


def send_match_alerts(item):
    return MatchNotifier().notify(item)
