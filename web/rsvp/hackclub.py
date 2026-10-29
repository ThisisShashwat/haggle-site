"""Sign-in with Hack Club Auth (OpenID Connect) through Authlib. Only the profile is kept, never the tokens."""

from authlib.integrations.django_client import OAuth, OAuthError
from django.conf import settings
from django.urls import reverse

# All five must also be ticked on the app at auth.hackclub.com/developer/apps. `profile` carries the name.
SCOPES = "openid profile email slack_id verification_status"

oauth = OAuth()
oauth.register(  # client id and secret come from AUTHLIB_OAUTH_CLIENTS in settings
    "hackclub",
    server_metadata_url="https://auth.hackclub.com/.well-known/openid-configuration",
    client_kwargs={"scope": SCOPES},
)


class SignInFailed(Exception):
    pass


def redirect_to_signin(request):
    return oauth.hackclub.authorize_redirect(request, request.build_absolute_uri(reverse("signin_callback")))


def finish_signin(request):
    """The signed-in person's claims, read from the verified ID token: sub, name, email, slack_id,
    verification_status, ysws_eligible. Empty claims are left out, so slack_id can be missing."""
    if "error" in request.GET:
        raise SignInFailed(request.GET["error"])
    try:
        token = oauth.hackclub.authorize_access_token(request)
        return dict(token["userinfo"])
    except OAuthError as error:
        raise SignInFailed(error.error) from error


def is_admin(person):
    """Admins are listed in DASHBOARD_ADMINS by Hack Club id, email or Slack id."""
    ids = {person.get(key) for key in ("sub", "email", "slack_id")} - {None, ""}
    return bool(ids & settings.DASHBOARD_ADMINS)
