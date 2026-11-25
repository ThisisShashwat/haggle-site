"""The only way the checks reach another site: a request to a short list of known hosts (GET or HEAD, plus the
GitHub App's token and visibility calls). A short timeout, no redirects, no retries. The URL is always built by our
code from parts we parsed, never from a participant's link."""

from urllib.parse import urlsplit

import requests

HOSTS = {"api.github.com", "hackatime.hackclub.com", "api.lapse.hackclub.com"}
TIMEOUT = 4  # seconds


class Unreachable(Exception):
    """The other site did not answer in time, or the connection failed."""


def get(url, method="GET", **kwargs):
    """The response. Raises Unreachable on a network failure and ValueError for a host that is not on the list."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS or parts.port not in (None, 443):
        raise ValueError(f"Not an allowed address: {parts.hostname}")
    try:
        return requests.request(method, url, timeout=TIMEOUT, allow_redirects=False, **kwargs)
    except requests.RequestException as error:
        raise Unreachable(str(error)) from error


def json_of(response):
    """The body as JSON, or None when it is not valid JSON."""
    try:
        return response.json()
    except ValueError:
        return None
