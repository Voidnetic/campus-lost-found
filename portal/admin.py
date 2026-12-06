from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (CampusLocation, Category, Claim, HandoverLog, Item, ItemImage,
                     Notification, User)


@admin.register(User)
class PortalUserAdmin(UserAdmin):
    list_display = ["username", "get_full_name", "role", "university_id", "department", "is_active"]
    list_filter = ["role", "is_active"]
    fieldsets = UserAdmin.fieldsets + (
        ("Portal", {"fields": ("role", "university_id", "department", "phone")}),
    )


class ItemImageInline(admin.TabularInline):
    model = ItemImage
    extra = 0


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ["title", "kind", "category", "location", "status", "reported_by", "created_at"]
    list_filter = ["kind", "status", "category", "location__zone"]
    search_fields = ["title", "description", "keywords"]
    inlines = [ItemImageInline]


@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display = ["item", "claimant", "status", "reviewed_by", "created_at"]
    list_filter = ["status"]


admin.site.register(Category)
admin.site.register(CampusLocation)
admin.site.register(HandoverLog)
admin.site.register(Notification)
