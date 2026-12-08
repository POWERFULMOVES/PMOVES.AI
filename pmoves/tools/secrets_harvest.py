#!/usr/bin/env python3
"""Recover live secret values from the running fleet BEFORE the funnel mints new ones.

THE DEFECT THIS CLOSES
----------------------
``make secrets-funnel`` calls ``secrets-ensure-generated`` unconditionally, and
that step mints every ``SECRETS_ENSURE_KEYS`` entry whose env.shared slot is
absent or empty. That is exactly right on a virgin node. It is a data-loss event
on a node in the recovery state PR #2886 describes -- env.shared has lost the
value but a RUNNING container still holds it -- because the very next line of the
funnel (``secrets-funnel-sync``) materializes the freshly minted value into the
generated tier files. A later ``supabase-pooler`` recreation then receives a
different ``VAULT_ENC_KEY`` and can no longer decrypt the tenant credentials
already stored under the old one, nor the YouTube OAuth cookies that the same key
protects (``services/yt-cookie-refresher/supabase_client.py`` builds a Fernet
from it via ``bytes.fromhex``).

``secrets-runtime-hydrate`` runs earlier in the funnel and does recover values
from containers -- but only Supabase aliases plus Meili, Firefly, Agent Zero and
Invidious. It never looks at these four. So the mint is reached with the slots
still empty and no warning is possible.

The PR body telling the operator to harvest first is not a fix. The step fires
automatically inside ``make secrets-funnel``; documentation cannot guard it.

THE ONE QUESTION
----------------
The branch is NOT "is this node new?". It is:

    does any running container or persisted volume hold state
    encrypted under the old value?

  STATE 1  no holder, no state volume      -> MINT. Correct, not degraded: a
                                              fresh key encrypts nothing that
                                              was encrypted before.
  STATE 2  a running container holds it    -> HARVEST. A harvested value is
                                              strictly better than a minted one.
  STATE 3  no holder, state volume present -> REFUSE. Harvest is impossible AND
                                              minting is destructive. Fail closed.

State 3 is the whole reason this file exists. Per this repo's audit doctrine,
``0 clean / 1 findings / 3 could not measure -- NOT a pass``: an unnecessary
refusal costs an operator five minutes, while an unnecessary mint silently
destroys tenant credentials and passes ``compose config`` on the way out. The
gate that would have caught the damage is the gate the mint satisfies.

WHAT THIS FILE DOES NOT DO
--------------------------
* It never OVERWRITES a slot that already holds a value, even one that disagrees
  with the fleet. It fills empty slots; it is not a reconciler. Rotating live
  material stays operator-invoked (``make secrets-rotate``). The one exception
  is a key with an ``authority`` (the node-sovereign JWT secret and DB password):
  a filled slot that disagrees with the running verifier is REFUSED, and is
  replaced only when the operator names it in ``SECRETS_HARVEST_ADOPT_LIVE``
  (or kept when named in ``SECRETS_HARVEST_KEEP_SOURCE``, which
  ``secrets-rotate`` sets for the key it rotates).
* It never ``docker exec``s. Every read is host-side ``docker inspect``.
* It never renders a value -- not to stdout, not to stderr, not masked. A masked
  ``abcd...wxyz`` still publishes eight characters into a make log that anyone
  can scroll back through. Names, lengths and container identities only.
* It never generates. When a key is safe to mint it says so and returns, leaving
  ``bootstrap_env.py --ensure`` as the single minting path in the repo.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pmoves.tools._secrets_common import is_placeholder as _looks_placeholder

# bootstrap_env.py lives in scripts/ and is not importable as a package member,
# so load it by path. Reusing its rotate_secret is deliberate: the surgical
# single-line replace, the multi-line refusal, the duplicate-key drop and the
# cleared-tombstone unmark are all behaviours a second writer would have to
# reimplement and would eventually get wrong.
_BOOTSTRAP_ENV = _REPO_ROOT / "pmoves" / "scripts" / "bootstrap_env.py"
_spec = importlib.util.spec_from_file_location("_bootstrap_env_for_harvest", _BOOTSTRAP_ENV)
_be = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _be
_spec.loader.exec_module(_be)

read_env_value = _be.read_env_value
rotate_secret = _be.rotate_secret

STATE_SATISFIED = "satisfied"
STATE_HARVEST = "harvest"
STATE_MINT = "mint"
STATE_REFUSE = "refuse"

# Bare truthy words are NOT acknowledgements. A blanket `=1` is the flag that
# gets pasted from a stale runbook into a node it was never reasoned about on;
# naming the key is the point of the gate.
_ACK_NON_KEYS = {"1", "0", "TRUE", "FALSE", "YES", "NO", "ON", "OFF", "ALL", "*"}


@dataclass(frozen=True)
class HarvestSpec:
    """Where a key's pre-existing encrypted state lives, if anywhere.

    ``state_volumes`` are matched as substrings of ``docker volume ls`` names so
    the table survives a project-prefix change (``pmoves_`` here, something else
    on another node) without becoming a guess.
    """

    state_volumes: Tuple[str, ...]
    state_note: str
    # (compose service, container env var) pairs whose value IS the truth for
    # this key. Set only where one verifier objectively decides: then ONLY those
    # containers count (an app container started from another checkout can hold
    # a stale copy), and a FILLED funnel slot that disagrees with them is refused
    # unless the operator names which side wins. Empty for the ensure keys, whose
    # behaviour is unchanged: fill empty slots, never judge a filled one.
    authority: Tuple[Tuple[str, str], ...] = ()
    # For a Supabase role key: the JWT ``role`` claim the authority's value must
    # carry. When set, the authority is trusted only for a value that is a LIVE
    # role key -- HS256, this role, verifying under the running PostgREST's
    # secret, not expired. Kong admits any string it started with, so an exact
    # match at the gateway does not make the key valid behind it.
    jwt_role: Optional[str] = None


# MEASURED against pmoves/docker-compose.yml on this branch, not assumed:
#   * supabase-pooler  DATABASE_URL         -> ...@supabase-db:5432/_supabase
#   * supabase-analytics POSTGRES_BACKEND_URL -> ...@supabase-db:5432/_supabase
#   * supabase-db      volumes: supabase-db-data:/var/lib/postgresql/data
# so every row those two services encrypt or authenticate against is inside the
# supabase-db-data volume. The YouTube OAuth ciphertext lives there too --
# services/yt-cookie-refresher/supabase_client.py stores the Fernet-encrypted
# cookies in Supabase; the yt-cookies volume holds only the decrypted output.
_SUPABASE_STATE = ("supabase-db-data",)

HARVEST_SPECS: Dict[str, HarvestSpec] = {
    "SECRET_KEY_BASE": HarvestSpec(
        state_volumes=_SUPABASE_STATE,
        state_note=(
            "Supavisor and Logflare sign session/cookie state with it against the "
            "_supabase database"
        ),
    ),
    "VAULT_ENC_KEY": HarvestSpec(
        state_volumes=_SUPABASE_STATE,
        state_note=(
            "Supavisor's Cloak vault encrypts tenant credentials with it, and the "
            "yt OAuth vault Fernet-encrypts stored YouTube cookies with it"
        ),
    ),
    "LOGFLARE_PUBLIC_ACCESS_TOKEN": HarvestSpec(
        state_volumes=_SUPABASE_STATE,
        state_note="Logflare persists the token's source bindings in the _supabase database",
    ),
    "LOGFLARE_PRIVATE_ACCESS_TOKEN": HarvestSpec(
        state_volumes=_SUPABASE_STATE,
        state_note="Logflare persists the token's source bindings in the _supabase database",
    ),
}

# NODE-SOVEREIGN SUPABASE SECRETS (#3498). The CHIT bundle never ships these, so
# a fresh checkout's ensure-env-shared invents new ones -- and the slot is then
# FILLED, which the ensure-key path above treats as satisfied. Recreating
# Supabase from that checkout locks every service out of the existing volume
# (role passwords are fixed at volume init; keys minted under the old JWT secret
# stop verifying). The running verifier is the referee, measured in compose:
#   docker-compose.yml supabase-postgrest  PGRST_JWT_SECRET=${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}
#   docker-compose.yml supabase-db         POSTGRES_PASSWORD=${SUPABASE_DB_PASSWORD:?...}
# Both slots of each pair are harvested from the same authority, so they cannot
# split (the split cipher-auth-check warns about). These keys are HARVESTED
# only: they are never passed to bootstrap_env.py --ensure.
_JWT_AUTHORITY = (("supabase-postgrest", "PGRST_JWT_SECRET"),)
_DB_AUTHORITY = (("supabase-db", "POSTGRES_PASSWORD"),)
_JWT_NOTE = "PostgREST verifies every anon/service_role key and per-agent lookup with it"
_DB_NOTE = "Postgres role passwords are fixed in the data volume at init"
for _k in ("JWT_SECRET", "SUPABASE_JWT_SECRET"):
    HARVEST_SPECS[_k] = HarvestSpec(_SUPABASE_STATE, _JWT_NOTE, authority=_JWT_AUTHORITY)
for _k in ("SUPABASE_DB_PASSWORD", "POSTGRES_PASSWORD"):
    HARVEST_SPECS[_k] = HarvestSpec(_SUPABASE_STATE, _DB_NOTE, authority=_DB_AUTHORITY)

# ROLE KEYS. Signed under the JWT secret above, and refereed by the RUNNING Kong:
# its key-auth is an exact-string match on the consumer key it started with
# (CIPHER_TOKEN_STORE_RECOVERY_2026-10-22.md, "Kong is the last key-holder"), so
# a key that merely VERIFIES under the live secret is still refused at the
# gateway. Every label of a role takes Kong's one value, in compose's mapping:
#   docker-compose.yml supabase-kong  SUPABASE_SERVICE_KEY=${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}
#   docker-compose.yml supabase-kong  SUPABASE_ANON_KEY=${ANON_KEY:-${SUPABASE_ANON_KEY:-}}
# Harvest-only: when no Kong runs, fill_self_generated (secrets_sync) mints them.
_SERVICE_AUTHORITY = (("supabase-kong", "SUPABASE_SERVICE_KEY"),)
_ANON_AUTHORITY = (("supabase-kong", "SUPABASE_ANON_KEY"),)
_ROLE_NOTE = "Kong admits only the exact consumer key it started with"
for _k in ("SERVICE_ROLE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY"):
    HARVEST_SPECS[_k] = HarvestSpec(_SUPABASE_STATE, _ROLE_NOTE, authority=_SERVICE_AUTHORITY,
                                    jwt_role="service_role")
for _k in ("ANON_KEY", "SUPABASE_ANON_KEY"):
    HARVEST_SPECS[_k] = HarvestSpec(_SUPABASE_STATE, _ROLE_NOTE, authority=_ANON_AUTHORITY,
                                    jwt_role="anon")


def _live_jwt_secret(
    container_envs: Mapping[str, Mapping[str, str]], services: Mapping[str, str],
) -> Optional[str]:
    """The ONE secret the running PostgREST verifies with, or None if unknown."""
    values = set(_authority_values(HARVEST_SPECS["JWT_SECRET"], container_envs, services).values())
    return values.pop() if len(values) == 1 else None


def _role_key_unfit(
    spec: HarvestSpec, value: str,
    container_envs: Mapping[str, Mapping[str, str]], services: Mapping[str, str],
) -> Optional[str]:
    """Why the authority's role key must NOT be adopted, or None when it is live.

    Never returns or embeds the value."""
    import time
    from pmoves.tools.secrets_self_generated import _is_live_role_key

    secret = _live_jwt_secret(container_envs, services)
    if secret is None:
        return "no single running PostgREST secret to verify it against"
    if not _is_live_role_key(value, spec.jwt_role or "", secret, int(time.time())):
        return ("it is not a live %s key under the running PostgREST secret "
                "(expired, wrong role claim, or signed with another secret)" % spec.jwt_role)
    return None


@dataclass
class Decision:
    key: str
    state: str
    reason: str
    detail: str = ""
    holders: Tuple[str, ...] = ()
    value: Optional[str] = None  # never logged, never returned to a caller that prints
    shape_ok: bool = True
    warning: Optional[str] = None

    @property
    def action(self) -> str:
        return {
            STATE_SATISFIED: "none",
            STATE_HARVEST: "harvest",
            STATE_MINT: "mint",
            STATE_REFUSE: "refuse",
        }[self.state]


class DockerProbeUnreadable(RuntimeError):
    """Docker answered (exit 0) but its output could not be decoded.

    Distinct from "docker absent": the unread output may hold a live holder or
    a state volume, so the only safe reading is "could not measure".
    """


class DockerProbe:
    """Host-side docker reads. Never ``exec``, never mutating.

    Every method degrades to "nothing found" rather than raising, because a node
    without docker is a legitimate STATE 1 (CI, a fresh clone) and must not be
    turned into a hard funnel failure. The one exception is docker that answered
    with undecodable output: that raises :class:`DockerProbeUnreadable`, because
    "could not read" must never be mistaken for "nothing there".
    """

    def __init__(self) -> None:
        self._checked = False
        self._available = False
        self._services: Dict[str, str] = {}

    def container_services(self) -> Dict[str, str]:
        """Container name -> compose service, filled by :meth:`container_envs`."""
        return dict(self._services)

    @staticmethod
    def _run(cmd: Sequence[str]) -> str:
        # Docker emits UTF-8. text=True alone decodes with the platform codec
        # (cp1252 on Windows): one UTF-8 byte such as 0x8d in `docker inspect`
        # kills the reader thread, stdout comes back None, and every live holder
        # vanishes -- a false "no holder" refusal. So capture BYTES and decode
        # stdout here, UTF-8 strict -- not "replace": a harvested value must
        # arrive byte-for-byte or not at all. stderr is never decoded: it is
        # diagnostics, and a localized non-UTF-8 docker error message must not
        # be able to turn a plain failure into an unreadable-output refusal.
        #
        # "" means exactly one thing here: docker is absent or the command
        # failed (a legitimate STATE 1). Docker that ANSWERED but whose output
        # cannot be read is a different fact -- it may be hiding a holder or a
        # state volume -- so it raises DockerProbeUnreadable and build_plan
        # refuses. Folding it into "" would let an undecodable `docker version`
        # read as "no docker", which classify() maps to MINT.
        try:
            proc = subprocess.run(cmd, capture_output=True, check=False, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return ""
        if proc.returncode != 0:
            return ""
        if proc.stdout is None:
            raise DockerProbeUnreadable("`%s` exited 0 but its output was lost" % " ".join(cmd[:2]))
        try:
            return proc.stdout.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            # Report the position only -- never the offending bytes, which may
            # be part of a secret.
            raise DockerProbeUnreadable(
                "`%s` output is not valid UTF-8 (position %d)" % (" ".join(cmd[:2]), exc.start)
            ) from None

    def available(self) -> bool:
        if not self._checked:
            self._checked = True
            self._available = bool(self._run(["docker", "version", "--format", "{{.Server.Version}}"]).strip())
        return self._available

    def container_envs(self) -> Dict[str, Dict[str, str]]:
        if not self.available():
            return {}
        names = [n.strip() for n in self._run(["docker", "ps", "--format", "{{.Names}}"]).splitlines() if n.strip()]
        if not names:
            return {}
        raw = self._run(["docker", "inspect", *names])
        if not raw:
            return {}
        try:
            blobs = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        out: Dict[str, Dict[str, str]] = {}
        for blob in blobs:
            name = (blob.get("Name") or "").lstrip("/")
            envs: Dict[str, str] = {}
            for entry in (blob.get("Config") or {}).get("Env") or []:
                k, sep, v = entry.partition("=")
                if sep:
                    envs[k] = v
            if name:
                out[name] = envs
                labels = (blob.get("Config") or {}).get("Labels") or {}
                service = labels.get("com.docker.compose.service")
                if service:
                    self._services[name] = service
        return out

    def volumes(self) -> List[str]:
        if not self.available():
            return []
        return [v.strip() for v in self._run(["docker", "volume", "ls", "--format", "{{.Name}}"]).splitlines() if v.strip()]


def parse_ack(raw: Optional[str]) -> Set[str]:
    """Parse SECRETS_HARVEST_ACK_DESTRUCTIVE into a set of key NAMES.

    Anything that is not a plausible env key name -- including every truthy word
    -- is discarded rather than treated as "yes, all of them". An operator who
    means it can name what they mean.
    """
    if not raw:
        return set()
    out: Set[str] = set()
    for token in raw.replace(",", " ").split():
        candidate = token.strip().upper()
        if not candidate or candidate in _ACK_NON_KEYS:
            continue
        if _be._ENV_KEY_RE.match(candidate):
            out.add(candidate)
    return out


def _holders(key: str, container_envs: Mapping[str, Mapping[str, str]]) -> Dict[str, str]:
    """Containers whose environment carries a usable value for *key*.

    Every running container is scanned, not a curated list: the point is to find
    disagreement, and a curated list can only find disagreement among the
    containers someone remembered to curate. A placeholder or empty value is not
    a holder -- there is nothing there worth preserving.
    """
    found: Dict[str, str] = {}
    for name in sorted(container_envs):
        value = (container_envs[name].get(key) or "").strip()
        if value and not _looks_placeholder(value):
            found[name] = value
    return found


def _matching_volumes(spec: Optional[HarvestSpec], volumes: Iterable[str]) -> List[str]:
    if not spec:
        return []
    return sorted({v for v in volumes for token in spec.state_volumes if token in v})


def _authority_values(
    spec: HarvestSpec,
    container_envs: Mapping[str, Mapping[str, str]],
    services: Mapping[str, str],
) -> Dict[str, str]:
    """Authority containers (by compose service label) and the value each holds."""
    found: Dict[str, str] = {}
    for name in sorted(container_envs):
        for service, var in spec.authority:
            if services.get(name) != service:
                continue
            value = (container_envs[name].get(var) or "").strip()
            if value and not _looks_placeholder(value):
                found[name] = value
    return found


def classify_authority(
    key: str,
    spec: HarvestSpec,
    *,
    existing: Optional[str],
    container_envs: Mapping[str, Mapping[str, str]],
    services: Mapping[str, str],
    keep_source: Set[str],
    adopt_live: Set[str],
) -> Decision:
    """A node-sovereign key: the running verifier decides, a filled slot is judged."""
    holders = _authority_values(spec, container_envs, services)
    distinct = sorted(set(holders.values()))
    where = ", ".join("%s:%s" % pair for pair in spec.authority)
    filled = existing not in (None, "")

    if len(distinct) > 1:
        return Decision(
            key, STATE_REFUSE, "authority containers disagree on %s" % key,
            detail=("%s: %d containers of %s hold %d different values (%s). Only one can "
                    "match the data volume; stop the stray one before harvesting."
                    % (key, len(holders), where, len(distinct), ", ".join(sorted(holders)))),
            holders=tuple(sorted(holders)),
        )

    if not distinct:
        if filled:
            # Supabase is down: nothing to arbitrate. Not a refusal -- a node with
            # its stack stopped must still be able to funnel -- but never silent.
            return Decision(
                key, STATE_SATISFIED, "already set; UNVERIFIED (no %s running)" % where,
                warning=("%s could not be checked against %s because it is not running. "
                         "Before recreating Supabase from this checkout, start the existing "
                         "stack and re-run the funnel so the harvest can compare." % (key, where)),
            )
        # Empty slot, no verifier: init/bootstrap owns first creation. The harvest
        # never mints, so this is a no-op report rather than a mint licence.
        return Decision(key, STATE_SATISFIED, "absent and no %s running -- left to init" % where)

    live = distinct[0]
    if spec.jwt_role:
        unfit = _role_key_unfit(spec, live, container_envs, services)
        if unfit is not None:
            # Not a refusal: a Kong holding a dead key is not a referee. Leave the
            # slot to fill_self_generated (which mints under the live secret) and
            # say Kong must be recreated to pick the new key up. Refusing here
            # would re-fire on every funnel after each re-mint.
            return Decision(
                key, STATE_SATISFIED, "running %s NOT adopted: %s" % (where, unfit),
                warning=("%s: %s holds a key that is not fit to adopt (%s). It was not "
                         "harvested. The generate step mints a live one; recreate Kong "
                         "afterwards so it serves that key." % (key, where, unfit)),
                holders=tuple(sorted(holders)),
            )
    if filled and existing == live:
        return Decision(key, STATE_SATISFIED, "matches the running %s" % where)
    if filled and key in keep_source:
        return Decision(
            key, STATE_SATISFIED, "differs from the running %s; KEPT by name" % where,
            warning=("%s in the funnel source differs from %s and was kept because "
                     "SECRETS_HARVEST_KEEP_SOURCE names it. Supabase must be recreated with "
                     "it (and for a DB password, roles ALTERed: make -C pmoves "
                     "supa-bootstrap-db) or it will refuse its own data." % (key, where)),
        )
    if filled and key not in adopt_live:
        return Decision(
            key, STATE_REFUSE, "funnel source disagrees with the running %s" % where,
            detail=("%s in the funnel source is not the value %s runs with -- %s. This is "
                    "what a fresh checkout's init leaves behind; recreating Supabase from it "
                    "locks every service out of the existing volume. Name which side wins: "
                    "SECRETS_HARVEST_ADOPT_LIVE=%s (take the running value; the usual "
                    "answer after a clone or move) or SECRETS_HARVEST_KEEP_SOURCE=%s (you "
                    "rotated it on purpose), then re-run the same make target."
                    % (key, where, spec.state_note, key, key)),
            holders=tuple(sorted(holders)),
        )
    return Decision(
        key, STATE_HARVEST,
        ("replaces the funnel value with the running one (adopted by name)" if filled
         else "%d authority container(s) hold it" % len(holders)),
        detail=", ".join(sorted(holders)),
        holders=tuple(sorted(holders)),
        value=live,
    )


def classify(
    key: str,
    *,
    env_path: Path,
    container_envs: Mapping[str, Mapping[str, str]],
    volumes: Sequence[str],
    registry_path: Optional[str] = None,
    ack_destructive: Optional[Set[str]] = None,
    services: Optional[Mapping[str, str]] = None,
    keep_source: Optional[Set[str]] = None,
    adopt_live: Optional[Set[str]] = None,
) -> Decision:
    spec = HARVEST_SPECS.get(key)
    if spec is not None and spec.authority:
        return classify_authority(
            key, spec,
            existing=read_env_value(key, env_path),
            container_envs=container_envs,
            services=services or {},
            keep_source=keep_source or set(),
            adopt_live=adopt_live or set(),
        )
    # Match ensure_secret's own predicate exactly. If the two disagreed there
    # would be a slot the guard skips and the mint then fills -- the defect,
    # reintroduced one layer down.
    existing = read_env_value(key, env_path)
    if existing not in (None, ""):
        return Decision(key, STATE_SATISFIED, "already set in the funnel source")

    ack = ack_destructive or set()
    spec = HARVEST_SPECS.get(key)
    holders = _holders(key, container_envs)
    distinct = sorted(set(holders.values()))

    if len(distinct) > 1:
        # Cannot know which value the persisted state is keyed to. Minting is a
        # third wrong answer, so refuse and let an operator decide. An ack does
        # NOT unlock this: acknowledging "there is state I cannot reach" is a
        # different decision from "pick one of two live values for me".
        groups: Dict[str, List[str]] = {}
        for name, value in holders.items():
            groups.setdefault(value, []).append(name)
        arms = " | ".join(
            "%d container(s): %s" % (len(names), ", ".join(sorted(names)))
            for names in sorted(groups.values(), key=lambda n: sorted(n)[0])
        )
        return Decision(
            key,
            STATE_REFUSE,
            "running containers disagree on %s" % key,
            detail=(
                "%s: %d running containers hold %d DIFFERENT values -- %s. "
                "Harvesting would pick one arbitrarily and minting would discard both. "
                "Decide which value the persisted state is keyed to, then set it "
                "explicitly: export PMOVES_ROTATE_VALUE=\"$(...)\" && "
                "make -C pmoves secrets-rotate KEY=%s"
                % (key, len(holders), len(distinct), arms, key)
            ),
            holders=tuple(sorted(holders)),
        )

    if distinct:
        value = distinct[0]
        declared = _be._registry_generator(key, registry_path)
        shape_ok = _be.value_matches_spec(value, declared)
        warning = None
        if not shape_ok:
            # Harvest anyway. Refusing on shape bricks recovery on exactly the
            # node that needs it -- the 4090's VAULT_ENC_KEY was minted urlsafe
            # into a random_hex slot, and the fleet agrees on that broken value.
            # Desync from the running fleet is the larger hazard; say it loudly.
            warning = (
                "harvested value does not match the shape the bootstrap registry "
                "declares for %s (%s). Preserved anyway because it is what the running "
                "fleet agrees on -- desync is worse than malformed -- but this key needs "
                "a deliberate re-key with its consumers stopped."
                % (key, json.dumps(declared or {}, sort_keys=True))
            )
        return Decision(
            key,
            STATE_HARVEST,
            "%d running container(s) hold it, unanimously" % len(holders),
            detail=", ".join(sorted(holders)),
            holders=tuple(sorted(holders)),
            value=value,
            shape_ok=shape_ok,
            warning=warning,
        )

    present = _matching_volumes(spec, volumes)
    if present and key not in ack:
        return Decision(
            key,
            STATE_REFUSE,
            "no holder, but persisted state exists",
            detail=(
                "%s is absent from the funnel source, NO running container holds it, "
                "and the volume(s) %s still exist -- %s. Harvest is impossible and "
                "minting is destructive, so this refuses rather than guessing. "
                "Recover by starting the stack so a holder exists (make -C pmoves supa-up) "
                "and re-running, or by restoring the value from a backup with "
                "make -C pmoves secrets-rotate KEY=%s. If this node genuinely has no "
                "state worth keeping, say so by name -- and only then: "
                "SECRETS_HARVEST_ACK_DESTRUCTIVE=%s make -C pmoves secrets-funnel "
                "(this DESTROYS whatever those volumes hold under the old %s)."
                % (key, ", ".join(present), spec.state_note if spec else "", key, key, key)
            ),
        )

    reason = "no holder and no state volume -- safe to generate"
    if present:
        reason = "no holder; destructive mint acknowledged by name for %s" % key
    return Decision(key, STATE_MINT, reason, detail=", ".join(present))


def _unmeasured(key: str, *, env_path: Path, why: str) -> Decision:
    existing = read_env_value(key, env_path)
    if existing not in (None, ""):
        return Decision(key, STATE_SATISFIED, "already set in the funnel source")
    return Decision(
        key,
        STATE_REFUSE,
        "docker output could not be read",
        detail=(
            "%s: docker is present but %s, so whether a running container holds %s "
            "or a state volume exists could NOT be measured. Harvest has no value and "
            "minting could destroy live state, so this refuses. Re-run once `docker "
            "ps` / `docker inspect` / `docker volume ls` decode as UTF-8, or set the "
            "value explicitly with make -C pmoves secrets-rotate KEY=%s."
            % (key, why, key, key)
        ),
    )


def build_plan(
    keys: Sequence[str],
    *,
    env_path: Path,
    probe: Optional[object] = None,
    registry_path: Optional[str] = None,
    ack_destructive: Optional[Set[str]] = None,
    keep_source: Optional[Set[str]] = None,
    adopt_live: Optional[Set[str]] = None,
) -> List[Decision]:
    probe = probe if probe is not None else DockerProbe()
    try:
        container_envs = probe.container_envs()
        volumes = probe.volumes()
        services = getattr(probe, "container_services", dict)()
    except DockerProbeUnreadable as exc:
        # Could not measure the fleet. A key already in the funnel source is
        # untouched either way; every other key refuses, because both harvest
        # (no value read) and mint (holders/volumes unproven absent) would guess.
        return [_unmeasured(key, env_path=env_path, why=str(exc)) for key in keys]
    return [
        classify(
            key,
            env_path=env_path,
            container_envs=container_envs,
            volumes=volumes,
            registry_path=registry_path,
            ack_destructive=ack_destructive,
            services=services,
            keep_source=keep_source,
            adopt_live=adopt_live,
        )
        for key in keys
    ]


def apply_plan(plan: Sequence[Decision], *, env_path: Path) -> List[str]:
    """Write every harvested value, or write nothing.

    ALL-OR-NOTHING IS LOAD-BEARING. A partial apply is the sequencing trap in
    miniature: some keys recovered, some minted, ``compose config`` green over
    the top of the damage, and no later run notices because ``--ensure`` reports
    "already set -- left untouched" from then on.
    """
    if any(d.state == STATE_REFUSE for d in plan):
        return []
    written: List[str] = []
    for d in plan:
        if d.state != STATE_HARVEST or d.value is None:
            continue
        rotate_secret(d.key, value=d.value, env_path=env_path)
        written.append(d.key)
    return written


def _report(plan: Sequence[Decision]) -> None:
    width = max((len(d.key) for d in plan), default=1)
    for d in plan:
        stream = sys.stderr if d.state == STATE_REFUSE else sys.stdout
        print("  %-*s  %-8s  %s" % (width, d.key, d.action, d.reason), file=stream)
        if d.warning:
            print("      WARNING: %s" % d.warning, file=sys.stderr)
        if d.state == STATE_REFUSE:
            print("      %s" % d.detail, file=sys.stderr)
        elif d.state == STATE_HARVEST:
            print("      from: %s" % d.detail, file=sys.stdout)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Recover live secret values from running containers before the funnel "
            "mints replacements. Writes nothing when a value can be minted safely."
        )
    )
    parser.add_argument(
        "--key",
        action="append",
        default=[],
        metavar="NAME",
        help="Key to examine. Repeatable. Normally the SECRETS_ENSURE_KEYS list.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=_be.ENV_SHARED_PATH,
        help="Funnel source to fill (default: pmoves/env.shared).",
    )
    parser.add_argument("--registry", default=None, help="Path to bootstrap registry JSON.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Classify and report; write nothing. Exit code is unchanged.",
    )
    args = parser.parse_args(argv)

    keys = [k.strip() for k in args.key if k.strip()]
    if not keys:
        # Mirrors secrets-ensure-generated's own empty-list guard: an empty key
        # list must mean "examine nothing", never "examine everything".
        print("secrets-harvest: no keys requested — nothing to examine")
        return 0

    ack = parse_ack(os.environ.get("SECRETS_HARVEST_ACK_DESTRUCTIVE"))
    # Same by-name discipline as the ack: a bare "1" names nothing.
    keep_source = parse_ack(os.environ.get("SECRETS_HARVEST_KEEP_SOURCE"))
    adopt_live = parse_ack(os.environ.get("SECRETS_HARVEST_ADOPT_LIVE"))
    both = keep_source & adopt_live
    if both:
        print("secrets-harvest: %s named in both SECRETS_HARVEST_KEEP_SOURCE and "
              "SECRETS_HARVEST_ADOPT_LIVE; pick one" % ", ".join(sorted(both)), file=sys.stderr)
        return 2
    plan = build_plan(
        keys,
        env_path=args.env_file,
        registry_path=args.registry,
        ack_destructive=ack,
        keep_source=keep_source,
        adopt_live=adopt_live,
    )

    print("secrets-harvest: examined %d key(s) against the running fleet" % len(plan))
    _report(plan)

    refusals = [d for d in plan if d.state == STATE_REFUSE]
    if refusals:
        print(
            "secrets-harvest: REFUSED — %d key(s) could not be measured safely: %s.\n"
            "  Nothing was written. The funnel is stopped BEFORE secrets-ensure-generated "
            "so no value has been minted over live state."
            % (len(refusals), ", ".join(d.key for d in refusals)),
            file=sys.stderr,
        )
        return 3

    if args.dry_run:
        return 0

    written = apply_plan(plan, env_path=args.env_file)
    if written:
        print("secrets-harvest: recovered %d key(s) into %s: %s" % (len(written), args.env_file, ", ".join(written)))
    else:
        print("secrets-harvest: nothing to recover — remaining keys are safe to mint")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
