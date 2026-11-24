"""Links into Telescreen (telescreen.hackclub.com), Hack Club's review tool, for staff pages only. Built from ids we
stored, never from page input. The URL shapes were read from Telescreen's own front-end on 2026-11-25
(docs/05-research-notes.md, "Telescreen links")."""

from urllib.parse import urlencode

WORKBENCH = "https://telescreen.hackclub.com/workbench"


def hackatime(hackatime_id):
    """The Hackatime account in Telescreen's Hackatime workbench, or "" with no account."""
    return f"{WORKBENCH}/hackatime/overview?{urlencode({'u': hackatime_id})}" if hackatime_id else ""


def timelapse(hackatime_id, timelapse_id):
    """One Lapse recording in Telescreen's Lapse workbench, which lists recordings by Hackatime account, or "" with no
    account."""
    return f"{WORKBENCH}/lapse?{urlencode({'u': hackatime_id, 't': timelapse_id})}" if hackatime_id else ""
