"""Password rules for sign-up and password changes.

Django's own UserAttributeSimilarityValidator compares which letters appear,
not their order, so it rejects passwords that look nothing like the username
("Nashas@123" for the username "hassan"). This version only rejects a
password that really contains the username, name or email, or is genuinely
close to one of them.

OOP: INHERITANCE + METHOD OVERRIDING. It extends Django's validator and keeps
its settings, error message and help text; only validate() is replaced.
"""
import re
from difflib import SequenceMatcher

from django.contrib.auth.password_validation import UserAttributeSimilarityValidator
from django.core.exceptions import FieldDoesNotExist, ValidationError


class SensibleSimilarityValidator(UserAttributeSimilarityValidator):
    """Rejects passwords that contain, or closely resemble, the user's own details."""

    min_contained_length = 4  # "ali" inside "valid2026" is a coincidence; "sara" inside "sara2026" is not

    @staticmethod
    def _parts(value):
        value = value.lower()
        return {part for part in re.split(r"\W+", value) + [value] if part}

    def _too_similar(self, password, part):
        if len(part) >= self.min_contained_length and part in password:
            return True
        return SequenceMatcher(a=password, b=part).ratio() >= self.max_similarity

    def validate(self, password, user=None):
        if not user:
            return
        password = password.lower()
        for attribute in self.user_attributes:
            value = getattr(user, attribute, None)
            if not value or not isinstance(value, str):
                continue
            if any(self._too_similar(password, part) for part in self._parts(value)):
                try:
                    name = user._meta.get_field(attribute).verbose_name
                except FieldDoesNotExist:
                    name = attribute
                raise ValidationError(self.get_error_message(), code="password_too_similar",
                                      params={"verbose_name": name})
