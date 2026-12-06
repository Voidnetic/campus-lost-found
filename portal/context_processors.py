def unread_notifications(request):
    """Unread count for the bell in the navbar."""
    if request.user.is_authenticated:
        return {"unread_count": request.user.notifications.filter(is_read=False).count()}
    return {}
