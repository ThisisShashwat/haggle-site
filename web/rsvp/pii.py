"""Personal data Hack Club HQ needs for its YSWS database (docs/20-pii.md): first and last name (the ones on the Hack Club
account; its legal name is out of reach), birthday and address from Hack Club sign-in, and the GitHub username Hackatime
knows. All of it sits in one field, RSVP.pii, as a Fernet token of a small JSON.
The keys come only from PII_KEY in the server's environment, never from SECRET_KEY, so a database dump or a leaked
SECRET_KEY reveals none of it. Without PII_KEY nothing is stored, never plain text. The Hackatime token uses the same keys.

Only the YSWS export for HQ (competitions/ysws.py) calls `read`; the ship gate only asks `complete`, a yes or no. Never
log, show or send on what `read` returns."""

import json
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.views.decorators.debug import sensitive_variables

NAME = ("given_name", "family_name")
ADDRESS = ("address_line_1", "address_line_2", "city", "state", "postal_code", "country")
FIELDS = (*NAME, "birthdate", *ADDRESS, "github_username")
BY_SCOPE = {"profile": NAME, "birthdate": ("birthdate",), "address": ADDRESS}  # the Hack Club Auth scope behind each field
# What a project can't go to Unified without (address line 2 and the state are optional there).
REQUIRED = (*NAME, "birthdate", "address_line_1", "city", "postal_code", "country")


def _cipher():
    """Encrypts with the newest key (the first) and reads with any of them, so keys can rotate. None without PII_KEY."""
    return MultiFernet([Fernet(key) for key in settings.PII_KEYS]) if settings.PII_KEYS else None


@sensitive_variables()
def seal(text):
    """`text` encrypted, or "" without PII_KEY (so nothing is stored)."""
    cipher = _cipher()
    return cipher.encrypt(text.encode()).decode() if cipher else ""


@sensitive_variables()
def unseal(token):
    """What `seal` made, or None when there is nothing or no key reads it."""
    cipher = _cipher()
    if not (cipher and token):
        return None
    try:
        return cipher.decrypt(token.encode()).decode()
    except InvalidToken:
        return None


@sensitive_variables()
def read(rsvp):
    """The person's PII as {field: text}, every field there ("" when unknown)."""
    stored = unseal(rsvp.pii)
    data = json.loads(stored) if stored else {}
    return {field: data.get(field, "") for field in FIELDS}


@sensitive_variables()
def write(rsvp, changes):
    """Merge `changes` ({field: text}) into the person's PII on `rsvp`; the caller saves. Nothing without PII_KEY."""
    if settings.PII_KEYS and changes:
        rsvp.pii = seal(json.dumps(read(rsvp) | {field: changes[field] for field in FIELDS if field in changes}))


@sensitive_variables()
def complete(rsvp):
    """Whether everything Unified needs is stored (REQUIRED). Only ever a yes or no."""
    data = read(rsvp)
    return all(data[field] for field in REQUIRED)


@sensitive_variables()
def from_claims(claims):
    """The fields a Hack Club sign-in settles, from its claims and the scopes the person granted (`scope`, added by
    hackclub.finish_signin). A scope's fields are settled when its claim came or the scope was granted: granted with no
    claim means the person has none (they removed their address), so those fields are emptied. A scope not granted
    (HCA_PII_SCOPES off, or a token that didn't say) settles nothing, and what we had stays."""
    granted = set(str(claims.get("scope") or "").split())
    values = {"given_name": _text(claims.get("given_name")), "family_name": _text(claims.get("family_name")),
              "birthdate": _text(claims.get("birthdate")), **_address(claims.get("address"))}
    return {field: values[field] for scope, fields in BY_SCOPE.items()
            if scope in granted or any(values[f] for f in fields) for field in fields}


def _address(claim):
    """OIDC's address object as our six fields. Hack Club Auth joins line 1 and line 2 with a newline."""
    claim = claim if isinstance(claim, dict) else {}
    street = str(claim.get("street_address") or "").split("\n", 1)
    return {"address_line_1": _text(street[0]), "address_line_2": _text(street[1]) if len(street) > 1 else "",
            "city": _text(claim.get("locality")), "state": _text(claim.get("region")),
            "postal_code": _text(claim.get("postal_code")), "country": _text(claim.get("country"))}


def _text(value):
    """One line of text, spaces tidied: a CSV cell for HQ."""
    return " ".join(str(value).split()) if value is not None else ""


def written_at(rsvp):
    """When the person's PII was last written (every sign-in writes it again), or None when no key reads it."""
    cipher = _cipher()
    try:
        return datetime.fromtimestamp(cipher.extract_timestamp(rsvp.pii.encode()), UTC) if cipher and rsvp.pii else None
    except InvalidToken:
        return None


def rotate(token):
    """`token` encrypted again with the newest key, keeping its timestamp, or None when no key reads it."""
    try:
        return _cipher().rotate(token.encode()).decode()
    except InvalidToken:
        return None


def forget(people):
    """Wipe the PII and the Hackatime token of every RSVP in the queryset `people`. Returns how many were wiped. The
    Ship tab may then send them to Hack Club sign-in once more (pii_asked_at)."""
    return people.exclude(pii="", hackatime_token="").update(pii="", hackatime_token="", pii_asked_at=None)
