# AirFind: Campus Lost & Found Portal, Air University H-11

A Django web app that replaces "has anyone seen my calculator?" messages in random WhatsApp groups. Students and faculty report lost or found items, the portal **automatically alerts people when a likely match is posted**, and the Student Helpdesk verifies claims and records each handover with a printable PDF slip.

![Home page](docs/screenshots/1-home.png)

## Design

The site uses Air University branding: the logo blue (`#005C99`), a navy top bar and footer, gold buttons, and serif headings (Playfair Display) with Open Sans body text. The layout follows common university websites:
- **Homepage**: top link bar, logo header with search, blue main menu, a full-width campus photo banner with a large "LOST & FOUND" watermark, tabs (Lost something / Found something / Claim & collect / Helpdesk staff), "Recently Found" and "Recently Lost" cards, three feature cards, a "right now" stats strip and a large footer.
- **Login and sign-up**: split screen, with the logo in a rounded tile on the left and the form on the right over a faint emblem pattern.

### Animations

All in `portal/static/portal/motion.css` and `site.js` (no extra libraries):
- A short logo intro the first time the site is opened in a browser session (click to skip).
- The AU logo is drawn in 3D (stacked layers) and turns with the mouse; the footer seal spins slowly.
- Homepage banner: the photo and the "LOST & FOUND" watermark move with the mouse and on scroll, the headline words slide up, and a floating tower photo card tilts in 3D with stat chips popping out of it.
- Cards and sections fade in as you scroll, numbers count up, item cards tilt under the mouse, and the menu sticks to the top.
- Login/sign-up: slow zoom on the campus photo and the form fields slide in one by one.
- Everything is switched off for people who turn on "reduce motion" in their system settings.

Fonts, Bootstrap, icons and Chart.js are bundled in `portal/static/vendor/`, so the site works without internet (handy for a demo on bad Wi-Fi).

### Campus photos

Put two photos in `portal/static/portal/img/` with exactly these names:

| File | Photo | Used on |
|---|---|---|
| `campus.jpg` | Wide photo, e.g. the H-11 main gate with the tower | Homepage banner |
| `campus-tower.jpg` | Tall photo of the tower building | Behind the logo on login/sign-up |

Without them the site still works: the banner shows a blue gradient and the login side panel is plain white. After adding them, refresh with Ctrl+F5.

![Sign up](docs/screenshots/10-signup.png)

## Features

| Area | What it does |
|---|---|
| Accounts | Sign up, log in with **username or email**, change password, **forgot password by email**, edit profile. Passwords hashed by Django (PBKDF2). |
| Roles | **Student/Faculty**, **Helpdesk Staff**, **Admin**, each with its own menu and access checks. |
| Items (CRUD) | Report lost/found items with category, campus location, date, keywords and up to 4 photos. Edit, close or delete your own reports. |
| Search | Keyword search plus filters for lost/found, category, campus zone and status, with pagination. |
| **Smart feature: match alerts** | When an item is posted, it is compared with open items of the opposite kind. Likely matches send a notification to both people and are listed on the item page. |
| Claims | Claim a found item by describing proof of ownership. One claim per person per item. |
| Helpdesk workflow | Claim queue → approve/reject (approving one automatically rejects the others) → record handover after checking the ID card. |
| PDF handover slip | ReportLab slip with slip/claim numbers and signature lines. |
| Notifications | Bell with unread count; match alerts and claim updates, also **sent by email** once Gmail is set up ([`docs/EMAIL_SETUP.md`](docs/EMAIL_SETUP.md)). |
| Reports | KPI cards, three Chart.js charts, recovery table, stale items, staff activity, top finders, CSV export, print view. |
| Admin | Manage users and roles, categories and campus locations (cannot delete one that is in use). Django admin at `/django-admin/`. |

## Roles

| Role | Can do |
|---|---|
| Student / Faculty | Report lost/found items, search, get match alerts, claim found items, download their own handover slip |
| Helpdesk Staff | Everything above, plus review claims, record handovers, view the handover log and reports, export CSV |
| Admin | Everything above, plus manage users/roles, categories and campus locations |

New sign-ups are always Student/Faculty. An admin promotes staff under **Helpdesk → Users & roles**.

### Photos of the items

`seed_demo` items get real photos from `portal/demo_photos/`, matched by file name (`black-backpack.jpg` → every "Black backpack" item). See [`portal/demo_photos/README.txt`](portal/demo_photos/README.txt). On a site that already has data, run `python manage.py add_item_photos`: it only adds photos to items without one and deletes nothing.

## Database (8 tables)

| Table | Purpose |
|---|---|
| `users` | Custom user with `role`, university ID, department, phone |
| `categories` | ID & Cards, Electronics, Calculators, … |
| `campus_locations` | A place (`CS Lab 1`) and its **zone** (`Academic Block A`) |
| `items` | A lost or found report (kind, title, description, keywords, category, location, date, status, reporter) |
| `item_images` | Photos for an item |
| `claims` | A user's claim on a found item, with proof and review status |
| `handover_logs` | The physical handover: who received it, which ID was checked, which staff member |
| `notifications` | Match alerts and claim updates per user |

```mermaid
erDiagram
    users ||--o{ items : reports
    users ||--o{ claims : makes
    users ||--o{ claims : reviews
    users ||--o{ handover_logs : "hands over"
    users ||--o{ notifications : receives
    categories ||--o{ items : groups
    campus_locations ||--o{ items : "lost/found at"
    items ||--o{ item_images : has
    items ||--o{ claims : "is claimed by"
    items ||--o{ notifications : "is about"
    claims ||--o| handover_logs : "ends with"
```

Constraints and indexes worth mentioning in the viva:
- `UNIQUE(item, claimant)`: a person can claim the same item only once.
- `UNIQUE(name, zone)` on locations; unique category names.
- `CHECK(kind IN ('lost','found'))` on items.
- Indexes on `items(kind, status)`, `items(title)`, `items(date_occurred)`, `notifications(user, is_read)`.
- `PROTECT` foreign keys: a category or location that is in use can't be deleted.
- Claim review and handover run inside `transaction.atomic()` with `select_for_update()`: claim status, item status and notifications are all saved or none are (`portal/services.py`).

## How the matching works (`portal/matching.py`)

When someone reports a **lost** item, the portal checks every **open found** item (and the other way round) reported within 30 days by someone else, and scores each one:

| Signal | Points |
|---|---|
| Each word shared between title + description + keywords (filler words removed) | +1 |
| Each word shared in the explicit *keywords* field | +2 more |
| Same category | +3 |
| Same campus zone (e.g. both in "Academic Block A") | +2 |
| Exact same location | +1 more |

A pair counts as a match when the score is at least `MATCH_SCORE_THRESHOLD` (5, in `settings.py`) **and**:
- they share at least one word that isn't a colour ("black earbuds" ≠ "black cap"),
- they share two such words if they are in different categories,
- place names are not counted as shared words, because the zone bonus already counts location.

Both people then get a notification, and the matches show on the item page with their score and the shared words.

![Match alerts](docs/screenshots/3-lost-item-matches.png)

## Setup (Windows, macOS or Linux)

You need **Python 3.12+**.

```bash
cd campus-lost-found
python -m venv venv
```

Activate it. On Windows: `venv\Scripts\activate`. On macOS/Linux: `source venv/bin/activate`.

```bash
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

On Windows use `copy .env.example .env` instead of `cp`. Open http://127.0.0.1:8000.

`seed_demo` creates 45 users, 12 categories, 18 campus locations, 150 items, about 75 claims, about 44 handovers and match notifications. Run `python manage.py seed_demo --reset` to start the demo data over.

### Demo accounts

| Role | Username | Password |
|---|---|---|
| Admin | `admin` | `admin123` |
| Helpdesk Staff | `helpdesk` | `helpdesk123` |
| Student | `student` | `student123` |
| Faculty | `faculty` | `faculty123` |

All 40 other seeded students use the password `student123`. Change these before deploying anywhere public.

### Using PostgreSQL instead of SQLite

1. `pip install "psycopg[binary]"`
2. Create a database, e.g. `lostfound`.
3. In `.env`: `DATABASE_URL=postgres://USER:PASSWORD@localhost:5432/lostfound`
4. `python manage.py migrate` and `python manage.py seed_demo`

## 5-minute demo script

1. **Home** (logged out): stats, recently found items, search for `casio`.
2. Log in as **student**. Report a *lost* item: "Casio fx-991ES calculator", category Calculators, location CS Department Lab 1, keywords `casio, fx-991`. If a matching found item exists, a "We found N possible matches" message appears. Open the item and show **Possible matches**.
3. Open a matching found item → **This is mine, claim it** → enter proof.
4. Log out, log in as **helpdesk**. The dashboard shows the pending claim. Open it → **Approve**.
5. Fill **Record handover** → **Confirm handover** → open the **Handover slip** PDF.
6. Log back in as **student**: the bell has notifications, and **My claims** has the slip.
7. As **admin**: **Helpdesk → Reports** (charts, CSV export), then **Users & roles** (promote someone to staff), then **Categories**.
8. Security: as student, type `/reports/` in the address bar → **403**.

## Reports and the "complex queries"

All are in `portal/reports.py`, written with the Django ORM. Each one is a `Report` subclass. Print its SQL in `python manage.py shell` with `from portal.reports import Report` then `print(Report.get("by-zone").sql())`.

1. `ItemsByCategory`: lost/found/returned per category (JOIN + GROUP BY + conditional COUNT)
2. `ItemsByZone`: hotspots per campus zone (GROUP BY on a joined column)
3. `MonthlyTrend`: lost vs found per month (date truncation + GROUP BY)
4. `AverageReturnTime`: average time from report to handover (JOIN across items → claims → handover_logs)
5. `StaleFoundItems`: found items unclaimed for 14+ days (NOT EXISTS subquery)
6. `StaffPerformance`: claims reviewed and handovers per staff member
7. `TopReporters`: users who handed in the most found items

![Reports](docs/screenshots/5-reports.png)

## Object-oriented design

The project's own logic is written as classes. [`docs/OOP_MAP.md`](docs/OOP_MAP.md) lists every OOP concept with its file and line number, for the report and the viva.

| Module | Classes | Shows |
|---|---|---|
| `matching.py` | `MatchRule` (abstract) and 5 rule subclasses, `ItemPair`, `Matcher`, `Match`, `MatchNotifier` | Abstraction, inheritance (multilevel), polymorphism, encapsulation, composition, operator overloading |
| `services.py` | `ClaimWorkflow`, `ClaimDecision` (abstract) with `Approval` and `Rejection`, `NotifyMixin`, `WorkflowError` | Encapsulation, polymorphism, mixins, template method, custom exception |
| `reports.py` | `Report` (abstract), `ChartReport`, 8 report classes | Abstraction, inheritance, polymorphism, self-registering subclasses |
| `pdf.py` | `PdfDocument` (abstract), `HandoverSlip` | Template method, inheritance |
| `notifications.py` | `Channel` (abstract), `InAppChannel`, `EmailChannel`, `Notifier` | Abstraction, polymorphism, composition |
| `backends.py` | `EmailOrUsernameBackend` extends Django's `ModelBackend` | Inheritance, method overriding |
| `models.py`, `forms.py` | 8 models (`User` extends `AbstractUser`), forms with `BootstrapMixin` | Inheritance, multiple inheritance, properties |

## Tests

```bash
python manage.py test
```

48 tests in `portal/tests.py`:
- **Unit**: tokenizer, scoring, match rules (same category + zone alone isn't enough, colour alone isn't enough, place names aren't counted twice, own/closed/old items ignored).
- **Workflow**: the full claim → approve → handover flow; you can't claim your own item, claim twice, claim a *lost* report, hand over an unapproved claim, or review a claim twice; approving one claim rejects the rest.
- **Password rules**: passwords that only share letters with the username are accepted; ones containing the username, name or email are rejected.
- **Login and email**: log in with username or email in any letter case, the full password-reset-by-email flow, match and claim emails, no emails to demo addresses or when email is off.
- **Security**: anonymous users are redirected to login; a student gets 403 on helpdesk/admin pages; staff can't manage users; you can't edit someone else's item or download someone else's slip.
- **OOP design**: abstract classes can't be created, a new rule plugs into the matcher, the score equals the sum of the rules, matches sort by score, the right decision class is chosen, all reports share one interface.
- **Integration**: sign-up, reporting with a photo and getting an alert, rejecting a fake image and a future date, search filters, reports page and CSV.

## Security checklist

- Passwords hashed (PBKDF2); CSRF tokens on every form; the ORM is used everywhere (no raw SQL), which prevents SQL injection; Django templates escape output (XSS).
- Role checks on every view (`portal/decorators.py`), not only hidden menu links.
- Uploads are checked on the server: JPG/PNG/WEBP only, 3 MB max, 4 per item, and Pillow verifies each one is a real image.
- Secrets live in `.env` (git-ignored). With `DJANGO_DEBUG=False`, secure cookies are enabled.
- Item reporters' names are only shown to logged-in users.

## Project structure

```
campus-lost-found/
├── manage.py
├── requirements.txt
├── .env.example            copy to .env
├── deploy/                 PythonAnywhere WSGI file
├── lostfound/              settings, root urls
├── portal/
│   ├── models.py           the 8 tables
│   ├── matching.py         smart match alerts (MatchRule classes, Matcher)
│   ├── services.py         claim/handover rules (ClaimWorkflow, Approval/Rejection)
│   ├── reports.py          report queries (Report classes)
│   ├── pdf.py              handover slip (PdfDocument, HandoverSlip)
│   ├── forms.py            forms + upload validation
│   ├── notifications.py    alerts on the site and by email (Notifier, channels)
│   ├── backends.py         log in with username or email
│   ├── validators.py       password rules
│   ├── decorators.py       role-based access
│   ├── views.py, urls.py
│   ├── tests.py
│   ├── management/commands/seed_demo.py
│   ├── templates/          Bootstrap 5 pages, split-screen login/sign-up, 403/404/500
│   └── static/             theme CSS, logo files, campus photos (img/), and bundled
│                           Bootstrap, Bootstrap Icons, Chart.js and fonts (vendor/)
└── docs/
    ├── OOP_MAP.md          every OOP concept with file and line
    ├── DEPLOY_PYTHONANYWHERE.md  step-by-step guide to put the site online
    ├── EMAIL_SETUP.md      sending real emails through Gmail
    └── screenshots/
```

## Putting it online

The project is ready for **PythonAnywhere** (free plan). Follow [`docs/DEPLOY_PYTHONANYWHERE.md`](docs/DEPLOY_PYTHONANYWHERE.md): it covers every click, the `.env` values, the WSGI file (`deploy/pythonanywhere_wsgi.py`), static and media files, updating after new commits, and fixes for common errors.

Online, `.env` must have `DJANGO_DEBUG=False`, a new `DJANGO_SECRET_KEY`, the site address in `DJANGO_ALLOWED_HOSTS`, and the same address with `https://` in `DJANGO_CSRF_TRUSTED_ORIGINS`. Run `python manage.py check --deploy` to check the settings.

## Possible future work

A QR code on the handover slip, auto-closing found items after 60 days with a scheduled command, image similarity for matching, and a REST API for a mobile app.
