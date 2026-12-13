#!/usr/bin/env python3
"""commit_pr_audit.py — deterministic commit & PR-readiness auditor (ZERO LLM, ZERO net).

Deterministic layer of the local-review lane (plans/LOCAL_REVIEW_INFRA_PLAN_2026-10-12.md
§4): audits a commit or commit range for atomicity and PR-readiness. Architecture
mirrors scripts/runbook_drift.py: named checks produce per-claim verdict records,
each record is sealed with sha256, seals chain into a tamper-evident run digest,
and the run writes a JSON report plus a human-readable stdout summary.

Verdicts: PASS / FAIL / WARN / UNDECIDED. Fail-closed: every check defaults
UNDECIDED; PASS/FAIL/WARN need positive evidence; extractor/probe errors yield
UNDECIDED, never PASS.

Secrets hygiene: any secret-like match is reported ONLY as a 4-char prefix,
ellipsis, and length — prefix…(len=N) — never a full value anywhere.

Git-local only: no API calls, no network. Stdlib only. Python 3.11+.
Exit codes: 0 = no FAIL, 1 = any FAIL, 2 = operational error.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

TOOL = "commit_pr_audit"
VERSION = "1.1.0"
VERDICTS = ("PASS", "FAIL", "WARN", "UNDECIDED")
DEFAULT_RANGE = "HEAD~1..HEAD"
REPORT_RELPATH = os.path.join("research", "commit_pr_audit_report.json")
GIT_TIMEOUT = 30

# Conventional Commits pattern per repo AGENTS.md 'Commit & PR Guidelines'.
RE_CONVENTIONAL = re.compile(
    r"^(?P<type>feat|fix|docs|chore|refactor|test|ci|build|perf)"
    r"(?:\((?P<scope>[^()\s]+)\))?:\s(?P<desc>\S.*)$")
RE_MERGE_SUBJECT = re.compile(r"^Merge\b")
ALLOWED_BRANCH_PREFIXES = ("feat/", "fix/", "infra/", "docs/", "refactor/")
RE_FORBIDDEN_BRANCH = re.compile(r"^(feature/|pr/|p[1-7]([-_/]|$))")
# Imperative heuristic: a description opening on a continuation word is a fragment.
CONTINUATION_WORDS = {"and", "or", "with", "then", "also", "but", "which", "plus"}

# Known token patterns (secrets_in_diff). Matches are ALWAYS reported masked.
SECRET_TOKEN_PATTERNS = (
    re.compile(r"\bgh[ps]_[A-Za-z0-9]{16,255}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,255}"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{16,255}"),
    re.compile(r"\bsk-proj-[A-Za-z0-9_\-]{16,255}"),
    re.compile(r"\bAIza[A-Za-z0-9_\-]{16,255}"),
    re.compile(r"\bxoxb-[A-Za-z0-9\-]{16,255}"),
    re.compile(r"\bhf_[A-Za-z0-9]{16,255}"),
    re.compile(r"\btskey-auth-[A-Za-z0-9\-]{16,255}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
# Generic SECRET_LIKE="longvalue" assignments, masked when name is secret-class.
SECRET_ASSIGN_RE = re.compile(r"\b([A-Z][A-Z0-9_]{3,63})\s*=\s*(\S{16,})")
# ${VAR:-default} fallbacks (fail_closed_guards; PR #3348 precedent).
SECRET_VAR_EXACT = {
    "SECRET_KEY", "CHIT_PASSPHRASE", "CHIT_PROD_PASSPHRASE",
    "MCP_SERVER_TOKEN", "OPENAI_API_KEY",
}
SECRET_VAR_PREFIXES = ("NATS_PASS_", "TENSORZERO_", "OPENAI_API_KEY")
RE_FALLBACK = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*):-")

# env/credential-like paths that must not be committed (env_files_not_committed).
ENV_FILE_PATTERNS = ("env.shared", ".env*", "env.tier-*", "*.pem", "*.key")
ENV_EXCLUDE_SUBSTR = ".example"  # templates are the sanctioned shape-carriers

# Generated artifacts (generated_files); *.lock outside the allowlist warns.
LOCKFILE_ALLOWLIST = {
    "uv.lock", "package-lock.json", "poetry.lock", "yarn.lock",
    "pnpm-lock.yaml", "Cargo.lock", "composer.lock", "Gemfile.lock",
    "flake.lock",
}

# Known Roads (AGENTS.md 'Operating in This Repo'): raw dangerous command ->
# canonical make target. Lines already routed through 'make -C pmoves' are exempt.
KNOWN_ROADS = (
    (re.compile(r"\bdocker\s+volume\s+rm\b"),
     "make -C pmoves volume-reset SERVICE=<svc>"),
    (re.compile(r"\bdocker\s+compose\s+up\b"),
     "make -C pmoves up-<svc> (grouped: up-agents/up-external; overlays: overlay-up-<tier>)"),
    (re.compile(r"\bdocker\s+compose\s+restart\b"),
     "make -C pmoves secrets-funnel && make -C pmoves up-<svc>"),
    (re.compile(r"\btailscale\s+status\b"),
     "make -C pmoves fleet-status (raw status leaks IPs)"),
    (re.compile(r"\bgh\s+workflow\s+run\b"),
     "make -C pmoves secrets-sync-trigger (sync-secrets-local)"),
)


class OperationalError(Exception):
    """Git probing failed hard enough to block the whole run (exit 2)."""


def sh(args, cwd, timeout=GIT_TIMEOUT):
    """Run a command as an arg list (no shell); return (rc, stdout, stderr)."""
    try:
        proc = subprocess.run(args, cwd=str(cwd), capture_output=True,
                              text=True, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 124, "", f"{type(exc).__name__}: {exc}"


def git(repo, args):
    """Run git in repo; raise OperationalError on nonzero exit."""
    rc, out, err = sh(["git"] + list(args), cwd=repo)
    if rc != 0:
        raise OperationalError(
            "git " + " ".join(args) + " rc=" + str(rc) + ": " + err.strip()[:200])
    return out


def now_iso():
    """UTC timestamp used in sealed records."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def make_record(source, kind, claim, verdict, evidence):
    """Build one verdict record (sealed later by seal_chain)."""
    return {"source": source, "kind": kind, "claim": claim,
            "verdict": verdict, "evidence": evidence, "ts": now_iso()}


def undecided(kind, source, claim, why):
    """Fail-closed record: an error never masquerades as a PASS."""
    return make_record(source, kind, claim, "UNDECIDED", why)


def safe_check(kind, source, claim, fn):
    """Run one check; any exception collapses to UNDECIDED (fail-closed)."""
    try:
        return fn()
    except Exception as exc:  # fail-closed net — errors are never PASS
        return [undecided(kind, source, claim,
                          "check error: " + type(exc).__name__ + ": " + str(exc))]


def mask_token(text):
    """Mask a secret-like match: 4-char prefix + ellipsis + length."""
    flat = " ".join(str(text).split())
    if len(flat) < 16:
        flat = (flat + "#" * 16)[:16]
    return flat[:4] + "…(len=" + str(len(flat)) + ")"


def mask_line(line):
    """Replace every secret-like substring in a line with its masked form."""
    out = str(line)
    for pat in SECRET_TOKEN_PATTERNS:
        out = pat.sub(lambda m: mask_token(m.group(0)), out)
    return SECRET_ASSIGN_RE.sub(
        lambda m: m.group(1) + "=" + mask_token(m.group(2)), out)


def is_test_path(path):
    """Heuristic: does this path look like a test file/directory?"""
    low = path.lower()
    base = os.path.basename(low)
    return ("test" in base or "spec" in base
            or "/tests/" in low or low.startswith("tests/"))


def top_dir(path):
    """Top-level path component ('@root' for files at repo root)."""
    return path.split("/")[0] if "/" in path else "@root"


def concern_bucket(path):
    """Map a file to a coarse concern bucket for the atomicity heuristic."""
    name = os.path.basename(path).lower()
    low = path.lower()
    if "docker-compose" in name or low.startswith("deploy/") or "/deploy/" in low:
        return "compose_infra"
    if name.endswith(".md"):
        return "docs"
    if name.endswith((".py", ".ts", ".js", ".mjs", ".sh", ".rs", ".go")):
        return "code"
    if name.endswith((".json", ".yaml", ".yml", ".toml", ".cfg", ".ini")):
        return "config"
    return "other"


def is_env_file(path):
    """True when a path matches env/credential patterns and is not a template."""
    if ENV_EXCLUDE_SUBSTR in path:
        return False
    base = os.path.basename(path)
    return any(fnmatch.fnmatch(base, pat) for pat in ENV_FILE_PATTERNS)


def is_generated(path):
    """True when a path looks like a generated artifact (lock allowlist-aware)."""
    base = os.path.basename(path)
    low = path.lower()
    if base in LOCKFILE_ALLOWLIST:
        return False
    if base.endswith(".lock") or base.endswith(".generated"):
        return True
    return ("__pycache__/" in low or ".pytest_cache/" in low
            or base.endswith(".pyc") or low.startswith(".pytest_cache/"))


def is_secret_var(name):
    """True when a variable name is in the secret class (exact or prefix)."""
    if name in SECRET_VAR_EXACT:
        return True
    return any(name.startswith(p) for p in SECRET_VAR_PREFIXES)


def assign_like_secret(value):
    """True when an assignment value looks secret-like.

    URLs (http://, https://) and variable references ($) are declared openly
    in compose/env files — they are endpoints, not secrets. Token patterns and
    other >=16-char literals remain in the secret-like class.
    """
    v = value.strip().strip("\"'")
    if v.startswith(("http://", "https://", "$")):
        return False
    return True


def is_compose_context(path):
    """True for compose/env-file contexts (PR #3348 precedent: FAIL, not WARN)."""
    low = path.lower()
    base = os.path.basename(low)
    return ("docker-compose" in base or base.endswith((".yml", ".yaml"))
            or base.startswith("env.") or base.startswith(".env"))


def line_is_makeroad_exempt(text):
    """True when the line already routes through the canonical make wrapper."""
    return bool(re.search(r"\bmake\s+-C\s+pmoves\b", text))


@dataclass
class CommitInfo:
    """Everything the checks need about one commit."""
    sha: str
    short: str
    author: str
    ts: str
    subject: str
    body: str
    parents: list
    is_merge: bool
    files: list        # [{path, status, submodule}]
    additions: int
    deletions: int
    added_lines: list  # [(path, lineno, text)] — empty for merge commits


def get_branch(repo):
    """Return (branch, detached, err) for the repo's current HEAD."""
    rc, out, err = sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo)
    if rc != 0:
        return None, False, err.strip()[:120]
    branch = out.strip()
    return branch, branch == "HEAD", ""


def collect_commits(repo, revspec):
    """Resolve a revspec to full SHAs, oldest-first (OperationalError on bad spec).

    A..B (or A...B) ranges audit exactly the range; a bare rev audits that one
    commit only (no ancestors), per the single-commit input contract.
    """
    if ".." in revspec:
        out = git(repo, ["rev-list", "--reverse", revspec])
    else:
        out = git(repo, ["rev-list", "--reverse", "-1", revspec])
    return [s for s in (ln.strip() for ln in out.splitlines()) if s]


def load_commit(repo, sha):
    """Load metadata, changed files, and added lines for one commit.

    Merge commits get an empty file set and no added lines: a combined diff is
    not attributable per-parent, so diff-based checks emit a WARN note instead.
    """
    fmt = "%H%x1f%h%x1f%an%x1f%aI%x1f%P%x1f%s%x1f%b%x1e"
    rec = git(repo, ["show", "-s", "--format=" + fmt, sha]).split("\x1e")[0]
    parts = rec.split("\x1f")
    if len(parts) < 7:
        raise OperationalError("unparsable show output for " + sha)
    sha40, short, author, ts, parents_s, subject, body = parts[:7]
    parents = parents_s.split()
    is_merge = len(parents) > 1

    files = []
    if not is_merge:
        raw = git(repo, ["diff-tree", "--root", "-r", "--no-renames", "-z", sha])
        toks = raw.split("\0")
        i = 0
        while i < len(toks):
            tok = toks[i]
            if tok.startswith(":"):
                meta = tok.lstrip(":").split(" ")
                if len(meta) >= 5 and i + 1 < len(toks):
                    files.append({
                        "path": toks[i + 1],
                        "status": meta[4],
                        "submodule": "160000" in (meta[0], meta[1]),
                    })
                    i += 2
                    continue
            i += 1

    additions = deletions = 0
    if not is_merge:
        ns = git(repo, ["show", "--numstat", "--format=", sha])
        for line in ns.splitlines():
            bits = line.split("\t")
            if len(bits) >= 3:
                additions += int(bits[0]) if bits[0].isdigit() else 0
                deletions += int(bits[1]) if bits[1].isdigit() else 0

    added_lines = []
    if not is_merge:
        patch = git(repo, ["show", "--format=", "--no-color", "-U0", sha])
        cur = None
        lineno = 0
        hunk = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
        for line in patch.splitlines():
            if line.startswith("+++ "):
                cur = line[4:] or None
                continue
            if line.startswith("@@"):
                m = hunk.match(line)
                lineno = int(m.group(1)) if (m and cur) else 0
                continue
            if cur and lineno and line.startswith("+") and not line.startswith("+++"):
                added_lines.append((cur, lineno, line[1:]))
                lineno += 1

    return CommitInfo(sha=sha40, short=short, author=author, ts=ts,
                      subject=subject, body=body, parents=parents,
                      is_merge=is_merge, files=files, additions=additions,
                      deletions=deletions, added_lines=added_lines)



def attach_loc(records):
    """Attach structured ``loc`` citations to every non-PASS record.

    This is the operator's timestamp-RAG pattern applied to review
    receipts: every claim carries its exact coordinates (commit, path,
    line) so a finding can be replayed at the precise spot, like a
    transcript citation at a timestamp. The parse is deliberately
    conservative: only well-known evidence shapes produce a loc, and
    anything unparsed stays loc-less rather than guessing coordinates.
    """
    for rec in records:
        if rec.get("verdict") == "PASS":
            continue
        loc = {"commit": "", "path": "", "line": None}
        # Kind-first: the audit knows the commit better than any regex.
        loc["commit"] = str(rec.get("source") or "")
        # Shape 0: the claim field carries path:line directly for
        # line-scoped checks (known_roads, fail_closed_guards, secrets).
        claim = str(rec.get("claim") or "")
        m = re.fullmatch(r"(?P<path>[\w./+-]+\.[\w]+):(?P<line>\d+)", claim)
        if m:
            loc["path"] = m.group("path")
            loc["line"] = int(m.group("line"))
        else:
            ev = str(rec.get("evidence") or "")
            # Shape 1: path:line inside evidence (secrets_in_diff style).
            m = re.search(r"(?P<path>[\w./+-]+\.[\w]+):(?P<line>\d+)", ev)
            if m:
                loc["path"] = m.group("path")
                loc["line"] = int(m.group("line"))
            else:
                # Shape 2: a bare added-file path (env_files/generated style).
                m = re.search(r"\b(?P<path>(?:[\w.-]+/)*[\w.-]+\.[\w]+)\b", ev)
                if m and not ev.startswith("merge commit"):
                    loc["path"] = m.group("path")
        rec["loc"] = loc
    return records


def write_markdown(report, path):
    """Emit a findings table citing commit · path:line for every non-PASS row.

    The operator's haystack trick turned into a habit: a finding without
    coordinates is a story; a finding with commit, path and line is a
    receipt you can replay at the exact spot.
    """
    lines = [
        "# Commit Audit Findings — " + report["run_digest"][:16],
        "",
        "Range: `" + report["inputs"]["rev"] + "` · "
        + str(len(report["inputs"]["commits"])) + " commits · "
        + "PASS=" + str(report["counts"].get("PASS", 0)) + " "
        + "FAIL=" + str(report["counts"].get("FAIL", 0)) + " "
        + "WARN=" + str(report["counts"].get("WARN", 0)) + " "
        + "UNDECIDED=" + str(report["counts"].get("UNDECIDED", 0)),
        "",
        "| Verdict | Kind | Commit | Location | Evidence |",
        "|---|---|---|---|---|",
    ]
    for rec in report["records"]:
        if rec.get("verdict") == "PASS":
            continue
        loc = rec.get("loc") or {}
        where = loc.get("path") or "—"
        if loc.get("line") is not None:
            where += ":" + str(loc["line"])
        commit = loc.get("commit") or rec.get("source") or "—"
        evidence = str(rec.get("evidence") or "").replace("|", "\\|")
        lines.append(
            "| " + str(rec.get("verdict"))
            + " | " + str(rec.get("kind"))
            + " | `" + str(commit)[:12]
            + "` | `" + str(where)
            + "` | " + evidence[:160]
            + " |"
        )
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def seal_chain(records):
    """Seal each record with sha256 chained to the previous digest; return chain tip."""
    chain = ""
    for rec in records:
        payload = json.dumps(rec, sort_keys=True)
        digest = hashlib.sha256((chain + payload).encode()).hexdigest()
        rec["seal"] = digest
        chain = digest
    return chain
    chain = ""
    for rec in records:
        payload = json.dumps(rec, sort_keys=True)
        digest = hashlib.sha256((chain + payload).encode()).hexdigest()
        rec["seal"] = digest
        chain = digest
    return chain


def merge_note(ci, kind):
    """Standard WARN record for diff-dependent checks run against a merge commit."""
    return [make_record(ci.short, kind, ci.subject, "WARN",
                        "merge commit — combined diff not audited; audit parent "
                        "commits directly (e.g. --range p1..p2)")]


def check_conventional_commit(ci):
    """Check 1: subject matches the repo's Conventional Commits contract."""
    if ci.is_merge:
        return [make_record(ci.short, "conventional_commit", ci.subject, "WARN",
                            "merge commit — exempt from conventional-subject rule")]
    m = RE_CONVENTIONAL.match(ci.subject)
    if m:
        scope = m.group("scope") or "-"
        return [make_record(ci.short, "conventional_commit", ci.subject, "PASS",
                            "type=" + m.group("type") + " scope=" + scope)]
    return [make_record(ci.short, "conventional_commit", ci.subject, "FAIL",
                        "subject does not match "
                        "(feat|fix|docs|chore|refactor|test|ci|build|perf)(scope)?: description")]


def check_subject_hygiene(ci):
    """Check 3: subject <=72 chars, imperative heuristics, body lines <=72."""
    if ci.is_merge:
        return [make_record(ci.short, "subject_hygiene", ci.subject, "WARN",
                            "merge commit — hygiene not evaluated")]
    problems = []
    if len(ci.subject) > 72:
        problems.append("subject len=" + str(len(ci.subject)) + " >72")
    if ci.subject.endswith("."):
        problems.append("trailing period (not imperative style)")
    if RE_CONVENTIONAL.match(ci.subject):
        first_word = ci.subject.split(":", 1)[-1].strip().split()[0].lower()
    else:
        first_word = ci.subject.split()[0].lower()
    if first_word in CONTINUATION_WORDS:
        problems.append("description opens with continuation word '" + first_word + "'")
    for idx, line in enumerate(ci.body.splitlines(), start=1):
        if len(line) > 72:
            problems.append("body line " + str(idx) + " len=" + str(len(line)) + " >72")
    if problems:
        return [make_record(ci.short, "subject_hygiene", ci.subject, "WARN",
                            "; ".join(problems))]
    return [make_record(ci.short, "subject_hygiene", ci.subject, "PASS",
                        "subject+body within hygiene limits")]


def check_atomicity(ci):
    """Check 4: one commit, one concern (heuristic) + mechanical contradictions.

    WARN when the changed-file set spans >=3 disjoint concern buckets without a
    multi-line body justification. FAIL only on the mechanical contradiction: a
    fix: commit with no body that touches >15 files across >=3 top-level dirs.
    """
    if ci.is_merge:
        return [make_record(ci.short, "atomicity_heuristic", ci.subject, "WARN",
                            "merge commit — file set not evaluated")]
    live = [f["path"] for f in ci.files if f["status"] != "D"]
    buckets = sorted({concern_bucket(p) for p in live})
    topdirs = sorted({top_dir(p) for p in live})
    body_lines = [ln for ln in ci.body.splitlines() if ln.strip()]
    is_fix = ci.subject.startswith("fix:")
    if is_fix and len(body_lines) < 2 and len(live) > 15 and len(topdirs) >= 3:
        return [make_record(ci.short, "atomicity_heuristic", ci.subject, "FAIL",
                            "fix: with empty body spans " + str(len(live))
                            + " files across " + str(len(topdirs))
                            + " top-level dirs: " + ", ".join(topdirs[:6]))]
    if len(buckets) >= 3:
        justified = len(body_lines) >= 2
        return [make_record(ci.short, "atomicity_heuristic", ci.subject, "WARN",
                            "concern buckets [" + ", ".join(buckets)
                            + "] with " + ("multi-line body (justified?)"
                                           if justified else "no body justification"))]
    return [make_record(ci.short, "atomicity_heuristic", ci.subject, "PASS",
                        "buckets [" + ", ".join(buckets) + "] — single concern")]


def check_large_commit(ci):
    """Check 12: >20 files or >400 insertions without a multi-line body -> WARN."""
    if ci.is_merge:
        return merge_note(ci, "large_commit")
    body_lines = [ln for ln in ci.body.splitlines() if ln.strip()]
    oversized = len(ci.files) > 20 or ci.additions > 400
    if oversized and len(body_lines) < 2:
        return [make_record(ci.short, "large_commit", ci.subject, "WARN",
                            str(len(ci.files)) + " files, +" + str(ci.additions)
                            + "/-" + str(ci.deletions) + " without multi-line body")]
    return [make_record(ci.short, "large_commit", ci.subject, "PASS",
                        str(len(ci.files)) + " files, +" + str(ci.additions)
                        + "/-" + str(ci.deletions)
                        + (" (justified by body)" if oversized else ""))]

def check_secrets_in_diff(ci):
    """Check 5: added lines matching token patterns -> FAIL, masked evidence only."""
    if ci.is_merge:
        return merge_note(ci, "secrets_in_diff")
    records = []
    for path, lineno, text in ci.added_lines:
        hits = [m.group(0) for pat in SECRET_TOKEN_PATTERNS
                for m in [pat.search(text)] if m]
        assign = SECRET_ASSIGN_RE.search(text)
        if (assign and is_secret_var(assign.group(1))
                and assign_like_secret(assign.group(2))):
            hits.append(assign.group(0))
        if hits:
            records.append(make_record(
                ci.short, "secrets_in_diff",
                path + ":" + str(lineno), "FAIL",
                "secret-like content: " + mask_line(text)
                + " | patterns=" + str(len(hits))
                + " (values masked; rotate + purge from history if real)"))
    if not records:
        records.append(make_record(ci.short, "secrets_in_diff", ci.subject, "PASS",
                                   "no token patterns in "
                                   + str(len(ci.added_lines)) + " added lines"))
    return records


def check_env_files(ci):
    """Check 6: committed env/credential files (non-template) -> FAIL."""
    if ci.is_merge:
        return merge_note(ci, "env_files_not_committed")
    bad = [f["path"] for f in ci.files
           if f["status"] in ("A", "M") and is_env_file(f["path"])]
    if bad:
        return [make_record(ci.short, "env_files_not_committed", ci.subject, "FAIL",
                            "env/credential paths committed: " + ", ".join(bad)
                            + " — move to env.shared/.env.local via "
                            "make -C pmoves env-local-set; commit *.example only")]
    return [make_record(ci.short, "env_files_not_committed", ci.subject, "PASS",
                        "no env/credential files in " + str(len(ci.files))
                        + " changed paths")]


def check_known_roads(ci):
    """Check 7: raw dangerous commands in added lines -> WARN with canonical target."""
    if ci.is_merge:
        return merge_note(ci, "known_roads")
    records = []
    for path, lineno, text in ci.added_lines:
        if line_is_makeroad_exempt(text):
            continue
        for pat, road in KNOWN_ROADS:
            if pat.search(text):
                records.append(make_record(
                    ci.short, "known_roads", path + ":" + str(lineno), "WARN",
                    "raw dangerous command; Known Road: " + road
                    + " | line: " + mask_line(text)[:120]))
                break
    if not records:
        return [make_record(ci.short, "known_roads", ci.subject, "PASS",
                            "no raw dangerous commands in added lines")]
    return records


def check_fail_closed_guards(ci):
    """Check 8: ${VAR:-default} fallbacks for secret-class vars.

    PR #3348 precedent: FAIL in compose/env-file context, WARN elsewhere.
    """
    if ci.is_merge:
        return merge_note(ci, "fail_closed_guards")
    records = []
    for path, lineno, text in ci.added_lines:
        for m in RE_FALLBACK.finditer(text):
            var = m.group(1)
            if is_secret_var(var):
                verdict = "FAIL" if is_compose_context(path) else "WARN"
                records.append(make_record(
                    ci.short, "fail_closed_guards", path + ":" + str(lineno), verdict,
                    "${" + var + ":-...} phantom default for secret-class var "
                    "(PR #3348 precedent) — remove the default, fail on unset"))
    if not records:
        return [make_record(ci.short, "fail_closed_guards", ci.subject, "PASS",
                            "no secret-var fallback defaults in added lines")]
    return records


def check_submodule_pointers(ci):
    """Check 9: gitlink (160000) changes -> WARN reminding submodule-integrity."""
    if ci.is_merge:
        return merge_note(ci, "submodule_pointers")
    subs = [f["path"] for f in ci.files if f["submodule"]]
    if subs:
        return [make_record(ci.short, "submodule_pointers", ci.subject, "WARN",
                            "submodule pointer(s) changed: " + ", ".join(subs)
                            + " — run make -C pmoves submodule-integrity "
                              "before/after")]
    return [make_record(ci.short, "submodule_pointers", ci.subject, "PASS",
                        "no submodule pointer changes")]


def check_tests_co_change(ci):
    """Check 10: pmoves/ .py source changed with zero test changes -> WARN (info)."""
    if ci.is_merge:
        return merge_note(ci, "tests_co_change")
    src = [f["path"] for f in ci.files
           if f["path"].startswith("pmoves/") and f["path"].endswith(".py")]
    src_non_test = [p for p in src if not is_test_path(p)]
    tests = [p for p in src if is_test_path(p)]
    if src_non_test and not tests:
        shown = src_non_test[:5]
        extra = len(src_non_test) - len(shown)
        suffix = "" if extra == 0 else " plus " + str(extra) + " more"
        return [make_record(
            ci.short, "tests_co_change", ci.subject, "WARN",
            "pmoves/ .py source changed with no test co-change: "
            + ", ".join(shown) + suffix
            + " - informational, co-change tests advised")]
    if src_non_test and tests:
        return [make_record(ci.short, "tests_co_change", ci.subject, "PASS",
                            str(len(src_non_test)) + " src files with "
                            + str(len(tests)) + " test file(s) co-changed")]
    return [make_record(ci.short, "tests_co_change", ci.subject, "PASS",
                        "no pmoves/ .py source in commit")]


def check_generated_files(ci):
    """Check 11: generated artifacts outside the lock allowlist -> WARN."""
    if ci.is_merge:
        return merge_note(ci, "generated_files")
    gen = [f["path"] for f in ci.files
           if f["status"] in ("A", "M") and is_generated(f["path"])]
    if gen:
        return [make_record(ci.short, "generated_files", ci.subject, "WARN",
                            "generated paths committed: " + ", ".join(gen[:8])
                            + " - exclude or regenerate via tooling")]
    return [make_record(ci.short, "generated_files", ci.subject, "PASS",
                        "no generated artifacts (lock allowlist honored)")]


def check_branch_prefix(branch, detached, err, ci):
    """Check 2: current branch prefix per AGENTS.md (WARN on detached/unknown)."""
    if err:
        return [make_record(ci.short, "branch_prefix", "(unknown)", "WARN",
                            "branch probe failed: " + err)]
    if detached:
        return [make_record(ci.short, "branch_prefix", "(detached HEAD)", "WARN",
                            "detached HEAD - branch policy not verifiable")]
    if branch.startswith(ALLOWED_BRANCH_PREFIXES):
        return [make_record(ci.short, "branch_prefix", branch, "PASS",
                            "allowed prefix")]
    if RE_FORBIDDEN_BRANCH.match(branch):
        return [make_record(ci.short, "branch_prefix", branch, "FAIL",
                            "forbidden branch prefix (feature/, pr/, p1-p7)")]
    return [make_record(ci.short, "branch_prefix", branch, "WARN",
                        "prefix not in allowed set feat/ fix/ infra/ docs/ refactor/")]


def audit_commit(ci, branch, detached, err):
    """Run all 12 named checks for one commit; return unsealed records.

    Every check runs under safe_check: an exception inside a check collapses
    it to UNDECIDED (fail-closed) instead of crashing the run or passing.
    """
    checks = (
        ("conventional_commit", lambda: check_conventional_commit(ci)),
        ("branch_prefix", lambda: check_branch_prefix(branch, detached, err, ci)),
        ("subject_hygiene", lambda: check_subject_hygiene(ci)),
        ("atomicity_heuristic", lambda: check_atomicity(ci)),
        ("secrets_in_diff", lambda: check_secrets_in_diff(ci)),
        ("env_files_not_committed", lambda: check_env_files(ci)),
        ("known_roads", lambda: check_known_roads(ci)),
        ("fail_closed_guards", lambda: check_fail_closed_guards(ci)),
        ("submodule_pointers", lambda: check_submodule_pointers(ci)),
        ("tests_co_change", lambda: check_tests_co_change(ci)),
        ("generated_files", lambda: check_generated_files(ci)),
        ("large_commit", lambda: check_large_commit(ci)),
    )
    records = []
    for kind, fn in checks:
        records += safe_check(kind, ci.short, ci.subject, fn)
    return records


def build_parser():
    """CLI: rev (range or single commit), repo dir, optional report path."""
    p = argparse.ArgumentParser(
        prog=TOOL,
        description="Deterministic commit/PR-readiness auditor (zero LLM, zero network).")
    p.add_argument("rev", nargs="?", default=DEFAULT_RANGE,
                   help="range A..B or single commit (default " + DEFAULT_RANGE + ")")
    p.add_argument("--range", dest="rev_range", default=None,
                   help="commit range A..B (overrides positional rev)")
    p.add_argument("--repo", default=".", help="git repository path (default: cwd)")
    p.add_argument("--report", default=None,
                   help="report path (default <repo>/research/commit_pr_audit_report.json)")
    p.add_argument("--format", choices=("json", "md"), default="json",
                   help="md also writes a findings table citing commit · path:line "
                        "for every non-PASS record (commit_pr_audit_report.md)")
    return p


def main(argv=None):
    """Audit entry point. Returns exit code (0 no FAIL, 1 FAIL, 2 operational)."""
    args = build_parser().parse_args(argv)
    revspec = args.rev_range or args.rev
    repo = Path(args.repo).resolve()
    try:
        if not (repo / ".git").exists():
            raise OperationalError("not a git repository: " + str(repo))
        branch, detached, err = get_branch(repo)
        shas = collect_commits(repo, revspec)
        if not shas:
            raise OperationalError("no commits resolved for: " + revspec)
    except OperationalError as exc:
        print("OPERATIONAL_ERROR: " + str(exc), file=sys.stderr)
        return 2

    records = []
    inputs = {"tool": TOOL, "version": VERSION, "repo": str(repo),
              "rev": revspec, "branch": branch, "detached": detached,
              "commits": []}
    try:
        for sha in shas:
            ci = load_commit(repo, sha)
            ci.subject = mask_line(ci.subject)  # defense-in-depth: never echo a token
            inputs["commits"].append({"sha": ci.sha, "short": ci.short,
                                      "subject": ci.subject, "merge": ci.is_merge})
            records += audit_commit(ci, branch, detached, err)
    except OperationalError as exc:
        print("OPERATIONAL_ERROR: " + str(exc), file=sys.stderr)
        return 2

    attach_loc(records)
    run_digest = seal_chain(records)
    counts = {v: 0 for v in VERDICTS}
    for rec in records:
        counts[rec["verdict"]] = counts.get(rec["verdict"], 0) + 1
    report = {"run_digest": run_digest, "inputs": inputs,
              "counts": counts, "records": records}

    outpath = Path(args.report) if args.report else repo / REPORT_RELPATH
    try:
        outpath.parent.mkdir(parents=True, exist_ok=True)
        outpath.write_text(json.dumps(report, indent=1) + "\n")
    except OSError as exc:
        print("OPERATIONAL_ERROR: cannot write report: " + str(exc), file=sys.stderr)
        return 2
    if getattr(args, "format", "json") == "md":
        mdpath = outpath.with_suffix(".md")
        try:
            write_markdown(report, mdpath)
        except OSError as exc:
            print("OPERATIONAL_ERROR: cannot write markdown: " + str(exc), file=sys.stderr)
            return 2
        print("findings=" + str(mdpath))

    lines = [TOOL + " v" + VERSION,
             "repo=" + str(repo), "rev=" + revspec,
             "branch=" + str(branch) + (" (DETACHED)" if detached else ""),
             "commits=" + str(len(inputs["commits"])) + " records=" + str(len(records)),
             "counts: " + " ".join(v + "=" + str(counts[v]) for v in VERDICTS),
             "run_digest=" + run_digest]
    for rec in records:
        if rec["verdict"] != "PASS":
            lines.append(rec["verdict"].ljust(9) + rec["kind"].ljust(24)
                         + rec["source"] + " | " + rec["claim"][:60]
                         + " | " + rec["evidence"][:160])
    lines.append("report=" + str(outpath))
    exit_code = 1 if counts["FAIL"] else 0
    lines.append("exit=" + str(exit_code)
                 + (" (FAIL present)" if exit_code else " (no FAIL)"))
    print("\n".join(lines))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
