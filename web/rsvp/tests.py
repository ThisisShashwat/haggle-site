import json
from datetime import timedelta
from unittest import mock

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.test import TestCase, override_settings
from django.utils import timezone
from django_ratelimit.exceptions import Ratelimited

from . import dashboard, hackatime_link
from .models import RSVP, Event, Visitor

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
PERSON = {"sub": "ident!abc123", "name": "Ada Lovelace", "email": "ada@example.com", "slack_id": "U0ADA",
          "verification_status": "verified", "ysws_eligible": True}
TO_HACK_CLUB = HttpResponseRedirect("https://auth.hackclub.com/oauth/authorize")


class Tracking(TestCase):
    def setUp(self):
        cache.clear()

    def beacon(self, payload, ua=CHROME):
        return self.client.post("/t/", json.dumps(payload), content_type="text/plain", headers={"User-Agent": ua})

    def test_a_blocked_request_gets_the_friendly_429_page(self):
        with mock.patch("rsvp.views.tracking.ingest", side_effect=Ratelimited):
            response = self.beacon({"name": "pageview", "path": "/"})
        self.assertContains(response, "Too many tries.", status_code=429)
        self.assertTemplateUsed(response, "base.html")

    def test_pageview_creates_visitor_with_country_from_timezone(self):
        self.client.get("/", headers={"User-Agent": CHROME})
        response = self.beacon({"name": "pageview", "path": "/", "data": {"pv": "p1", "tz": "Asia/Kolkata", "screen": "390x844"}})
        self.assertEqual(response.status_code, 204)
        visitor = Visitor.objects.get()
        self.assertEqual((visitor.country, visitor.timezone, visitor.device, visitor.browser), ("IN", "Asia/Kolkata", "desktop", "Chrome"))
        self.assertEqual(Event.objects.get().data["screen"], "390x844")

    def test_old_timezone_names_and_language_region_give_a_country(self):
        self.beacon({"name": "pageview", "path": "/", "data": {"tz": "Asia/Calcutta"}})
        self.assertEqual(Visitor.objects.get().country, "IN")
        Visitor.objects.all().delete()
        self.beacon({"name": "pageview", "path": "/", "data": {"tz": "Mars/Base", "lang": "pt-BR"}})
        self.assertEqual(Visitor.objects.get().country, "BR")

    def test_unknown_events_bots_and_server_only_names_are_dropped(self):
        self.beacon({"name": "auth_done", "path": "/"})
        self.beacon({"name": "nonsense", "path": "/"})
        self.beacon({"name": "pageview", "path": "/"}, ua="Googlebot/2.1 (+http://www.google.com/bot.html)")
        self.beacon({"name": "pageview", "path": "/"}, ua=CHROME.replace("Chrome/", "HeadlessChrome/"))
        self.client.post("/t/", "not json", content_type="text/plain")
        self.assertFalse(Event.objects.exists())

    def test_health_check_answers_any_host(self):
        response = self.client.get("/healthz", HTTP_HOST="10.0.0.5:8000")
        self.assertEqual((response.status_code, response.content), (200, b"ok"))
        self.assertEqual(self.client.get("/", HTTP_HOST="10.0.0.5:8000").status_code, 400)  # everything else stays strict

    def test_sign_in_callback_is_https_even_if_the_proxy_says_http(self):
        with mock.patch("rsvp.hackclub.oauth.hackclub.authorize_redirect", return_value=TO_HACK_CLUB) as authorize:
            self.client.post("/rsvp/", {"email": "ada@example.com"}, HTTP_HOST="haggle.hackclub.com", HTTP_X_FORWARDED_PROTO="http")
        self.assertEqual(authorize.call_args.args[1], "https://haggle.hackclub.com/auth/callback/")

    def test_missing_page_is_recorded(self):
        self.client.get("/no-such-page/", headers={"User-Agent": CHROME})
        self.assertEqual(Event.objects.get().name, "not_found")


def sign_in_admin(client, person):
    with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
        client.get("/auth/admin/")
    with mock.patch("rsvp.hackclub.finish_signin", return_value=person):
        return client.get("/auth/callback/?code=x&state=y")


ADMIN = {**PERSON, "sub": "ident!boss", "slack_id": "U0ADMIN", "email": "boss@example.com"}


@override_settings(SLACK_BOT_TOKEN="", DASHBOARD_ADMINS={"U0ADMIN"})
class SignUp(TestCase):
    def setUp(self):
        cache.clear()
        self.client.defaults["HTTP_USER_AGENT"] = CHROME

    def rsvp_and_sign_in(self, person=PERSON):
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            response = self.client.post("/rsvp/", {"email": " Ada@Example.com "})
        self.assertEqual(response.url, TO_HACK_CLUB.url)
        with mock.patch("rsvp.hackclub.finish_signin", return_value=person), mock.patch("rsvp.slack.post_staff") as staff:
            response = self.client.get("/auth/callback/?code=x&state=y")
        return response, staff

    def join_from(self, next_url, person=PERSON):
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            response = self.client.get("/join/", {"next": next_url})
        self.assertEqual(response.url, TO_HACK_CLUB.url)  # straight to Hack Club, no email step
        with mock.patch("rsvp.hackclub.finish_signin", return_value=person):
            return self.client.get("/auth/callback/?code=x&state=y")

    def test_join_goes_to_hack_club_and_back_to_the_same_page(self):
        self.assertRedirects(self.join_from("/prizes/"), "/prizes/", fetch_redirect_response=False)
        self.assertEqual(RSVP.objects.get().email, "ada@example.com")  # from the Hack Club account
        self.assertContains(self.client.get("/prizes/"), "You're in, Ada!")
        self.assertNotContains(self.client.get("/prizes/"), "You're in, Ada!")  # once only

    def test_join_never_sends_people_to_other_sites(self):
        self.assertRedirects(self.join_from("https://evil.example/"), "/")
        self.client.logout()
        self.assertRedirects(self.join_from("//evil.example/"), "/", fetch_redirect_response=False)

    def test_home_join_box_works_without_an_email(self):
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            response = self.client.post("/rsvp/", {"email": ""})
        self.assertEqual(response.url, TO_HACK_CLUB.url)
        self.assertFalse(RSVP.objects.exists())

    def test_full_rsvp(self):
        response, log = self.rsvp_and_sign_in()
        self.assertRedirects(response, "/")  # back to the page the Join box is on
        self.assertContains(self.client.get("/"), "You're in, Ada!")
        rsvp = RSVP.objects.get()
        self.assertEqual((rsvp.email, rsvp.name, rsvp.slack_id, rsvp.hca_id), ("ada@example.com", "Ada Lovelace", "U0ADA", "ident!abc123"))
        self.assertEqual(rsvp.visitor.hca_id, "ident!abc123")
        log.assert_not_called()  # sign-ups don't post to Slack any more (Shashwat, 2026-11-24)
        page = self.client.get("/rsvp/done/").content.decode()
        self.assertIn("Thanks, Ada!", page)
        self.assertNotIn("Add me to the Slack channels", page)  # no bot token here, so a link instead
        self.assertIn("https://hackclub.slack.com/channels/haggle", page)
        self.assertNotIn("Join Hack Club Slack", page)  # she already has Slack
        with override_settings(SLACK_BOT_TOKEN="xoxb-test", SLACK_CHANNELS=["C1"]):
            self.assertIn("Add me to the Slack channels", self.client.get("/rsvp/done/").content.decode())
        with mock.patch("rsvp.slack.invite", return_value=[]) as invite:
            self.client.post("/rsvp/slack/")
        invite.assert_called_once_with("U0ADA")
        self.assertIsNotNone(RSVP.objects.get().slack_joined_at)
        names = set(Event.objects.values_list("name", flat=True))
        self.assertTrue({"rsvp_submit", "auth_start", "auth_done", "slack_click", "slack_joined"} <= names)
        self.assertEqual(self.client.get("/").context["rsvp"]["count"], 1)

    def test_browser_stays_signed_in_until_log_out(self):
        self.rsvp_and_sign_in()
        home = self.client.get("/").content.decode()
        self.assertIn("You're in, Ada!", home)
        self.assertIn("You're #1", home)
        self.assertIn("Log out", home)
        self.assertNotIn('name="email"', home)
        self.assertAlmostEqual(self.client.session.get_expiry_age(), 90 * 86400, delta=60)
        self.assertNotContains(self.client.get("/"), 'href="/admin/"')  # not an admin
        self.client.post("/auth/logout/")
        home = self.client.get("/").content.decode()
        self.assertIn('name="email"', home)
        self.assertNotIn("Log out", home)

    def test_admins_who_rsvp_get_the_admin_tab_without_visiting_admin(self):
        self.rsvp_and_sign_in(ADMIN)
        self.assertContains(self.client.get("/"), 'href="/admin/"')
        self.assertEqual(self.client.get("/admin/metrics/").status_code, 200)
        self.assertContains(self.client.get("/"), "Log out")
        self.assertAlmostEqual(self.client.session.get_expiry_age(), 8 * 3600, delta=60)

    def test_second_sign_in_keeps_one_rsvp_and_logs_once(self):
        self.rsvp_and_sign_in()
        _, log = self.rsvp_and_sign_in()
        self.assertEqual(RSVP.objects.count(), 1)
        log.assert_not_called()

    def test_every_browser_they_sign_in_on_is_linked(self):
        self.rsvp_and_sign_in()
        laptop = self.client.cookies["hv"].value
        self.client.cookies.clear()  # same person, new browser
        self.client.get("/prizes/")
        self.rsvp_and_sign_in()
        browsers = Visitor.objects.filter(hca_id="ident!abc123")
        self.assertEqual(browsers.count(), 2)
        self.assertEqual(RSVP.objects.count(), 1)
        sign_in_admin(self.client, ADMIN)
        page = self.client.get(f"/admin/visitors/{laptop}/")
        self.assertContains(page, "Their browsers")
        self.assertEqual({e.visitor_id for e in page.context["events"]}, set(browsers.values_list("id", flat=True)))
        row = self.client.get("/admin/people/").context["rsvps"][0]
        self.assertEqual((row["browsers"], row["visits"]), (2, 2))

    @override_settings(SLACK_BOT_TOKEN="xoxb-test", SLACK_CHANNELS=["C1"])
    def test_failed_slack_join_swaps_the_button_for_links(self):
        self.rsvp_and_sign_in()
        self.client.get("/")  # shows (and uses up) the one-time joined banner
        with mock.patch("rsvp.slack.invite", return_value=["cant_invite"]):
            page = self.client.post("/rsvp/slack/", follow=True).content.decode()
        self.assertNotIn("Add me to the Slack channels", page)
        self.assertIn("Open #haggle", page)
        self.assertIsNone(RSVP.objects.get().slack_joined_at)

    @override_settings(SLACK_BOT_TOKEN="xoxb-test", SLACK_CHANNELS=["C1"], SLACK_LOG_CHANNEL="C2")
    def test_slack_being_down_never_breaks_sign_up(self):
        with mock.patch("slack_sdk.WebClient.api_call", side_effect=OSError("network down")):
            with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
                self.client.post("/rsvp/", {"email": "ada@example.com"})
            with mock.patch("rsvp.hackclub.finish_signin", return_value=PERSON):
                self.assertRedirects(self.client.get("/auth/callback/?code=x&state=y"), "/")
            page = self.client.post("/rsvp/slack/", follow=True).content.decode()
        self.assertIn("Open #haggle", page)
        self.assertEqual(Event.objects.get(name="slack_fail").data["errors"], "slack_unreachable")

    @override_settings(SLACK_BOT_TOKEN="xoxb-test", SLACK_CHANNELS=["C1"])
    def test_the_bot_joins_the_channel_before_inviting(self):
        from slack_sdk import WebClient
        from .slack import invite
        calls = []
        with mock.patch.object(WebClient, "conversations_join", side_effect=lambda **kw: calls.append(("join", kw))), \
                mock.patch.object(WebClient, "conversations_invite", side_effect=lambda **kw: calls.append(("invite", kw))):
            self.assertEqual(invite("U0ADA"), [])
        self.assertEqual(calls, [("join", {"channel": "C1"}), ("invite", {"channel": "C1", "users": "U0ADA"})])

    def test_no_slack_linked(self):
        self.rsvp_and_sign_in({k: v for k, v in PERSON.items() if k != "slack_id"})
        page = self.client.get("/rsvp/done/").content.decode()
        self.assertIn("Join Hack Club Slack", page)  # no Slack yet: join first, then the channel
        self.assertIn("https://hackclub.slack.com/channels/haggle", page)

    def test_home_count_is_cached_and_cleared_by_a_new_sign_up(self):
        self.assertEqual(self.client.get("/").context["rsvp"]["count"], 0)
        RSVP.objects.create(email="x@example.com", signed_in_at="2026-10-29T00:00Z")  # not through the flow: stays cached
        self.assertEqual(self.client.get("/").context["rsvp"]["count"], 0)
        self.rsvp_and_sign_in()
        self.assertEqual(self.client.get("/").context["rsvp"]["count"], 2)

    def test_rsvp_spam_is_rate_limited(self):
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            responses = [self.client.post("/rsvp/", {"email": f"a{i}@example.com"}) for i in range(31)]
        self.assertEqual([r.status_code for r in responses[:30]], [302] * 30)
        self.assertContains(responses[30], "Too many tries.", status_code=429)
        self.assertTemplateUsed(responses[30], "base.html")  # in the site's own layout, not a bare 403

    def test_bad_email_is_rejected(self):
        response = self.client.post("/rsvp/", {"email": "nope"})
        self.assertEqual(response.url, "/")
        self.assertFalse(RSVP.objects.exists())

    def test_cancelled_sign_in_keeps_the_email(self):
        from .hackclub import SignInFailed
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            self.client.post("/rsvp/", {"email": "ada@example.com"})
        with mock.patch("rsvp.hackclub.finish_signin", side_effect=SignInFailed("access_denied")):
            self.client.get("/auth/callback/?error=access_denied")
        self.assertEqual(RSVP.objects.get().signed_in_at, None)
        self.assertEqual(Event.objects.get(name="auth_fail").data["error"], "access_denied")


@override_settings(DASHBOARD_ADMINS={"U0ADMIN", "chief@example.com", "ident!AbC"})
class Dashboard(TestCase):
    def setUp(self):
        cache.clear()

    def sign_in_admin(self, person):
        return sign_in_admin(self.client, person)

    def test_needs_hack_club_sign_in(self):
        self.assertTrue(self.client.get("/admin/").url.startswith("/auth/admin/"))
        self.assertTrue(self.client.get("/admin/db/").url.startswith("/admin/db/login/"))

    def test_admin_button_only_for_admins(self):
        self.assertNotContains(self.client.get("/"), 'href="/admin/"')
        self.sign_in_admin(PERSON)  # signed in with Hack Club but not on the list
        self.assertNotContains(self.client.get("/"), 'href="/admin/"')
        self.sign_in_admin(ADMIN)
        self.assertContains(self.client.get("/"), 'href="/admin/"')

    def test_strangers_are_refused(self):
        self.assertEqual(self.sign_in_admin(PERSON).status_code, 403)
        self.assertFalse(User.objects.exists())
        self.assertTrue(self.client.get("/admin/").url.startswith("/auth/admin/"))

    def test_hack_club_and_slack_ids_must_match_exactly(self):
        self.assertEqual(self.sign_in_admin({**PERSON, "sub": "ident!abc"}).status_code, 403)
        self.assertEqual(self.sign_in_admin({**PERSON, "sub": "ident!x", "slack_id": "u0admin"}).status_code, 403)
        self.assertRedirects(self.sign_in_admin({**PERSON, "sub": "ident!AbC"}), "/admin/metrics/")

    def test_email_on_the_list_works_whatever_the_case(self):
        self.assertRedirects(self.sign_in_admin({**PERSON, "sub": "ident!chief", "email": "Chief@Example.com"}), "/admin/metrics/")

    def test_staff_without_hack_club_allowlist_sign_in_get_nothing(self):
        self.client.force_login(User.objects.create(username="sneaky", is_staff=True, is_superuser=True))
        self.assertTrue(self.client.get("/admin/").url.startswith("/auth/admin/"))
        self.assertNotEqual(self.client.get("/admin/db/rsvp/rsvp/").status_code, 200)

    def test_removing_someone_from_the_list_locks_them_out_at_once(self):
        self.sign_in_admin(ADMIN)
        self.assertEqual(self.client.get("/admin/metrics/").status_code, 200)
        self.assertEqual(self.client.get("/admin/db/rsvp/rsvp/").status_code, 200)
        with override_settings(DASHBOARD_ADMINS={"someone-else"}):
            self.assertTrue(self.client.get("/admin/").url.startswith("/auth/admin/"))
        self.assertTrue(self.client.get("/admin/").url.startswith("/auth/admin/"))  # and the session is gone

    def test_admin_sees_everything(self):
        self.client.get("/", headers={"User-Agent": CHROME})
        for name, data in (("pageview", {"pv": "p1", "tz": "Europe/London"}), ("section", {"pv": "p1", "section": "road"}),
                           ("email_focus", {"pv": "p1"}), ("engage", {"pv": "p1", "visible": 9000, "active": 4000, "scroll": 80, "t_road": 3000}),
                           ("click", {"pv": "p1", "text": "RSVP", "x": 40, "y": 300}), ("speed", {"pv": "p1", "lcp": 900})):
            self.client.post("/t/", json.dumps({"name": name, "path": "/", "data": data}), content_type="text/plain",
                             headers={"User-Agent": CHROME})
        self.assertRedirects(self.sign_in_admin(ADMIN), "/admin/metrics/")
        for days in ("1", "7", "30", "0"):
            page = self.client.get(f"/admin/metrics/?days={days}")
            self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Saw the prizes")
        self.assertContains(self.client.get("/admin/metrics/health/"), "Server setup check")
        for view in dashboard.VIEWS:
            self.assertEqual(self.client.get(f"/admin/metrics/{view}/").status_code, 200, view)
        self.assertEqual(self.client.get("/admin/people/").status_code, 200)
        visitor = Visitor.objects.get()
        self.assertContains(self.client.get(f"/admin/visitors/{visitor.id}/"), "pageview")
        self.client.post("/t/", json.dumps({"name": "pageview", "path": "/"}), content_type="text/plain")
        self.assertEqual(Event.objects.count(), 6)  # admins are never tracked

    def test_metrics_read_only_the_newest_events_and_say_so(self):
        """A page holds at most MAX_EVENTS events in memory (more OOM-killed the site), and says where its numbers start."""
        visitor = Visitor.objects.create(id="v1")
        now = timezone.now()
        for minutes in (30, 20, 10):
            Event.objects.create(visitor=visitor, session=f"s{minutes}", name="pageview", path="/", data={"pv": f"p{minutes}"},
                                 created=now - timedelta(minutes=minutes))
        self.sign_in_admin(ADMIN)
        with mock.patch.object(dashboard, "MAX_EVENTS", 2):
            data = dashboard.Data(30)
            self.assertEqual([e["session"] for e in data.events], ["s20", "s10"])
            self.assertEqual(data.capped_from, now - timedelta(minutes=20))
            self.assertEqual(data.starts, {"v1": [now - timedelta(minutes=m) for m in (30, 20, 10)]})  # all time
            self.assertContains(self.client.get("/admin/metrics/"), "more than one page can hold")
        self.assertNotContains(self.client.get("/admin/metrics/"), "more than one page can hold")

    def test_a_range_is_built_once_for_all_its_tabs(self):
        """Reading the events is the slow part, so one read serves every tab of a range until the cache expires."""
        self.sign_in_admin(ADMIN)
        shared = {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "metrics-test"}
        with override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}, "metrics": shared}), \
             mock.patch.object(dashboard, "_build_range", wraps=dashboard._build_range) as built:
            self.assertContains(self.client.get("/admin/metrics/"), "Numbers as of")
            for view in ("traffic", "audience", "health", "feed"):
                self.assertEqual(self.client.get(f"/admin/metrics/{view}/").status_code, 200, view)
            self.assertEqual(built.call_count, 1)
            self.client.get("/admin/metrics/?days=7")
            self.assertEqual(built.call_count, 2)  # another range is another read


class ClientIp(TestCase):
    """Rate limits behind a proxy: the configured header, its last address, or the direct peer when it is missing."""

    def ip(self, **meta):
        from django.test import RequestFactory

        from .middleware import client_ip
        return client_ip(RequestFactory().get("/", REMOTE_ADDR="10.0.0.9", **meta))

    @override_settings(RATELIMIT_IP_HEADER="HTTP_CF_CONNECTING_IP")
    def test_header_first_address_or_direct_peer(self):
        self.assertEqual(self.ip(HTTP_CF_CONNECTING_IP="2401:db8::1"), "2401:db8::1")
        self.assertEqual(self.ip(HTTP_CF_CONNECTING_IP="203.0.113.5, 203.0.113.5"), "203.0.113.5")
        self.assertEqual(self.ip(), "10.0.0.9")

    @override_settings(RATELIMIT_IP_HEADER="HTTP_X_FORWARDED_FOR")
    def test_a_client_can_t_pick_its_address_with_x_forwarded_for(self):
        """The client writes the left of the list; our proxy appends the address it really saw."""
        self.assertEqual(self.ip(HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.5"), "203.0.113.5")

    @override_settings(RATELIMIT_IP_HEADER="HTTP_CF_CONNECTING_IP", RATELIMIT_IP_META_KEY="rsvp.middleware.client_ip")
    def test_rsvp_works_without_the_header(self):
        response = self.client.post("/rsvp/", {"email": "ada@example.com"}, headers={"User-Agent": CHROME})
        self.assertLess(response.status_code, 500)


class Connecting:
    """A signed-in Ada with no leaderboard name yet, and Hackatime's side of connecting faked."""

    def setUp(self):
        cache.clear()
        self.me = RSVP.objects.create(email="ada@example.com", name="Ada Lovelace", hca_id="ident!abc123", slack_id="U0ADA", signed_in_at=timezone.now())

    def sign_in(self):
        session = self.client.session
        session["person"], session["me"] = self.me.pk, {"name": "Ada", "number": 1}
        session.save()

    def connect(self, me, back="/competitions/"):
        with mock.patch("rsvp.hackatime_link.oauth.hackatime.authorize_redirect", return_value=HttpResponseRedirect("https://hackatime.hackclub.com/oauth/authorize")):
            self.client.get(f"/hackatime/connect/?next={back}")
        with mock.patch("rsvp.hackatime_link.oauth.hackatime.authorize_access_token", return_value={"access_token": "secret-token"}),                 mock.patch("rsvp.hackatime_link.oauth.hackatime.get") as get:
            get.return_value.json.return_value = me
            return self.client.get("/hackatime/callback/?code=x&state=y")


@override_settings(PII_KEYS=[Fernet.generate_key().decode()])
class HackatimeLink(Connecting, TestCase):
    """Connecting Hackatime: only your own account, one account per person, the token never stored in clear."""

    def test_connecting_needs_a_sign_in_first(self):
        response = self.client.get("/hackatime/connect/?next=/competitions/")
        self.assertRedirects(response, "/join/?next=%2Fcompetitions%2F", fetch_redirect_response=False)

    def test_your_own_account_connects_with_the_token_encrypted(self):
        self.sign_in()
        response = self.connect({"id": 42, "slack_id": "U0ADA"})
        self.assertRedirects(response, "/name/?next=%2Fcompetitions%2F", fetch_redirect_response=False)  # Onboarding
        self.me.refresh_from_db()
        self.assertEqual(self.me.hackatime_id, "42")
        self.assertNotIn("secret-token", self.me.hackatime_token)
        self.assertEqual(hackatime_link.token_of(self.me), "secret-token")

    def test_reconnecting_from_settings_gets_a_fresh_token_and_comes_back_to_settings(self):
        """The Reconnect button on Settings is the ordinary connect flow, with next=/settings/."""
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        self.sign_in()
        hackatime_link.link(self.me, {"id": 42, "slack_id": "U0ADA"}, "old-token")
        self.me.refresh_from_db()
        before = self.me.hackatime_connected_at
        response = self.connect({"id": 42, "slack_id": "U0ADA"}, back="/settings/")
        self.assertRedirects(response, "/settings/", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual((self.me.hackatime_id, hackatime_link.token_of(self.me)), ("42", "secret-token"))
        self.assertGreater(self.me.hackatime_connected_at, before)
        self.assertContains(self.client.get("/settings/"), "Hackatime connected.")

    def test_someone_else_s_hackatime_is_refused(self):
        self.sign_in()
        self.connect({"id": 42, "slack_id": "U0FRIEND"})
        self.me.refresh_from_db()
        self.assertIsNone(self.me.hackatime_id)
        self.assertEqual(self.me.hackatime_token, "")

    def test_one_hackatime_account_per_person(self):
        RSVP.objects.create(email="bo@example.com", hca_id="ident!bo", hackatime_id="42")
        self.sign_in()
        self.connect({"id": 42, "slack_id": "U0ADA"})
        self.me.refresh_from_db()
        self.assertIsNone(self.me.hackatime_id)

    def test_no_slack_id_on_either_side_connects_nothing(self):
        """Without a Slack id to compare, anyone could claim a friend's hours or squat the account so its owner can't."""
        self.sign_in()
        for mine, theirs in (("", "U0FRIEND"), ("", ""), ("U0ADA", "")):
            with self.subTest(mine=mine, theirs=theirs):
                RSVP.objects.filter(pk=self.me.pk).update(slack_id=mine)
                self.connect({"id": 42, "slack_id": theirs})
                self.me.refresh_from_db()
                self.assertIsNone(self.me.hackatime_id)
        RSVP.objects.filter(pk=self.me.pk).update(slack_id="")
        self.connect({"id": 42, "slack_id": "U0FRIEND"})
        self.assertContains(self.client.get("/competitions/"), "Link Slack to your Hack Club account first")

    def test_the_token_is_ignored_once_the_slack_id_changes(self):
        hackatime_link.link(self.me, {"id": 42, "slack_id": "U0ADA"}, "secret-token")
        self.me.refresh_from_db()
        self.assertEqual((self.me.hackatime_slack_id, hackatime_link.token_of(self.me)), ("U0ADA", "secret-token"))
        for other in ("U0SOMEONE", ""):
            self.me.slack_id = other
            self.assertIsNone(hackatime_link.token_of(self.me))

    def test_a_declined_consent_changes_nothing(self):
        self.sign_in()
        self.client.get("/hackatime/callback/?error=access_denied")
        self.me.refresh_from_db()
        self.assertIsNone(self.me.hackatime_id)

    def test_a_new_pii_key_only_means_connecting_again(self):
        hackatime_link.link(self.me, {"id": 42, "slack_id": "U0ADA"}, "secret-token")
        with override_settings(PII_KEYS=[Fernet.generate_key().decode()]):
            self.assertIsNone(hackatime_link.token_of(self.me))


OFFER = "Join the Hack Club Slack?"


@override_settings(SLACK_BOT_TOKEN="xoxb-test", SLACK_CHANNELS=["C1"])
class Onboarding(Connecting, TestCase):
    """After Hackatime connects: the leaderboard name once, then the Slack pop-up once ever, then back. Settings after."""

    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_first_connect_asks_for_the_name_then_offers_slack_then_goes_back(self):
        response = self.connect({"id": 42, "slack_id": "U0ADA"})
        self.assertRedirects(response, "/name/?next=%2Fcompetitions%2F", fetch_redirect_response=False)
        page = self.client.get(response.url)
        self.assertContains(page, "Hackatime connected.")
        self.assertContains(page, 'value="Ada"')  # their first name, ready to keep
        self.assertNotContains(page, OFFER)
        response = self.client.post(response.url, {"display_name": "  Ada   the Great "})
        self.assertRedirects(response, "/competitions/", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "Ada the Great")
        self.assertIsNotNone(self.me.slack_offered_at)
        page = self.client.get("/competitions/")
        self.assertContains(page, OFFER)
        self.assertContains(page, 'action="/rsvp/slack/"')
        self.assertContains(page, 'name="next" value="/competitions/"')
        self.assertNotContains(self.client.get("/competitions/"), OFFER)  # one page, once

    def test_people_with_a_name_skip_the_name_step(self):
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        response = self.connect({"id": 42, "slack_id": "U0ADA"})
        self.assertRedirects(response, "/competitions/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/competitions/"), OFFER)

    def test_a_refused_connect_goes_straight_back(self):
        response = self.connect({"id": 42, "slack_id": "U0FRIEND"})
        self.assertRedirects(response, "/competitions/", fetch_redirect_response=False)
        page = self.client.get("/competitions/")
        self.assertContains(page, "different Slack account")
        self.assertNotContains(page, OFFER)
        self.me.refresh_from_db()
        self.assertIsNone(self.me.slack_offered_at)

    def test_the_slack_pop_up_shows_once_ever(self):
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        self.connect({"id": 42, "slack_id": "U0ADA"})
        self.assertContains(self.client.get("/competitions/"), OFFER)
        RSVP.objects.filter(pk=self.me.pk).update(hackatime_id=None, hackatime_connected_at=None)
        self.connect({"id": 42, "slack_id": "U0ADA"})  # connecting again
        self.client.post("/name/?next=/competitions/", {"display_name": "Ada L"})  # and a new name
        self.assertNotContains(self.client.get("/competitions/"), OFFER)

    def test_no_pop_up_for_people_already_in_the_channels(self):
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada", slack_joined_at=timezone.now())
        self.connect({"id": 42, "slack_id": "U0ADA"})
        self.assertNotContains(self.client.get("/competitions/"), OFFER)
        self.me.refresh_from_db()
        self.assertIsNone(self.me.slack_offered_at)

    def test_yes_joins_the_channels_and_comes_back(self):
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        self.connect({"id": 42, "slack_id": "U0ADA"})
        self.client.get("/competitions/")
        with mock.patch("rsvp.slack.invite", return_value=[]) as invite:
            response = self.client.post("/rsvp/slack/", {"next": "/competitions/"})
        self.assertRedirects(response, "/competitions/", fetch_redirect_response=False)
        invite.assert_called_once_with("U0ADA")
        self.me.refresh_from_db()
        self.assertIsNotNone(self.me.slack_joined_at)

    def test_the_pop_up_fits_how_they_can_join(self):
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        with override_settings(SLACK_BOT_TOKEN=""):
            self.connect({"id": 42, "slack_id": "U0ADA"})
            page = self.client.get("/competitions/")
        self.assertContains(page, OFFER)
        self.assertContains(page, "Open #haggle")  # no bot: a link to the channel
        RSVP.objects.filter(pk=self.me.pk).update(slack_id="", slack_offered_at=None, display_name="")
        self.client.post("/name/?next=/competitions/", {"display_name": "Ada"})  # no Slack: Hackatime can't connect, the name step still offers it
        page = self.client.get("/competitions/")
        self.assertContains(page, "Join Hack Club Slack")  # no Slack on their account yet
        self.assertContains(page, "https://hackclub.com/slack/")

    def test_the_name_step_checks_the_name(self):
        for name, problem in (("<b>ada</b>", "2 to 30 letters"), ("a", "2 to 30 letters"), ("x" * 31, "at most 30 characters"),
                              ("", "This field is required."), (" " * 5, "This field is required.")):
            with self.subTest(name=name):
                response = self.client.post("/name/?next=/competitions/", {"display_name": name})
                self.assertContains(response, problem)
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "")

    def test_no_lookalike_and_no_one_else_s_name(self):
        RSVP.objects.create(email="top@example.com", hca_id="ident!top", display_name="Grace Hopper")
        for name in ("Аda", "Adа", "Ada​", "Adá", "grace  HOPPER", "Grace Hopper"):  # Cyrillic a, zero-width space
            with self.subTest(name=name):
                response = self.client.post("/name/?next=/competitions/", {"display_name": name})
                self.assertEqual(response.status_code, 200)
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "")
        self.assertContains(self.client.post("/settings/", {"display_name": "GRACE hopper"}), "Someone already has that name")
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        self.assertRedirects(self.client.post("/settings/", {"display_name": "ADA"}), "/settings/", fetch_redirect_response=False)  # your own, recased

    def test_the_name_step_only_goes_back_to_this_site(self):
        response = self.client.post("/name/?next=https://evil.example/", {"display_name": "Ada"})
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_the_name_step_and_settings_need_a_sign_in(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/name/?next=/competitions/"), "/join/?next=%2Fname%2F%3Fnext%3D%2Fcompetitions%2F", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/settings/"), "/join/?next=%2Fsettings%2F", fetch_redirect_response=False)
        self.client.post("/settings/", {"display_name": "Mallory"})
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "")

    def test_settings_change_the_name(self):
        RSVP.objects.filter(pk=self.me.pk).update(display_name="Ada")
        self.assertContains(self.client.get("/"), 'href="/settings/"')  # from the top bar
        page = self.client.get("/settings/")
        self.assertContains(page, 'value="Ada"')
        response = self.client.post("/settings/", {"display_name": "Countess"})
        self.assertRedirects(response, "/settings/", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "Countess")
        self.assertContains(self.client.post("/settings/", {"display_name": "<script>"}), "2 to 30 letters")
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "Countess")
        self.assertNotContains(self.client.get("/settings/"), OFFER)  # settings never pops it up

    def test_settings_show_hackatime_and_slack(self):
        page = self.client.get("/settings/")
        self.assertContains(page, 'href="/hackatime/connect/?next=/settings/"')
        self.assertContains(page, "Join #haggle")
        RSVP.objects.filter(pk=self.me.pk).update(hackatime_connected_at=timezone.now(), slack_joined_at=timezone.now())
        page = self.client.get("/settings/")
        self.assertContains(page, "Connected")
        self.assertContains(page, "In #haggle")
        self.assertNotContains(page, "Join #haggle")  # people already in get Rejoin instead
        self.assertNotContains(page, ">Connect<")

    def test_settings_offer_reconnecting_hackatime_to_people_who_are_connected(self):
        RSVP.objects.filter(pk=self.me.pk).update(hackatime_connected_at=timezone.now())
        page = self.client.get("/settings/")
        self.assertRegex(page.content.decode(), r'<a href="/hackatime/connect/\?next=/settings/" class="btn btn-sm"[^>]*>Reconnect</a>')  # the same connect flow, back here

    def test_settings_offer_rejoining_slack_to_people_who_are_in(self):
        RSVP.objects.filter(pk=self.me.pk).update(slack_joined_at=timezone.now())
        page = self.client.get("/settings/")
        self.assertContains(page, "In #haggle")
        self.assertContains(page, 'action="/rsvp/slack/"')
        self.assertContains(page, 'name="next" value="/settings/"')
        self.assertRegex(page.content.decode(), r"(?s)<button class=\"btn btn-sm\"[^>]*>.*?</svg> Rejoin #haggle</button>")
        with mock.patch("rsvp.slack.invite", return_value=[]) as invite:
            response = self.client.post("/rsvp/slack/", {"next": "/settings/"}, follow=True)
        invite.assert_called_once_with("U0ADA")  # the join flow runs again even though they are in, so the bot re-adds them
        self.assertRedirects(response, "/settings/")
        self.assertContains(response, "You&#x27;re in the Slack channels.")
        self.me.refresh_from_db()
        self.assertIsNotNone(self.me.slack_joined_at)

    def test_a_failed_rejoin_says_so_and_keeps_them_in(self):
        joined = timezone.now()
        RSVP.objects.filter(pk=self.me.pk).update(slack_joined_at=joined)
        with mock.patch("rsvp.slack.invite", return_value=["not_in_channel"]):
            response = self.client.post("/rsvp/slack/", {"next": "/settings/"}, follow=True)
        self.assertContains(response, "Couldn&#x27;t add you automatically.")
        self.me.refresh_from_db()
        self.assertEqual(self.me.slack_joined_at, joined)

    def test_rejoin_follows_how_they_can_join(self):
        RSVP.objects.filter(pk=self.me.pk).update(slack_joined_at=timezone.now())
        with override_settings(SLACK_BOT_TOKEN=""):  # no bot: only a link to the channel
            page = self.client.get("/settings/")
        self.assertContains(page, "Open #haggle")
        self.assertNotContains(page, "Rejoin #haggle")
        self.assertNotContains(page, 'action="/rsvp/slack/"')
