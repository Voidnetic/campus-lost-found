# OOP map

Where each object-oriented idea appears in the code, with something short to say about it in the viva. All paths are under `portal/`.

## The four pillars

| Concept | Where | What to say |
|---|---|---|
| **Abstraction** | `matching.py:112` `MatchRule(ABC)` | Every scoring signal must implement `points()`. The `Matcher` only knows this interface, not the individual rules. `MatchRule()` itself raises `TypeError`. |
| | `reports.py:26` `Report(ABC)` | Every report must implement `query()`. The page calls `run()`, `sql()` or `chart()` on any report. |
| | `services.py:44` `ClaimDecision(ABC)` | "What happens when a claim is reviewed", without saying which decision. |
| | `pdf.py:22` `PdfDocument(ABC)` | A PDF must provide `document_title` and `body()`; the base class does the rest. |
| **Encapsulation** | `services.py:123` `ClaimWorkflow` | Views can only call `submit`, `review` and `hand_over`. The checks (`_lock_item`, `_lock_claim`, `_require`) are private, so nobody can change a claim's status while skipping the rules. |
| | `matching.py:65` `ItemPair` | Computes the shared words once and hides them behind properties (`shared_words`, `same_zone`...). |
| | `matching.py:217` `Matcher` | Rules, threshold and date window are private (`_rules`, `_threshold`, `_window`). `rules` (line 231) is a read-only property that returns a tuple. |
| | `models.py:118` `Item.is_open`, `models.py:29` `User.is_helpdesk` | Properties: callers ask a question instead of comparing raw status/role strings. |
| **Inheritance** | `matching.py:129-178` | Five rules extend `MatchRule`. |
| | `reports.py:99-242` | Eight reports extend `Report` or `ChartReport`. |
| | `services.py:83` `Approval`, `services.py:110` `Rejection` | Both extend `ClaimDecision`. |
| | `pdf.py:72` `HandoverSlip(PdfDocument)` | Gets the heading, footer and table styling from the parent and only adds its own rows. |
| | `models.py:13` `User(AbstractUser)` | Reuses Django's login, password hashing and permissions, and adds `role`, `university_id`, `department`, `phone`. |
| | `services.py:23` `WorkflowError(Exception)` | A custom exception, so views catch exactly this error. |
| **Polymorphism** | `matching.py:234` `Matcher.score()` | `sum(rule.points(pair) for rule in self._rules)`: the same call runs different code for each rule. |
| | `services.py:71` `ClaimDecision.for_status()` | Returns an `Approval` or a `Rejection`. `review()` just calls `.apply()` on whatever it gets. |
| | `views.py` `report_dashboard` | Calls `run()` and `chart()` the same way on three different report classes. |
| | every `__str__` in `models.py` | `str(item)`, `str(claim)`... each class decides how it prints. |

## More OOP features

| Concept | Where | What to say |
|---|---|---|
| **Multilevel inheritance** | `matching.py:168` `SameLocationRule(SameZoneRule)` | `MatchRule` → `SameZoneRule` → `SameLocationRule`. |
| | `reports.py:71` `ChartReport` | `Report` → `ChartReport` → `ItemsByCategory` / `ItemsByZone` / `MonthlyTrend`. |
| **`super()`** | `matching.py:179` | `SameLocationRule` reuses its parent's zone check: an exact location only counts if the zone matched. |
| | `pdf.py:79`, `forms.py:17` | Child constructors call the parent constructor first. |
| **Method overriding** | `reports.py:168` `MonthlyTrend.format_label()` | Overrides the default label to show dates as "Dec 2026". |
| | `reports.py:99`, `reports.py:185` | `Summary` and `AverageReturnTime` override `run()` because they return one value, not rows. |
| | `services.py:88` `Approval.check()` | Overrides an optional hook; `Rejection` keeps the default. |
| **Multiple inheritance / mixins** | `forms.py:13` `BootstrapMixin` | Added to every form (`class SignUpForm(BootstrapMixin, UserCreationForm)`) to style all fields. |
| | `services.py:30` `NotifyMixin` | Gives `ClaimDecision` and `ClaimWorkflow` a `_notify()` helper. `ClaimDecision(NotifyMixin, ABC)` has two parents. |
| **Template method pattern** | `pdf.py:55` `PdfDocument.render()` | The fixed steps (title, body, footer) are in the parent; subclasses only fill in `body()`. |
| | `services.py:53` `ClaimDecision.apply()` | Saves the review the same way, then calls the subclass's `after_review()`. |
| **Composition ("has a")** | `matching.py:217` `Matcher` | A Matcher *has* a list of rules; swap the list to change how matching works (see `test_custom_rule_plugs_into_matcher`). |
| | `matching.py:272` `MatchNotifier` | Has a Matcher and adds notifications on top. |
| **Dunder methods / operator overloading** | `matching.py:187` `Match` | `@dataclass(order=True)` gives `<` and `>` by score, so `sorted()` works. `__iter__`, `__len__` and `__getitem__` let a `Match` be unpacked like a tuple. |
| | `reports.py` `Report.__str__` / `__repr__`, `matching.py` `MatchRule.__repr__` | Readable output in the shell: `<ItemsByZone 'by-zone'>`. |
| **Class methods / class attributes** | `matching.py:49` `Tokenizer` | The stop words are a class attribute; `Tokenizer.words()` is a class method. |
| | `reports.py` `Report.get()` / `Report.all()` | Build reports from the class without an object. |
| **`__init_subclass__` (class registry)** | `reports.py:38` | Each report subclass registers itself by its slug when Python defines it, so `Report.get("by-zone")` works with no hand-written list. |
| **Static methods** | `services.py:149` `ClaimWorkflow.can_claim()`, `reports.py:82` `ChartReport._value()` | Belong to the class but don't need `self`. |
| **Properties / cached properties** | `matching.py:80-100` `ItemPair` | `@cached_property` works a value out once per object. |
| **Nested classes / enums** | `models.py:16` `User.Role`, `models.py:74` `Item.Kind`, `models.py:78` `Item.Status` | Choices live inside the class they belong to. |
| **Decorators (higher-order functions)** | `decorators.py:8` `helpdesk_required`, `decorators.py:18` `admin_required` | Wrap a view with a role check, using `functools.wraps`. |

## Try it in the shell

```bash
python manage.py shell
```

```python
from portal.models import Item
from portal.matching import Matcher
from portal.reports import Report

lost = Item.objects.filter(kind="lost").first()
m = Matcher()
m.rules                      # the five rule objects
matches = m.find(lost)       # list of Match objects, best first
m.breakdown(lost, matches[0].item)   # points per rule

Report.all()                 # every report, registered automatically
print(Report.get("by-zone").sql())   # the SQL for one report
```

The tests in `tests.py` (`OOPDesignTests`) check the design itself: abstract classes can't be created, a new rule plugs into the Matcher, the score equals the sum of the rules, matches sort by score, the right decision class is picked, and all reports share one interface.
