from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import dashboard, hackclub, slack, tracking
from .models import RSVP, Event, Visitor

admin_only = staff_member_required(login_url="admin_signin")


@csrf_exempt
@require_POST
def beacon(request):
    tracking.ingest(request)
    return HttpResponse(status=204)


@require_POST
def submit(request):
    """Save the typed email, then send the person to Hack Club sign-in."""
    email = request.POST.get("email", "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        tracking.track(request, "rsvp_invalid")
        messages.error(request, "That email doesn't look right.")
        return redirect("/#rsvp")
    rsvp = RSVP.objects.filter(email=email).first()
    tracking.track(request, "rsvp_submit", domain=email.rsplit("@", 1)[-1], repeat=bool(rsvp))
    rsvp = rsvp or RSVP.objects.create(email=email, visitor=tracking.visitor(request))
    request.session["rsvp"] = rsvp.pk
    return _signin(request, "rsvp")


def admin_signin(request):
    return _signin(request, "admin")


def _signin(request, purpose):
    request.session["signin_for"] = purpose
    if purpose == "rsvp":
        tracking.track(request, "auth_start")
    return hackclub.redirect_to_signin(request)


def callback(request):
    purpose = request.session.pop("signin_for", "rsvp")
    try:
        person = hackclub.finish_signin(request)
    except hackclub.SignInFailed as error:
        if purpose == "rsvp":
            tracking.track(request, "auth_fail", error=str(error))
        messages.error(request, "Sign-in didn't finish. Your email is saved, try again any time.")
        return redirect("/#rsvp")
    return _admin_signed_in(request, person) if purpose == "admin" else _rsvp_signed_in(request, person)


def _admin_signed_in(request, person):
    if not hackclub.is_admin(person):
        return HttpResponseForbidden("This Hack Club account is not on the admin list.")
    user, _ = User.objects.get_or_create(username=person["sub"])
    user.first_name, user.email = person.get("name", "")[:150], person.get("email", "")
    user.is_staff = user.is_superuser = True
    user.save()
    login(request, user)
    return redirect("dashboard")


def _rsvp_signed_in(request, person):
    """Attach the Hack Club profile to the RSVP. A returning person keeps their first RSVP."""
    known = RSVP.objects.filter(hca_id=person["sub"]).first()
    pending = RSVP.objects.filter(pk=request.session.get("rsvp"), hca_id__isnull=True).first()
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
    rsvp.visitor = rsvp.visitor or browser
    rsvp.signed_in_at = rsvp.signed_in_at or timezone.now()
    rsvp.save()
    request.session["rsvp"] = rsvp.pk
    tracking.track(request, "auth_done", new=new, has_slack=bool(rsvp.slack_id),
                   verification=rsvp.verification_status, ysws_eligible=bool(rsvp.ysws_eligible))
    if new:
        slack.log_signup(rsvp, RSVP.objects.filter(signed_in_at__isnull=False).count())
    return redirect("rsvp_done")


def _signed_in_rsvp(request):
    return RSVP.objects.filter(pk=request.session.get("rsvp"), signed_in_at__isnull=False).first()


def done(request):
    rsvp = _signed_in_rsvp(request)
    if not rsvp:
        return redirect("/#rsvp")
    number = RSVP.objects.filter(signed_in_at__lte=rsvp.signed_in_at).count()
    return render(request, "rsvp/done.html", {"rsvp": rsvp, "number": number, "channels": slack.channel_links()})


@require_POST
def join_slack(request):
    rsvp = _signed_in_rsvp(request)
    if not (rsvp and rsvp.slack_id):
        return redirect("rsvp_done")
    tracking.track(request, "slack_click")
    errors = slack.invite(rsvp.slack_id)
    if errors:
        tracking.track(request, "slack_fail", errors=",".join(errors))
        messages.error(request, "Couldn't add you to every channel. We'll sort it out and DM you.")
    else:
        rsvp.slack_joined_at = rsvp.slack_joined_at or timezone.now()
        rsvp.save()
        tracking.track(request, "slack_joined")
    return redirect("rsvp_done")


@admin_only
def dashboard_view(request):
    days = request.GET.get("days", "30")
    days = int(days) if days in dashboard.RANGES else 30
    return render(request, "rsvp/dashboard.html", dashboard.build(days))


@admin_only
def visitor_view(request, vid):
    """One visitor's journey. For a signed-in person, every browser they signed in on, merged."""
    visitor = get_object_or_404(Visitor, pk=vid)
    browsers = Visitor.objects.filter(hca_id=visitor.hca_id) if visitor.hca_id else Visitor.objects.filter(pk=vid)
    rsvp = RSVP.objects.filter(hca_id=visitor.hca_id).first() if visitor.hca_id else RSVP.objects.filter(visitor=visitor).first()
    return render(request, "rsvp/visitor.html", {
        "visitor": visitor,
        "browsers": browsers.order_by("first_seen"),
        "first_seen": min(b.first_seen for b in browsers), "last_seen": max(b.last_seen for b in browsers),
        "rsvp": rsvp,
        "events": Event.objects.filter(visitor__in=browsers).select_related("visitor")[:1000],
    })
