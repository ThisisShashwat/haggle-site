"""Everything about haggle you might want to change, in one place. Edit, then restart the server.

Secrets and server settings (database, keys, admins, domains) live in .env instead, see docs/11-backend.md.
Page wording lives in the templates; each week's text lives in competitions/content/<week>/.
"""

# Launch -----------------------------------------------------------------------------------------

LAUNCHED = True  # launched 2026-11-20 (Shashwat). False: the site only collects RSVPs and every week says "Starts at launch"
RSVP_GOAL = 200  # before launch: the home page bar fills up to this, and the FAQ names it
DATA_REPO = "https://github.com/ThisisShashwat/haggle-data"  # public: each week's data as release assets (2026-11-21)
WEEK_1 = ("2026-11-20 00:00", "2026-12-02 23:59")  # UTC: Week 1 opens at launch, closes Wednesday 2 Dec (Shashwat, 2026-11-24; it was Sunday 29 Nov)
SUBMISSIONS_PER_DAY = 5  # ships a day per person, reset at midnight UTC; shown in the rules
SHIPPING_OPENS = None  # a date like "Monday 23 Nov" locks the Ship tab and says when it opens; None once ships work (runner branch, 2026-11-22)

# Ships and the runner (docs/17-runner.md) ------------------------------------------------------

PUBLIC_SHARE = 30  # percent of the hidden rows behind the live board; the rest decide the final board
SHIP_REPO_PATTERN = r"https://github\.com/[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}"  # the only repos we clone
RUN_MINUTES = 10  # predict.py must finish within this (the runner enforces it; pages show it)
INSTALL_MINUTES = 5  # cloning plus pip install of requirements.txt
RUN_MEMORY = "2 GB"  # shown on the Ship tab; the runner's RUN_MEMORY env sets the real limit
STUCK_MINUTES = 45  # a ship running longer than this goes back in the queue (the runner died); above install plus two runs

# Live predictions on a ship's page (competitions/trials.py, docs/17-runner.md "Live predictions"). Every try starts a
# paid Vercel VM; switched on with LIVE_PREDICTIONS=1 in .env, where a runner runs `vercel_worker.py trials`.
TRIAL_SECONDS = 120  # predict.py's limit on a visitor's rows
TRIAL_ROWS = 50  # rows a visitor may upload at once
TRIAL_BYTES = 200_000
TRIALS_PER_VISITOR = "10/h"  # per signed-in person, else per IP (never stored)
TRIALS_PER_PERSON = 30  # a day per signed-in person, so no one person can spend the day's cap
TRIALS_PER_DAY = 300  # across the whole site, a cap on what visitors can spend; people not signed in share half of it
TRIAL_WAIT_MINUTES = 3  # a try nobody picked up by then fails ("no machine free")
TRIAL_STUCK_MINUTES = 10  # a try running longer fails: room for a first-time setup (install) plus the run
SCREENSHOT_MAX_MB = 3
# What the runner image has installed, shown on the Ship tab. Must match runner/image/requirements.txt.
RUNNER_PYTHON = "3.13"
RUNNER_PACKAGES = (("pandas", "3.1.1"), ("scikit-learn", "1.9.1"), ("XGBoost", "3.4.1"), ("LightGBM", "4.7.0"),
                   ("CatBoost", "1.2.10"), ("NumPy", "2.5.5"))

# Python modules the runner image already has (import names), so the pre-flight doesn't ask for them in
# requirements.txt. The packages above plus what they pull in. Check against `pip list` in the image when it changes.
RUNNER_IMPORTS = ("numpy", "pandas", "sklearn", "scipy", "joblib", "xgboost", "lightgbm", "catboost", "threadpoolctl",
                  "dateutil", "tzdata", "six", "graphviz", "matplotlib", "plotly", "narwhals", "PIL", "packaging",
                  "pyparsing", "cycler", "kiwisolver", "fontTools", "contourpy")

# Ship checks (docs/19-ship-checks.md) --------------------------------------------------------------

PREFLIGHTS_PER_DAY = 20  # pre-flight checks a day per person (each reads GitHub and may call the AI); only queued ships count toward SUBMISSIONS_PER_DAY
# Hours rules (Shashwat, 2026-11-24): a person's first ship of the week needs this much Hackatime time, later ships that
# week need none; and a project (one GitHub repo) counts at review only with this many hours across its ships that week.
FIRST_SHIP_MINUTES = 30
PROJECT_MIN_HOURS = 2
GOAL_HOURS = 10  # the weekly goal on the Ship tab's bar until a person picks their own (it carries over week to week)
GOAL_CHOICES = (5, 10, 20, 30)  # the goal buttons; any whole number from PROJECT_MIN_HOURS + 1 to GOAL_MAX_HOURS can be typed
GOAL_MAX_HOURS = 100
# On Hack Club AI (AI_BASE_URL): the cheapest model there that reads images and follows a JSON schema ($0.10 in, $0.50
# out per million tokens on 2026-11-24), about a tenth of a cent a check, so about 2,500 checks in its $3 a day.
AI_MODEL = "anthropic/claude-haiku-5.5"
# Tried in order when the one before doesn't answer: each runs on daily credits that refill at different times.
# (name, base URL, model); the key is <NAME>_API_KEY in .env, and one without a key is skipped. docs/19-ship-checks.md.
AI_FALLBACKS = (
    ("horizon", "https://horizon-api.dino.icu/v1", "deepseek/deepseek-v4.1-flash"),
    ("kavyansh", "https://ai.kavyansh.org/v1", "claude-haiku-5-5"),  # tested 2026-11-24: schema and images, about 3 s
    ("devansh", "https://llm.devanshx.com/v1", "deepseek/deepseek-v4.1-flash"),  # tested 2026-11-24: schema and images, under 2 s
    ("devansh", "https://llm.devanshx.com/v1", "google/gemini-3.5-flash"),  # the same service's other working model, about 3 s
)
AI_TIMEOUT = 20  # seconds one service gets
AI_TOTAL_SECONDS = 25  # all of them together; the check goes on without the AI after this
BIG_JUMP = 0.15  # a live score this much better than the project's last ship, with few lines changed, is flagged for staff
BIG_JUMP_LINES = 20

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
    ("Build ML models", "code", "bg-hc-orange text-white"),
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

# Invites (Shashwat, 2026-11-25): every INVITES_PER_COIN people who sign up through your link (new sign-ups only) and
# get more than INVITE_MIN_HOURS approved, across all weeks, earn you 1 free coin.
INVITES_PER_COIN = 3
INVITE_MIN_HOURS = 2
PODIUM = (  # in podium order 2, 1, 3: (place, colour, height)
    (2, "bg-hc-cyan text-white", "h-28"),
    (1, "bg-hc-yellow text-hc-black", "h-40"),
    (3, "bg-hc-orange text-white", "h-20"),
)

# Shop (draft, D33) -------------------------------------------------------------------------------
# 1 hour = 1 coin. Prices here are US dollars (item plus shipping); the page shows coins, rounded up.

COIN_VALUE = 4  # dollars one coin buys in the shop (Shashwat, 2026-11-20)
BLACK_MARKET_COIN_VALUE = 16  # dollars one coin buys in the black market; one ticket buys one item, items up to $400 (Shashwat, 2026-11-20)

SHOP = (  # (name, dollars, photo in assets/prizes/), shown in this order; dollars None is a mystery card. Prices checked 2026-11-21.
    ("Hack Club tee", 30, "tee.jpg"),  # estimate: Hack Club's shop is donation-based and shows no cost
    ("Anker Prime 67W charger", 49.99, "anker-prime-67w-charger.png"),  # anker.com regular ($32.99 on sale today)
    ("Raspberry Pi AI Camera", 70, "ai-camera.jpg"),
    ("Anker MagGo Power Bank 10K", 79.86, "anker-maggo-power-bank.png"),  # anker.com regular ($62.99 on sale today)
    ("Logitech MX Keys S Combo", 199.99, "mx-keys-s-combo.png"),  # logitech.com regular price ($179.99 on sale today)
    ("Sony ZV-1F camera", 549.99, "sony-zv-1f.jpg"),  # Best Buy (first-party); Sony's store blocked the check
    ("MacBook Neo", 699, "macbook-neo.png"),  # apple.com, 13-inch A18 Pro 8GB/256GB (a laptop, not a "grant": a grant shows a coin's dollar value)
    ("???", None, None),
)

BLACK_MARKET = (  # same shape; dollars None is a mystery card. Official US prices checked 2026-11-21, all at or under $400.
    # Order (Shashwat, 2026-11-21): printer, Jetson, monitor, LEGO, then the rest.
    ("Bambu Lab A1 mini", 219, "bambu-a1-mini.jpg"),  # regular price; $199 in Bambu's Black Friday sale until 2026-12-01
    ("Jetson Orin Nano Super", 399, "jetson-orin-nano-super.jpg"),  # NVIDIA FAQ (was $249); often backordered
    ("Alienware 27 monitor", 269.99, "alienware-aw2725dm.png"),  # dell.com AW2725DM, 27" QHD 180Hz; $199.99 on sale, $269.99 is Dell's "estimated value"
    ("LEGO S.H.I.E.L.D. Helicarrier", 399.99, "lego-shield-helicarrier.png"),  # lego.com, set 76354, 3,057 pieces
    ("Samsung Galaxy A27", 379.99, "galaxy-a27.png"),  # samsung.com, 128GB unlocked
    ("Samsung Galaxy Watch9", 379.99, "galaxy-watch9.png"),  # samsung.com, 40mm Bluetooth (44mm is $409.99, over the cap)
    ("Wacom One 14 pen display", 299.95, "wacom-one-14.jpg"),  # estore.wacom.com regular ($224.95 on sale today)
    ("???", None, None),
    # Left out: iPad (A16) is $449 on apple.com since 2026-06-25, over the $400 cap. Nothing Phone (4a) is not sold in the US
    # (us.nothing.tech sends it to the (4a) Pro, $399 only on sale, regular $499).
)

# FAQ on the home page ---------------------------------------------------------------------------

FAQ = (
    ("Who can join?", "Anyone 13 to 18. It's free."),
    ("Do I need to know ML?", "No, but you need basic Python. Every week has guides."),
    ("What do I win?", f"Free stickers once you ship {STICKER_HOURS} hours. Each week your first {WEEKLY_FEE_HOURS} hours are the fee, "
                       f"which pays for the podium: once everyone's hours that week reach {PODIUM_UNLOCK_HOURS}, #1 wins a black market ticket, "
                       f"and more unlocks later. Every hour after the fee is 1 coin for the shop."),
    ("Where do I code?", "In VS Code with Hackatime on. It's required: hours it didn't track don't count. Record with Lapse too, as a backup, "
                         "and commit every 30 minutes. Hours in Google Colab, Kaggle or other browser notebooks don't. "
                         "The Guides page shows how to set it up."),
    ("Teams?", "Solo only."),
    ("When does it start?", "Now. Week 1 is live." if LAUNCHED else f"When {RSVP_GOAL} people RSVP. You'll get a Slack ping."),
)

# Guides page ------------------------------------------------------------------------------------

OUR_GUIDES = (  # (title, icon, slug): a slug links to competitions/content/guides/<slug>.md; None shows "Soon"
    ("Set up VS Code and Hackatime", "clock", "setup"),
    ("Your first ship", "bolt", "first-ship"),
    # ("Host your playable URL", "external", "host"): retired 2026-11-22, haggle makes every ship's playable page (host.md kept)
)

RESOURCES = (  # "New to ML?" on the Guides page, in order: (stage, ((title, link, what it's for), ...))
    # For people who know basic Python but not ML (Shashwat, 2026-11-20: no "never coded" material, the weeks are too short).
    # Every link checked 2026-11-20 (loads, no paywall, no sign-in to read), see docs/05-research-notes.md.
    # Only what Week 1 uses: pandas, a model on a table, missing values and text columns, a log-scale target, shipping
    # (Shashwat, 2026-11-20: nothing that isn't relevant to the task).
    ("Read the data", (
        ("Kaggle: Pandas", "https://www.kaggle.com/learn/pandas", "Load train.csv, pick columns, find what's missing"),
        ("10 minutes to pandas", "https://pandas.pydata.org/docs/user_guide/10min.html", "The official tour, for looking things up"),
    )),
    ("Your first model", (
        ("Kaggle: Intro to Machine Learning", "https://www.kaggle.com/learn/intro-to-machine-learning", "Predict a number from a table and check your score: Week 1 in small"),
    )),
    ("Get better", (
        ("Kaggle: Intermediate Machine Learning", "https://www.kaggle.com/learn/intermediate-machine-learning", "Empty cells, text columns and XGBoost, all in train.csv"),
        ("Kaggle: Feature Engineering", "https://www.kaggle.com/learn/feature-engineering", "Make new columns, like lines of code per active day"),
        ("Training on the log of the target", "https://scikit-learn.org/stable/auto_examples/compose/plot_transformed_target.html", "Train on log(hours): it's how RMSLE scores"),
        ("House Prices on Kaggle", "https://www.kaggle.com/competitions/house-prices-advanced-regression-techniques", "Practice on a twin task: a table, a number, a log-scale score"),
    )),
    ("Ship it", (
        ("Git in VS Code", "https://code.visualstudio.com/docs/sourcecontrol/overview", "Commit your repo and publish it to GitHub"),
    )),
)

# Admin, limits and analytics --------------------------------------------------------------------

ADMIN_SESSION_HOURS = 8  # admins sign in again after this
RSVP_SESSION_DAYS = 90  # people who RSVP'd stay signed in on that browser this long
RATE_LIMITS = {  # per visitor IP (never stored), except the YSWS export: per staff account
    "tracker": "600/m",
    "rsvp": "30/m",
    "sign_in": "30/m",
    "slack_button": "10/m",
    "ysws_export": "20/h",
}
VISITOR_COOKIE_DAYS = 730  # how long a browser is recognised as the same visitor
SESSION_MINUTES = 30  # a visit ends after this long without activity
