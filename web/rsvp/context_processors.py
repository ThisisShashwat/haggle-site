from .views import is_admin


def admin(request):
    """Lets every template show admin-only links, such as the sidebar's Admin button."""
    return {"is_admin": is_admin(request)}
