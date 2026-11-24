"""Numbers for the admin metrics, computed from the Event, Visitor and RSVP tables.
The events are aggregated in Python, about 1.5 KiB of memory each, so one range reads at most MAX_EVENTS of them and
each worker builds one range at a time. Without those limits a 30-day page OOM-killed the site (2026-11-24).
Reading the events is the slow part (about 20 s on Orchard), so a range's sub-tabs (VIEWS) are all built from one
read and kept for CACHE_SECONDS in the "metrics" cache, which every worker shares."""

import threading
from collections import Counter, defaultdict
from datetime import timedelta
from functools import cached_property
from statistics import mean, median
from zoneinfo import ZoneInfo

from django.core.cache import caches
from django.db.models import Min, Q
from django.utils import timezone

from .models import RSVP, Event, Visitor

# About 90 MiB per range. The web container has 768 MiB for 3 workers that idle near 350 MiB together, and a worker
# keeps most of a range's memory after it, so three workers that each built one range still fit.
MAX_EVENTS = 60_000
CACHE_SECONDS = 600
_building = threading.Lock()  # one range at a time per worker, so a worker's threads never add their ranges up
RANGES = {"1": "24 hours", "7": "7 days", "30": "30 days", "0": "All time"}
VIEWS = {  # the sub-tabs of the metrics page, in order
    "overview": "Overview", "traffic": "Traffic", "journeys": "Journeys", "sources": "Sources", "activity": "Activity",
    "returning": "Returning", "signups": "Sign-ups", "audience": "Audience", "health": "Health", "feed": "Live feed",
}
PRIZE_SECTIONS = {"road", "map", "stickers", "podium"}
INTERACTIONS = {"click", "outbound", "faq", "email_focus", "section", "scroll"}
FUNNEL = (
    ("Visited", "pageview"),
    ("Saw the prizes", "prizes"),
    ("Clicked the email box", "email_focus"),
    ("Typed an email", "email_typed"),
    ("Pressed RSVP", "rsvp_submit"),
    ("Signed in with Hack Club", "auth_done"),
    ("Pressed join Slack", "slack_click"),
    ("Joined the channels", "slack_joined"),
)
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


# Small helpers -------------------------------------------------------------------------------

def _chart(title, kind, labels, *series, horizontal=False, wide=False):
    return {"title": title, "type": kind, "labels": [str(x) for x in labels], "horizontal": horizontal,
            "wide": wide, "series": [{"label": name, "data": data} for name, data in series]}


def _top(title, counter, n=12, kind="bar"):
    top = counter.most_common(n)
    return _chart(title, kind, [k if k not in ("", None) else "(none)" for k, _ in top], ("Count", [v for _, v in top]),
                  horizontal=kind == "bar")


def _table(title, cols, rows):
    return {"title": title, "cols": cols, "rows": rows}


def _pct(part, whole):
    return round(100 * part / whole) if whole else 0


def _p(values, q):
    values = sorted(v for v in values if v is not None)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def _secs(ms):
    return round(ms / 1000) if ms is not None else None


def _duration(seconds):
    if seconds is None:
        return "-"
    seconds = round(seconds)
    return f"{seconds // 60}m {seconds % 60}s" if seconds >= 60 else f"{seconds}s"


def _histogram(values, edges, labels):
    counts = [0] * len(labels)
    for v in values:
        counts[next((i for i, edge in enumerate(edges) if v < edge), len(labels) - 1)] += 1
    return counts


def _local(dt, tz):
    try:
        return dt.astimezone(ZoneInfo(tz)) if tz else dt
    except (KeyError, ValueError):
        return dt


# Loading -------------------------------------------------------------------------------------

class Data:
    """What one metrics page is made from, read only when a panel asks for it: the events in the chosen range, their
    visitors, each visitor's session starts, the page views and the RSVPs."""

    def __init__(self, days):
        self.now = timezone.now()
        self.since = self.now - timedelta(days=days) if days else None
        self.capped_from = None  # when the events start, if the range held more than MAX_EVENTS

    @cached_property
    def events(self):
        """The newest MAX_EVENTS events in the range, oldest first."""
        events = Event.objects.order_by("-created")
        if self.since:
            events = events.filter(created__gte=self.since)
        events = list(events.values("visitor_id", "session", "name", "path", "created", "data")[:MAX_EVENTS])[::-1]
        if len(events) == MAX_EVENTS:
            self.capped_from = events[0]["created"]
        return events

    @cached_property
    def visitors(self):
        return Visitor.objects.in_bulk({e["visitor_id"] for e in self.events})

    @cached_property
    def starts(self):
        """Session starts across all time, so "coming back" counts visits before the chosen range too."""
        starts = defaultdict(list)
        for row in _session_starts(Event.objects.filter(visitor__in=self.visitors), "visitor_id"):
            starts[row["visitor_id"]].append(row["start"])
        return {v: sorted(s) for v, s in starts.items()}

    @cached_property
    def views(self):
        return _pages(self.events)

    @cached_property
    def people(self):
        return _people()


def _pages(events):
    """Per page view (keyed by the browser's pv id): path, visitor, and summed engagement."""
    views = {}
    for e in events:
        pv = e["data"].get("pv")
        if not pv:
            continue
        if e["name"] == "pageview":
            views.setdefault(pv, {"path": e["path"], "visitor": e["visitor_id"], "session": e["session"],
                                  "visible": 0, "active": 0, "scroll": 0, "sections": Counter(), "data": e["data"]})
        elif e["name"] == "engage" and pv in views:
            v, d = views[pv], e["data"]
            v["visible"] += d.get("visible", 0)
            v["active"] += d.get("active", 0)
            v["scroll"] = max(v["scroll"], d.get("scroll", 0))
            v["sections"].update({k[2:]: n for k, n in d.items() if k.startswith("t_")})
    return views


def _session_starts(events, *fields):
    """One row per session of these events: the fields, the session and when it started. The database does the
    grouping, so memory follows the number of sessions, not events."""
    return events.values(*fields, "session").annotate(start=Min("created")).order_by()


def _people():
    """Every RSVP, plus each person's session starts and browsers across all time. Signed-in people are
    keyed by Hack Club id (every browser they signed in on); the rest by the browser they RSVP'd from."""
    rsvps = list(RSVP.objects.select_related("visitor").order_by("-created"))
    linked = Q(visitor__hca_id__in={r.hca_id for r in rsvps if r.hca_id}) | Q(visitor__in={r.visitor_id for r in rsvps if r.visitor_id})
    starts, browsers = defaultdict(dict), defaultdict(set)
    for row in _session_starts(Event.objects.filter(linked), "visitor_id", "visitor__hca_id"):
        key = row["visitor__hca_id"] or row["visitor_id"]
        starts[key][row["session"]] = min(row["start"], starts[key].get(row["session"], row["start"]))
        browsers[key].add(row["visitor_id"])
    return rsvps, {k: sorted(v.values()) for k, v in starts.items()}, browsers


def _key(rsvp):
    return rsvp.hca_id or rsvp.visitor_id


# Panels --------------------------------------------------------------------------------------

def _kpis(since, events, visitors, starts, views):
    by = Counter(e["name"] for e in events)
    vids = set(visitors)
    new = {v for v in vids if since is None or visitors[v].first_seen >= since}
    returning = {v for v in vids if len(starts.get(v, ())) > 1}
    sessions = defaultdict(list)
    for e in events:
        sessions[e["session"]].append(e["name"])
    views_in = Counter(e["session"] for e in events if e["name"] == "pageview")
    browsing = [s for s in sessions if views_in[s]]
    bounces = sum(1 for s in browsing if views_in[s] == 1 and not INTERACTIONS & set(sessions[s]))
    visible, active = defaultdict(int), defaultdict(int)
    for v in views.values():
        visible[v["session"]] += v["visible"]
        active[v["session"]] += v["active"]
    signups = sum(1 for e in events if e["name"] == "auth_done" and e["data"].get("new"))
    emails = len({e["visitor_id"] for e in events if e["name"] == "rsvp_submit"})
    return [
        ("Visitors", len(vids), f"{len(new)} new"),
        ("Returning visitors", len(returning), f"{_pct(len(returning), len(vids))}% of visitors"),
        ("Sessions", len(browsing), f"{round(len(browsing) / len(vids), 1) if vids else 0} per visitor"),
        ("Page views", by["pageview"], f"{round(by['pageview'] / len(browsing), 1) if browsing else 0} per session"),
        ("Time per session", _duration(_secs(mean(visible.values())) if visible else None), "tab visible"),
        ("Active time per session", _duration(_secs(mean(active.values())) if active else None), "input in last 10 s"),
        ("Bounce rate", f"{_pct(bounces, len(browsing))}%", "1 page, no interaction"),
        ("Emails entered", emails, f"{_pct(emails, len(vids))}% of visitors"),
        ("Signed up", signups, f"{_pct(signups, len(vids))}% of visitors"),
        ("Joined Slack", by["slack_joined"], f"{_pct(by['slack_joined'], signups)}% of sign-ups"),
        ("Total sign-ups ever", RSVP.objects.filter(signed_in_at__isnull=False).count(), "all time"),
        ("Rage clicks", by["rage_click"], f"{by['dead_click']} dead clicks"),
        ("Errors", by["js_error"], f"{by['not_found']} page not found"),
    ]


def _funnel(events):
    reached = defaultdict(set)
    for e in events:
        reached[e["name"]].add(e["visitor_id"])
        if e["name"] == "section" and e["data"].get("section") in PRIZE_SECTIONS:
            reached["prizes"].add(e["visitor_id"])
    steps, first, previous = [], None, None
    for label, key in FUNNEL:
        n = len(reached[key])
        first = n if first is None else first
        steps.append({"label": label, "count": n, "of_first": _pct(n, first), "of_previous": _pct(n, previous or n),
                      "width": max(_pct(n, first), 1)})
        previous = n
    return steps


def _over_time(now, since, events, visitors):
    hourly = since is not None and now - since <= timedelta(days=1)
    step = timedelta(hours=1) if hourly else timedelta(days=1)
    fmt = "%d %b %H:00" if hourly else "%d %b"
    start = since or (events[0]["created"] if events else now)
    keys, t = [], start
    while t <= now + step:
        keys.append(t.strftime(fmt))
        t += step
    series = {name: defaultdict(set if name in ("Visitors", "Sessions") else int) for name in
              ("Visitors", "Sessions", "Page views", "Emails entered", "Sign-ups", "Joined Slack")}
    for e in events:
        k = e["created"].strftime(fmt)
        series["Visitors"][k].add(e["visitor_id"])
        series["Sessions"][k].add(e["session"])
        for label, name in (("Page views", "pageview"), ("Emails entered", "rsvp_submit"), ("Joined Slack", "slack_joined")):
            series[label][k] += e["name"] == name
        series["Sign-ups"][k] += e["name"] == "auth_done" and bool(e["data"].get("new"))
    new = Counter(v.first_seen.strftime(fmt) for v in visitors.values() if since is None or v.first_seen >= since)
    count = lambda s, k: len(s[k]) if isinstance(s[k], set) else s[k]
    return [
        _chart("Visitors and sessions", "line", keys, *[(n, [count(series[n], k) for k in keys]) for n in ("Visitors", "Sessions")],
               ("New visitors", [new[k] for k in keys]), wide=True),
        _chart("Page views", "line", keys, ("Page views", [series["Page views"][k] for k in keys])),
        _chart("Sign-up steps", "line", keys, *[(n, [series[n][k] for k in keys]) for n in ("Emails entered", "Sign-ups", "Joined Slack")]),
    ]


def _heatmap(events, visitors):
    """Page views by weekday and hour in each visitor's own timezone."""
    grid = [[0] * 24 for _ in DAYS]
    for e in events:
        if e["name"] == "pageview":
            local = _local(e["created"], visitors[e["visitor_id"]].timezone)
            grid[local.weekday()][local.hour] += 1
    top = max(max(row) for row in grid) or 1
    return [{"day": day, "cells": [{"n": n, "alpha": round(n / top, 2)} for n in row]} for day, row in zip(DAYS, grid)]


def _page_table(events, views):
    firsts, lasts = {}, {}
    for e in events:
        if e["name"] == "pageview":
            firsts.setdefault(e["session"], e["path"])
            lasts[e["session"]] = e["path"]
    stats = defaultdict(lambda: {"views": 0, "visitors": set(), "visible": [], "active": [], "scroll": []})
    for v in views.values():
        s = stats[v["path"]]
        s["views"] += 1
        s["visitors"].add(v["visitor"])
        s["visible"].append(v["visible"])
        s["active"].append(v["active"])
        s["scroll"].append(v["scroll"])
    entries, exits = Counter(firsts.values()), Counter(lasts.values())
    rows = [[path, s["views"], len(s["visitors"]), _duration(_secs(mean(s["visible"]))), _duration(_secs(mean(s["active"]))),
             f"{round(mean(s['scroll']))}%", entries[path], exits[path]]
            for path, s in sorted(stats.items(), key=lambda kv: -kv[1]["views"])]
    return _table("Pages", ["Page", "Views", "Visitors", "Avg time", "Avg active", "Avg scroll", "Entries", "Exits"], rows)


def _sources(since, visitors, events):
    fresh = [v for v in visitors.values() if since is None or v.first_seen >= since]
    tags = [e["data"] for e in events if e["name"] == "pageview"]
    return [
        _top("Where new visitors came from", Counter(v.referrer or "Direct" for v in fresh)),
        _top("Campaigns (utm_source / utm_medium)", Counter(f"{v.utm_source} / {v.utm_medium}".strip(" /") for v in fresh if v.utm_source)),
        _top("Campaign names (utm_campaign)", Counter(v.utm_campaign for v in fresh if v.utm_campaign)),
        _top("Landing pages", Counter(v.landing_path for v in fresh)),
        _top("?ref= links", Counter(d.get("ref_param") for d in tags if d.get("ref_param"))),
        _top("utm_content and utm_term", Counter(d.get("utm_content") or d.get("utm_term") for d in tags if d.get("utm_content") or d.get("utm_term"))),
    ]


def _conversion(events, visitors):
    """Which groups of visitors sign up best."""
    emailed = {e["visitor_id"] for e in events if e["name"] == "rsvp_submit"}
    signed = {e["visitor_id"] for e in events if e["name"] == "auth_done"}

    def table(title, key):
        groups = defaultdict(set)
        for vid, v in visitors.items():
            groups[key(v) or "(none)"].add(vid)
        rows = sorted(groups.items(), key=lambda kv: -len(kv[1]))[:12]
        return _table(title, ["Group", "Visitors", "Emails", "Sign-ups", "Sign-up rate"],
                      [[g, len(vs), len(vs & emailed), len(vs & signed), f"{_pct(len(vs & signed), len(vs))}%"] for g, vs in rows])

    return [
        table("Sign-up rate by source", lambda v: v.referrer or "Direct"),
        table("Sign-up rate by campaign", lambda v: v.utm_source and f"{v.utm_source} / {v.utm_medium}".strip(" /")),
        table("Sign-up rate by country", lambda v: v.country),
        table("Sign-up rate by device", lambda v: v.device),
        table("Sign-up rate by browser", lambda v: v.browser),
        table("Sign-up rate by landing page", lambda v: v.landing_path),
    ]


def _journeys(events, views):
    """How sessions move through the site: paths, length, pages per session, days active, how pages were opened."""
    trails, pages, length, days = defaultdict(list), Counter(), Counter(), defaultdict(set)
    for e in events:
        days[e["visitor_id"]].add(e["created"].date())
        if e["name"] == "pageview":
            pages[e["session"]] += 1
            if trails[e["session"]][-1:] != [e["path"]]:
                trails[e["session"]].append(e["path"])
    for v in views.values():
        length[v["session"]] += v["visible"]
    spans = ["< 10 s", "10-30 s", "30-60 s", "1-3 min", "3-10 min", "10+ min"]
    return {
        "charts": [
            _chart("Session length (tab visible)", "bar", spans, ("Sessions", _histogram([length[s] / 1000 for s in pages], [10, 30, 60, 180, 600], spans))),
            _chart("Pages per session", "bar", ["1", "2", "3", "4", "5+"], ("Sessions", _histogram(pages.values(), [2, 3, 4, 5], ["1", "2", "3", "4", "5+"]))),
            _chart("Days active per visitor", "bar", ["1", "2", "3", "4-6", "7+"],
                   ("Visitors", _histogram([len(d) for d in days.values()], [2, 3, 4, 7], ["1", "2", "3", "4-6", "7+"]))),
            _top("How pages were opened", Counter(e["data"].get("nav") for e in events if e["name"] == "pageview"), kind="doughnut"),
        ],
        "tables": [_table("Most common paths through the site", ["Path", "Sessions"],
                          Counter(" → ".join(t) for t in trails.values() if t).most_common(15))],
    }


def _timing(events):
    """How long after the home page loads people reach each moment."""
    home = [e for e in events if e["path"] == "/"]

    def at(name, test=lambda d: True, key="at"):
        return [e["data"][key] for e in home if e["name"] == name and test(e["data"]) and isinstance(e["data"].get(key), (int, float))]

    rows = [
        ("First interaction", at("engage", key="first_input")),
        ("Prize road on screen", at("section", lambda d: d.get("section") == "road")),
        ("Podium on screen", at("section", lambda d: d.get("section") == "podium")),
        ("FAQ on screen", at("section", lambda d: d.get("section") == "faq")),
        ("Any click", at("click")),
        ("FAQ question opened", at("faq", lambda d: d.get("open"))),
        ("Clicked the email box", at("email_focus")),
        ("Started typing an email", at("email_typed")),
        ("Pressed RSVP", at("rsvp_click")),
    ]
    return _table("Time from home page load to...", ["Moment", "Median", "75th percentile", "Times"],
                  [[label, _duration(_secs(_p(v, .5))), _duration(_secs(_p(v, .75))), len(v)] for label, v in rows])


def _engagement(events, views):
    by = defaultdict(list)
    for e in events:
        by[e["name"]].append(e)
    home = [v for v in views.values() if v["path"] == "/"]
    seen = defaultdict(set)
    for e in by["section"]:
        seen[(e["path"], e["data"].get("section"))].add(e["data"].get("pv"))
    home_sections = sorted({s for p, s in seen if p == "/"}, key=lambda s: -len(seen[("/", s)]))
    prize_views = [v for v in views.values() if v["path"] == "/prizes/"]
    prize_sections = sorted({s for p, s in seen if p == "/prizes/"}, key=lambda s: -len(seen[("/prizes/", s)]))
    dwell = {s: mean([v["sections"][s] for v in home if v["sections"][s]] or [0]) for s in home_sections}
    scroll = [_pct(sum(1 for e in by["scroll"] if e["path"] == "/" and e["data"].get("depth") == d), len(home)) for d in (25, 50, 75, 100)]
    hovers = defaultdict(list)
    for e in by["hover"]:
        hovers[e["data"].get("target")].append(e["data"].get("ms", 0))
    email = Counter(e["name"] for e in events if e["name"].startswith("email_") or e["name"] in ("rsvp_click", "rsvp_submit", "rsvp_invalid"))
    blurs = by["email_blur"]
    typing = [e["data"].get("typing_ms") for e in by["rsvp_click"]]
    clicks = Counter((e["path"], e["data"].get("text") or e["data"].get("el"), e["data"].get("href", "")) for e in by["click"])
    return {
        "charts": [
            _chart("Home sections seen (% of home views)", "bar", home_sections, ("Seen", [_pct(len(seen[("/", s)]), len(home)) for s in home_sections]), horizontal=True),
            _chart("Prizes page sections seen (% of prizes views)", "bar", prize_sections,
                   ("Seen", [_pct(len(seen[("/prizes/", s)]), len(prize_views)) for s in prize_sections]), horizontal=True),
            _chart("Seconds each home section was on screen (avg)", "bar", home_sections, ("Seconds", [_secs(dwell[s]) for s in home_sections]), horizontal=True),
            _chart("How far down the home page people scroll", "bar", ["25%", "50%", "75%", "100%"], ("% of home views", scroll)),
            _top("FAQ questions opened", Counter(e["data"].get("q") for e in by["faq"] if e["data"].get("open"))),
            _chart("Clicks on the home page (x across, y down)", "scatter", [],
                   *[(name, [{"x": e["data"].get("x"), "y": e["data"].get("y")} for e in by[name] if e["path"] == "/"][-500:])
                     for name in ("click", "dead_click", "rage_click")], wide=True),
        ],
        "tables": [
            _table("Top clicks", ["Page", "What", "Link", "Clicks"], [[*k, n] for k, n in clicks.most_common(25)]),
            _table("Links out of the site", ["Link", "Clicks"], Counter(e["data"].get("href") for e in by["outbound"]).most_common(15)),
            _table("Clicks on things that do nothing", ["Section", "What", "Clicks"],
                   [[*k, n] for k, n in Counter((e["data"].get("section"), e["data"].get("text")) for e in by["dead_click"]).most_common(15)]),
            _table("Rage clicks (3 fast clicks)", ["Page", "Section", "What", "Count"],
                   [[*k, n] for k, n in Counter((e["path"], e["data"].get("section"), e["data"].get("text")) for e in by["rage_click"]).most_common(15)]),
            _table("Hovers over half a second", ["Card", "Hovers", "Avg time"],
                   [[k, len(ms), _duration(_secs(mean(ms)))] for k, ms in sorted(hovers.items(), key=lambda kv: -len(kv[1]))]),
            _table("The email box", ["Step", "Count"], [
                ["Clicked into it", email["email_focus"]], ["Typed", email["email_typed"]], ["Pasted", email["email_paste"]],
                ["Left it empty", sum(1 for e in blurs if not e["data"].get("filled"))],
                ["Left it with a bad email", sum(1 for e in blurs if e["data"].get("filled") and not e["data"].get("valid"))],
                ["Browser blocked a bad email", email["email_invalid"]], ["Server rejected a bad email", email["rsvp_invalid"]],
                ["Pressed RSVP", email["rsvp_click"]], ["Email saved", email["rsvp_submit"]],
                ["Median time in the box", _duration(_secs(median([t for t in typing if t] or [0])))],
            ]),
            _table("Other actions", ["Action", "Count"], [
                ["Copied text", len(by["copy"])], ["Characters copied (total)", sum(e["data"].get("chars", 0) for e in by["copy"])],
                ["Printed", len(by["print"])], ["FAQ questions closed again", sum(1 for e in by["faq"] if not e["data"].get("open"))],
                ["Links out of the site", len(by["outbound"])],
                ["Reloads", sum(1 for e in by["pageview"] if e["data"].get("nav") == "reload")],
                ["Back or forward", sum(1 for e in by["pageview"] if str(e["data"].get("nav", "")).startswith("back"))],
            ]),
        ],
    }


def _coming_back(now, visitors, starts, rsvps, people):
    counts = [len(starts.get(v, ())) for v in visitors]
    gaps = [(b - a).total_seconds() / 3600 for v in visitors for a, b in zip(starts.get(v, []), starts.get(v, [])[1:])]
    after = [sum(1 for s in people.get(_key(r), ()) if s > r.signed_in_at) for r in rsvps if r.signed_in_at]
    # Day cohorts: of visitors first seen on a day, the share who came back 1 to 7 days later.
    cohorts = defaultdict(lambda: {"size": 0, "back": Counter()})
    for vid, v in visitors.items():
        if now - v.first_seen > timedelta(days=21):
            continue
        c = cohorts[v.first_seen.date()]
        c["size"] += 1
        c["back"].update({(s.date() - v.first_seen.date()).days for s in starts.get(vid, ()) if s.date() > v.first_seen.date()})
    rows = [[day.strftime("%d %b"), c["size"], *[f"{_pct(c['back'][d], c['size'])}%" for d in range(1, 8)]]
            for day, c in sorted(cohorts.items(), reverse=True)]
    return {
        "charts": [
            _chart("Visits per visitor (all time)", "bar", ["1", "2", "3", "4", "5-9", "10+"],
                   ("Visitors", _histogram(counts, [2, 3, 4, 5, 10], ["1", "2", "3", "4", "5-9", "10+"]))),
            _chart("Time between visits", "bar", ["< 1 hr", "1-24 hrs", "1-3 days", "3-7 days", "7+ days"],
                   ("Gaps", _histogram(gaps, [1, 24, 72, 168], ["< 1 hr", "1-24 hrs", "1-3 days", "3-7 days", "7+ days"]))),
            _chart("Visits after signing up (check-backs)", "bar", ["0", "1", "2", "3-5", "6-10", "11+"],
                   ("People", _histogram(after, [1, 2, 3, 6, 11], ["0", "1", "2", "3-5", "6-10", "11+"]))),
        ],
        "tables": [
            _table("Coming back", ["Measure", "Value"], [
                ["Median time between visits", f"{round(median(gaps), 1)} hrs" if gaps else "-"],
                ["Signed-up people who came back after", f"{sum(1 for a in after if a)} of {len(after)}"],
                ["Average check-backs per signed-up person", round(mean(after), 1) if after else "-"],
            ]),
            _table("Who came back, by first-visit day", ["First visit", "Visitors", *[f"Day {d}" for d in range(1, 8)]], rows),
        ],
    }


def _signups(events, rsvps, people, browsers):
    signed = [r for r in rsvps if r.signed_in_at and people.get(_key(r))]
    hours = [(r.signed_in_at - people[_key(r)][0]).total_seconds() / 3600 for r in signed]
    before = [sum(1 for s in people[_key(r)] if s <= r.signed_in_at) for r in signed]
    devices = [len(browsers[_key(r)]) for r in signed]
    by = defaultdict(list)
    for e in events:
        by[e["name"]].append(e["data"])
    return {
        "charts": [
            _chart("Time from first visit to sign-up", "bar", ["< 10 min", "10-60 min", "1-24 hrs", "1-7 days", "7+ days"],
                   ("People", _histogram(hours, [1 / 6, 1, 24, 168], ["< 10 min", "10-60 min", "1-24 hrs", "1-7 days", "7+ days"]))),
            _chart("Visits before signing up", "bar", ["1", "2", "3", "4", "5+"], ("People", _histogram(before, [2, 3, 4, 5], ["1", "2", "3", "4", "5+"]))),
            _top("Email providers", Counter(d.get("domain") for d in by["rsvp_submit"]), kind="doughnut"),
            _top("Hack Club verification", Counter(d.get("verification") or "unknown" for d in by["auth_done"]), kind="doughnut"),
            _top("YSWS eligible", Counter("eligible" if d.get("ysws_eligible") else "not eligible" for d in by["auth_done"]), kind="doughnut"),
            _chart("Browsers per signed-up person", "bar", ["1", "2", "3+"], ("People", _histogram(devices, [2, 3], ["1", "2", "3+"]))),
        ],
        "tables": [
            _table("Sign-in and Slack problems", ["What", "Count"], [
                *[[f"Sign-in failed: {k}", n] for k, n in Counter(d.get("error") for d in by["auth_fail"]).items()],
                ["Signed in without a Slack id", sum(1 for d in by["auth_done"] if not d.get("has_slack"))],
                *[[f"Slack join failed: {k}", n] for k, n in Counter(d.get("errors") for d in by["slack_fail"]).items()],
            ]),
            _table("Sign-up timing", ["Measure", "Value"], [
                ["Median hours from first visit to sign-up", round(median(hours), 1) if hours else "-"],
                ["Median visits before sign-up", median(before) if before else "-"],
                ["Signed-up people seen on more than one browser", f"{sum(1 for d in devices if d > 1)} of {len(devices)}"],
            ]),
        ],
    }


def _who(events, visitors):
    first_view = {}
    for e in events:
        if e["name"] == "pageview":
            first_view.setdefault(e["visitor_id"], e["data"])
    vs, setups = list(visitors.values()), list(first_view.values())
    flag = lambda key: Counter("yes" if d.get(key) else "no" for d in setups)
    return [
        _top("Countries", Counter(v.country for v in vs)),
        _top("Timezones", Counter(v.timezone for v in vs)),
        _top("Languages", Counter(v.language for v in vs)),
        _top("Devices", Counter(v.device for v in vs), kind="doughnut"),
        _top("Browsers", Counter(v.browser for v in vs)),
        _top("Browser versions", Counter(f"{v.browser} {v.browser_version}".strip() for v in vs)),
        _top("Operating systems", Counter(v.os for v in vs)),
        _top("Operating system versions", Counter(f"{v.os} {v.os_version}".strip() for v in vs)),
        _top("Phone and tablet models", Counter(v.device_model for v in vs if v.device_model)),
        _top("Screen sizes", Counter(v.screen for v in vs)),
        _top("Window sizes", Counter(d.get("viewport") for d in setups)),
        _top("Network", Counter(d.get("net") for d in setups), kind="doughnut"),
        _top("Dark mode", flag("dark"), kind="doughnut"),
        _top("Touch or mouse", Counter(d.get("pointer") for d in setups), kind="doughnut"),
        _top("CPU cores", Counter(d.get("cores") for d in setups)),
        _top("Memory (GB)", Counter(d.get("memory_gb") for d in setups)),
        _top("Orientation", Counter(d.get("orientation") for d in setups), kind="doughnut"),
    ]


def _settings(events):
    """Everything else the browser reported on each visitor's first page view."""
    first = {}
    for e in events:
        if e["name"] == "pageview":
            first.setdefault(e["visitor_id"], e["data"])
    setups = list(first.values())
    share = lambda test: f"{_pct(sum(1 for d in setups if test(d)), len(setups))}%"
    med = lambda key: _p([d[key] for d in setups if isinstance(d.get(key), (int, float)) and not isinstance(d.get(key), bool)], .5)
    return _table("Browser settings (first visit of each visitor)", ["Setting", "Value"], [
        ["Dark mode", share(lambda d: d.get("dark"))], ["Reduced motion", share(lambda d: d.get("reduced_motion"))],
        ["Data saver", share(lambda d: d.get("save_data"))], ["Installed as an app", share(lambda d: d.get("standalone"))],
        ["Touchscreen", share(lambda d: d.get("touch_points"))], ["More than one language set", share(lambda d: "," in str(d.get("langs", "")))],
        ["Median bandwidth (Mbps)", med("downlink") or "-"], ["Median round trip (ms)", med("rtt") if med("rtt") is not None else "-"],
        ["Median CPU cores", med("cores") or "-"], ["Median memory (GB)", med("memory_gb") or "-"],
        ["Median UTC offset (hours)", round(med("tz_offset") / 60, 1) if med("tz_offset") is not None else "-"],
    ])


def _speed(events):
    rows = []
    by_path = defaultdict(list)
    for e in events:
        if e["name"] == "speed":
            by_path[e["path"]].append(e["data"])
    for path, items in sorted(by_path.items()):
        for key, label in (("ttfb", "Server response"), ("fcp", "First paint"), ("lcp", "Largest paint"),
                           ("load", "Fully loaded"), ("fid", "First input delay"), ("cls", "Layout shift")):
            values = [d.get(key) for d in items if d.get(key) is not None]
            if values:
                fmt = (lambda x: x) if key == "cls" else (lambda x: f"{x} ms")
                rows.append([path, label, fmt(_p(values, 0.5)), fmt(_p(values, 0.75)), len(values)])
    return _table("Speed", ["Page", "Measure", "Median", "75th percentile", "Samples"], rows)


def _problems(events):
    errors = [e for e in events if e["name"] == "js_error"][-20:]
    return [
        _table("Script and file errors (latest)", ["When", "Page", "Error"],
               [[e["created"].strftime("%d %b %H:%M"), e["path"], e["data"].get("msg")] for e in reversed(errors)]),
        _table("Page not found", ["Path", "Hits"], Counter(e["path"] for e in events if e["name"] == "not_found").most_common(15)),
    ]


def rsvp_rows():
    """Everyone who RSVP'd, newest first, each with their visits, browsers, country and where they came from."""
    rsvps, people, browsers = _people()
    return [{"r": r, "visits": len(people.get(_key(r), ())), "browsers": len(browsers.get(_key(r), ())),
             "country": r.visitor.country if r.visitor else "",
             "source": (r.visitor.referrer or "Direct") if r.visitor else ""} for r in rsvps]


# One function per sub-tab. Each returns what its page shows: any of kpis, funnel, charts, heatmap, tables, feed.

def _panel_overview(d):
    return {"kpis": _kpis(d.since, d.events, d.visitors, d.starts, d.views), "funnel": _funnel(d.events)}


def _panel_traffic(d):
    return {"charts": _over_time(d.now, d.since, d.events, d.visitors), "heatmap": _heatmap(d.events, d.visitors),
            "hours": range(24), "tables": [_page_table(d.events, d.views)]}


def _panel_sources(d):
    return {"charts": _sources(d.since, d.visitors, d.events), "tables": _conversion(d.events, d.visitors)}


def _panel_journeys(d):
    return _journeys(d.events, d.views)


def _panel_activity(d):
    engagement = _engagement(d.events, d.views)
    return {"charts": engagement["charts"], "tables": [_timing(d.events), *engagement["tables"]]}


def _panel_returning(d):
    rsvps, people, _ = d.people
    return _coming_back(d.now, d.visitors, d.starts, rsvps, people)


def _panel_signups(d):
    rsvps, people, browsers = d.people
    return _signups(d.events, rsvps, people, browsers)


def _panel_audience(d):
    return {"charts": _who(d.events, d.visitors), "tables": [_settings(d.events)]}


def _panel_health(d):
    return {"tables": [_speed(d.events), *_problems(d.events)]}


PANELS = {  # every sub-tab but the live feed, which is never cached
    "overview": _panel_overview, "traffic": _panel_traffic, "journeys": _panel_journeys, "sources": _panel_sources,
    "activity": _panel_activity, "returning": _panel_returning, "signups": _panel_signups, "audience": _panel_audience,
    "health": _panel_health,
}


def build(days, view):
    """The numbers for one sub-tab of the metrics page, over the last `days` days (0 for all time)."""
    if view == "feed":
        return _page(days, {"feed": Event.objects.select_related("visitor")[:80]})
    key = f"range-{days}"
    pages = caches["metrics"].get(key)
    if pages is None:
        pages = _build_range(days)
        caches["metrics"].set(key, pages, CACHE_SECONDS)
    return pages[view]


def _build_range(days):
    """Every cached sub-tab of one range, from one read of the events."""
    data = Data(days)
    with _building:
        pages = {view: panel(data) for view, panel in PANELS.items()}
    return {view: _page(days, {**page, "capped_from": data.capped_from, "built_at": data.now}) for view, page in pages.items()}


def _page(days, page):
    charts = page.setdefault("charts", [])
    for i, chart in enumerate(charts):
        chart["id"] = i
    return {"days": str(days), "ranges": RANGES, "range_label": RANGES[str(days)], "max_events": MAX_EVENTS,
            "cache_minutes": CACHE_SECONDS // 60, **page}
