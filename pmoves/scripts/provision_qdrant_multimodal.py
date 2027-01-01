#!/usr/bin/env python3
"""Provision the Qdrant collections the multimodal embedders write into.

WHY THIS EXISTS
---------------
`clip-embed` (768-d) and `clap-embed` (512-d) both serve embeddings today, but neither
has anywhere to persist them: the live Qdrant held exactly two collections
(`pmoves_cipher_memory`, `pmoves_chunks_qwen3`) and neither can hold a 768-d or 512-d
vector. A collection's dense size is fixed at creation and Qdrant cannot widen it, so the
choice made here is the one that costs a re-embed if it is wrong.

LAYOUT — why two collections and not named vectors on one point
---------------------------------------------------------------
The estate's convention is one collection per model (`provision_qdrant_cipher_memory.py`
and its sibling `provision_qdrant_pmoves_chunks_qwen3.py`), and named vectors are used
WITHIN a collection, not across models: cipher writes `{dense, bm25}` into one collection
because both halves describe the same text. CLIP and CLAP describe different media in
different spaces; putting them as named vectors on one point would claim a point is both
an image and a sound, which no caller has.

Note what is deliberately NOT here: a `bm25` sparse vector. There is no server-side text
to tokenise — `qdrant/bm25` tokenises the document text you send, and an image or an audio
window is not text. CLIP's own text tower is `/embed/text` on :8109, and when it is stored
it belongs in the CLIP collection as a dense vector, not as BM25.

Exit codes (same contract as provision_qdrant_cipher_memory.py):
    0 — every collection matches the expected schema, or was just created
        (and, with --self-test, the round trips succeeded)
    1 — auth or network error (Qdrant unreachable, or auth rejected), or a
        --self-test round trip failed
    2 — schema mismatch on an existing collection (operator decides; this script
        never drops data on its own)
    3 — unexpected exception

USAGE
-----
    make -C pmoves qdrant-provision-multimodal
    make -C pmoves qdrant-verify-multimodal          # provision, then --self-test

    # or directly against a reachable Qdrant
    cd pmoves && . ./scripts/with-env.sh
    python3 scripts/provision_qdrant_multimodal.py --self-test
    python3 scripts/provision_qdrant_multimodal.py --only clip

Environment:
    QDRANT_URL                      default http://qdrant:6333
    QDRANT_API_KEY / QDRANT__API_KEY  required when Qdrant enforces auth
    CLIP_EMBED_DIM                  default 768  (clip-vit-large-patch14 projection_dim)
    CLAP_EMBED_DIM                  default 512  (larger_clap_general)
    QDRANT_WAIT_SECONDS             default 0    (how long to wait for Qdrant to come up)
    QDRANT_RECREATE_ON_MISMATCH     default false — set 1/true/yes to DROP AND RECREATE on
                                    schema mismatch (DATA LOSS; never do this by accident)

Dims are read from the same variables the services read, so a model swap moves both sides
together instead of leaving a collection that no longer matches its writer.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

DENSE_FIELD = "dense"
DISTANCE = "Cosine"

_TRUTHY = ("1", "true", "yes", "on")


def _env_flag(name: str, default: str = "false") -> bool:
    return os.environ.get(name, default).strip().lower() in _TRUTHY


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        print("[warn] %s=%r is not an integer; using %d" % (name, raw, default), file=sys.stderr)
        return default
    if value <= 0:
        print("[warn] %s=%d is not positive; using %d" % (name, value, default), file=sys.stderr)
        return default
    return value


def targets() -> dict:
    """Collection name -> dense dim. Keys are the names the ingest path will use."""
    return {
        "pmoves_images_clip": _int_env("CLIP_EMBED_DIM", 768),
        "pmoves_audio_clap": _int_env("CLAP_EMBED_DIM", 512),
    }


def _request(method, url, api_key, payload=None, timeout=15.0):
    """Return (status, parsed_body). Raises URLError/OSError on transport failure."""
    data = None
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["api-key"] = api_key
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8") or "{}"
            parsed = json.loads(body)
            # A JSON scalar is legal JSON but never a Qdrant payload; coerce so callers
            # can treat every successful response as a mapping.
            return resp.status, parsed if isinstance(parsed, dict) else {"raw": parsed}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return exc.code, parsed


def _wait_for_qdrant(base, api_key, seconds):
    deadline = time.time() + seconds
    while True:
        try:
            status, _ = _request("GET", base + "/collections", api_key, timeout=5.0)
            if status == 200:
                return True
            if status in (401, 403):
                return False  # auth wrong; waiting will not fix it
        except (urllib.error.URLError, OSError):
            pass
        if time.time() >= deadline:
            return False
        time.sleep(2.0)


def _describe(config):
    """Pull (dense_size, dense_distance) out of a collection config.

    Returns None for dense_size when there is no vector named `dense`, which also covers
    the single-unnamed-vector layout (`params.vectors` being a flat {size, distance}).
    """
    params = config.get("params") or {}
    vectors = params.get("vectors") or {}
    dense = vectors.get(DENSE_FIELD) if isinstance(vectors, dict) else None
    if not isinstance(dense, dict):
        return None, None
    return dense.get("size"), dense.get("distance")


def _schema(dim):
    return {"vectors": {DENSE_FIELD: {"size": dim, "distance": DISTANCE}}}


def _create(base, api_key, collection, dim):
    status, body = _request("PUT", "%s/collections/%s" % (base, collection), api_key, _schema(dim))
    if status not in (200, 201):
        print("  [FAIL] create %s -> HTTP %s %s" % (collection, status, body))
        return False
    print("  [ok]   created %s (dense %dd, %s)" % (collection, dim, DISTANCE))
    return True


def _recreate(base, api_key, collection, dim):
    print("  [warn] QDRANT_RECREATE_ON_MISMATCH is set; DROPPING %s (data loss)" % collection)
    _request("DELETE", "%s/collections/%s" % (base, collection), api_key)
    return _create(base, api_key, collection, dim)


def ensure_collection(base, api_key, collection, dim):
    """Return 0 on match/created, 2 on mismatch, 1 on transport/auth."""
    status, body = _request("GET", "%s/collections/%s" % (base, collection), api_key)
    if status == 404:
        return 0 if _create(base, api_key, collection, dim) else 1
    if status in (401, 403):
        print("  [FAIL] auth rejected for %s (HTTP %s)" % (collection, status))
        return 1
    if status != 200:
        print("  [FAIL] GET %s -> HTTP %s %s" % (collection, status, body))
        return 1

    size, distance = _describe(body.get("result", {}).get("config", {}))
    if size == dim and (distance or "").lower() == DISTANCE.lower():
        points = body.get("result", {}).get("points_count")
        print("  [ok]   %s matches (dense %dd, %s, %s points)" % (collection, size, distance, points))
        return 0

    print("  [MISMATCH] %s exists as dense=%s distance=%s, expected dense=%dd %s"
          % (collection, size, distance, dim, DISTANCE))
    print("             Qdrant cannot resize a vector in place; reconciling means a recreate.")
    if _env_flag("QDRANT_RECREATE_ON_MISMATCH"):
        return 0 if _recreate(base, api_key, collection, dim) else 1
    print("             Left alone. Re-run with QDRANT_RECREATE_ON_MISMATCH=1 to drop it.")
    return 2


PROBE_POINT_ID = "00000000-0000-4000-8000-0000cafe0002"
PROBE_FILTER_KEY = "__multimodal_provision_self_test__"


def _delete_probe(base, api_key, collection):
    try:
        _request("POST", "%s/collections/%s/points/delete?wait=true" % (base, collection), api_key,
                 {"filter": {"must": [{"key": PROBE_FILTER_KEY, "match": {"value": True}}]}})
    except (urllib.error.URLError, OSError) as exc:
        print("  [self-test] WARN — could not clean up the probe: %s" % exc, file=sys.stderr)


def self_test(base, api_key, collection, dim):
    """Upsert a synthetic unit vector, search it back, delete it.

    A synthetic vector is enough: the question is whether the COLLECTION accepts and
    serves the shape a 768-d or 512-d writer will send, which is answerable on a node
    whose embedder happens to be down.
    """
    print("  [self-test] round-tripping %s (%dd)" % (collection, dim))
    _delete_probe(base, api_key, collection)

    dense = [0.0] * dim
    dense[0] = 1.0
    status, body = _request("PUT", "%s/collections/%s/points?wait=true" % (base, collection), api_key,
                            {"points": [{"id": PROBE_POINT_ID, "vector": {DENSE_FIELD: dense},
                                         "payload": {PROBE_FILTER_KEY: True}}]})
    if status not in (200, 201):
        print("  [self-test] FAIL upsert -> HTTP %s %s" % (status, body))
        return 1

    status, body = _request("POST", "%s/collections/%s/points/query" % (base, collection), api_key,
                            {"query": dense, "using": DENSE_FIELD, "limit": 1, "with_payload": True})
    if status != 200:
        print("  [self-test] FAIL query -> HTTP %s %s" % (status, body))
        _delete_probe(base, api_key, collection)
        return 1

    points = (body.get("result") or {}).get("points") or []
    if not points or str(points[0].get("id")).replace("-", "").lower() != PROBE_POINT_ID.replace("-", ""):
        print("  [self-test] FAIL — probe was not the nearest result: %s" % points[:1])
        _delete_probe(base, api_key, collection)
        return 1

    _delete_probe(base, api_key, collection)
    print("  [self-test] ok — upsert, query and delete all worked")
    return 0


def main(argv):
    only = None
    if "--only" in argv:
        try:
            only = argv[argv.index("--only") + 1].strip().lower()
        except IndexError:
            print("--only needs a value: clip | clap", file=sys.stderr)
            return 3
        if only not in ("clip", "clap"):
            print("--only accepts clip or clap, not %r" % only, file=sys.stderr)
            return 3
    run_self_test = "--self-test" in argv

    base = os.environ.get("QDRANT_URL", "http://qdrant:6333").rstrip("/")
    api_key = os.environ.get("QDRANT_API_KEY") or os.environ.get("QDRANT__API_KEY") or ""
    wait_s = _int_env("QDRANT_WAIT_SECONDS", 0)

    if wait_s and not _wait_for_qdrant(base, api_key, wait_s):
        print("[FAIL] Qdrant not reachable at %s after %ds" % (base, wait_s), file=sys.stderr)
        return 1

    selected = [(name, dim) for name, dim in targets().items()
                if only is None or (only == "clip") == ("clip" in name)]

    worst = 0
    for name, dim in selected:
        rc = ensure_collection(base, api_key, name, dim)
        if rc == 2:
            worst = max(worst, 2)
        elif rc != 0:
            return rc
        if run_self_test:
            trc = self_test(base, api_key, name, dim)
            if trc != 0:
                return trc
    return worst


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (urllib.error.URLError, OSError) as exc:
        print("[FAIL] transport error talking to Qdrant: %s" % exc, file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001 - exit-code contract, not a hot path
        print("[FAIL] unexpected: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        sys.exit(3)
