"""Log in with a username OR an email address.

OOP: INHERITANCE + METHOD OVERRIDING. EmailOrUsernameBackend extends Django's
ModelBackend and overrides only authenticate(); password checks, permissions
and "is the account active?" are all reused from the parent class.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailOrUsernameBackend(ModelBackend):
    """Accepts `student` or `student@example.com` in the login box (any letter case)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        User = get_user_model()
        login = username.strip()
        candidates = User.objects.filter(Q(username__iexact=login) | Q(email__iexact=login))
        for user in candidates:  # usually one; emails are unique for new sign-ups
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        # Run the password hasher once anyway, so a wrong username takes as long
        # as a wrong password (doesn't reveal which accounts exist).
        User().set_password(password)
        return None
