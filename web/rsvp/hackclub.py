"""Sign-in with Hack Club Auth (OpenID Connect) through Authlib. Only the profile is kept, never the tokens."""

from authlib.integrations.django_client import OAuth, OAuthError
from django.conf import settings
from django.urls import reverse

# All five must also be ticked on the app at auth.hackclub.com/developer/apps. `profile` carries the name.
SCOPES = "openid profile email slack_id verification_status"

oauth = OAuth()
oauth.register(  # client id and secret come from AUTHLIB_OAUTH_CLIENTS in settings
    "hackclub",
    server_metadata_url=settings.HCA_METADATA_URL,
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


def identifiers(person):
    """The ids an admin can be listed under: Hack Club id and Slack id exactly as given (they are
    case-sensitive), email in lower case. Empty claims are left out."""
    ids = {str(person[key]) for key in ("sub", "slack_id") if person.get(key)}
    return sorted(ids | ({str(person["email"]).lower()} if person.get("email") else set()))


def on_admin_list(ids):
    return bool(set(ids) & settings.DASHBOARD_ADMINS)
