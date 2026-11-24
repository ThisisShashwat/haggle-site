"""Invites: who counts as invited (new sign-ups through a link only) and the free coins. All data is synthetic."""

from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from rsvp import identity
from rsvp.models import RSVP
from rsvp.tests import CHROME, PERSON, TO_HACK_CLUB

from . import invites
from .models import WeekReview
from .test_reviews import person


@override_settings(SLACK_BOT_TOKEN="")
class Invites(TestCase):
    def setUp(self):
        cache.clear()
        self.client.defaults["HTTP_USER_AGENT"] = CHROME
        self.inviter = person(1)

    def sign_up(self, link=None, who=PERSON):
        """Open `link` (if any), then Join and finish Hack Club sign-in as `who`. Returns their RSVP."""
        if link:
            self.client.get(link)
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            self.client.get("/join/")
        with mock.patch("rsvp.hackclub.finish_signin", return_value=who):
            self.client.get("/auth/callback/?code=x&state=y")
        return RSVP.objects.get(hca_id=who["sub"])

    def link(self):
        return f"/i/{self.inviter.ensure_invite_code()}/"

    def approve(self, rsvp, hours, week="hour-detective", status=WeekReview.APPROVED):
        WeekReview.objects.create(competition=week, rsvp=rsvp, status=status, project_hours={"1": hours})

    def test_a_new_sign_up_through_the_link_is_theirs(self):
        self.assertEqual(self.sign_up(self.link()).invited_by, self.inviter)

    def test_people_already_in_haggle_never_count(self):
        self.sign_up()
        self.client.post("/auth/logout/")
        self.assertIsNone(self.sign_up(self.link()).invited_by)  # signed in before: not a new sign-up

    def test_an_unknown_code_or_no_link_records_nothing(self):
        self.assertIsNone(self.sign_up("/i/nope/").invited_by)
        self.assertIsNone(RSVP.objects.get(hca_id=PERSON["sub"]).invited_by)

    def test_the_link_says_who_invited_you_once(self):
        self.inviter.display_name = "AdaCodes"
        self.inviter.save()
        self.assertContains(self.client.get(self.link(), follow=True), "AdaCodes invited you to haggle!")
        self.assertNotContains(self.client.get("/"), "invited you")  # once only
        self.assertNotContains(self.client.get("/i/nope/", follow=True), "invited you")

    def test_a_link_opened_while_signed_in_is_ignored(self):
        self.sign_up()
        self.assertNotContains(self.client.get(self.link(), follow=True), "invited you")
        self.assertNotIn("invited_by", self.client.session)

    def test_every_three_who_get_more_than_two_hours_approved_earn_a_coin(self):
        friends = [person(n, invited_by=self.inviter) for n in range(2, 9)]
        for friend in friends[:3]:
            self.approve(friend, "2.5")
        self.approve(friends[3], "1.5")
        self.approve(friends[3], "1", week="week-2")  # 2.5 across two weeks counts
        self.approve(friends[4], "2")  # exactly 2: not more than 2
        self.approve(friends[5], "9", status=WeekReview.REJECTED)  # not approved
        self.assertEqual(invites.progress(self.inviter), (7, 4, 1))
        self.approve(friends[6], "3")
        self.approve(friends[4], "0.5", week="week-2")
        self.assertEqual(invites.progress(self.inviter), (7, 6, 2))

    def test_settings_show_the_link_and_progress(self):
        session = self.client.session
        session[identity.KEY] = self.inviter.pk
        session.save()
        friend = person(2, invited_by=self.inviter)
        self.approve(friend, "3")
        page = self.client.get("/settings/", HTTP_HOST="haggle.hackclub.com").content.decode()
        self.inviter.refresh_from_db()
        self.assertIn(f'value="https://haggle.hackclub.com/i/{self.inviter.invite_code}/"', page)
        self.assertIn("1 joined, 1 count so far.", page)
        self.assertIn('href="https://pfp.hackclub.com/c/haggle"', page)  # the profile picture button
        self.assertEqual(self.client.get("/settings/").context["invites"]["coins"], 0)
        code = self.inviter.invite_code
        self.client.get("/settings/")
        self.inviter.refresh_from_db()
        self.assertEqual(self.inviter.invite_code, code)  # made once, then kept
