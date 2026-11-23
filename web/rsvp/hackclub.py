"""Sign-in with Hack Club Auth (OpenID Connect) through Authlib. Only the profile is kept, never the tokens."""

from authlib.integrations.django_client import OAuth, OAuthError
from django.conf import settings
from django.urls import reverse

# All five must also be ticked on the app at auth.hackclub.com/developer/apps. `profile` carries the name.
SCOPES = "openid profile email slack_id verification_status"
# Only apps HQ made "HQ official" may ask for these; for any other app every sign-in fails. So only with HCA_PII_SCOPES.
PII_SCOPES = "birthdate address"

oauth = OAuth()
oauth.register(  # client id and secret come from AUTHLIB_OAUTH_CLIENTS in settings
    "hackclub",
    server_metadata_url=settings.HCA_METADATA_URL,
    client_kwargs={"scope": SCOPES},
)


class SignInFailed(Exception):
    pass


def scopes(purpose):
    """What a sign-in asks for. Birthday and address only on the way to shipping (purpose "details", from the Ship tab),
    never on a plain Join or an admin sign-in, and only when HCA_PII_SCOPES is on."""
    return f"{SCOPES} {PII_SCOPES}" if settings.HCA_PII_SCOPES and purpose == "details" else SCOPES


def redirect_to_signin(request, purpose="rsvp"):
    return oauth.hackclub.authorize_redirect(request, request.build_absolute_uri(reverse("signin_callback")), scope=scopes(purpose))


def finish_signin(request):
    """The signed-in person's claims, read from the verified ID token: sub, name, given_name, family_name, email,
    slack_id, verification_status, ysws_eligible, and birthdate and address when asked for. Empty claims are left out,
    so slack_id can be missing. Plus `scope`, the scopes the person granted, from the token response (rsvp/pii.py)."""
    if "error" in request.GET:
        raise SignInFailed(request.GET["error"])
    try:
        token = oauth.hackclub.authorize_access_token(request)
        return dict(token["userinfo"]) | {"scope": token.get("scope") or ""}
    except OAuthError as error:
        raise SignInFailed(error.error) from error


def identifiers(person):
    """The ids an admin can be listed under: Hack Club id and Slack id exactly as given (they are
    case-sensitive), email in lower case. Empty claims are left out."""
    ids = {str(person[key]) for key in ("sub", "slack_id") if person.get(key)}
    return sorted(ids | ({str(person["email"]).lower()} if person.get("email") else set()))


def on_admin_list(ids):
    return bool(set(ids) & settings.DASHBOARD_ADMINS)
