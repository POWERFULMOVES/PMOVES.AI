"""Tests for ``pmoves/tools/cast_notebook_logger.py`` — the name-to-record-id resolver.

PR #3650 taught the cast logger to resolve a notebook NAME to an Open Notebook
record ID and to post to ``/sources/json``. The review asked for the resolver
to be tested (including the not-found path) and for a failed resolution to be
LOUD at the call site: the first cut returned ``None`` from ``log_cast_event``
when the notebook was missing, which is also what a failed POST returns, so a
dropped log write read like any other unsuccessful call.

Hermetic: ``httpx.get`` / ``httpx.post`` are replaced, no network.
"""

from __future__ import annotations

import json
import re

import httpx
import pytest

from pmoves.tools import cast_notebook_logger as cnl

API = "http://notebook:5055"
TOKEN = "test-token"
NOTEBOOKS = [
    {"id": "nb-other", "name": "general"},
    {"id": "nb-cast", "name": "cast-logs"},
]


class _Transport:
    """Records every call and answers from canned responses.

    Each answer is built per call: an ``httpx.Response`` needs its ``request``
    set before ``raise_for_status()`` will work, and a response cannot be
    re-read once its stream has been consumed.
    """

    def __init__(self) -> None:
        """Start with the default notebook list and a successful write."""
        self.gets: list[str] = []
        self.posts: list[tuple[str, dict]] = []
        self.notebooks_payload = NOTEBOOKS
        self.notebooks_status = 200
        self.get_error: Exception | None = None
        self.post_payload = {"id": "src-1"}
        self.post_status = 200
        self.post_text = None

    def get(self, url, **_kwargs):
        """Answer ``GET /notebooks``."""
        self.gets.append(url)
        if self.get_error is not None:
            raise self.get_error
        return httpx.Response(
            self.notebooks_status,
            json=self.notebooks_payload,
            request=httpx.Request("GET", url),
        )

    def post(self, url, json=None, **_kwargs):
        """Answer ``POST /sources/json`` and record the payload."""
        self.posts.append((url, json))
        if self.post_text is not None:
            return httpx.Response(
                self.post_status, text=self.post_text, request=httpx.Request("POST", url)
            )
        return httpx.Response(
            self.post_status, json=self.post_payload, request=httpx.Request("POST", url)
        )


@pytest.fixture
def transport(monkeypatch) -> _Transport:
    """Route the module's httpx calls through the recording transport."""
    t = _Transport()
    monkeypatch.setattr(cnl.httpx, "get", t.get)
    monkeypatch.setattr(cnl.httpx, "post", t.post)
    return t


@pytest.fixture
def logger() -> cnl.CastNotebookLogger:
    """A logger aimed at the canned API, defaulting to ``cast-logs``."""
    return cnl.CastNotebookLogger(api_base=API, token=TOKEN)


# ---------------------------------------------------------------------------
# the resolver
# ---------------------------------------------------------------------------


def test_resolve_by_name_returns_record_id(logger, transport):
    """A name is looked up in ``GET /api/notebooks`` and mapped to its record id."""
    assert logger._resolve_notebook_id("cast-logs") == "nb-cast"
    assert transport.gets == [f"{API}/api/notebooks"]


def test_resolve_sends_bearer_token(logger, transport, monkeypatch):
    """The notebook list is an authenticated call."""
    seen = {}

    def _get(url, headers=None, timeout=None):
        """Capture the headers the resolver sent."""
        seen["headers"] = headers
        return transport.get(url)

    monkeypatch.setattr(cnl.httpx, "get", _get)
    logger._resolve_notebook_id("cast-logs")
    assert seen["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_resolve_trims_and_ignores_case(logger, transport):
    """``" Cast-Logs "`` is the same notebook as ``cast-logs``."""
    assert logger._resolve_notebook_id(" Cast-Logs ") == "nb-cast"


def test_resolve_matches_title_when_name_is_absent(logger, transport):
    """A record with only a ``title`` still resolves by that title."""
    transport.notebooks_payload = [{"id": "nb-t", "title": "Cast Logs"}]
    assert logger._resolve_notebook_id("cast logs") == "nb-t"


def test_resolve_matches_a_bare_record_id(logger, transport):
    """An id that is passed as the target resolves to itself."""
    assert logger._resolve_notebook_id("nb-cast") == "nb-cast"


@pytest.mark.parametrize("payload", [{"items": NOTEBOOKS}, {"notebooks": NOTEBOOKS}])
def test_resolve_accepts_enveloped_lists(logger, transport, payload):
    """The list route is answered as a bare list or wrapped in ``items`` / ``notebooks``."""
    transport.notebooks_payload = payload
    assert logger._resolve_notebook_id("cast-logs") == "nb-cast"


def test_resolve_record_id_passthrough_makes_no_request(logger, transport):
    """``notebook:<id>`` is already a record id: no lookup, nothing to resolve."""
    assert logger._resolve_notebook_id("notebook:abc123") == "notebook:abc123"
    assert transport.gets == []


def test_resolve_empty_target_returns_none_without_a_request(logger, transport):
    """An empty name is not looked up; the caller decides what that means."""
    assert logger._resolve_notebook_id("   ") is None
    assert transport.gets == []


def test_resolve_skips_malformed_items(logger, transport):
    """Non-dict entries and entries without an id cannot match."""
    transport.notebooks_payload = [
        "cast-logs", {"name": "cast-logs"}, None, {"id": "nb-cast", "name": "cast-logs"},
    ]
    assert logger._resolve_notebook_id("cast-logs") == "nb-cast"


def test_resolve_caches_a_hit(logger, transport):
    """A resolved name is not looked up again on the next event."""
    assert logger._resolve_notebook_id("cast-logs") == "nb-cast"
    assert logger._resolve_notebook_id("cast-logs") == "nb-cast"
    assert len(transport.gets) == 1


# --- the not-found path ---


def test_resolve_not_found_returns_none_and_says_so(logger, transport, capsys):
    """A name with no record resolves to None and is reported on stderr."""
    assert logger._resolve_notebook_id("no-such-notebook") is None
    assert "Notebook not found: no-such-notebook" in capsys.readouterr().err


def test_resolve_not_found_is_not_cached(logger, transport):
    """A miss is retried: the notebook may be created later."""
    assert logger._resolve_notebook_id("later") is None
    assert logger._resolve_notebook_id("later") is None
    assert len(transport.gets) == 2


def test_resolve_empty_notebook_list_is_not_found(logger, transport, capsys):
    """An API with no notebooks answers 'not found' for any name."""
    transport.notebooks_payload = []
    assert logger._resolve_notebook_id("cast-logs") is None
    assert "Notebook not found" in capsys.readouterr().err


def test_resolve_list_failure_returns_none_and_reports_the_error(logger, transport, capsys):
    """When the list cannot be fetched the resolver reports it and returns None."""
    transport.get_error = httpx.ConnectError("connection refused")
    assert logger._resolve_notebook_id("cast-logs") is None
    assert "Failed to list notebooks" in capsys.readouterr().err


def test_resolve_list_http_error_returns_none(logger, transport, capsys):
    """A non-2xx from the list route is a failed resolution, not a crash."""
    transport.notebooks_status = 503
    assert logger._resolve_notebook_id("cast-logs") is None
    assert "Failed to list notebooks" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# the call site: a failed resolution is loud, a resolved one writes once
# ---------------------------------------------------------------------------


def test_log_cast_event_raises_when_the_notebook_is_not_found(logger, transport):
    """Not found: the call site raises instead of returning None — and nothing is posted."""
    transport.notebooks_payload = [{"id": "nb-other", "name": "general"}]  # no "cast-logs"
    with pytest.raises(cnl.NotebookResolutionError) as excinfo:
        logger.log_cast_event(
            event_type="voice_cast_completed", device="Speaker", text="hello", voice="default"
        )
    assert excinfo.value.notebook == "cast-logs"
    assert "NOT logged" in str(excinfo.value)
    assert transport.posts == []


def test_log_cast_event_raises_when_the_list_cannot_be_fetched(logger, transport):
    """List failure is the same loud outcome: no write, an exception."""
    transport.get_error = httpx.ConnectError("connection refused")
    with pytest.raises(cnl.NotebookResolutionError):
        logger.log_cast_event(
            event_type="voice_cast_failed", device="Speaker", text="hello", voice="default", error="x"
        )
    assert transport.posts == []


def test_log_cast_event_posts_to_the_resolved_record_id(logger, transport):
    """Resolved: one write to ``/sources/json`` addressed to the record id, not the name."""
    source_id = logger.log_cast_event(
        event_type="voice_cast_completed",
        device="Speaker",
        text="hello",
        voice="default",
        duration_ms=2500,
        metadata={"room": "livingdoc"},
        notebook="cast-logs",
    )
    assert source_id == "src-1"
    assert len(transport.posts) == 1
    url, payload = transport.posts[0]
    assert url == f"{API}/api/sources/json"
    assert payload["notebooks"] == ["nb-cast"]
    assert payload["type"] == "text"
    assert payload["title"].startswith("Cast Success: voice_cast_completed @ Speaker")
    # ...and ends in the UTC stamp, Zulu form (what datetime.utcnow() used to give).
    title_stamp = payload["title"].rsplit(" - ", 1)[1]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z", title_stamp), title_stamp
    assert "**Duration:** 2.50s" in payload["content"]
    assert json.loads(payload["content"].split("```json\n")[1].split("```")[0]) == {"room": "livingdoc"}


def test_log_cast_event_accepts_an_explicit_record_id(logger, transport):
    """A caller that already holds ``notebook:<id>`` skips the lookup entirely."""
    logger.log_cast_event(
        event_type="voice_cast_completed", device="Speaker", text="hi", voice="default",
        notebook="notebook:abc",
    )
    assert transport.gets == []
    assert transport.posts[0][1]["notebooks"] == ["notebook:abc"]


def test_log_cast_completed_and_failed_propagate_the_resolution_error(logger, transport):
    """The convenience wrappers do not swallow it either."""
    transport.notebooks_payload = []  # the default notebook does not exist
    with pytest.raises(cnl.NotebookResolutionError):
        logger.log_cast_completed(device="Speaker", text="hi", voice="default", duration_ms=10)
    with pytest.raises(cnl.NotebookResolutionError):
        logger.log_cast_failed(device="Speaker", text="hi", voice="default", error="boom")


def test_log_cast_event_post_failure_still_returns_none(logger, transport, capsys):
    """Only the RESOLUTION is loud-by-exception; a failed write keeps its None contract."""
    transport.post_status = 500
    transport.post_text = "boom"
    assert (
        logger.log_cast_event(
            event_type="voice_cast_completed", device="Speaker", text="hi", voice="default"
        )
        is None
    )
    err = capsys.readouterr().err
    assert "HTTP error: 500" in err
    assert "boom" in err


# ---------------------------------------------------------------------------
# the CLI
# ---------------------------------------------------------------------------


def test_main_exits_nonzero_when_the_notebook_cannot_be_resolved(transport, monkeypatch, capsys):
    """CLI: a missing notebook is a failed run that names the notebook."""
    monkeypatch.setenv("OPEN_NOTEBOOK_API_URL", API)
    monkeypatch.setenv("OPEN_NOTEBOOK_API_TOKEN", TOKEN)
    rc = cnl.main(
        ["--event", "voice_cast_completed", "--device", "Speaker", "--text", "hello",
         "--notebook", "missing-notebook"]
    )
    assert rc == 1
    assert "Event NOT logged" in capsys.readouterr().err
    assert transport.posts == []


def test_main_returns_zero_after_a_successful_write(transport, monkeypatch, capsys):
    """CLI: the happy path still reports the source id and exits 0."""
    monkeypatch.setenv("OPEN_NOTEBOOK_API_URL", API)
    monkeypatch.setenv("OPEN_NOTEBOOK_API_TOKEN", TOKEN)
    rc = cnl.main(["--event", "voice_cast_completed", "--device", "Speaker", "--text", "hello"])
    assert rc == 0
    assert "src-1" in capsys.readouterr().err
    assert transport.posts[0][1]["notebooks"] == ["nb-cast"]
