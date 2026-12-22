"""Test-environment stand-ins for channel-monitor's optional dependencies.

``channel_monitor`` imports third-party packages that the repository's shared
test venv (``pmoves/.venv-pmoves``) does not carry; CI installs them from this
service's ``requirements.txt``. Without a stand-in ``test_monitor.py`` fails
at *collection* -- ``youtube_api.py`` imports ``googleapiclient`` at module
level -- and pytest interrupts the whole directory before running a single
test.

Each stand-in is registered only when the real package cannot be imported, so
CI and any environment holding the service requirements always exercise the
real libraries. This is the guard the top of ``test_monitor.py`` uses for its
own stubs; those are left as they are.
"""

from __future__ import annotations

import importlib
import sys
from types import ModuleType, SimpleNamespace
from typing import Any, Callable

#: ``(dotted name, {attribute: value})`` registered when ``import name`` fails.
_STAND_INS: list[tuple[str, dict[str, Any]]] = []


def _missing(name: str) -> bool:
    """Return True when ``import name`` fails, i.e. a stand-in is warranted."""
    try:
        importlib.import_module(name)
    except ImportError:
        return True
    return False


def _register(name: str, **attributes: Any) -> None:
    """Queue a stand-in module *name* exposing *attributes*."""
    _STAND_INS.append((name, attributes))


def _install(name: str, attributes: dict[str, Any]) -> None:
    """Put the stand-in for *name* in ``sys.modules``, parents first."""
    module = ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    sys.modules[name] = module


class _HTTPException(Exception):
    """Stand-in for ``fastapi.HTTPException``: keeps status code and detail."""

    def __init__(self, status_code: int = 500, detail: Any = None) -> None:
        """Record the *status_code* and *detail* the handler raised with."""
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class _TextResponse:
    """Stand-in for ``PlainTextResponse``: body plus media type."""

    def __init__(self, body: str = "", media_type: str | None = None) -> None:
        """Hold *body* and *media_type* for the caller to read."""
        self.body = body
        self.media_type = media_type


class _StubApp:
    """Stand-in for ``fastapi.FastAPI`` that records the decorated handlers.

    ``routes`` is ``[(method, path, handler), ...]`` in decoration order.
    A test without the real router uses it to call a route's handler
    directly.
    """

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        """Start with no routes and an empty ``state``."""
        self.routes: list[tuple[str, str, Callable[..., Any]]] = []
        self.state = SimpleNamespace()

    def _register(self, method: str, path: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Return a decorator that records *handler* under *method* and *path*."""

        def decorate(handler: Callable[..., Any]) -> Callable[..., Any]:
            """Record *handler* and return it unchanged."""
            self.routes.append((method, path, handler))
            return handler

        return decorate

    def get(self, path: str, **_kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Record a GET route."""
        return self._register("GET", path)

    def post(self, path: str, **_kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Record a POST route."""
        return self._register("POST", path)


async def _unconfigured_create_pool(*_args: Any, **_kwargs: Any) -> Any:  # pragma: no cover - guard path
    """Refuse a database connection: unit tests never reach a real Postgres."""
    raise RuntimeError("asyncpg stand-in is not configured for unit tests")


class _StubCounter:
    """Stand-in for ``prometheus_client.Counter``: ``labels()``/``inc()`` absorb calls."""

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        """Accept the metric name, help text and label names the service passes."""

    def labels(self, **_labels: Any) -> "_StubCounter":
        """Return the counter itself, whatever the label values."""
        return self

    def inc(self, _amount: float = 1.0) -> None:
        """Record nothing."""


def _default(value: Any) -> Callable[..., Any]:
    """Return a callable usable in place of ``Depends``/``Header``/``Query``/singletons."""
    return lambda *_args, **_kwargs: value


# --- what the test modules need merely to import `channel_monitor` ---------
_register("google", __path__=[])  # type: ignore[arg-type]
_register("google.oauth2", __path__=[])  # type: ignore[arg-type]
_register("google.oauth2.credentials", Credentials=_default(None))
_register("googleapiclient", __path__=[])  # type: ignore[arg-type]
_register("googleapiclient.discovery", build=_default(None))
_register("asyncpg", Pool=object, Record=dict,
          PostgresConnectionError=type("PostgresConnectionError", (Exception,), {}),
          create_pool=_unconfigured_create_pool)
_register("dateutil", __path__=[])  # type: ignore[arg-type]
_register("dateutil.parser", parse=_default(None))
_register("feedparser", parse=_default(SimpleNamespace(entries=[])))
_register("yt_dlp", YoutubeDL=type("YoutubeDL", (), {"__enter__": lambda self: self,
                                                      "__exit__": lambda *exc: False}))
_register("prometheus_client", CONTENT_TYPE_LATEST="text/plain",
          generate_latest=lambda: b"", Counter=_StubCounter)
_register("fastapi.responses", PlainTextResponse=_TextResponse)
_register("fastapi", FastAPI=_StubApp, HTTPException=_HTTPException, Request=object,
          Depends=_default(None), Header=_default(None), Query=_default(None))

for _name, _attributes in _STAND_INS:
    if _missing(_name):
        _install(_name, _attributes)
