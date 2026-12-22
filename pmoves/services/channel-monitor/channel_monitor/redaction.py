"""Credential redaction helpers for channel-monitor.

Local on purpose. ``services.common.nats_client`` ships a ``redact_url``, but
this service's image copies only ``channel_monitor/`` (see the Dockerfile), so
importing it would be a dependency the container cannot satisfy -- the same
reason ``main.py`` guards its ``services.common.events`` import. It also drops
the whole userinfo, while a health payload should keep the username that says
*which* account a URL authenticates as.
"""

from __future__ import annotations

import re
from typing import Any, Dict

#: Replaces the password in a redacted URL.
PASSWORD_MASK = "***"

#: Returned instead of a value whose credentials cannot be located reliably.
UNREDACTABLE = "<redacted>"

#: Where ``_build_dynamic_channel`` keeps a user's OAuth token for yt-dlp.
OAUTH_TOKEN_OPTION = "oauth_refresh_token"

# "scheme://" only when it starts the value (the RFC 3986 scheme grammar).
_LEADING_SCHEME = re.compile(r"\A[A-Za-z][A-Za-z0-9+.\-]*://")
# A URL embedded in free text; it ends at whitespace or a quote.
_URL_IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://[^\s'\"<>]+")
# An authority ends at the first path, query or fragment delimiter.
_AUTHORITY_DELIMITERS = "/?#"


def redact_url_credentials(url: str) -> str:
    """Return *url* with the password of its ``user:password@`` replaced by ``***``.

    Everything else is kept -- scheme, username, host, port, path, query and
    fragment -- so a health payload still shows which database or queue is
    configured::

        postgresql://postgres:<password>@db:5432/x  ->  postgresql://postgres:***@db:5432/x
        http://pmoves-yt:8077/yt/ingest            ->  http://pmoves-yt:8077/yt/ingest

    Args:
        url: A URL, or any other string. A value without a ``://`` scheme is
            treated as a scheme-less ``user:password@host`` address, which is
            how nats-py accepts a server.

    Returns:
        The redacted URL. Anything that holds no password comes back
        unchanged: no userinfo, a username without a password, or text that
        is not a URL. An empty password field is still masked, so the output
        never depends on the password's content.

    Notes:
        Fail-closed, and it never raises. The authority ends at the first
        ``/``, ``?`` or ``#``. If an ``@`` turns up *after* that point, the
        split cannot be trusted -- an unencoded delimiter inside the
        password, a comma-separated server list, an ``@`` in the path -- and
        the whole value becomes ``<redacted>`` rather than risk echoing part
        of a password. A well-formed URL with ``@`` in its path or query is
        over-redacted the same way.
    """
    if not url or "@" not in url:
        return url
    scheme = _LEADING_SCHEME.match(url)
    if scheme:
        start = scheme.end()
    elif url.startswith("//"):
        start = 2
    else:
        start = 0
    authority = url[start:]
    ends = (index for index in (authority.find(delim) for delim in _AUTHORITY_DELIMITERS) if index != -1)
    cut = min(ends, default=len(authority))
    userinfo_and_host, tail = authority[:cut], authority[cut:]
    if "@" in tail:
        return UNREDACTABLE
    # The last "@" ends the userinfo and the first ":" inside it starts the
    # password; this is the same split urllib.parse.urlsplit applies.
    userinfo, at, host = userinfo_and_host.rpartition("@")
    user, colon, _password = userinfo.partition(":")
    if not at or not colon:
        return url
    return f"{url[:start]}{user}:{PASSWORD_MASK}@{host}{tail}"


def redact_credentials(text: str) -> str:
    """Mask the password of every URL inside *text*.

    For log lines and error messages. httpx, for one, formats the request URL
    into ``HTTPStatusError`` with the password intact, so ``str(exc)`` around
    an outbound call is a place a credential can reach a log or a stored
    error. Only ``scheme://`` URLs are rewritten; the surrounding text is
    left as it is, so the message stays readable::

        Server error '503' for url 'http://yt:<password>@h/x'
          ->  Server error '503' for url 'http://yt:***@h/x'

    Args:
        text: Free text, such as ``str(exc)``.

    Returns:
        *text* with each embedded URL passed through
        :func:`redact_url_credentials`.
    """
    if not text or "@" not in text:
        return text
    return _URL_IN_TEXT.sub(lambda match: redact_url_credentials(match.group(0)), text)


def strip_oauth_refresh_token(channel: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of *channel* without the OAuth refresh token yt-dlp is given.

    ``_build_dynamic_channel`` stores a user source's refresh token under
    ``yt_options.oauth_refresh_token`` because the download needs it. That
    value must not leave the service, and ``GET /api/monitor/channels`` is
    unauthenticated, so the listing passes every entry through here first.

    Args:
        channel: A channel configuration, as kept in ``config["channels"]``
            or built by ``_build_dynamic_channel``.

    Returns:
        A shallow copy of *channel*. ``yt_options`` is a new dict without
        ``oauth_refresh_token``, and a top-level ``oauth_refresh_token`` key
        (the other place ``_extract_refresh_token`` reads) is dropped. The
        entry passed in is left unchanged.
    """
    shown = dict(channel)
    shown.pop(OAUTH_TOKEN_OPTION, None)
    yt_options = shown.get("yt_options")
    if isinstance(yt_options, dict):
        shown["yt_options"] = {
            key: value for key, value in yt_options.items() if key != OAUTH_TOKEN_OPTION
        }
    return shown
