"""Log helpers that keep the broker password out of NATS log lines.

``NATS_URL`` carries the broker password in the URL, so the URL as configured
must never be logged. This module is local on purpose: the image copies only
this service directory, so ``services.common.nats_client.redact_url`` is not
importable in the container. The behaviour matches that helper.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

#: Replaces userinfo that could not be split safely.
_REDACTED = "<redacted>"
#: A scheme-less server address is read as if it carried this scheme; nats-py does the same.
_ASSUMED_SCHEME = "nats://"
#: A run of non-blank characters inside free text: a URL or an address ends at
#: whitespace or at a quote.
_TOKEN_IN_TEXT = re.compile(r"[^\s'\"<>]+")
#: Trailing punctuation of a token: kept out of the redaction and put back after it.
_TOKEN_TAIL = ".,;:!?)])"
#: ``host:port`` (or ``[v6-host]:port``) as the authority of a URL.
_HOST_PORT = re.compile(r"^(?:\[[^\]]*\]|[^:/]+):[0-9]+$")


def _strip_userinfo(url: str) -> str:
    """Return *url* without the ``user:password@`` part of its netloc."""
    parts = urlsplit(url)
    if not parts.netloc or "@" not in parts.netloc:
        return url
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = host
    if parts.port is not None:
        netloc = f"{netloc}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def redact_url(url: str) -> str:
    """Return *url* with its userinfo removed, safe to put in a log line.

    A value without userinfo comes back unchanged::

        nats://nats:4222  ->  nats://nats:4222

    A scheme-less value such as ``user:password@nats:4222`` is redacted as if
    it were ``nats://...`` and returned without the added scheme. Anything
    that cannot be split safely -- a password containing an unescaped ``/``,
    ``?`` or ``#``, a comma-separated server list, an unparseable port, an
    ``@`` left over after the split -- becomes ``<redacted>`` rather than risk
    echoing part of a credential. Never raises.
    """
    try:
        if not url or "@" not in url:
            return url
        if "://" in url:
            result = _strip_userinfo(url)
        else:
            result = _strip_userinfo(f"{_ASSUMED_SCHEME}{url}")
            if not result.startswith(_ASSUMED_SCHEME):
                return _REDACTED
            result = result[len(_ASSUMED_SCHEME):]
        return result if "@" not in result else _REDACTED
    except Exception:
        return _REDACTED


def _redact_token(token: str) -> str:
    """Return one token of free text with its credentials removed. Fail-closed.

    A token holding an ``@`` is an address, with or without a scheme, and goes
    through :func:`redact_url`: everything before the ``@`` goes, because after
    a password was cut short by a space or a quote that is where its last piece
    sits (``frag@host``), and a username is no loss in a log line. A URL whose
    authority is not a plain ``host:port`` and holds no ``@`` is such a cut
    password too (``scheme://user:frag``), so it becomes ``<redacted>``.
    Anything else is left alone.
    """
    body = token.rstrip(_TOKEN_TAIL)
    tail = token[len(body):]
    if "://" in body:
        if "@" not in body:
            authority = body.split("://", 1)[1]
            for delimiter in "/?#":
                authority = authority.split(delimiter, 1)[0]
            if ":" in authority and not _HOST_PORT.match(authority):
                return _REDACTED + tail
            return token
    elif "@" not in body:
        return token
    return redact_url(body) + tail


def redact_url_in_text(text: str) -> str:
    """Return *text* with every credentialed URL, or ``user:password@host`` address, redacted.

    For exception messages from a connect attempt, which can quote the server
    they were given. Only those tokens are rewritten, so the rest of the
    message stays readable::

        could not connect to nats://<user>:<password>@nats:4222
          ->  could not connect to nats://nats:4222

    A token with no ``@`` (``host:4222``) is left alone; one with an ``@``
    loses everything before it, username included. A non-string value (for
    example an exception) is stringified first, as a log formatter would.
    Never raises.
    """
    try:
        if not text:
            return text
        if not isinstance(text, str):
            text = str(text)
        if "@" not in text and "://" not in text:
            return text
        return _TOKEN_IN_TEXT.sub(lambda match: _redact_token(match.group(0)), text)
    except Exception:
        return _REDACTED


__all__ = ["redact_url", "redact_url_in_text"]
