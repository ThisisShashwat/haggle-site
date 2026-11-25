from datetime import timedelta
from functools import wraps

from competitions import github_app, invites
from config import haggle
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from . import hackatime_link, hackclub, identity, pii, slack, tracking
from .forms import GoalForm, NameForm
from .models import COUNT_KEY, RSVP


def is_admin(request):
    """Signed in through the admin sign-in AND still on DASHBOARD_ADMINS. Checked on every request, so
    removing someone from the list locks them out at once, even mid-session."""
    user = request.user
    return user.is_active and user.is_staff and hackclub.on_admin_list(request.session.get("admin_ids", []))


def admin_only(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not is_admin(request):
            if request.user.is_authenticated:
                logout(request)
            return redirect_to_login(request.get_full_path(), "admin_signin")
        return view(request, *args, **kwargs)
    return wrapped


def too_many_tries(request, exception):
    """The page for a request django-ratelimit blocked (RATELIMIT_VIEW)."""
    return render(request, "429.html", status=429)


@csrf_exempt
@require_POST
@ratelimit(key="ip", rate=haggle.RATE_LIMITS["tracker"], block=True)
def beacon(request):
    tracking.ingest(request)
    return HttpResponse(status=204)


def _back_to(request, url):
    """A path on this site to return to after sign-in, or None for anything else (other hosts, odd schemes)."""
    if url and url.startswith("/") and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return url
    return None


@ratelimit(key="ip", rate=haggle.RATE_LIMITS["sign_in"], block=True)
def join(request):
    """Every Join button: straight to Hack Club sign-in, then back to the page it was pressed on. `details=1` (only from
    the Ship tab) also asks for birthday and address, when HCA_PII_SCOPES is on."""
    request.session["after_signin"] = _back_to(request, request.GET.get("next")) or "/"
    return _signin(request, "details" if request.GET.get("details") == "1" else "rsvp")


@ratelimit(key="ip", rate=haggle.RATE_LIMITS["sign_in"], block=True)
def hackatime_connect(request):
    """Connect Hackatime, then back to the page the button was on. Signed-in people only: sign in first."""
    back = _back_to(request, request.GET.get("next")) or "/"
    if not identity.signed_in(request):
        return redirect(f"{reverse('join')}?{urlencode({'next': back})}")
    request.session["after_hackatime"] = back
    return hackatime_link.redirect_to_hackatime(request)


@ratelimit(key="ip", rate=haggle.RATE_LIMITS["sign_in"], block=True)
def hackatime_callback(request):
    back = request.session.pop("after_hackatime", None) or "/"
    me = identity.signed_in(request)
    if me is None:
        return redirect(back)
    try:
        hackatime_link.finish(request, me)
    except hackatime_link.Refused as refused:
        messages.error(request, str(refused))
        return redirect(back)
    messages.success(request, "Hackatime connected.")
    if not me.display_name:  # first their name on the leaderboard (pick_name), then the Slack pop-up, then back
        return redirect(f"{reverse('pick_name')}?{urlencode({'next': back})}")
    _offer_slack(request, me)
    return redirect(back)


def _offer_slack(request, rsvp):
    """The one-time "Join the Hack Club Slack?" pop-up, on the next page they see (partials/slack_offer.html).
    Once per person, ever, and never to someone already in the channels. The message's text is slack.way_in."""
    if rsvp.slack_offered_at or rsvp.slack_joined_at:
        return
    rsvp.slack_offered_at = timezone.now()
    rsvp.save(update_fields=["slack_offered_at"])
    messages.info(request, slack.way_in(rsvp), extra_tags="offer-slack")


def _sign_in_first(request):
    return redirect(f"{reverse('join')}?{urlencode({'next': request.get_full_path()})}")


def _name_form(request, me):
    """The leaderboard name form, bound on a POST. Returns (form, saved)."""
    form = NameForm(request.POST or None, initial={"display_name": me.board_name}, person=me)
    if request.method != "POST" or not form.is_valid():
        return form, False
    me.display_name = form.cleaned_data["display_name"]
    me.save(update_fields=["display_name"])
    return form, True


def pick_name(request):
    """The step right after Hackatime connects, for someone with no leaderboard name yet: pick one, see the Slack
    pop-up, go back to where they were. The Ship tab links here too when a name is all that's missing."""
    me = identity.signed_in(request)
    if me is None:
        return _sign_in_first(request)
    form, saved = _name_form(request, me)
    if not saved:
        return render(request, "rsvp/name.html", {"form": form})
    _offer_slack(request, me)
    return redirect(_back_to(request, request.GET.get("next")) or "/")


def settings_page(request):
    """A signed-in person's settings: their leaderboard name, Hackatime, Slack, the haggle GitHub app (when it's set up)
    and their invite link."""
    me = identity.signed_in(request)
    if me is None:
        return _sign_in_first(request)
    form, saved = _name_form(request, me)
    if saved:
        messages.success(request, "Saved.")
        return redirect("settings")
    joined, counted, coins = invites.progress(me)
    return render(request, "rsvp/settings.html", {
        "nav": "settings", "form": form, "person": me, "slack_way": slack.way_in(me),
        "invite_link": request.build_absolute_uri(reverse("invite", args=[me.ensure_invite_code()])),
        "invites": {"joined": joined, "counted": counted, "coins": coins, "per_coin": haggle.INVITES_PER_COIN,
                    "min_hours": haggle.INVITE_MIN_HOURS},
        "github_app_url": github_app.install_url()})


def invite(request, code):
    """Someone's invite link: remember whose it was until this browser signs in, then go home. It only counts if that
    sign-in is the person's first ever (_rsvp_signed_in), so people already in haggle never count."""
    inviter = RSVP.objects.filter(invite_code=code, signed_in_at__isnull=False).first()
    if inviter and not identity.known(request):
        request.session["invited_by"] = inviter.pk
        messages.info(request, inviter.board_name, extra_tags="invited")  # "<name> invited you" on the home page (partials/invited.html)
    return redirect("home")


@require_POST
@ratelimit(key="ip", rate=haggle.RATE_LIMITS["rsvp"], block=True)
def set_goal(request):
    """The weekly hours goal from the Ship tab's bar: a goal button, or a typed number (which wins), then back."""
    back = _back_to(request, request.POST.get("next")) or "/"
    me = identity.signed_in(request)
    if me is None:
        return redirect(f"{reverse('join')}?{urlencode({'next': back})}")
    form = GoalForm({"hours": request.POST.get("custom") or request.POST.get("hours")})
    if form.is_valid():
        me.goal_hours = form.cleaned_data["hours"]
        me.save(update_fields=["goal_hours"])
    else:
        messages.error(request, f"Pick a goal from {haggle.PROJECT_MIN_HOURS + 1} to {haggle.GOAL_MAX_HOURS} hours.")
    return redirect(back)


@require_POST
@ratelimit(key="ip", rate=haggle.RATE_LIMITS["rsvp"], block=True)
def submit(request):
    """Home's Join box: save the email if one was typed (it's optional), then Hack Club sign-in, then back home."""
    email = request.POST.get("email", "").strip().lower()
    request.session["after_signin"] = "/"
    if not email:
        return _signin(request, "rsvp")
    try:
        validate_email(email)
    except ValidationError:
        tracking.track(request, "rsvp_invalid")
        messages.error(request, "That email doesn't look right.")
        return redirect("home")  # the top of the page, where the message shows
    rsvp = RSVP.objects.filter(email=email).first()
    tracking.track(request, "rsvp_submit", domain=email.rsplit("@", 1)[-1], repeat=bool(rsvp))
    rsvp = rsvp or RSVP.objects.create(email=email, visitor=tracking.visitor(request))
    # Only a finished Hack Club sign-in may say who this browser is (identity.py). Typing someone's email must
    # never make you them: that once let anyone ship as, or read the thanks page of, a person whose email they knew.
    request.session["pending_rsvp"] = rsvp.pk
    return _signin(request, "rsvp")


@ratelimit(key="ip", rate=haggle.RATE_LIMITS["sign_in"], block=True)
def admin_signin(request):
    return _signin(request, "admin")


def _signin(request, purpose):
    request.session["signin_for"] = purpose
    if purpose != "admin":
        tracking.track(request, "auth_start")
    return hackclub.redirect_to_signin(request, purpose)


@ratelimit(key="ip", rate=haggle.RATE_LIMITS["sign_in"], block=True)
@sensitive_variables("person")
def callback(request):
    purpose = request.session.pop("signin_for", "rsvp")
    try:
        person = hackclub.finish_signin(request)
    except hackclub.SignInFailed as error:
        if purpose != "admin":
            tracking.track(request, "auth_fail", error=str(error))
        messages.error(request, "Sign-in didn't finish. Try again any time.")
        return redirect(request.session.pop("after_signin", None) or "home")
    return _admin_signed_in(request, person) if purpose == "admin" else _rsvp_signed_in(request, person)


def _admin_signed_in(request, person):
    ids = hackclub.identifiers(person)
    if not hackclub.on_admin_list(ids):
        return render(request, "rsvp/refused.html", status=403)
    _make_admin(request, person, ids)
    return redirect("metrics")


def _make_admin(request, person, ids):
    """Sign an allowlisted person in as a Django staff user (the admin panel and raw data)."""
    user, _ = User.objects.get_or_create(username=person["sub"])
    user.first_name, user.email = person.get("name", "")[:150], person.get("email", "")
    user.is_staff = user.is_superuser = True
    user.set_unusable_password()  # Hack Club sign-in is the only way in
    user.save()
    login(request, user)
    request.session["admin_ids"] = ids
    request.session.set_expiry(timedelta(hours=haggle.ADMIN_SESSION_HOURS))


@sensitive_variables("person")
def _rsvp_signed_in(request, person):
    """Attach the Hack Club profile to the RSVP. A returning person keeps their first RSVP. A participant gets a fresh
    session: an admin login left on this browser (a shared or school laptop) must never carry over to them."""
    back = request.session.pop("after_signin", None)
    inviter = request.session.pop("invited_by", None)
    known = RSVP.objects.filter(hca_id=person["sub"]).first()
    pending = RSVP.objects.filter(pk=request.session.pop("pending_rsvp", None), hca_id__isnull=True).first()
    if pending and pending.email.lower() != (person.get("email") or "").lower():
        pending = None  # an email typed into the Join box joins your sign-in only if it is your own
    if known and pending:
        pending.delete()
    browser = tracking.visitor(request)
    browser.hca_id = person["sub"]  # links every past and future event of this browser to the person
    browser.save(update_fields=["hca_id"])
    rsvp = known or pending or RSVP(email=person.get("email", ""))
    new = rsvp.signed_in_at is None
    rsvp.hca_id, rsvp.name = person["sub"], person.get("name") or ""
    rsvp.hca_email, rsvp.slack_id = person.get("email") or "", person.get("slack_id") or ""
    rsvp.verification_status, rsvp.ysws_eligible = person.get("verification_status") or "", person.get("ysws_eligible")
    pii.write(rsvp, pii.from_claims(person))  # first and last name, birthday, address: encrypted, or not kept without PII_KEY
    rsvp.visitor = rsvp.visitor or browser
    rsvp.signed_in_at = rsvp.signed_in_at or timezone.now()
    if new and inviter:  # only a first ever sign-in counts as an invite: new sign-ups only (Shashwat, 2026-11-25)
        rsvp.invited_by = RSVP.objects.filter(pk=inviter, signed_in_at__isnull=False).exclude(pk=rsvp.pk).first()
    rsvp.save()
    tracking.track(request, "auth_done", new=new, has_slack=bool(rsvp.slack_id),
                   verification=rsvp.verification_status, ysws_eligible=bool(rsvp.ysws_eligible))
    if new:
        cache.delete(COUNT_KEY)
    ids = hackclub.identifiers(person)
    if hackclub.on_admin_list(ids):
        _make_admin(request, person, ids)  # admins get the Admin tab straight away, and the shorter admin session
    else:
        logout(request)  # drops any staff login and admin ids, and gives the browser a new session key
        request.session.set_expiry(timedelta(days=haggle.RSVP_SESSION_DAYS))
    # The browser stays signed in: pages show "You're in" and a Log out button instead of the RSVP form.
    identity.remember(request.session, rsvp)
    request.session["me"] = {"name": rsvp.name.split(" ")[0], "number": _number(rsvp)}
    if not back:
        return redirect("rsvp_done")
    if new:  # a one-time banner on the page they came back to, with the Slack button the thanks page used to have
        messages.success(request, "joined", extra_tags="joined slack" if rsvp.slack_id and slack.ready() else "joined")
    return redirect(back)


def _number(rsvp):
    return RSVP.objects.filter(signed_in_at__lte=rsvp.signed_in_at).count()


def _signed_in_rsvp(request):
    return identity.signed_in(request)


def done(request):
    rsvp = _signed_in_rsvp(request)
    if not rsvp:
        return redirect("/#rsvp")
    number = _number(rsvp)
    show_button = rsvp.slack_id and slack.ready() and not request.session.get("slack_failed")
    return render(request, "rsvp/done.html", {"rsvp": rsvp, "number": number, "show_button": show_button})


@require_POST
@ratelimit(key="ip", rate=haggle.RATE_LIMITS["slack_button"], block=True)
def join_slack(request):
    rsvp = _signed_in_rsvp(request)
    back = _back_to(request, request.POST.get("next"))
    if not (rsvp and rsvp.slack_id):
        return redirect(back or "rsvp_done")
    tracking.track(request, "slack_click")
    errors = slack.invite(rsvp.slack_id)
    if errors:
        tracking.track(request, "slack_fail", errors=",".join(errors))
        request.session["slack_failed"] = True  # the thanks page swaps the button for links
        messages.error(request, "Couldn't add you automatically. " + ("Open #haggle from the sidebar." if back else "Join with the links below."))
    else:
        request.session.pop("slack_failed", None)
        rsvp.slack_joined_at = rsvp.slack_joined_at or timezone.now()
        rsvp.save()
        tracking.track(request, "slack_joined")
    if back and not errors:
        messages.success(request, "You're in the Slack channels.")
    return redirect(back or "rsvp_done")
