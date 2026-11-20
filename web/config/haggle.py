"""Everything about haggle you might want to change, in one place. Edit, then restart the server.

Secrets and server settings (database, keys, admins, domains) live in .env instead, see docs/11-backend.md.
Page wording lives in the templates; each week's text lives in competitions/content/<week>/.
"""

# Launch -----------------------------------------------------------------------------------------

LAUNCHED = True  # launched 2026-11-20 (Shashwat). False: the site only collects RSVPs and every week says "Starts at launch"
RSVP_GOAL = 200  # before launch: the home page bar fills up to this, and the FAQ names it
WEEK_1 = ("2026-11-20 00:00", "2026-11-29 23:59")  # UTC: Week 1 opens at launch, closes Sunday night (Shashwat, 2026-11-20)
SUBMISSIONS_PER_DAY = 5  # shown in the rules
SHIPPING_OPENS = "Monday 23 Nov"  # the Ship tab stays locked and says when it opens; set None once ships work (Shashwat, 2026-11-20)

# Links ------------------------------------------------------------------------------------------

SITE_URL = "https://haggle.hackclub.com"  # canonical links, share previews (Slack, X, iMessage), sitemap

SLACK_CHANNEL_URL = "https://hackclub.slack.com/channels/haggle"  # sidebar, home banner, thanks page
CREDITS = (  # footer: "Program run with love by ..."
    ("seba", "https://hackclub.enterprise.slack.com/team/REDACTED"),
    ("shash", "https://hackclub.enterprise.slack.com/team/REDACTED"),
)

# Home: how a week works, under the hero. (label, icon, circle colour)
STEPS = (
    ("Get the data", "download", "bg-hc-yellow text-hc-black"),
    ("Build a detector", "code", "bg-hc-orange text-white"),
    ("Catch the fraudsters", "search", "bg-hc-red text-white"),
    ("Climb the leaderboard", "leader", "bg-hc-blue text-white"),
)

# Prizes -----------------------------------------------------------------------------------------

# Free stickers, a weekly fee that pays for the podium, the podium, the shop (D33; the roadmap was dropped 2026-11-20).
STICKER_HOURS = 5  # ship this many hours in total, get free stickers
WEEKLY_FEE_HOURS = 2  # each week your first hours are the fee: no coins, they pay for the podium; every hour after is 1 coin

# Podium: nothing unlocks until everyone's shipped hours that week reach the first mark; then #1 wins a ticket.
# Marks with shown=False appear as a locked "?" (no hours, no prize) until we reveal them (Shashwat, 2026-11-20).
# (everyone's hours that week, what unlocks, picture: "ticket" or a photo in assets/prizes/, shown)
PODIUM_LADDER = (
    (200, "#1 wins a black market ticket", "ticket", True),  # Shashwat, 2026-11-20
    (700, "#2 and #3 win a Raspberry Pi 5", "raspberry-pi-5.jpg", False),  # draft, hidden
    (1000, "#2 and #3 win a Raspberry Pi 500, #1 gets 2 tickets", "pi-500.jpg", False),  # draft, hidden
)
PODIUM_UNLOCK_HOURS = PODIUM_LADDER[0][0]
PODIUM = (  # in podium order 2, 1, 3: (place, colour, height)
    (2, "bg-hc-cyan text-white", "h-28"),
    (1, "bg-hc-yellow text-hc-black", "h-40"),
    (3, "bg-hc-orange text-white", "h-20"),
)

# Shop (draft, D33) -------------------------------------------------------------------------------
# 1 hour = 1 coin. Prices here are US dollars (item plus shipping); the page shows coins, rounded up.

COIN_VALUE = 4  # dollars one coin buys in the shop (Shashwat, 2026-11-20)
BLACK_MARKET_COIN_VALUE = 16  # dollars one coin buys in the black market; one ticket buys one item, items up to $400 (Shashwat, 2026-11-20)

SHOP = (  # (name, dollars, photo in assets/prizes/), shown in this order
    ("AI Camera", 70, "ai-camera.jpg"),
    ("Hack Club hoodie", 80, "hoodie.jpg"),
    ("Raspberry Pi 5", 110, "raspberry-pi-5.jpg"),
)

BLACK_MARKET = (  # same shape; dollars None is a mystery card
    ("Jetson Orin Nano", 399, "jetson-orin-nano.jpg"),  # photo is a stand-in, see assets/prizes/CREDITS.md
    ("Raspberry Pi 500", 180, "pi-500.jpg"),
    ("AI HAT+ 26 TOPS", 119.95, "ai-hat.jpg"),
    ("???", None, None),
)

# FAQ on the home page ---------------------------------------------------------------------------

FAQ = (
    ("Who can join?", "Anyone 13 to 18. It's free."),
    ("Do I need to know ML?", "No. Every week has a starter notebook and guides."),
    ("What do I win?", f"Free stickers once you ship {STICKER_HOURS} hours. Each week your first {WEEKLY_FEE_HOURS} hours are the fee, "
                       f"which pays for the podium: once everyone's hours that week reach {PODIUM_UNLOCK_HOURS}, #1 wins a black market ticket, "
                       f"and more unlocks later. Every hour after the fee is 1 coin for the shop."),
    ("Teams?", "Solo only."),
    ("When does it start?", "Now. Week 1 is live." if LAUNCHED else f"When {RSVP_GOAL} people RSVP. You'll get a Slack ping."),
)

# Guides page ------------------------------------------------------------------------------------

OUR_GUIDES = (  # (title, icon, slug): a slug links to competitions/content/guides/<slug>.md; None shows "Soon"
    ("Set up VS Code and Hackatime", "clock", "setup"),
    ("Your first ship", "bolt", None),
    ("Shipping your project", "github", None),
)

KAGGLE_GUIDES = (  # (title, link, colour); links verified 2026-10-29, see docs/05-research-notes.md
    ("Intro to Programming", "https://www.kaggle.com/learn/intro-to-programming", "bg-hc-yellow"),
    ("Python", "https://www.kaggle.com/learn/python", "bg-hc-orange"),
    ("Pandas", "https://www.kaggle.com/learn/pandas", "bg-hc-red"),
    ("Intro to Machine Learning", "https://www.kaggle.com/learn/intro-to-machine-learning", "bg-hc-green"),
    ("Intermediate Machine Learning", "https://www.kaggle.com/learn/intermediate-machine-learning", "bg-hc-cyan"),
    ("Intro to Deep Learning", "https://www.kaggle.com/learn/intro-to-deep-learning", "bg-hc-blue"),
    ("Computer Vision", "https://www.kaggle.com/learn/computer-vision", "bg-hc-purple"),
    ("Kaggle competition docs", "https://www.kaggle.com/docs/competitions", "bg-base-300"),
)

# Admin, limits and analytics --------------------------------------------------------------------

ADMIN_SESSION_HOURS = 8  # admins sign in again after this
RSVP_SESSION_DAYS = 90  # people who RSVP'd stay signed in on that browser this long
RATE_LIMITS = {  # per visitor IP (never stored)
    "tracker": "600/m",
    "rsvp": "30/m",
    "sign_in": "30/m",
    "slack_button": "10/m",
}
VISITOR_COOKIE_DAYS = 730  # how long a browser is recognised as the same visitor
SESSION_MINUTES = 30  # a visit ends after this long without activity
