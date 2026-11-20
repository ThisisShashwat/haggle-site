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
    ("Where do I code?", "In VS Code with Hackatime on, so your hours count. Hours in Google Colab, Kaggle or other browser notebooks don't. "
                         "The Guides page shows how to set it up."),
    ("Teams?", "Solo only."),
    ("When does it start?", "Now. Week 1 is live." if LAUNCHED else f"When {RSVP_GOAL} people RSVP. You'll get a Slack ping."),
)

# Guides page ------------------------------------------------------------------------------------

OUR_GUIDES = (  # (title, icon, slug): a slug links to competitions/content/guides/<slug>.md; None shows "Soon"
    ("Set up VS Code and Hackatime", "clock", "setup"),
    ("Your first ship", "bolt", "first-ship"),
)

RESOURCES = (  # "Start from zero" on the Guides page, in order: (stage, ((title, link, what it's for), ...))
    # Every link checked 2026-11-20 (loads, no paywall, no sign-in to read), see docs/05-research-notes.md.
    ("Never coded?", (
        ("CS50's Python course", "https://cs50.harvard.edu/python/", "Harvard's free course for people who've never coded"),
        ("Kaggle: Intro to Programming", "https://www.kaggle.com/learn/intro-to-programming", "Short lessons you do in the browser"),
    )),
    ("Python in VS Code", (
        ("Python in VS Code", "https://code.visualstudio.com/docs/python/python-tutorial", "Set up Python and run your first file"),
        ("Kaggle: Python", "https://www.kaggle.com/learn/python", "The Python you need for data"),
    )),
    ("Work with data", (
        ("Kaggle: Pandas", "https://www.kaggle.com/learn/pandas", "Load, pick and clean tables"),
        ("10 minutes to pandas", "https://pandas.pydata.org/docs/user_guide/10min.html", "The official quick tour"),
    )),
    ("Your first model", (
        ("Kaggle: Intro to Machine Learning", "https://www.kaggle.com/learn/intro-to-machine-learning", "Train and check your first model"),
        ("Google's ML Crash Course", "https://developers.google.com/machine-learning/crash-course", "What ML is, with a regression module"),
        ("StatQuest", "https://www.youtube.com/@statquest", "Short videos that explain ML clearly"),
    )),
    ("Get better", (
        ("Kaggle: Intermediate Machine Learning", "https://www.kaggle.com/learn/intermediate-machine-learning", "Missing values, text columns, leakage"),
        ("Kaggle: Feature Engineering", "https://www.kaggle.com/learn/feature-engineering", "Make new columns that help"),
        ("scikit-learn course", "https://inria.github.io/scikit-learn-mooc/", "Tabular data and regression, from the makers"),
        ("House Prices on Kaggle", "https://www.kaggle.com/competitions/house-prices-advanced-regression-techniques", "Practice: a very similar task"),
    )),
    ("Ship on GitHub", (
        ("Git in VS Code", "https://code.visualstudio.com/docs/sourcecontrol/overview", "Commit and publish without the terminal"),
        ("GitHub Hello World", "https://docs.github.com/en/get-started/using-github/hello-world", "Repos and commits in 10 minutes"),
    )),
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
