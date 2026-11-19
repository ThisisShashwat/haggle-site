"""Everything about haggle you might want to change, in one place. Edit, then restart the server.

Secrets and server settings (database, keys, admins, domains) live in .env instead, see docs/11-backend.md.
Page wording lives in the templates; each week's text lives in competitions/content/<week>/.
"""

# Launch -----------------------------------------------------------------------------------------

LAUNCHED = False  # False: the site only collects RSVPs and every week says "Starts at launch"
RSVP_GOAL = 200  # the home page bar fills up to this; also the FAQ and the Prizes page's "We launch" goal
SUBMISSIONS_PER_DAY = 5  # shown in the rules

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

# Three kinds of prizes (D33): the leaderboard (top 3 each week), the roadmap (your total hours), the shop (coins).
FREE_HOURS_PER_WEEK = 2  # the first hours of each week earn no coins; every hour after is 1 coin

# Roadmap: total hours unlock a prize. Add or remove rows freely, the road redraws itself.
# (hours, prize, picture, card colour). Picture: a photo in assets/prizes/, "ticket", "?" for a mystery, or "$10" (a coin with that text).
ROADMAP = (
    (5, "Stickers", "stickers.webp", "bg-hc-yellow text-hc-black"),
    (15, "$10 credit", "$10", "bg-hc-orange text-white"),
    (40, "Mystery prize", "?", "bg-hc-blue text-white"),
    (150, "Ticket", "ticket", "bg-hc-red text-white"),  # the ticket itself says "Black market"
)
STICKER_HOURS = ROADMAP[0][0]  # the FAQ names the first stop

# Leaderboard: #1 always wins a ticket; #2 and #3 grow with everyone's hours that week.
# (everyone's hours that week, what #2 and #3 each win, photo, extra line or "")
PODIUM_LADDER = (
    (400, "AI Camera", "ai-camera.jpg", ""),
    (700, "Raspberry Pi 5", "raspberry-pi-5.jpg", ""),
    (1000, "Raspberry Pi 500", "pi-500.jpg", "#1 gets 2 tickets"),
)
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
    ("What do I win?", f"Three ways: top 3 on the weekly leaderboard, roadmap prizes as your hours add up (stickers at {STICKER_HOURS}), "
                       f"and coins for the shop: every hour after your first {FREE_HOURS_PER_WEEK} each week is 1 coin."),
    ("Teams?", "Solo only."),
    ("When does it start?", f"When {RSVP_GOAL} people RSVP. You'll get a Slack ping."),
)

# Guides page ------------------------------------------------------------------------------------

OUR_GUIDES = (  # (title, icon); shown as "Soon"
    ("Your first submission", "bolt"),
    ("Using the starter notebook", "terminal"),
    ("Tracking hours with Hackatime", "clock"),
    ("Shipping your project", "github"),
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
