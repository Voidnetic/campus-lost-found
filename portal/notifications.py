"""Delivering notifications: on the site (the bell) and by email.

Every alert in the portal (match alerts, claim updates, handovers) goes
through a Notifier. The Notifier hands the same notification to each of its
channels, and each channel delivers it in its own way:

    InAppChannel   saves it, so it appears under the bell icon
    EmailChannel   emails it to the user, if email is set up (see .env)

OOP: ABSTRACTION + POLYMORPHISM (Channel and its subclasses), COMPOSITION
(a Notifier has a list of channels), CLASS-LEVEL STATE + CONTEXT MANAGER
(EmailChannel.muted()).
"""
import logging
from abc import ABC, abstractmethod
from contextlib import contextmanager

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string

from .models import Notification

log = logging.getLogger(__name__)


class Channel(ABC):
    """One way of delivering a notification."""

    name = "channel"

    @abstractmethod
    def deliver(self, notification: Notification) -> None:
        """Deliver this notification (or quietly skip it if not possible)."""

    def __repr__(self):
        return f"<{type(self).__name__}>"


class InAppChannel(Channel):
    """Saves the notification so it shows under the bell icon."""

    name = "in-app"

    def deliver(self, notification):
        notification.save()


class EmailChannel(Channel):
    """Emails the notification to the user.

    Only sends when email is set up (settings.EMAIL_ENABLED) and the user has
    an address. The email goes out after the database transaction commits, so
    nobody is emailed about a change that was rolled back.
    """

    name = "email"
    _muted = False  # class-level switch, shared by every EmailChannel
    skip_domains = ("example.com", "example.org", "example.net", "example.edu")

    @classmethod
    @contextmanager
    def muted(cls):
        """`with EmailChannel.muted():` sends no emails inside the block (used by seed_demo)."""
        previous, cls._muted = cls._muted, True
        try:
            yield
        finally:
            cls._muted = previous

    @classmethod
    def is_active(cls):
        return settings.EMAIL_ENABLED and not cls._muted

    def _address(self, user):
        email = (user.email or "").strip()
        if not email or email.lower().endswith(self.skip_domains):
            return None  # no address, or a made-up demo address
        return email

    def subject(self, notification):
        return f"AirFind: {notification.get_kind_display()}"

    def body(self, notification):
        link = settings.SITE_URL.rstrip("/") + (
            notification.item.get_absolute_url() if notification.item else "/notifications/"
        )
        return render_to_string("emails/notification.txt", {"n": notification, "link": link})

    def deliver(self, notification):
        address = self._address(notification.user)
        if not self.is_active() or not address:
            return
        subject, body = self.subject(notification), self.body(notification)
        transaction.on_commit(lambda: self._send(subject, body, address))

    @staticmethod
    def _send(subject, body, address):
        try:
            send_mail(subject, body, None, [address])
        except Exception:  # a mail problem must never break the website
            log.exception("Could not email %s", address)


class Notifier:
    """Sends one notification through every channel it has."""

    def __init__(self, channels=None):
        self.channels = list(channels) if channels is not None else [InAppChannel(), EmailChannel()]

    def send(self, user, message, kind=Notification.Kind.SYSTEM, item=None):
        notification = Notification(user=user, kind=kind, item=item, message=message)
        for channel in self.channels:  # OOP: POLYMORPHISM, each channel delivers its own way
            channel.deliver(notification)
        return notification
