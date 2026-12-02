# haggle (public copy)

haggle is a Hack Club program for teens: weekly machine learning competitions with a leaderboard. This repository is a trimmed public copy of the private project, with its commit history.

The app is in `web/` (Django 6, Tailwind with daisyUI, django-cotton templates).

## What is missing

Documentation, internal tools, the ship runner and the code that handles the hidden answer key were removed from every commit. Some modules the app imports are among them, so the app will not start as is. Commits that only touched removed files show no changes.

## Read the code

Editable values are in `web/config/haggle.py`. Secrets and server settings come from the environment (see `web/config/settings.py`).
