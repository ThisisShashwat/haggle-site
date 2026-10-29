from config import haggle

from .views import is_admin


def admin(request):
    """Lets every template show admin-only links, such as the sidebar's Admin button."""
    return {"is_admin": is_admin(request)}


def links(request):
    return {"slack_channel_url": haggle.SLACK_CHANNEL_URL, "credits": haggle.CREDITS}
