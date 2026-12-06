from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from portal.forms import StyledPasswordChangeForm, StyledSetPasswordForm
from portal.views import PasswordResetRequestView

urlpatterns = [
    path("django-admin/", admin.site.urls),
    # Our own reset page first, so it replaces Django's default one.
    path("accounts/password_reset/", PasswordResetRequestView.as_view(), name="password_reset"),
    path("accounts/reset/<uidb64>/<token>/",
         auth_views.PasswordResetConfirmView.as_view(form_class=StyledSetPasswordForm),
         name="password_reset_confirm"),
    path("accounts/password_change/",
         auth_views.PasswordChangeView.as_view(form_class=StyledPasswordChangeForm),
         name="password_change"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("portal.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
