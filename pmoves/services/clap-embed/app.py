"""clap-embed FastAPI service — stateless deterministic CLAP embedder (port 8108)."""
from __future__ import annotations

import io
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from urllib.parse import urlsplit, urlunsplit

import librosa
import numpy as np
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel

from config import Config
from embedder import ClapHFModel, Embedder

logger = logging.getLogger("clap-embed")


# NATS URL redaction -- a FAITHFUL COPY of
# pmoves/services/common/nats_client.py::redact_url and its _strip_userinfo
# helper. This service's image does not ship services/common, so importing the
# shared function would fail at runtime. Do not edit this copy on its own:
# pmoves/tests/test_common/test_redactor_parity.py fails if it drifts from the
# shared function.
_REDACTED = "<redacted>"
_ASSUMED_SCHEME = "nats://"


def _strip_userinfo(url: str) -> str:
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


def _redact_url(url: str) -> str:
    """Return *url* with userinfo removed, safe to log or return from an endpoint.

    Empty/None pass through unchanged. A scheme-less value such as
    ``user:pass@nats:4222`` is redacted as if it were ``nats://...`` (nats-py
    prepends that scheme and connects with the embedded credentials) and is
    returned without the added scheme. Anything that still carries an ``@``
    after redaction -- a password containing an unescaped ``/``, ``?`` or ``#``,
    a comma-separated server list, an unparseable port -- is returned as
    ``<redacted>`` rather than risk echoing a credential.
    """
    if not url:
        return url
    try:
        if "://" in url:
            result = _strip_userinfo(url)
        elif "@" not in url:
            return url
        else:
            result = _strip_userinfo(f"{_ASSUMED_SCHEME}{url}")
            if not result.startswith(_ASSUMED_SCHEME):
                return _REDACTED
            result = result[len(_ASSUMED_SCHEME):]
        if "@" in url and "@" in result:
            return _REDACTED
        return result
    except Exception:
        return _REDACTED


REQUESTS = Counter("clap_embed_requests_total", "Total requests", ["endpoint"])
LATENCY = Histogram("clap_embed_seconds", "Embed latency seconds", ["endpoint"])

_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        model = ClapHFModel(Config.MODEL_ID, Config.MODEL_REVISION, Config.DEVICE, Config.SR)
        _embedder = Embedder(model, Config.SR, Config.CLIP_SECONDS, Config.HOP_SECONDS)
    return _embedder


class TextRequest(BaseModel):
    texts: list[str]


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # --- startup: register with the model registry (non-fatal if offline) ---
    import httpx
    payload = {
        "service": "clap-embed",
        "model_id": Config.MODEL_ID,
        "revision": Config.MODEL_REVISION,
        "license": "Apache-2.0",
        "provenance": "laion/larger_clap_music",
        "endpoint": f"http://clap-embed:{Config.PORT}",
    }
    try:
        async with httpx.AsyncClient(timeout=4) as c:
            await c.post(f"{Config.REGISTRY_URL}/api/deployments", json=payload)
    except Exception:
        pass  # registry offline is non-fatal; service still serves

    # --- startup: optional NATS responder (audio.embed.request.v1) ---
    app.state.nats_conn = None
    if Config.NATS_URL:
        try:
            from nats_responder import run_responder
            try:
                get_embedder()
            except Exception:
                pass
            app.state.nats_conn = await run_responder(get_embedder)
        except Exception as exc:
            # HTTP endpoints still serve, but the advertised NATS path is dead —
            # log it so the silent degradation is debuggable. Redact the URL and
            # avoid exc_info: NATS URLs/exceptions can echo embedded credentials.
            logger.warning(
                "clap-embed NATS responder failed to start (NATS_URL=%s): %s; "
                "HTTP endpoints remain available, NATS embed path disabled",
                _redact_url(Config.NATS_URL) or "<unset>",
                type(exc).__name__,
            )
            app.state.nats_conn = None

    try:
        yield
    finally:
        # --- shutdown: drain NATS connection if one was established ---
        nc = getattr(app.state, "nats_conn", None)
        if nc is not None:
            try:
                await nc.drain()
            except Exception:
                pass


def create_app() -> FastAPI:
    app = FastAPI(title="clap-embed", version="1.0.0", lifespan=_lifespan)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "model_id": Config.MODEL_ID, "model_rev": Config.MODEL_REVISION,
                "sr": Config.SR, "clip_seconds": Config.CLIP_SECONDS, "dim": Config.EMBED_DIM}

    @app.post("/embed/audio")
    async def embed_audio(
        request: Request,
        file: UploadFile = File(...),
        emb: Embedder = Depends(get_embedder),
    ):
        REQUESTS.labels("embed_audio").inc()
        with LATENCY.labels("embed_audio").time():
            cap = Config.MAX_UPLOAD_BYTES
            # Cheap reject when the client declares an oversized body.
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    if int(content_length) > cap:
                        raise HTTPException(status_code=413, detail="audio upload too large")
                except ValueError:
                    pass  # malformed header; fall through to streaming guard
            # Streaming guard: read at most cap+1 bytes so an undeclared or lying
            # Content-Length can't force an unbounded read into memory.
            raw = await file.read(cap + 1)
            if len(raw) > cap:
                raise HTTPException(status_code=413, detail="audio upload too large")
            # Offload blocking decode + inference so concurrent requests aren't
            # starved on the event loop. Write to a temp file so librosa's
            # audioread (ffmpeg) fallback handles m4a/opus/mp3 that soundfile
            # (libsndfile) can't decode from a BytesIO buffer.
            suffix = os.path.splitext(file.filename or ".wav")[1] or ".wav"
            tmp_path = None
            try:
                fd, tmp_path = tempfile.mkstemp(suffix=suffix)
                os.close(fd)
                with open(tmp_path, "wb") as f:
                    f.write(raw)
                audio, sr = await run_in_threadpool(librosa.load, tmp_path, sr=None, mono=True)
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            vec = await run_in_threadpool(
                emb.embed_audio, np.asarray(audio, dtype="float32"), int(sr)
            )
        return {"embedding": vec, "model_rev": Config.MODEL_REVISION, "sr": Config.SR}

    @app.post("/embed/text")
    def embed_text(req: TextRequest, emb: Embedder = Depends(get_embedder)):
        REQUESTS.labels("embed_text").inc()
        with LATENCY.labels("embed_text").time():
            vecs = emb.embed_text(req.texts)
            out = [[round(float(x), 7) for x in row] for row in np.asarray(vecs)]
        return {"embeddings": out, "model_rev": Config.MODEL_REVISION}

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
