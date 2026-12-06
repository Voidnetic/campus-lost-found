from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("signup/", views.signup, name="signup"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.profile, name="profile"),

    path("items/", views.item_list, name="item_list"),
    path("items/new/", views.item_create, name="item_create"),
    path("items/<int:pk>/", views.item_detail, name="item_detail"),
    path("items/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("items/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("items/<int:pk>/close/", views.item_close, name="item_close"),
    path("items/<int:pk>/claim/", views.claim_create, name="claim_create"),

    path("claims/mine/", views.my_claims, name="my_claims"),
    path("claims/", views.claim_queue, name="claim_queue"),
    path("claims/<int:pk>/", views.claim_review, name="claim_review"),
    path("claims/<int:pk>/handover/", views.handover_create, name="handover_create"),
    path("handovers/", views.handover_list, name="handover_list"),
    path("handovers/<int:pk>/slip.pdf", views.handover_pdf, name="handover_pdf"),

    path("notifications/", views.notifications, name="notifications"),
    path("notifications/<int:pk>/", views.notification_open, name="notification_open"),
    path("notifications/read-all/", views.notifications_read_all, name="notifications_read_all"),

    path("reports/", views.report_dashboard, name="reports"),
    path("reports/items.csv", views.export_items_csv, name="export_items_csv"),

    path("manage/users/", views.user_list, name="user_list"),
    path("manage/users/<int:pk>/", views.user_edit, name="user_edit"),
    path("manage/<str:kind>/", views.manage_list, name="manage_list"),
    path("manage/<str:kind>/new/", views.manage_edit, name="manage_create"),
    path("manage/<str:kind>/<int:pk>/", views.manage_edit, name="manage_edit"),
    path("manage/<str:kind>/<int:pk>/delete/", views.manage_delete, name="manage_delete"),
]
