from django import forms
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import CampusLocation, Category, Claim, HandoverLog, Item, User

MAX_IMAGE_MB = 3
MAX_IMAGES = 4
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


class BootstrapMixin:
    """Adds Bootstrap classes to every widget so templates stay short."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput,)):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                widget.attrs.setdefault("class", "form-select")
            else:
                widget.attrs.setdefault("class", "form-control")


class SignUpForm(BootstrapMixin, UserCreationForm):
    """Public sign-up. Everyone starts as Student/Faculty; admins promote staff."""

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email",
                  "university_id", "department", "phone"]
        labels = {"university_id": "Registration No.", "department": "Programme / Department",
                  "password1": "Password"}

    PLACEHOLDERS = {
        "first_name": "Sara", "last_name": "Janjua", "university_id": "e.g. 231234",
        "department": "e.g. BS Computer Science", "email": "you@example.com",
        "username": "Choose a username", "phone": "03xx-xxxxxxx (optional)",
        "password1": "**************", "password2": "**************",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.pop("autofocus", None)  # keep the logo in view on phones
        self.fields["university_id"].required = True  # the helpdesk checks it at handover
        self.fields["first_name"].label = "First Name"
        self.fields["last_name"].label = "Last Name"
        self.fields["password1"].label = "Password"
        self.fields["password2"].label = "Confirm Password"
        for name, text in self.PLACEHOLDERS.items():
            self.fields[name].widget.attrs["placeholder"] = text

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email


class StyledPasswordChangeForm(BootstrapMixin, PasswordChangeForm):
    """Django's change-password form with the site's styling. OOP: MIXIN."""


class StyledSetPasswordForm(BootstrapMixin, SetPasswordForm):
    """The 'choose a new password' form from a reset link, with the site's styling."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].help_text = "At least 8 characters, not only numbers."
        self.fields["new_password2"].label = "Confirm new password"


class ProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "university_id", "department", "phone"]


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    """Accepts up to MAX_IMAGES photos and checks each one on the server."""

    widget = MultipleFileInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        if len(files) > MAX_IMAGES:
            raise ValidationError(f"Upload at most {MAX_IMAGES} photos.")
        image_field = forms.ImageField()  # Pillow verifies it is a real image
        cleaned = []
        for f in files:
            if f.content_type not in ALLOWED_IMAGE_TYPES:
                raise ValidationError(f"{f.name}: only JPG, PNG or WEBP images are allowed.")
            if f.size > MAX_IMAGE_MB * 1024 * 1024:
                raise ValidationError(f"{f.name}: images must be under {MAX_IMAGE_MB} MB.")
            cleaned.append(image_field.clean(f))
        return cleaned


class ItemForm(BootstrapMixin, forms.ModelForm):
    photos = MultipleImageField(
        label="Photos", help_text=f"Up to {MAX_IMAGES} images, JPG/PNG/WEBP, {MAX_IMAGE_MB} MB each."
    )

    class Meta:
        model = Item
        fields = ["kind", "title", "category", "location", "date_occurred",
                  "description", "keywords"]
        widgets = {
            "date_occurred": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 4}),
            "kind": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].widget.attrs["class"] = "form-check-input"
        self.fields["location"].queryset = CampusLocation.objects.order_by("zone", "name")

    def clean_date_occurred(self):
        d = self.cleaned_data["date_occurred"]
        if d > timezone.localdate():
            raise ValidationError("The date cannot be in the future.")
        return d


class ItemSearchForm(BootstrapMixin, forms.Form):
    q = forms.CharField(required=False, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "e.g. calculator, blue bottle"}))
    kind = forms.ChoiceField(required=False, choices=[("", "Lost & found")] + list(Item.Kind.choices))
    category = forms.ModelChoiceField(required=False, queryset=Category.objects.all(),
                                      empty_label="All categories")
    zone = forms.ChoiceField(required=False)
    status = forms.ChoiceField(required=False,
                               choices=[("", "Any status")] + list(Item.Status.choices))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        zones = CampusLocation.objects.values_list("zone", flat=True).distinct().order_by("zone")
        self.fields["zone"].choices = [("", "All zones")] + [(z, z) for z in zones]


class ClaimForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Claim
        fields = ["proof"]
        widgets = {"proof": forms.Textarea(attrs={"rows": 4})}

    def clean_proof(self):
        proof = self.cleaned_data["proof"].strip()
        if len(proof) < 15:
            raise ValidationError("Please give more detail so the helpdesk can verify you.")
        return proof


class ClaimReviewForm(BootstrapMixin, forms.Form):
    decision = forms.ChoiceField(choices=[("approved", "Approve"), ("rejected", "Reject")])
    note = forms.CharField(max_length=200, required=False, label="Note to claimant")


class HandoverForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = HandoverLog
        fields = ["received_by_name", "id_checked", "notes"]


class CategoryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]


class LocationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = CampusLocation
        fields = ["name", "zone", "description"]


class UserRoleForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["role", "is_active"]
