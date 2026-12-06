"""Unit and integration tests. Run: python manage.py test"""
import io
from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .matching import find_matches, score_pair, send_match_alerts, tokenize
from .models import CampusLocation, Category, Claim, HandoverLog, Item, Notification, User
from .services import WorkflowError, record_handover, review_claim, submit_claim


class BaseData(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.calc = Category.objects.create(name="Calculators")
        cls.keys = Category.objects.create(name="Keys")
        cls.lab = CampusLocation.objects.create(name="CS Lab 1", zone="Academic Block A")
        cls.room = CampusLocation.objects.create(name="Room A-204", zone="Academic Block A")
        cls.gym = CampusLocation.objects.create(name="Gym", zone="Sports Complex")
        cls.owner = User.objects.create_user("owner", password="pass12345", first_name="Ali")
        cls.finder = User.objects.create_user("finder", password="pass12345")
        cls.other = User.objects.create_user("other", password="pass12345")
        cls.staff = User.objects.create_user("desk", password="pass12345", role=User.Role.STAFF)
        cls.admin = User.objects.create_user("boss", password="pass12345", role=User.Role.ADMIN)

    def make_item(self, kind, title, user, category=None, location=None, keywords="", desc="", **kw):
        return Item.objects.create(
            kind=kind, title=title, description=desc or title, keywords=keywords,
            category=category or self.calc, location=location or self.lab,
            reported_by=user, date_occurred=kw.pop("date_occurred", date.today()), **kw,
        )


class MatchingTests(BaseData):
    def test_tokenize_drops_stopwords(self):
        self.assertEqual(tokenize("Lost my Casio fx-991 in the lab"), {"casio", "fx-991", "lab"})

    def test_same_item_scores_high(self):
        lost = self.make_item("lost", "Casio fx-991 calculator", self.owner, keywords="casio, fx-991")
        found = self.make_item("found", "Casio calculator fx-991", self.finder,
                               location=self.room, keywords="casio, fx-991")
        score, shared = score_pair(lost, found)
        # 3 shared words + 2*2 keyword bonus + 3 category + 2 zone = 12
        self.assertEqual(score, 12)
        self.assertIn("casio", shared)

    def test_place_names_in_description_do_not_count_twice(self):
        lost = self.make_item("lost", "Laptop charger", self.owner, category=self.keys,
                              desc="Lost my laptop charger in CS Lab 1")
        found = self.make_item("found", "Water bottle", self.finder,
                               desc="Found a water bottle in CS Lab 1")
        score, shared = score_pair(lost, found)
        self.assertEqual(shared, set())
        self.assertEqual(find_matches(lost), [])

    def test_same_category_and_zone_alone_is_not_a_match(self):
        lost = self.make_item("lost", "Steel bottle", self.owner)
        self.make_item("found", "Lunch box", self.finder)  # same category + same place
        self.assertEqual(find_matches(lost), [])

    def test_colour_alone_is_not_a_match(self):
        lost = self.make_item("lost", "Black earbuds", self.owner, keywords="black")
        self.make_item("found", "Black cap", self.finder, keywords="black")
        self.assertEqual(find_matches(lost), [])

    def test_different_category_needs_two_shared_words(self):
        lost = self.make_item("lost", "Bike keys on a ring", self.owner, category=self.keys,
                              keywords="keys, ring")
        self.make_item("found", "Gold ring", self.finder, keywords="ring")  # 1 word, other category
        self.assertEqual(find_matches(lost), [])

    def test_unrelated_item_not_matched(self):
        lost = self.make_item("lost", "Casio calculator", self.owner)
        self.make_item("found", "Bike keys", self.finder, category=self.keys, location=self.gym)
        self.assertEqual(find_matches(lost), [])

    def test_ignores_own_items_closed_items_and_old_items(self):
        lost = self.make_item("lost", "Casio calculator", self.owner, keywords="casio")
        self.make_item("found", "Casio calculator", self.owner, keywords="casio")  # own
        self.make_item("found", "Casio calculator", self.finder, keywords="casio",
                       status=Item.Status.RETURNED)  # not open
        self.make_item("found", "Casio calculator", self.finder, keywords="casio",
                       date_occurred=date.today() - timedelta(days=60))  # too old
        self.assertEqual(find_matches(lost), [])

    def test_alert_notifies_both_people(self):
        self.make_item("lost", "Casio calculator", self.owner, keywords="casio")
        found = self.make_item("found", "Casio calculator", self.finder, keywords="casio")
        self.assertEqual(send_match_alerts(found), 1)
        self.assertTrue(Notification.objects.filter(user=self.owner, kind="match", item=found).exists())
        self.assertTrue(Notification.objects.filter(user=self.finder, kind="match").exists())


class ClaimWorkflowTests(BaseData):
    def setUp(self):
        self.found = self.make_item("found", "Casio calculator", self.finder)

    def test_full_flow_claim_approve_handover(self):
        claim = submit_claim(self.owner, self.found, "Name scratched on the back cover")
        review_claim(claim, self.staff, Claim.Status.APPROVED)
        self.found.refresh_from_db()
        self.assertEqual(self.found.status, Item.Status.CLAIMED)
        log = record_handover(claim, self.staff, "Ali Khan", "BSCS-001")
        self.found.refresh_from_db()
        self.assertEqual(self.found.status, Item.Status.RETURNED)
        self.assertEqual(log.claim, claim)

    def test_finder_cannot_claim_own_item(self):
        with self.assertRaises(WorkflowError):
            submit_claim(self.finder, self.found, "I want it back please thanks")

    def test_cannot_claim_twice(self):
        submit_claim(self.owner, self.found, "Name scratched on the back cover")
        with self.assertRaises(WorkflowError):
            submit_claim(self.owner, self.found, "Name scratched on the back cover")

    def test_cannot_claim_lost_report(self):
        lost = self.make_item("lost", "Bike keys", self.other, category=self.keys)
        with self.assertRaises(WorkflowError):
            submit_claim(self.owner, lost, "These are my keys with a red ring")

    def test_approving_one_claim_rejects_the_others(self):
        good = submit_claim(self.owner, self.found, "Name scratched on the back cover")
        bad = submit_claim(self.other, self.found, "It is mine I lost it yesterday")
        review_claim(good, self.staff, Claim.Status.APPROVED)
        bad.refresh_from_db()
        self.assertEqual(bad.status, Claim.Status.REJECTED)

    def test_cannot_hand_over_unapproved_claim(self):
        claim = submit_claim(self.owner, self.found, "Name scratched on the back cover")
        with self.assertRaises(WorkflowError):
            record_handover(claim, self.staff, "Ali", "123")
        self.assertFalse(HandoverLog.objects.exists())

    def test_cannot_review_twice(self):
        claim = submit_claim(self.owner, self.found, "Name scratched on the back cover")
        review_claim(claim, self.staff, Claim.Status.REJECTED)
        with self.assertRaises(WorkflowError):
            review_claim(claim, self.staff, Claim.Status.APPROVED)


class AccessControlTests(BaseData):
    """Security tests: a member cannot open helpdesk/admin pages by typing the URL."""

    def test_anonymous_redirected_to_login(self):
        for name in ["dashboard", "item_create", "claim_queue", "reports"]:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn(reverse("login"), r.url)

    def test_member_blocked_from_helpdesk_and_admin(self):
        self.client.force_login(self.owner)
        for url in [reverse("claim_queue"), reverse("reports"), reverse("export_items_csv"),
                    reverse("user_list"), reverse("manage_list", args=["categories"])]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_staff_can_review_but_not_manage_users(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("claim_queue")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 403)

    def test_admin_pages(self):
        self.client.force_login(self.admin)
        for url in [reverse("user_list"), reverse("manage_list", args=["categories"]),
                    reverse("manage_list", args=["locations"])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_member_cannot_edit_someone_elses_item(self):
        item = self.make_item("lost", "Casio", self.owner)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("item_edit", args=[item.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("item_delete", args=[item.pk])).status_code, 403)
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())

    def test_member_cannot_download_another_persons_slip(self):
        found = self.make_item("found", "Casio", self.finder)
        claim = submit_claim(self.owner, found, "Name scratched on the back cover")
        review_claim(claim, self.staff, Claim.Status.APPROVED)
        log = record_handover(claim, self.staff, "Ali", "123")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("handover_pdf", args=[log.pk])).status_code, 403)
        self.client.force_login(self.owner)
        r = self.client.get(reverse("handover_pdf", args=[log.pk]))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))


@override_settings(MEDIA_ROOT="/tmp/lostfound-test-media")
class ViewFlowTests(BaseData):
    """Integration tests through the real pages."""

    def png(self, name="photo.png"):
        buf = io.BytesIO()
        Image.new("RGB", (10, 10), "red").save(buf, "PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def test_signup_and_login(self):
        r = self.client.post(reverse("signup"), {
            "username": "newbie", "first_name": "New", "last_name": "User",
            "email": "new@campus.example.edu", "university_id": "BS-1", "department": "CS",
            "phone": "", "password1": "Strong-pass-987", "password2": "Strong-pass-987",
        })
        self.assertRedirects(r, reverse("dashboard"))
        self.assertEqual(User.objects.get(username="newbie").role, User.Role.MEMBER)

    def test_report_item_with_photo_triggers_match_alert(self):
        self.make_item("lost", "Casio fx-991 calculator", self.owner, keywords="casio, fx-991")
        self.client.force_login(self.finder)
        r = self.client.post(reverse("item_create"), {
            "kind": "found", "title": "Casio calculator", "category": self.calc.pk,
            "location": self.room.pk, "date_occurred": date.today().isoformat(),
            "description": "Found a Casio fx-991 on a desk", "keywords": "casio, fx-991",
            "photos": [self.png()],
        })
        item = Item.objects.get(kind="found")
        self.assertRedirects(r, item.get_absolute_url())
        self.assertEqual(item.images.count(), 1)
        self.assertTrue(self.owner.notifications.filter(kind="match").exists())

    def test_rejects_non_image_upload(self):
        self.client.force_login(self.finder)
        fake = SimpleUploadedFile("virus.png", b"not an image", content_type="image/png")
        r = self.client.post(reverse("item_create"), {
            "kind": "found", "title": "Thing", "category": self.calc.pk, "location": self.lab.pk,
            "date_occurred": date.today().isoformat(), "description": "x", "photos": [fake],
        })
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Item.objects.exists())

    def test_rejects_future_date(self):
        self.client.force_login(self.finder)
        r = self.client.post(reverse("item_create"), {
            "kind": "found", "title": "Thing", "category": self.calc.pk, "location": self.lab.pk,
            "date_occurred": (date.today() + timedelta(days=3)).isoformat(), "description": "x",
        })
        self.assertContains(r, "cannot be in the future")

    def test_search_filters(self):
        self.make_item("found", "Casio calculator", self.finder)
        self.make_item("lost", "Bike keys", self.owner, category=self.keys, location=self.gym)
        r = self.client.get(reverse("item_list"), {"q": "casio"})
        self.assertContains(r, "Casio calculator")
        self.assertNotContains(r, "Bike keys")
        r = self.client.get(reverse("item_list"), {"zone": "Sports Complex"})
        self.assertContains(r, "Bike keys")
        self.assertNotContains(r, "Casio calculator")

    def test_claim_and_review_through_pages(self):
        found = self.make_item("found", "Casio calculator", self.finder)
        self.client.force_login(self.owner)
        self.client.post(reverse("claim_create", args=[found.pk]),
                         {"proof": "My name is scratched on the back cover"})
        claim = Claim.objects.get()
        self.client.force_login(self.staff)
        self.client.post(reverse("claim_review", args=[claim.pk]), {"decision": "approved", "note": ""})
        self.client.post(reverse("handover_create", args=[claim.pk]),
                         {"received_by_name": "Ali", "id_checked": "BS-1", "notes": ""})
        found.refresh_from_db()
        self.assertEqual(found.status, Item.Status.RETURNED)

    def test_reports_page_and_csv(self):
        self.make_item("found", "Casio calculator", self.finder)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("reports")), "Lost vs found by category")
        r = self.client.get(reverse("export_items_csv"))
        self.assertIn("Casio calculator", r.content.decode())

    def test_category_in_use_cannot_be_deleted(self):
        self.make_item("found", "Casio calculator", self.finder)
        self.client.force_login(self.admin)
        self.client.post(reverse("manage_delete", args=["categories", self.calc.pk]))
        self.assertTrue(Category.objects.filter(pk=self.calc.pk).exists())


class OOPDesignTests(BaseData):
    """Checks the class design itself: abstract bases, overriding, polymorphism."""

    def test_abstract_base_classes_cannot_be_created(self):
        from .matching import MatchRule
        from .pdf import PdfDocument
        from .reports import Report
        from .services import ClaimDecision
        for abstract in (MatchRule, Report, ClaimDecision, PdfDocument):
            with self.assertRaises(TypeError):
                abstract()

    def test_custom_rule_plugs_into_matcher(self):
        from .matching import Matcher, MatchRule

        class AlwaysTen(MatchRule):
            label = "always ten"

            def points(self, pair):
                return 10

        lost = self.make_item("lost", "Casio calculator", self.owner)
        found = self.make_item("found", "Bike keys", self.finder, category=self.keys, location=self.gym)
        self.assertEqual(Matcher(rules=[AlwaysTen()]).score(lost, found)[0], 10)

    def test_score_is_sum_of_rule_breakdown(self):
        from .matching import Matcher
        lost = self.make_item("lost", "Casio calculator", self.owner, keywords="casio")
        found = self.make_item("found", "Casio calculator", self.finder, keywords="casio")
        matcher = Matcher()
        self.assertEqual(sum(matcher.breakdown(lost, found).values()), matcher.score(lost, found)[0])

    def test_matches_sort_by_score_and_unpack_like_tuples(self):
        from .matching import Match
        a = self.make_item("found", "A", self.finder)
        low, high = Match(5, a, ["x"]), Match(9, a, ["y"])
        self.assertEqual(sorted([low, high], reverse=True)[0], high)
        item, score, shared = high
        self.assertEqual((item, score, shared), (a, 9, ["y"]))

    def test_decision_class_is_chosen_by_status(self):
        from .services import Approval, ClaimDecision, Rejection, WorkflowError
        self.assertIsInstance(ClaimDecision.for_status(Claim.Status.APPROVED), Approval)
        self.assertIsInstance(ClaimDecision.for_status(Claim.Status.REJECTED), Rejection)
        with self.assertRaises(WorkflowError):
            ClaimDecision.for_status("maybe")

    def test_reports_register_themselves_and_share_one_interface(self):
        from .reports import ChartReport, Report
        self.make_item("lost", "Casio calculator", self.owner)
        reports = Report.all()
        self.assertEqual(len(reports), 8)
        for report in reports:
            self.assertTrue(report.sql().startswith("SELECT"))
            report.run()
        chart = Report.get("by-category").chart()
        self.assertIsInstance(Report.get("by-category"), ChartReport)
        self.assertEqual(chart["labels"], ["Calculators"])
        self.assertEqual(chart["lost"], [1])


class LoginAndEmailTests(BaseData):
    """Logging in with an email address, password reset by email, and alert emails."""

    def setUp(self):
        self.owner.email = "Ali.Khan@mail.com"
        self.owner.save()
        self.finder.email = "finder@mail.com"
        self.finder.save()

    def test_login_with_username_or_email_any_case(self):
        for login_name in ("owner", "OWNER", "ali.khan@mail.com", "Ali.Khan@mail.com"):
            response = self.client.post("/accounts/login/", {"username": login_name, "password": "pass12345"})
            self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False, msg_prefix=login_name)
            self.client.logout()

    def test_login_fails_with_wrong_password_or_unknown_email(self):
        for login_name, password in (("ali.khan@mail.com", "wrong"), ("nobody@mail.com", "pass12345")):
            response = self.client.post("/accounts/login/", {"username": login_name, "password": password})
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Wrong username, email or password")

    @override_settings(EMAIL_ENABLED=True)
    def test_password_reset_by_email(self):
        from django.core import mail
        response = self.client.post("/accounts/password_reset/", {"email": "ali.khan@mail.com"})
        self.assertRedirects(response, "/accounts/password_reset/done/")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["Ali.Khan@mail.com"])
        self.assertIn("Your username is: owner", message.body)
        link = next(line for line in message.body.splitlines() if "/accounts/reset/" in line)
        path = link.split("testserver", 1)[1]
        response = self.client.get(path, follow=True)  # Django swaps the token for a session
        self.assertContains(response, "New Password")
        response = self.client.post(response.redirect_chain[-1][0],
                                    {"new_password1": "Fresh-pass-2026", "new_password2": "Fresh-pass-2026"})
        self.assertRedirects(response, "/accounts/reset/done/")
        self.assertTrue(self.client.login(username="ali.khan@mail.com", password="Fresh-pass-2026"))

    @override_settings(EMAIL_ENABLED=False)
    def test_password_reset_explains_when_email_is_off(self):
        from django.core import mail
        response = self.client.post("/accounts/password_reset/", {"email": "ali.khan@mail.com"})
        self.assertContains(response, "can't send emails yet")
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(EMAIL_ENABLED=True, SITE_URL="https://airfind.example")
    def test_match_alert_is_emailed_to_both_people(self):
        from django.core import mail
        self.make_item("lost", "Casio calculator", self.owner, keywords="casio")
        found = self.make_item("found", "Casio calculator", self.finder, keywords="casio")
        with self.captureOnCommitCallbacks(execute=True):
            send_match_alerts(found)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["Ali.Khan@mail.com", "finder@mail.com"])
        to_owner = next(m for m in mail.outbox if m.to == ["Ali.Khan@mail.com"])
        self.assertIn(f"https://airfind.example/items/{found.pk}/", to_owner.body)
        self.assertEqual(to_owner.subject, "AirFind: Possible match")

    @override_settings(EMAIL_ENABLED=True)
    def test_claim_update_is_emailed_and_still_shown_on_site(self):
        from django.core import mail
        found = self.make_item("found", "Casio calculator", self.finder)
        with self.captureOnCommitCallbacks(execute=True):
            submit_claim(self.owner, found, "Name scratched on the back cover")
        self.assertEqual([m.to for m in mail.outbox], [["finder@mail.com"]])
        self.assertTrue(Notification.objects.filter(user=self.finder, kind="claim").exists())

    @override_settings(EMAIL_ENABLED=True)
    def test_no_email_when_muted_or_address_is_fake(self):
        from django.core import mail

        from .notifications import EmailChannel, Notifier
        with self.captureOnCommitCallbacks(execute=True):
            with EmailChannel.muted():
                Notifier().send(self.owner, "muted")
            self.other.email = "other@campus.example.edu"
            Notifier().send(self.other, "fake address")
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notification.objects.filter(message__in=["muted", "fake address"]).count(), 2)

    @override_settings(EMAIL_ENABLED=False)
    def test_alerts_stay_on_site_when_email_is_off(self):
        from django.core import mail

        from .notifications import Notifier
        with self.captureOnCommitCallbacks(execute=True):
            Notifier().send(self.owner, "hello")
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(Notification.objects.filter(user=self.owner, message="hello").exists())


class PasswordRuleTests(TestCase):
    """The similarity rule rejects real look-alikes, not passwords that just share letters."""

    def check(self, password, username="hassan"):
        from .validators import SensibleSimilarityValidator
        user = User(username=username, first_name="Sara", last_name="Janjua", email=f"{username}@gmail.com")
        try:
            SensibleSimilarityValidator().validate(password, user)
            return True
        except ValidationError:
            return False

    def test_shuffled_letters_are_allowed(self):
        self.assertTrue(self.check("Nashas@123"))             # Django's own rule rejects this
        self.assertTrue(self.check("Mahdeen99", username="ahmed"))
        self.assertTrue(self.check("assar99", username="sara"))
        self.assertTrue(self.check("Airfind2026!", username="sara"))

    def test_passwords_containing_your_details_are_rejected(self):
        self.assertFalse(self.check("hassan2026"))            # username
        self.assertFalse(self.check("Janjua@2026"))           # last name
        self.assertFalse(self.check("hassanx"))               # almost the username
        self.assertFalse(self.check("gmail.com"))             # email part

    def test_signup_accepts_password_that_only_shares_letters(self):
        response = self.client.post("/signup/", {
            "username": "hassan", "first_name": "Hassan", "last_name": "Raza", "email": "hassan@mail.com",
            "university_id": "231234", "department": "BS CS", "phone": "",
            "password1": "Nashas@123", "password2": "Nashas@123",
        })
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)


class ItemPhotoCommandTests(BaseData):
    """add_item_photos attaches photos by file name and never touches items that have one."""

    def test_photos_are_matched_by_title_and_resized(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as media:
            Image.new("RGB", (3000, 2000), "navy").save(Path(folder) / "casio-calculator.jpg")
            a = self.make_item("found", "Casio calculator", self.finder)
            b = self.make_item("lost", "Casio Calculator", self.owner)
            other = self.make_item("lost", "Bike keys", self.owner, category=self.keys)
            with self.settings(MEDIA_ROOT=media):
                call_command("add_item_photos", folder=folder, stdout=io.StringIO())
                call_command("add_item_photos", folder=folder, stdout=io.StringIO())  # second run adds nothing
                self.assertEqual(a.images.count(), 1)
                self.assertEqual(b.images.count(), 1)
                self.assertEqual(other.images.count(), 0)
                with Image.open(a.images.first().image.path) as saved:
                    self.assertEqual(max(saved.size), 1200)
