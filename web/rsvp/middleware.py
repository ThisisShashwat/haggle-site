from uuid import UUID, uuid4

from config import haggle
from django.conf import settings
from django.http import HttpResponse

from .tracking import track

VISITOR_COOKIE, SESSION_COOKIE = "hv", "hs"


def _valid(value):
    try:
        return str(UUID(value)) == value
    except (TypeError, ValueError):
        return False


def client_ip(request):
    """The visitor's IP for rate limits (never stored): from the proxy's header, or the direct peer when the request
    skipped that proxy (Orchard's test host does not go through Cloudflare). In a comma-separated list (X-Forwarded-For)
    each proxy appends the address that connected to it, so the client can write anything to the left and only the
    last value, appended by our own proxy, is trustworthy. That assumes exactly one proxy appends in front of us
    (docs/17-runner.md); CF-Connecting-IP is one value Cloudflare sets itself."""
    value = request.META.get(settings.RATELIMIT_IP_HEADER) or request.META["REMOTE_ADDR"]
    return value.split(",")[-1].strip()


def health_check(get_response):
    """Answer /healthz before anything else, so hosting probes work whatever Host header they send."""

    def middleware(request):
        return HttpResponse("ok", content_type="text/plain") if request.path == "/healthz" else get_response(request)

    return middleware


def assume_https(get_response):
    """In production the site is only served over HTTPS, but some proxies (Nest's) pass requests on as plain HTTP
    without saying so. Treat every request as HTTPS, so the sign-in callback, secure cookies and HSTS are right."""

    def middleware(request):
        if settings.ASSUME_HTTPS:
            request.META["wsgi.url_scheme"] = request.META["HTTP_X_FORWARDED_PROTO"] = "https"
        return get_response(request)

    return middleware


def visitor_cookies(get_response):
    """Give each browser a random visitor id (2 years) and session id (ends after 30 idle minutes)."""

    def middleware(request):
        request.vid = request.COOKIES.get(VISITOR_COOKIE)
        request.sid = request.COOKIES.get(SESSION_COOKIE)
        request.vid = request.vid if _valid(request.vid) else str(uuid4())
        request.sid = request.sid if _valid(request.sid) else str(uuid4())
        response = get_response(request)
        if response.status_code == 404 and "." not in request.path.rsplit("/", 1)[-1]:
            track(request, "not_found")
        secure = request.is_secure()
        response.set_cookie(VISITOR_COOKIE, request.vid, max_age=haggle.VISITOR_COOKIE_DAYS * 86400, samesite="Lax", httponly=True, secure=secure)
        response.set_cookie(SESSION_COOKIE, request.sid, max_age=haggle.SESSION_MINUTES * 60, samesite="Lax", httponly=True, secure=secure)
        return response

    return middleware
