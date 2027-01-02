"""Shared utilities for the secrets pipeline.

Single source-of-truth for placeholder detection, config path resolution,
and env-file parsing — used by brand_defaults, secrets_local_hydrate,
runtime_secrets_hydrate, auth_bootstrap_check, and local_cert_runners.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import os
import re
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def force_utf8_stdio() -> None:
    """Make stdout/stderr UTF-8 so status glyphs don't crash a cp1252 Windows console.

    Windows Python defaults stdout to the locale encoding (cp1252), which raises
    ``UnicodeEncodeError`` on ``✔``/``ℹ``/``→`` etc. The funnel sets no
    ``PYTHONUTF8``/``PYTHONIOENCODING``, so tools that print glyphs must self-defend.
    A no-op when the stream can't be reconfigured (e.g. under pytest capture).
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


# ---------------------------------------------------------------------------
# Placeholder Detection
# ---------------------------------------------------------------------------

PLACEHOLDER_VALUES: frozenset[str] = frozenset({
    "",
    "changeme",
    "change_me",
    "base64:change_me",
    "generate_from_wger_ui",
    "surreal_user_here",
    "surreal_pass_here",
    "root",
    "pmoves4482",
    "minioadmin",
    "none",
    "null",
    "your_key_here",
    "placeholder",
    "example",
    "master_key",
    "localhack",
    "example.com",
})


def normalize_env_value(value: str) -> str:
    """Strip whitespace and unquote matching outer single/double quotes.

    Also unescapes \\" → " so repeated _set_kv calls are idempotent
    (Codex P2: quote escaping must not accumulate on re-runs).
    """
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    # Unescape any backslash-escaped quotes from prior _set_kv runs
    value = value.replace('\\"', '"').replace("\\'", "'")
    return value


# Digests of secret values that were committed to this public repo as compose
# literal defaults. A value published in git history is compromised for good:
# removing it from HEAD does not un-publish it. Every predicate that asks "does
# this slot already hold a usable secret?" must answer NO for these, or the
# funnel would harvest the public value back out of a running container and keep
# it forever. Digests, not values -- the point is to stop re-publishing them.
#
# Cost: is_placeholder() runs over whole env files from ~17 callers, so the
# KDF must almost never run. Three cheap gates come first -- the length must
# match a published one, the value must be in the published charset (lowercase
# hex), and results are cached per process. PBKDF2 rather than a bare SHA-256
# because CodeQL (py/weak-sensitive-data-hashing) flags a fast hash over
# password-tainted input; the iteration count is deliberately low, since the
# inputs are already public and the digest protects nothing -- it only keeps the
# literal out of HEAD. The salt is fixed for the same reason: a lookup table,
# not password storage.
#
#   64  INVIDIOUS_HMAC_KEY       docker-compose{,.ui}.yml until fix/invidious-required-keys
#   16  INVIDIOUS_COMPANION_KEY  same files (also the companion's SERVER_SECRET_KEY default)
KNOWN_PUBLIC_SECRET_SALT = b"pmoves-known-public-secret-v1"
KNOWN_PUBLIC_SECRET_ITERATIONS = 10_000
KNOWN_PUBLIC_SECRET_CHARSET = re.compile(r"[0-9a-f]+")
KNOWN_PUBLIC_SECRET_DIGESTS: Dict[int, frozenset[str]] = {
    64: frozenset({"a322b75ef9d4831532616245c5e47146d1fe6c4b3f36b7566d28c7f493138586"}),
    16: frozenset({"bc5dccd2f4cc885002a13ef6420e430bcf9cad374f38f993041e30f52b9abc36"}),
}


@functools.lru_cache(maxsize=512)
def known_public_digest(value: str) -> str:
    """The denylist digest of *value* (already normalized)."""
    return hashlib.pbkdf2_hmac(
        "sha256", value.encode("utf-8"), KNOWN_PUBLIC_SECRET_SALT, KNOWN_PUBLIC_SECRET_ITERATIONS
    ).hex()


def is_known_public(value: str | None) -> bool:
    """Return True if *value* is a secret that was published in this repo."""
    if not value:
        return False
    normalized = normalize_env_value(value)
    candidates = KNOWN_PUBLIC_SECRET_DIGESTS.get(len(normalized))
    if not candidates or not KNOWN_PUBLIC_SECRET_CHARSET.fullmatch(normalized):
        return False
    return known_public_digest(normalized) in candidates


ENV_WRITE_LOCK_NAME = ".pmoves-env-write.lock"
ENV_WRITE_LOCK_HELD = "PMOVES_ENV_WRITE_LOCK_HELD"


TEMP_PREFIX = ".pmoves-tmp-"


@contextlib.contextmanager
def env_write_lock(env_path: Path, *, shared: bool = False):
    """Serialize read-modify-write cycles on the env files in *env_path*'s directory.

    ``make -j`` can run ensure-env-shared (brand_defaults + the Invidious key
    preflight) and a goal's own preflight at the same time; each rewrites
    env.shared from what it read, so one would silently drop the other's write.
    One advisory lock per directory: writers take it EXCLUSIVE across the whole
    cycle, read-only checks take it SHARED (many readers, never beside a
    writer). The holder exports ``PMOVES_ENV_WRITE_LOCK_HELD``; anything under
    it -- a child process or a nested call -- must not re-acquire (flock is per
    open file, so a child would deadlock on its parent). No fcntl (Windows):
    unlocked, as before this existed.
    """
    lock_path = Path(env_path).resolve().parent / ENV_WRITE_LOCK_NAME
    if os.environ.get(ENV_WRITE_LOCK_HELD) == str(lock_path):
        yield lock_path
        return
    try:
        import fcntl
    except ImportError:  # pragma: no cover - non-POSIX
        yield lock_path
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        previous = os.environ.get(ENV_WRITE_LOCK_HELD)
        os.environ[ENV_WRITE_LOCK_HELD] = str(lock_path)
        try:
            yield lock_path
        finally:
            if previous is None:
                os.environ.pop(ENV_WRITE_LOCK_HELD, None)
            else:
                os.environ[ENV_WRITE_LOCK_HELD] = previous
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_write_text(path: Path, text: str) -> None:
    """Replace *path* with *text* so a reader or a crash sees old or new, never half.

    ``write_text`` truncates then writes: a crash in between leaves an empty or
    torn env file, i.e. every secret on the node gone. Instead: write a temp file
    in the SAME directory (same filesystem, so the rename is atomic), flush and
    fsync it, give it the original's mode and owner, then ``os.replace``. If the
    owner cannot be preserved the replace is refused and the original stays,
    rather than silently handing a secret file to another user. The temp file
    never survives an error. New files get 0600.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = os.stat(path)
    except FileNotFoundError:
        st = None
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=TEMP_PREFIX + path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if st is not None:
            os.chmod(tmp, st.st_mode & 0o7777)
            if hasattr(os, "chown") and (st.st_uid, st.st_gid) != (os.getuid(), os.getgid()):
                os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, path)
        tmp = None
        try:  # make the rename itself durable
            dfd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass


def is_placeholder(value: str | None) -> bool:
    """Return True if value is missing, empty, or a known placeholder.

    Consolidated from four implementations:
    - brand_defaults._is_blank_or_placeholder
    - secrets_local_hydrate._is_empty_or_placeholder
    - runtime_secrets_hydrate._looks_placeholder
    - auth_bootstrap_check._looks_placeholder
    """
    if value is None:
        return True
    normalized = normalize_env_value(value)
    lowered = normalized.lower()
    if not lowered or lowered in PLACEHOLDER_VALUES:
        return True
    # A published secret is no secret: treat it exactly like a template value.
    if is_known_public(normalized):
        return True
    # Pattern: your_* prefix (any position), placeholder_* prefix
    if "your_" in lowered:
        return True
    if lowered.startswith("placeholder_"):
        return True
    # Pattern: <name>_here template text (CLICKHOUSE_PASSWORD_HERE). The exact
    # list only knew surreal_*_here, so other templates rode the CI bundle into
    # env.shared. Suffix + identifier-only: real secrets that contain "here"
    # elsewhere, or base64 with "_here" in it, are not templates.
    if lowered.endswith("_here") and re.fullmatch(r"[a-z0-9_]+", lowered):
        return True
    # Example domain checks (URLs and emails)
    if lowered.endswith("@example.com") or lowered.endswith(".example.com"):
        return True
    try:
        candidate = normalized if "://" in normalized else f"https://{normalized}"
        host = (urllib.parse.urlparse(candidate).hostname or "").lower()
        if host in {"example.com", "www.example.com"}:
            return True
    except (ValueError, UnicodeError):
        pass
    return False


# Whole-value unexpanded variable references. A bare `$VAR` is matched by this
# regex; a braced `${...}` expansion is matched by _is_braced_expansion, a
# brace-balanced scan, because a regex like `\$\{NAME(:-[^}]*)?\}` stops at the
# FIRST `}` and so misses nested defaults -- env.shared.example ships
# SUPABASE_JWT_SECRET=${SUPABASE_JWT_SECRET:-${JWT_SECRET}}.
_BARE_REF_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*")
_PARAM_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# POSIX/compose parameter-expansion operators that may follow the name.
_PARAM_OPERATORS = (":-", ":=", ":+", ":?", "-", "=", "+", "?")


def _is_braced_expansion(value: str) -> bool:
    """True if *value* is exactly ONE ``${NAME}`` / ``${NAME<op>word}`` expansion.

    The braces must balance and the ``}`` matching the opening ``${`` must be the
    LAST character, so ``${A:-${B}}`` and ``${A:+${B}}`` are refs while
    ``${A}${B}`` and ``${A}-suffix`` are not (the opening brace closes early).
    The *word* after the operator is not interpreted -- whatever it holds, the
    value is still a pointer, not a secret.
    """
    if not value.startswith("${"):
        return False
    depth = 0
    for i, ch in enumerate(value):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                if i != len(value) - 1:
                    return False
                break
    else:
        return False  # unbalanced: never closed
    body = value[2:-1]
    name = _PARAM_NAME_RE.match(body)
    if name is None:
        return False
    rest = body[name.end():]
    return rest == "" or rest.startswith(_PARAM_OPERATORS)


def is_unexpanded_ref(value: str | None) -> bool:
    """Return True if the WHOLE value is an unexpanded ``${VAR}``/``$VAR`` reference.

    Semantics: whole-value only. ``$VAR``, ``${VAR}`` and one braced expansion
    with any operator and any (nested) word -- ``${A:-${B}}``, ``${A:+${B}}``,
    ``${A-x}`` -- are refs. A value that merely CONTAINS ``${`` or ``$NAME``
    (``prefix${A}``, ``sk-live-$OTHER``, ``${A}${B}``) is NOT: a real secret may
    legitimately contain ``$`` and ``{``, and refusing it would drop a value.

    Deliberately not folded into ``is_placeholder``. env.shared legitimately
    carries refs for non-secret interpolation keys, and ``is_placeholder`` also
    drives brand_defaults' config defaults and local.env hydration -- folding refs
    in there would overwrite a deliberate ``KEY=${OTHER}`` with a default. Only
    the secrets funnel (chit-export, secrets_sync, self-generated fill) treats a
    ref as a non-value, because a secret is a value, and a ref is a pointer to one.

    Measured on Z890, 2026-09-09: env.shared held SUPABASE_JWT_SECRET=``${JWT_SECRET}``
    (13 chars) where a fresh 58-char value belonged; chit-export carried it into
    the CGP, secrets_sync accepted it as non-empty, and the merge write-back spread
    it across every tier file.
    """
    if value is None:
        return False
    value = normalize_env_value(value)
    return bool(_BARE_REF_RE.fullmatch(value)) or _is_braced_expansion(value)


# ---------------------------------------------------------------------------
# Config Path Resolution
# ---------------------------------------------------------------------------

def host_config_dir() -> Path:
    """Return the platform-appropriate PMOVES config directory.

    Mirrors _config_paths.sh:pmoves_host_config_dir() logic exactly:
    checks APPDATA first (covers Windows + WSL with APPDATA set),
    then XDG_CONFIG_HOME, then platform-specific fallback.
    """
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        return Path(appdata) / "pmoves"
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    if xdg:
        return Path(xdg) / "pmoves"
    if sys.platform == "win32":
        return Path.home() / "AppData" / "Roaming" / "pmoves"
    return Path.home() / ".config" / "pmoves"


def local_env_path() -> Path:
    """Resolve the local.env path, preferring project-local over per-user.

    Search order:
      1. pmoves/secrets/local.env (project-local, written by CI runner)
      2. $host_config_dir/secrets/local.env (per-user)
    """
    project_path = PROJECT_ROOT / "secrets" / "local.env"
    if project_path.exists():
        return project_path
    return host_config_dir() / "secrets" / "local.env"


# ---------------------------------------------------------------------------
# Env File Parsing
# ---------------------------------------------------------------------------

def validate_secret_value(key: str, value: str) -> tuple[bool, str | None]:
    """Validate a secret value for corruption or format issues.

    Returns:
        (is_valid, error_message) - If invalid, error_message explains why

    Checks for:
    - Actual newlines (literal \\n is allowed for JWTs/multiline configs)
    - Suspicious patterns (base64 fragments concatenated to API keys)

    There is deliberately NO rule against '+' with '=' padding. An earlier rule
    rejected any unquoted value containing '+' and ending in '=', claiming it
    "will break Docker Compose parsing". Measured 2026-11-20 (B850): a throwaway
    compose file with ``PW=Ab+cd/ef12345678=`` in both ``env_file`` and
    ``--env-file`` rendered the value unchanged through ``env_file`` AND
    ``${PW}`` interpolation (``docker compose config``). The rule only dropped
    legitimate base64 passwords (WGER_ADMIN_PASSWORD on B850).
    """
    if not value:
        return True, None

    # Check for actual newlines (literal \n is allowed for JWTs/multiline configs)
    if "\n" in value or "\r" in value:
        return False, "contains actual newline characters - secret values must be single-line"

    # Check for suspicious base64 concatenation patterns
    # Pattern: API key followed by base64-like string (alnum+/= with padding)
    if len(value) > 100:  # Normal API keys are < 100 chars
        # Look for base64 padding (= or ==) not at the start
        if value.find("=") > 50:
            # Check if there's a transition from non-base64 to base64
            # Common API keys: alnum with specific prefixes (AIza, sk-, etc.)
            # Pattern: prefix like "AIza" or "sk-" followed by base64
            if re.search(r'[A-Za-z0-9_-]{20,}[=]{1,2}[A-Za-z0-9+/=]{10,}', value):
                return False, "appears to be multiple values concatenated (API key + base64 fragment)"

    return True, None


def parse_env_file(path: Path) -> Dict[str, str]:
    """Parse KEY=VALUE lines from a dotenv file, skipping comments and blanks.

    Values that fail ``validate_secret_value`` are dropped (a key-name-only
    WARNING goes to stderr). A caller that must know WHICH keys were dropped
    should call ``parse_env_file_with_report`` instead.
    """
    values, _skipped = parse_env_file_with_report(path)
    return values


def parse_env_file_with_report(path: Path) -> Tuple[Dict[str, str], List[str]]:
    """Like ``parse_env_file``, but also return the keys it dropped.

    Returns ``(values, skipped_keys)``. ``skipped_keys`` lists, in file order,
    the KEY NAMES whose value failed ``validate_secret_value``; values are never
    reported. Lines whose left side is not a valid key are not reported: that
    branch exists to discard base64 fragments, so the "key" there may be part
    of a secret.
    """
    values: Dict[str, str] = {}
    skipped: List[str] = []
    if not path.exists():
        return values, skipped
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:]

        # Skip lines without proper KEY=VALUE format
        # Must have '=' with non-empty key and value on both sides
        if "=" not in line:
            continue

        # Split on first '=' only
        parts = line.split("=", 1)
        if len(parts) != 2:
            continue

        key, value = parts
        key = key.strip()

        # Validate key format (uppercase alphanumeric with underscores)
        if not key or not key.isupper() or not key.replace("_", "").isalnum():
            # Skip lines that don't look like KEY=VALUE format
            # This catches base64 fragments with '=' padding like "abcd1234=="
            continue

        # Validate the value format
        is_valid, error = validate_secret_value(key, value)
        if not is_valid:
            # Log only key name (CodeQL safe: no value taint, no error message)
            print(f"WARNING: Skipping malformed secret '{key}' (validation failed)", file=sys.stderr)
            skipped.append(key)
            continue

        # Strip/normalize value before storage (regression prevention from PR #1356)
        value = normalize_env_value(value)
        values[key] = value
    return values, skipped
