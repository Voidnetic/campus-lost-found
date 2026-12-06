"""python manage.py seed_demo  -> fills the database with realistic demo data.

Creates the demo accounts listed in README.md, categories, campus locations
and about 150 lost/found reports with claims, handovers and notifications.
Run with --reset to wipe portal data first.
"""
import random
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from portal.matching import send_match_alerts
from portal.notifications import EmailChannel
from portal.models import (CampusLocation, Category, Claim, HandoverLog, Item, Notification,
                           User)
from portal.services import record_handover, review_claim

CATEGORIES = {
    "ID & Cards": "University ID cards, CNIC, ATM and transport cards",
    "Electronics": "Phones, earbuds, chargers, power banks, laptops",
    "Storage Devices": "USB drives, hard disks, memory cards",
    "Calculators": "Scientific and graphing calculators",
    "Books & Notes": "Textbooks, registers, lab manuals",
    "Bags": "Backpacks, laptop bags, pouches",
    "Bottles & Lunch Boxes": "Water bottles, tiffins, mugs",
    "Clothing": "Jackets, scarves, caps, shawls",
    "Keys": "Room, bike, car and hostel keys",
    "Jewellery & Watches": "Watches, rings, bracelets",
    "Stationery": "Geometry boxes, pens, lab coats",
    "Other": "Anything else",
}

LOCATIONS = [
    ("Main Library - Reading Hall", "Library"),
    ("Main Library - Computer Section", "Library"),
    ("CS Department Lab 1", "Academic Block A"),
    ("CS Department Lab 3", "Academic Block A"),
    ("Room A-204", "Academic Block A"),
    ("Main Auditorium", "Academic Block B"),
    ("Room B-110", "Academic Block B"),
    ("Electrical Engineering Lab", "Academic Block B"),
    ("Main Cafeteria", "Cafeteria & Food Court"),
    ("Juice Corner", "Cafeteria & Food Court"),
    ("Boys Hostel 1 Common Room", "Hostels"),
    ("Girls Hostel Lobby", "Hostels"),
    ("Cricket Ground", "Sports Complex"),
    ("Gymnasium", "Sports Complex"),
    ("Point (Bus) Stop - Main Gate", "Transport Area"),
    ("Parking Lot B", "Transport Area"),
    ("Admin Block Reception", "Admin Block"),
    ("Mosque Wudu Area", "Mosque"),
]

# (category, title, description, keywords)
ITEM_TEMPLATES = [
    ("ID & Cards", "University ID card", "Blue student card on a black lanyard.", "student card, lanyard, blue"),
    ("ID & Cards", "CNIC card", "National identity card, kept inside a clear plastic cover.", "cnic, identity card"),
    ("ID & Cards", "Bank ATM card", "Debit card with a sticker on the back.", "atm, debit card, bank"),
    ("Electronics", "Black wireless earbuds", "Earbuds in a black charging case with a small scratch on the lid.", "earbuds, black, case, bluetooth"),
    ("Electronics", "Samsung phone", "Samsung phone with a cracked screen protector and a clear cover.", "samsung, phone, mobile, cracked"),
    ("Electronics", "White phone charger", "Fast charger brick with a USB-C cable.", "charger, usb-c, white, cable"),
    ("Electronics", "Power bank 10000mAh", "Grey power bank with two USB ports.", "power bank, grey, 10000mah"),
    ("Electronics", "Laptop charger", "Dell laptop charger with a round pin.", "dell, laptop, charger"),
    ("Storage Devices", "SanDisk USB 32GB", "Small SanDisk USB drive, has final year project files.", "usb, sandisk, 32gb, flash drive"),
    ("Storage Devices", "Kingston USB drive", "Kingston 64GB USB with a red keychain.", "usb, kingston, 64gb, red keychain"),
    ("Storage Devices", "External hard drive", "Black Seagate 1TB external hard drive in a pouch.", "hard drive, seagate, 1tb, black"),
    ("Calculators", "Casio fx-991ES calculator", "Casio fx-991ES Plus, name scratched on the back cover.", "casio, fx-991, calculator, scientific"),
    ("Calculators", "Casio fx-82MS calculator", "Grey Casio calculator with a cracked slide cover.", "casio, fx-82, calculator, grey"),
    ("Books & Notes", "Data Structures textbook", "Data Structures and Algorithms book with highlighted pages.", "book, data structures, textbook"),
    ("Books & Notes", "Physics lab manual", "Physics lab manual with roll number on the first page.", "lab manual, physics"),
    ("Books & Notes", "Blue spiral register", "Spiral notebook with calculus notes.", "register, notebook, blue, calculus"),
    ("Bags", "Black backpack", "Black backpack with a laptop sleeve and a keychain.", "backpack, black, bag"),
    ("Bags", "Grey laptop bag", "Grey laptop bag, contains notebooks.", "laptop bag, grey"),
    ("Bags", "Small makeup pouch", "Pink pouch with a zip.", "pouch, pink"),
    ("Bottles & Lunch Boxes", "Steel water bottle", "Silver steel water bottle with stickers.", "bottle, steel, silver, stickers"),
    ("Bottles & Lunch Boxes", "Blue water bottle", "Blue plastic Milton bottle.", "bottle, blue, milton"),
    ("Bottles & Lunch Boxes", "Lunch box", "Green tiffin box with two compartments.", "lunch box, tiffin, green"),
    ("Clothing", "Navy blue jacket", "Navy blue zip-up jacket, size M.", "jacket, navy, blue, hoodie"),
    ("Clothing", "Brown shawl", "Brown woollen shawl.", "shawl, brown, wool"),
    ("Clothing", "Black cap", "Black baseball cap with a white logo.", "cap, black"),
    ("Keys", "Bike keys", "Honda bike keys on a red ring.", "keys, bike, honda, red"),
    ("Keys", "Hostel room keys", "Two keys on a ring with a numbered tag.", "keys, hostel, room"),
    ("Keys", "Car key", "Suzuki car key with a remote.", "car key, suzuki, remote"),
    ("Jewellery & Watches", "Silver wrist watch", "Silver Casio wrist watch with a metal strap.", "watch, silver, casio"),
    ("Jewellery & Watches", "Gold ring", "Small gold ring.", "ring, gold"),
    ("Stationery", "Geometry box", "Blue geometry box with compass and protractor.", "geometry box, compass, blue"),
    ("Stationery", "White lab coat", "Lab coat with a name tag on the pocket.", "lab coat, white"),
    ("Other", "Umbrella", "Black folding umbrella.", "umbrella, black"),
    ("Other", "Prescription glasses", "Black frame glasses in a brown case.", "glasses, spectacles, black frame"),
]

FIRST = ["Ali", "Ayesha", "Hamza", "Fatima", "Usman", "Zainab", "Bilal", "Maryam", "Hassan", "Hira",
         "Saad", "Iqra", "Omer", "Sana", "Ahmed", "Noor", "Talha", "Amna", "Abdullah", "Mahnoor",
         "Faizan", "Areeba", "Danish", "Laiba", "Umar", "Rida", "Shahzaib", "Eman", "Haris", "Kinza"]
LAST = ["Khan", "Ahmed", "Raza", "Malik", "Hussain", "Sheikh", "Butt", "Qureshi", "Siddiqui", "Javed",
        "Iqbal", "Chaudhry", "Mirza", "Abbasi", "Anwar"]
DEPARTMENTS = ["Computer Science", "Software Engineering", "Electrical Engineering", "Business Administration",
               "Mathematics", "Physics", "English", "Psychology"]

PROOFS = [
    "It has my name written on the back with a marker.",
    "There is a scratch near the corner and a sticker of a cat on it.",
    "My roll number is written on the first page and the lock screen has a photo of my brother.",
    "The keychain has a small football and the drive has a folder called FYP_Final.",
    "It has a dent near the cap and a Pakistan flag sticker.",
    "Inside the front pocket there is a receipt from the campus bookshop.",
]


class Command(BaseCommand):
    help = "Fill the database with demo data (users, items, claims, handovers)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete portal data first.")
        parser.add_argument("--items", type=int, default=150)

    @transaction.atomic
    def handle(self, *args, **opts):
        # Demo users have made-up addresses: never email them.
        with EmailChannel.muted():
            self._seed(opts)

    def _seed(self, opts):
        rng = random.Random(42)
        if opts["reset"]:
            Notification.objects.all().delete()
            HandoverLog.objects.all().delete()
            Claim.objects.all().delete()
            Item.objects.all().delete()
            User.objects.filter(is_superuser=False).delete()
            CampusLocation.objects.all().delete()
            Category.objects.all().delete()

        cats = {name: Category.objects.get_or_create(name=name, defaults={"description": d})[0]
                for name, d in CATEGORIES.items()}
        locs = [CampusLocation.objects.get_or_create(name=n, zone=z)[0] for n, z in LOCATIONS]

        def make_user(username, password, role, first, last, uid="", dept=""):
            user, created = User.objects.get_or_create(username=username, defaults={
                "first_name": first, "last_name": last, "role": role,
                "email": f"{username}@campus.example.edu", "university_id": uid, "department": dept,
                "is_staff": role == User.Role.ADMIN, "is_superuser": role == User.Role.ADMIN,
            })
            if created:
                user.set_password(password)
                user.save()
            return user

        make_user("admin", "admin123", User.Role.ADMIN, "Portal", "Admin", "EMP-0001", "Student Affairs")
        staff = [
            make_user("helpdesk", "helpdesk123", User.Role.STAFF, "Imran", "Aslam", "EMP-0102", "Student Helpdesk"),
            make_user("helpdesk2", "helpdesk123", User.Role.STAFF, "Saima", "Noreen", "EMP-0107", "Student Helpdesk"),
        ]
        members = [make_user("student", "student123", User.Role.MEMBER, "Ali", "Khan",
                             "BSCS-2023-001", "Computer Science")]
        members.append(make_user("faculty", "faculty123", User.Role.MEMBER, "Dr. Sadia", "Rehman",
                                 "EMP-0450", "Mathematics"))
        for i in range(40):
            first, last = rng.choice(FIRST), rng.choice(LAST)
            members.append(make_user(f"{first.lower()}{i:02d}", "student123", User.Role.MEMBER, first, last,
                                     f"BS-2023-{100 + i:03d}", rng.choice(DEPARTMENTS)))

        now = timezone.now()
        created_items = []
        for _ in range(opts["items"]):
            cat_name, title, desc, keywords = rng.choice(ITEM_TEMPLATES)
            kind = rng.choice([Item.Kind.LOST, Item.Kind.FOUND, Item.Kind.FOUND])
            days_ago = int(rng.triangular(0, 170, 10))
            occurred = (now - timedelta(days=days_ago, hours=rng.randint(0, 10))).date()
            loc = rng.choice(locs)
            if kind == Item.Kind.LOST:
                text = f"I lost my {title.lower()} somewhere around {loc.name}. {desc} Please contact me."
            else:
                text = f"Found near {loc.name}. {desc} Handed in at the Student Helpdesk."
            item = Item.objects.create(
                kind=kind, title=title, description=text, keywords=keywords, category=cats[cat_name],
                location=loc, date_occurred=occurred, reported_by=rng.choice(members),
            )
            created_at = now - timedelta(days=days_ago, hours=rng.randint(0, 8))
            Item.objects.filter(pk=item.pk).update(created_at=created_at)
            item.created_at = created_at
            created_items.append(item)

        # Claims and handovers on older found items, so reports have history.
        for item in created_items:
            if item.kind != Item.Kind.FOUND:
                continue
            age = (now - item.created_at).days
            roll = rng.random()
            if age < 3 or roll < 0.3:
                continue  # unclaimed
            claimant = rng.choice([m for m in members if m != item.reported_by])
            claim = Claim.objects.create(item=item, claimant=claimant, proof=rng.choice(PROOFS))
            claim_time = item.created_at + timedelta(days=rng.randint(0, min(age, 6)), hours=2)
            Claim.objects.filter(pk=claim.pk).update(created_at=claim_time)
            if age < 15 and roll < 0.6:
                continue  # still pending
            reviewer = rng.choice(staff)
            if roll < 0.62:
                review_claim(claim, reviewer, Claim.Status.REJECTED, "Description did not match the item.")
                continue
            review_claim(claim, reviewer, Claim.Status.APPROVED)
            if roll < 0.7 and age < 20:
                continue  # approved, waiting for collection
            log = record_handover(claim, reviewer, claimant.get_full_name(),
                                  claimant.university_id or "N/A", "Checked university ID card.")
            hand_time = min(claim_time + timedelta(days=rng.randint(1, 5), hours=rng.randint(1, 6)), now)
            HandoverLog.objects.filter(pk=log.pk).update(handed_over_at=hand_time)

        # Some lost reports were resolved by their owners.
        for item in created_items:
            if item.kind == Item.Kind.LOST and (now - item.created_at).days > 45 and rng.random() < 0.4:
                Item.objects.filter(pk=item.pk).update(status=Item.Status.CLOSED)

        # Match alerts for the last two weeks of reports.
        Notification.objects.filter(kind=Notification.Kind.MATCH).delete()
        alerts = 0
        for item in Item.objects.filter(status=Item.Status.OPEN, created_at__gte=now - timedelta(days=14)):
            alerts += send_match_alerts(item)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {User.objects.count()} users, {Category.objects.count()} categories, "
            f"{CampusLocation.objects.count()} locations, {Item.objects.count()} items, "
            f"{Claim.objects.count()} claims, {HandoverLog.objects.count()} handovers, "
            f"{Notification.objects.count()} notifications ({alerts} match pairs)."
        ))
        # Real photos for the items, if any are in portal/demo_photos/.
        call_command("add_item_photos", stdout=self.stdout)
        self.stdout.write("Log in as admin/admin123, helpdesk/helpdesk123 or student/student123.")
