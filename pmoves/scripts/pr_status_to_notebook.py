#!/usr/bin/env python3
"""
Post a PMOVES pull-request status note into Open Notebook.

Reads the open PRs of a GitHub repository (default POWERFULMOVES/PMOVES.AI),
sorts each one into a merge-readiness group, and writes the result as one
dated text source in an Open Notebook notebook. The default notebook is the
DARKXSIDES room's own notebook workspace (``notebook.workspace_ref`` in
``pmoves/config/rooms/darkxsides.room.json``), so the note lands where the
room's publish-gate notebook panel points.

Groups, in order:
  ready to merge     no conflict, up to date with main, every required check passed
  waiting on checks  a check still queued or running, or a required check
                     that has not reported yet
  checks failing     a required check failed, was cancelled or timed out
  conflicts          GitHub reports a merge conflict with the base branch
  behind main        mergeable, but the branch must be updated first
  drafts             draft PRs, whatever their state
  still computing    GitHub has not finished computing mergeability

Required checks come from the base branch's rules. A failing check that the
rules do not require (an advisory reviewer bot, say) is listed beside the PR
but does not hold it out of "ready". "Ready" does not count unresolved review
threads (the REST API does not expose them) or approvals; the note says so.

The note also lists old PRs that are set to close once the PR replacing them
merges. Pairs come from ``pmoves/config/notebook/pr_close_after.json`` and from
"Supersedes #N" lines in open PR descriptions. Pairs whose old PR is no longer
open are dropped.

Auth:
  GitHub   GITHUB_TOKEN or GH_TOKEN, else ``gh auth token``.
  Notebook OPEN_NOTEBOOK_API_TOKEN (bearer), OPEN_NOTEBOOK_API_URL.

Use ``--dry-run`` to print the note without posting. ``--html-out PATH``
also writes a self-contained HTML copy (no scripts, no forms) for surfaces
that can only iframe a static page.

Run through the Make road: ``make -C pmoves notebook-pr-status [ARGS=...]``.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import requests

HERE = Path(__file__).resolve().parent
PMOVES_DIR = HERE.parent
DEFAULT_ROOM_MANIFEST = PMOVES_DIR / "config" / "rooms" / "darkxsides.room.json"
DEFAULT_CLOSE_AFTER = PMOVES_DIR / "config" / "notebook" / "pr_close_after.json"
DEFAULT_REPO = os.environ.get("PR_STATUS_REPO", "POWERFULMOVES/PMOVES.AI")
DEFAULT_NOTEBOOK_API = os.environ.get("OPEN_NOTEBOOK_API_URL", "http://localhost:5055")
GITHUB_API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")

GROUPS: Tuple[Tuple[str, str], ...] = (
    ("ready", "Ready to merge"),
    ("pending", "Waiting on checks"),
    ("failing", "Checks failing"),
    ("conflict", "Conflicts with main"),
    ("behind", "Behind main"),
    ("draft", "Drafts"),
    ("unknown", "GitHub still computing"),
)

FAILED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "action_required", "startup_failure"}
SUPERSEDES_RE = re.compile(r"\bsupersed(?:es|ing)\s+(?:PR\s+)?#(\d+)", re.IGNORECASE)


@dataclass
class PullStatus:
    number: int
    title: str
    url: str
    group: str
    head_ref: str = ""
    failing: List[str] = field(default_factory=list)
    advisory: List[str] = field(default_factory=list)
    pending: int = 0


@dataclass
class ClosePair:
    old: int
    replacement: int
    replacement_state: str  # "open" or "merged" or "closed"


# --------------------------------------------------------------------------- GitHub


def github_token() -> Optional[str]:
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    token = out.stdout.strip()
    return token or None


class GitHub:
    def __init__(self, repo: str, token: Optional[str], session: Optional[requests.Session] = None):
        self.repo = repo
        self.session = session or requests.Session()
        self.session.headers.update(
            {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        )
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"

    def _get(self, path: str, params: Optional[Dict[str, object]] = None,
             _retry: int = 0) -> object:
        resp = self.session.get(f"{GITHUB_API}{path}", params=params, timeout=30)
        if resp.status_code == 429 and _retry < 2:
            # Secondary rate limit: honor Retry-After (seconds), capped at 30.
            # Bounded like every other retry loop here: 3 attempts total.
            wait = min(float(resp.headers.get("Retry-After") or 2 ** _retry), 30.0)
            time.sleep(wait)
            return self._get(path, params=params, _retry=_retry + 1)
        if resp.status_code >= 300:
            raise RuntimeError(f"GitHub GET {path} failed: {resp.status_code} {resp.text[:200]}")
        return resp.json()

    def _paged(self, path: str, key: Optional[str] = None) -> Iterable[dict]:
        # Explicit page numbers: a list endpoint returns fewer than per_page
        # items only on its last page.
        page = 1
        while True:
            data = self._get(path, {"per_page": 100, "page": page})
            items = data.get(key, []) if key else data  # type: ignore[union-attr]
            for item in items:  # type: ignore[union-attr]
                yield item
            if len(items) < 100:  # type: ignore[arg-type]
                return
            page += 1

    def open_pulls(self) -> List[dict]:
        return list(self._paged(f"/repos/{self.repo}/pulls?state=open"))

    def pull(self, number: int) -> dict:
        return self._get(f"/repos/{self.repo}/pulls/{number}")  # type: ignore[return-value]

    def check_runs(self, sha: str) -> List[dict]:
        return list(self._paged(f"/repos/{self.repo}/commits/{sha}/check-runs", key="check_runs"))

    def commit_statuses(self, sha: str) -> List[dict]:
        """Legacy commit statuses, shaped like check runs (name/status/conclusion)."""
        data = self._get(f"/repos/{self.repo}/commits/{sha}/status", {"per_page": 100})
        out = []
        for st in data.get("statuses", []):  # type: ignore[union-attr]
            state = st.get("state")
            out.append({
                "name": st.get("context", "?"),
                "status": "completed" if state in {"success", "failure", "error"} else "queued",
                "conclusion": {"success": "success", "failure": "failure",
                               "error": "failure"}.get(state),
                "id": st.get("id", 0),
            })
        return out

    def required_checks(self, branch: str) -> Optional[set]:
        """Check names the branch rules require, or None when they can't be read."""
        try:
            rules = self._get(f"/repos/{self.repo}/rules/branches/{branch}")
        except RuntimeError:
            return None
        names = set()
        for rule in rules:  # type: ignore[union-attr]
            if rule.get("type") != "required_status_checks":
                continue
            for check in (rule.get("parameters") or {}).get("required_status_checks", []):
                if check.get("context"):
                    names.add(check["context"])
        return names


def latest_runs(runs: Sequence[dict]) -> List[dict]:
    """Keep the newest run of each check name, so a passing re-run hides an old failure."""
    newest: Dict[str, dict] = {}
    for run in runs:
        name = run.get("name", "?")
        if name not in newest or int(run.get("id", 0)) > int(newest[name].get("id", 0)):
            newest[name] = run
    return list(newest.values())


def classify(detail: dict, runs: Sequence[dict], required: Optional[set] = None) -> PullStatus:
    """Sort one PR into a group from its detail record and its head check runs.

    ``required`` is the set of check names the base branch requires. A failure
    in any other check is advisory: it is listed but does not stop "ready".
    When ``required`` is None every check counts as required.
    """
    runs = latest_runs(runs)
    failed = sorted(
        {r.get("name", "?") for r in runs if (r.get("conclusion") or "") in FAILED_CONCLUSIONS}
    )
    blocking = [n for n in failed if required is None or n in required]
    advisory = [n for n in failed if n not in blocking]
    pending = sum(1 for r in runs if r.get("status") != "completed")
    # A required check that has not reported at all has not passed: count it
    # as pending, so "blocked" never reads as ready before required CI runs.
    reported = {r.get("name") for r in runs}
    missing = sorted((required or set()) - reported)
    pending += len(missing)
    state = (detail.get("mergeable_state") or "unknown").lower()

    if detail.get("draft"):
        group = "draft"
    elif state == "dirty":
        group = "conflict"
    elif state == "behind":
        group = "behind"
    elif blocking:
        group = "failing"
    elif pending:
        group = "pending"
    elif state in {"clean", "blocked", "has_hooks", "unstable"}:
        # blocked = waiting on an approval or review rule only; the owner
        # admin-merges, so it counts as ready once required checks are green.
        group = "ready"
    else:
        group = "unknown"

    return PullStatus(
        number=int(detail["number"]),
        title=str(detail.get("title", "")),
        url=str(detail.get("html_url", "")),
        group=group,
        head_ref=str((detail.get("head") or {}).get("ref", "")),
        failing=blocking,
        advisory=advisory,
        pending=pending,
    )


def collect_status(gh: GitHub, base: str = "main", wait: float = 3.0,
                   retries: int = 2) -> Tuple[List[PullStatus], Dict[int, dict]]:
    """Fetch every open PR's detail and checks.

    GitHub computes mergeability lazily: the first read of a PR can return
    ``mergeable: null``. PRs still unknown after the first pass are read
    again after ``wait`` seconds, up to ``retries`` more passes.
    """
    required = gh.required_checks(base)
    details: Dict[int, dict] = {}
    for summary in gh.open_pulls():
        number = int(summary["number"])
        details[number] = gh.pull(number)
    for _ in range(retries):
        unknown = [n for n, d in details.items() if d.get("mergeable") is None and not d.get("draft")]
        if not unknown:
            break
        time.sleep(wait)
        for number in unknown:
            details[number] = gh.pull(number)

    statuses: List[PullStatus] = []
    for number, detail in details.items():
        sha = (detail.get("head") or {}).get("sha", "")
        runs = (gh.check_runs(sha) + gh.commit_statuses(sha)) if sha else []
        statuses.append(classify(detail, runs, required))
    statuses.sort(key=lambda s: s.number)
    return statuses, details


# --------------------------------------------------------------------------- close-after pairs


def load_close_after(path: Optional[Path]) -> List[Tuple[int, int]]:
    """Return (old, replacement) pairs from the config file, if it exists."""
    if not path or not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    pairs: List[Tuple[int, int]] = []
    for row in data.get("pairs", []):
        replacement = int(row["replacement"])
        for old in row.get("closes", []):
            pairs.append((int(old), replacement))
    return pairs


def supersedes_pairs(details: Dict[int, dict]) -> List[Tuple[int, int]]:
    pairs: List[Tuple[int, int]] = []
    for number, detail in details.items():
        for match in SUPERSEDES_RE.finditer(detail.get("body") or ""):
            old = int(match.group(1))
            if old != number:
                pairs.append((old, number))
    return pairs


def resolve_pairs(
    pairs: Iterable[Tuple[int, int]],
    open_numbers: Iterable[int],
    lookup: Callable[[int], dict],
) -> List[ClosePair]:
    """Keep pairs whose old PR is still open, and record the replacement's state."""
    open_set = set(open_numbers)
    seen = set()
    out: List[ClosePair] = []
    for old, replacement in pairs:
        if (old, replacement) in seen or old not in open_set:
            continue
        seen.add((old, replacement))
        if replacement in open_set:
            state = "open"
        else:
            detail = lookup(replacement)
            state = "merged" if detail.get("merged_at") else "closed"
        out.append(ClosePair(old=old, replacement=replacement, replacement_state=state))
    out.sort(key=lambda p: (p.replacement, p.old))
    return out


# --------------------------------------------------------------------------- rendering


def _grouped(statuses: Sequence[PullStatus]) -> Dict[str, List[PullStatus]]:
    grouped: Dict[str, List[PullStatus]] = {key: [] for key, _ in GROUPS}
    for status in statuses:
        grouped.setdefault(status.group, []).append(status)
    return grouped


def _detail_suffix(status: PullStatus) -> str:
    if status.group == "failing" and status.failing:
        shown = ", ".join(status.failing[:3])
        more = len(status.failing) - 3
        return f" (failing: {shown}{f' and {more} more' if more > 0 else ''})"
    if status.group == "pending" and status.pending:
        return f" ({status.pending} checks still running or not yet reported)"
    if status.group == "ready" and status.advisory:
        return f" (advisory check failing: {', '.join(status.advisory[:3])})"
    return ""


def _pair_line(pair: ClosePair) -> str:
    if pair.replacement_state == "merged":
        return f"#{pair.old} can close now: #{pair.replacement} has merged."
    if pair.replacement_state == "closed":
        return f"#{pair.old} waits on #{pair.replacement}, which was closed without merging."
    return f"#{pair.old} closes once #{pair.replacement} merges."


def render_markdown(
    repo: str, statuses: Sequence[PullStatus], pairs: Sequence[ClosePair], now: _dt.datetime
) -> str:
    grouped = _grouped(statuses)
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# PMOVES PR status, {stamp}",
        "",
        f"{len(statuses)} open pull requests in {repo}.",
        "",
        "| Group | PRs |",
        "|---|---|",
    ]
    for key, label in GROUPS:
        lines.append(f"| {label} | {len(grouped.get(key, []))} |")
    for key, label in GROUPS:
        items = grouped.get(key, [])
        if not items:
            continue
        lines += ["", f"## {label} ({len(items)})", ""]
        for status in items:
            lines.append(f"- [#{status.number}]({status.url}) {status.title}{_detail_suffix(status)}")
    if pairs:
        lines += ["", f"## Close after the replacement merges ({len(pairs)})", ""]
        lines += [f"- {_pair_line(pair)}" for pair in pairs]
    lines += [
        "",
        "Ready means no conflict, up to date with main and every required check passed."
        " Advisory checks, unresolved review threads and approvals are not counted.",
    ]
    return "\n".join(lines) + "\n"


def render_html(title: str, statuses: Sequence[PullStatus], pairs: Sequence[ClosePair],
                repo: str, now: _dt.datetime) -> str:
    """Self-contained page: no scripts, no forms, links open in a new tab."""
    grouped = _grouped(statuses)
    esc = html.escape
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>{esc(title)}</title>",
        "<style>body{font-family:system-ui,sans-serif;margin:16px;color:#1f2937}"
        "h1{font-size:18px}h2{font-size:15px;margin-top:18px}li{margin:3px 0}"
        "a{color:#7C1FA2}small{color:#6b7280}</style></head><body>",
        f"<h1>{esc(title)}</h1>",
        f"<p>{len(statuses)} open pull requests in {esc(repo)}.</p>",
    ]
    for key, label in GROUPS:
        items = grouped.get(key, [])
        if not items:
            continue
        parts.append(f"<h2>{esc(label)} ({len(items)})</h2><ul>")
        for status in items:
            parts.append(
                f'<li><a href="{esc(status.url)}" target="_blank" rel="noopener">'
                f"#{status.number}</a> {esc(status.title)}{esc(_detail_suffix(status))}</li>"
            )
        parts.append("</ul>")
    if pairs:
        parts.append(f"<h2>Close after the replacement merges ({len(pairs)})</h2><ul>")
        parts += [f"<li>{esc(_pair_line(pair))}</li>" for pair in pairs]
        parts.append("</ul>")
    parts.append(
        f"<p><small>Updated {esc(now.strftime('%Y-%m-%d %H:%M UTC'))}. Ready means no conflict,"
        " up to date with main and every required check passed. Advisory checks, unresolved"
        " review threads and approvals are not counted.</small></p></body></html>"
    )
    return "\n".join(parts) + "\n"


# --------------------------------------------------------------------------- notebook


def default_notebook_name(manifest: Path = DEFAULT_ROOM_MANIFEST) -> Optional[str]:
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return (data.get("notebook") or {}).get("workspace_ref")


def find_notebook_id(api_base: str, token: str, name: str, session=requests) -> Optional[str]:
    wanted = name.strip().lower()
    resp = None  # type: Optional[requests.Response]
    for attempt in range(3):
        resp = session.get(
            f"{api_base.rstrip('/')}/api/notebooks",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=30,
        )
        if resp.status_code in {429, 502, 503, 504} and attempt < 2:
            time.sleep(1.5 * (2 ** attempt))
            continue
        break
    if resp.status_code >= 300:
        raise RuntimeError(f"Notebook list failed: {resp.status_code} {resp.text[:200]}")
    for notebook in resp.json():
        if str(notebook.get("name", "")).strip().lower() == wanted:
            return str(notebook.get("id"))
    return None


def post_note(api_base: str, token: str, notebook_id: str, title: str, content: str,
              embed: bool) -> Optional[str]:
    sys.path.insert(0, str(HERE))
    from notebook_ingest_utils import NotebookClient, NotebookSource  # noqa: E402

    client = NotebookClient(api_base, token)
    source = NotebookSource(
        title=title,
        source_type="text",
        notebooks=[notebook_id],
        content=content,
        embed=embed,
        async_processing=True,
    )
    for attempt in range(3):
        try:
            return client.create_source(source)
        except Exception as exc:  # noqa: BLE001 - retried only when transient
            # NotebookAPIError carries status_code; also accept a bare .response.
            status = getattr(exc, "status_code", None)
            if status is None:
                status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in {429, 502, 503, 504} and attempt < 2:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise


# --------------------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", default=DEFAULT_REPO, help="owner/name (default %(default)s)")
    parser.add_argument("--api-url", default=DEFAULT_NOTEBOOK_API, help="Open Notebook API base URL")
    parser.add_argument("--token", default=os.environ.get("OPEN_NOTEBOOK_API_TOKEN"),
                        help="Open Notebook bearer token (default: OPEN_NOTEBOOK_API_TOKEN)")
    parser.add_argument("--notebook-id", default=os.environ.get("PR_STATUS_NOTEBOOK_ID"),
                        help="Notebook id; default looks the notebook up by --notebook-name")
    parser.add_argument("--notebook-name",
                        default=os.environ.get("PR_STATUS_NOTEBOOK_NAME") or default_notebook_name(),
                        help="Notebook name to look up (default: the DARKXSIDES room's workspace_ref)")
    parser.add_argument("--close-after", type=Path, default=DEFAULT_CLOSE_AFTER,
                        help="JSON file of replacement -> old PR pairs (default %(default)s)")
    parser.add_argument("--no-embed", action="store_true", help="Do not embed the note for search")
    parser.add_argument("--html-out", type=Path, help="Also write a static HTML copy here")
    parser.add_argument("--dry-run", action="store_true", help="Print the note; post nothing")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    now = _dt.datetime.now(_dt.timezone.utc)

    gh = GitHub(args.repo, github_token())
    statuses, details = collect_status(gh)
    pairs = load_close_after(args.close_after) + supersedes_pairs(details)
    resolved = resolve_pairs(pairs, details.keys(), gh.pull)

    title = f"PMOVES PR status, {now.strftime('%Y-%m-%d %H:%M UTC')}"
    content = render_markdown(args.repo, statuses, resolved, now)

    if args.html_out:
        args.html_out.parent.mkdir(parents=True, exist_ok=True)
        args.html_out.write_text(render_html(title, statuses, resolved, args.repo, now),
                                 encoding="utf-8")
        print(f"wrote {args.html_out}")

    if args.dry_run:
        print(content)
        return 0

    if not args.token:
        sys.stderr.write("ERROR: OPEN_NOTEBOOK_API_TOKEN must be set via env or --token.\n")
        return 2
    notebook_id = args.notebook_id
    if not notebook_id:
        if not args.notebook_name:
            sys.stderr.write("ERROR: set PR_STATUS_NOTEBOOK_ID or --notebook-name.\n")
            return 2
        notebook_id = find_notebook_id(args.api_url, args.token, args.notebook_name)
        if not notebook_id:
            sys.stderr.write(f"ERROR: no Open Notebook notebook named {args.notebook_name!r}.\n")
            return 2

    source_id = post_note(args.api_url, args.token, notebook_id, title, content,
                          embed=not args.no_embed)
    counts = {key: sum(1 for s in statuses if s.group == key) for key, _ in GROUPS}
    print(f"posted '{title}' to notebook {notebook_id} (source {source_id}): "
          + ", ".join(f"{label.lower()} {counts[key]}" for key, label in GROUPS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
