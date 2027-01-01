#!/usr/bin/env python3
"""Generate the tracked repo inventory derived from the UNTRACKED note.md.

WHY A GENERATED DERIVATIVE
--------------------------
`note.md` is a scratchpad: 274 lines, no structure, no version history, one copy on this node,
deliberately left untracked. Analyses of it have been written three times (the fold-in plan, the
V3 review, the composition map) and each read a slightly different version, because nothing
records which one was read. That is why "analyse note.md" keeps recurring.

This script produces the durable half: a tracked inventory naming every repo the scratchpad
mentions, carrying forward every verdict already established, and pinning a fingerprint of the
scratchpad it was built from. When the scratchpad changes, the fingerprint stops matching and the
diff becomes a re-run of this script rather than a re-read of the file.

Inputs (all read-only):
  ~/agent-zero/PMOVES.AI/note.md                                       (untracked scratchpad)
  pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_NOTE_V3_REVIEW_2026-12-24.md  (verdicts, upstreams)
  pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_COMPOSITION_MAP_2026-12-24.md (stack mapping)
  pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md (plan coverage)
  .gitmodules                                                          (wired submodules)

Outputs:
  pmoves/docs/PMOVES.AI PLANS/repo_inventory_2026-12-31.json   (machine-readable)
  pmoves/docs/PMOVES.AI PLANS/REPO_INVENTORY_2026-12-31.md      (human-readable)
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit
from pathlib import Path

NOTE = Path.home() / "agent-zero/PMOVES.AI/note.md"
PLANS = Path("pmoves/docs/PMOVES.AI PLANS")
STAMP = "2026-12-31"

# Cluster -> fabric layer. Cluster comes from the repo name (token after Pmoves-/PMOVES-), which
# is far more reliable than keyword matching for this estate, because the naming is deliberate:
# the family prefix says what the repo is FOR.
CLUSTER_LAYER = {
    "crush": "harness/execute",
    "hermes": "harness/execute",
    "opencode": "harness/execute",
    "codex": "harness/execute",
    "kimi": "harness/execute",
    "kilo": "harness/execute",
    "agent-zero": "harness/execute",
    "archon": "harness/execute",
    "baku": "harness/execute",
    "opentui": "harness/execute",
    "antigravitti": "harness/execute",
    # claude is CONTENT (plugin packs, reference harnesses), not a harness family.
    "claude": "skills/content",
    "skill": "skills/content",
    "vllm": "serve",
    "ollama": "serve",
    "deepseek": "serve/model",
    "glm": "serve/model",
    "litellm": "route",
    "anthropic": "route",
    "juicefs": "store",
    "juicesync": "store",
    "juice": "store",
    "creator": "ui/render",
    "cypher": "store",
}

KEYWORD_LAYER = [
    ("store", r"juice|minio|postgres|supabase|redis|neo4j|qdrant|clickhouse"),
    ("route", r"litellm|proxy|gateway|router|anthropic"),
    ("serve", r"vllm|ollama|deepseek|model-|weights|lora|gguf"),
    ("skills/content", r"skill|plugin|prompt|constitution|notes|marketplace"),
    ("ui/render", r"ui|web|dash|render|d3|remotion|player|design"),
    ("infra/CI", r"runner|action|ci-|compose|docker|k8s|terraform|traefik"),
    ("harness/execute", r"agent|crush|hermes|claude|codex|opencode"),
]


def norm(name: str) -> str:
    return re.sub(r"^(Pmoves|PMOVES|pmoves)[-_]", "", name, flags=re.I).lower().replace("_", "-").rstrip(".")


def cluster_of(name: str) -> str:
    n = re.sub(r"^(Pmoves|PMOVES|pmoves)[-_]", "", name, flags=re.I)
    return (re.split(r"[-_]", n)[0].lower() if n else "").rstrip(".")


def layer_of(name: str) -> str:
    c = cluster_of(name)
    if c in CLUSTER_LAYER:
        return CLUSTER_LAYER[c]
    low = name.lower()
    for layer, pat in KEYWORD_LAYER:
        if re.search(pat, low):
            return layer
    return "unclassified"


def fingerprint(path: Path) -> dict:
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    urls = re.findall(r"https?://[^\s)]+", text)
    # CodeQL flagged the previous `"github.com" in u` as incomplete URL substring sanitization: the
    # substring can appear anywhere in a URL (path, query, userinfo), so "https://evil.test/github.com/x"
    # counted as GitHub. Compare the parsed host instead.
    gh = [u for u in urls if (urlsplit(u).hostname or "").lower() in {"github.com", "www.github.com"}]
    return {
        "path": str(path),
        "tracked": False,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "lines": text.count("\n") + 1,
        "urls_total": len(urls),
        "urls_github": len(gh),
        "unique_powerfulmoves_repos": len({m.group(2) for m in (re.match(r"https?://github\.com/([^/]+)/([^/#?]+)", u) for u in gh) if m and m.group(1).upper() == "POWERFULMOVES"}),
    }


def main() -> int:
    if not NOTE.exists():
        print(f"note.md not found at {NOTE}", file=sys.stderr)
        return 1

    fp = fingerprint(NOTE)
    raw = NOTE.read_text(encoding="utf-8", errors="replace")
    repos = sorted(
        {
            m.group(2).removesuffix(".git")
            for m in (re.match(r"https?://github\.com/([^/]+)/([^/#?]+)", u) for u in re.findall(r"https?://[^\s)]+", raw))
            if m and m.group(1).upper() == "POWERFULMOVES"
        }
    )

    # verdicts + upstreams already established by the V3 review
    v3 = (PLANS / "REPO_FOLDIN_NOTE_V3_REVIEW_2026-12-24.md").read_text(encoding="utf-8", errors="replace")
    rows = re.findall(
        r"^\|\s*L\d+\s*`([^`]+)`\s*\|\s*`([^`]*)`\s*\|\s*([0-9/ ]+)\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*\|\s*(.+?)\s*\|\s*$",
        v3, re.M,
    )
    known = {}
    for name, upstream, ab, size, _push, verdict in rows:
        m = re.search(r"\*\*(FOLD|SKIP|REGISTRY[A-Z -]*|ALREADY[A-Z -]*|DECISION)\*\*", verdict)
        known[norm(name)] = {
            "repo": name,
            "upstream": upstream,
            "ahead_behind": " ".join(ab.split()),
            "size_mib": float(size),
            "verdict": m.group(1).strip() if m else "NOTE",
            "verdict_note": re.sub(r"\s+", " ", verdict)[:200],
        }

    plan = (PLANS / "REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md").read_text(encoding="utf-8", errors="replace")
    comp = (PLANS / "REPO_FOLDIN_COMPOSITION_MAP_2026-12-24.md").read_text(encoding="utf-8", errors="replace")
    plan_set = {norm(x) for x in re.findall(r"\b((?:Pmoves|PMOVES|pmoves)-[A-Za-z0-9._-]+)", plan)}
    comp_set = {norm(x) for x in re.findall(r"\b((?:Pmoves|PMOVES|pmoves)-[A-Za-z0-9._-]+)", comp)}
    v3_set = {norm(x) for x in re.findall(r"\b((?:Pmoves|PMOVES|pmoves)-[A-Za-z0-9._-]+)", v3)}

    gm = subprocess.run(
        ["git", "config", "-f", ".gitmodules", "--get-regexp", r"submodule\..*\.path"],
        capture_output=True, text=True,
    ).stdout
    wired = {norm(os.path.basename(l.split()[-1])) for l in gm.splitlines() if l.strip()}

    entries = []
    for r in repos:
        k = norm(r)
        e = {
            "repo": r,
            "cluster": cluster_of(r),
            "layer": layer_of(r),
            "wired_submodule": k in wired,
            "in_research_plan": k in plan_set,
            "in_v3_review": k in v3_set,
            "in_composition_map": k in comp_set,
        }
        if k in known:
            e.update({kk: vv for kk, vv in known[k].items() if kk != "repo"})
        else:
            e["verdict"] = None  # never analysed
        e["covered"] = any(
            (e["in_research_plan"], e["in_v3_review"], e["in_composition_map"], e["wired_submodule"])
        )
        entries.append(e)

    by_layer = collections.Counter(e["layer"] for e in entries)
    by_verdict = collections.Counter(e["verdict"] or "never analysed" for e in entries)
    uncovered = [e for e in entries if not e["covered"]]
    doc = {
        "generated": STAMP,
        "source": fp,
        "totals": {
            "repos": len(entries),
            "wired": sum(e["wired_submodule"] for e in entries),
            "in_research_plan": sum(e["in_research_plan"] for e in entries),
            "in_v3_review": sum(e["in_v3_review"] for e in entries),
            "in_composition_map": sum(e["in_composition_map"] for e in entries),
            "covered_any": sum(e["covered"] for e in entries),
            "never_analysed": sum(1 for e in entries if e["verdict"] is None),
            "uncovered_and_unwired": sum(1 for e in uncovered if not e["wired_submodule"]),
        },
        "by_layer": dict(by_layer),
        "by_verdict": dict(by_verdict),
        "repos": entries,
    }
    out_json = PLANS / f"repo_inventory_{STAMP}.json"
    out_json.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    # ---- human-readable document -------------------------------------------------
    L = []
    A = L.append
    A(f"# Repo inventory — derived from `note.md` ({STAMP})")
    A("")
    A("**Generated** by `pmoves/scripts/gen_repo_inventory.py` · **Machine-readable twin:** "
      f"`{out_json.name}` · **Source is NOT tracked**")
    A("")
    A("---")
    A("")
    A("## Why this file exists")
    A("")
    A("`note.md` is a scratchpad: 274 lines, no headings, no version history, one copy on this node,")
    A("and deliberately left **untracked**. It has been analysed three times — the fold-in plan")
    A("(2026-12-22), the V3 review (2026-12-24) and the composition map (2026-12-24) — and each pass")
    A("read a slightly different version of it, because nothing recorded which one. That is the")
    A("recurrence, and this file is the fix for it: the scratchpad stays a scratchpad, while the")
    A("inventory it implies becomes tracked and diffable.")
    A("")
    A("## Fingerprint of the source it was built from")
    A("")
    A("```")
    A(f"  path     {fp['path']}   (untracked by design)")
    A(f"  sha256   {fp['sha256']}")
    A(f"  bytes    {fp['bytes']}   lines {fp['lines']}")
    A(f"  urls     {fp['urls_total']} total · {fp['urls_github']} GitHub")
    A(f"  repos    {fp['unique_powerfulmoves_repos']} unique POWERFULMOVES")
    A("```")
    A("")
    A("When the scratchpad changes, this fingerprint stops matching. Re-run the generator and diff")
    A("the JSON — that is the whole workflow. No one needs a git history for a file that was never")
    A("meant to have one.")
    A("")
    A("## Totals")
    A("")
    A("| metric | count |")
    A("|---|---|")
    for k, v in doc["totals"].items():
        A(f"| {k.replace('_', ' ')} | {v} |")
    A("")
    A("## By layer")
    A("")
    A("| layer | repos |")
    A("|---|---|")
    for layer, n in by_layer.most_common():
        A(f"| {layer} | {n} |")
    A("")
    A("## By verdict carried forward from the V3 review")
    A("")
    A("| verdict | repos |")
    A("|---|---|")
    for v, n in by_verdict.most_common():
        A(f"| {v} | {n} |")
    A("")
    A("`never analysed` is the honest bucket: the V3 review established verdicts for 65 repos and")
    A("nothing has adjudicated the rest. It is not a task list — the V3 review's own conclusion is that")
    A("most of a cluster is alternatives rather than additions.")
    A("")
    A("## Uncovered and unwired")
    A("")
    A(f"{doc['totals']['uncovered_and_unwired']} repos appear in no analysis and are not submodules.")
    A("Grouped by layer — this is the shortlist any future pass should read first, largest bucket first:")
    A("")
    buckets = collections.defaultdict(list)
    for e in uncovered:
        if not e["wired_submodule"]:
            buckets[e["layer"]].append(e["repo"])
    for layer, names in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        A(f"### {layer} — {len(names)}")
        A("")
        for n in sorted(names):
            A(f"- `{n}`")
        A("")
    A("## Full inventory")
    A("")
    A("Every repo the scratchpad mentions, with what is already known about it. "
      "`—` means no analysis has been done.")
    A("")
    A("| repo | layer | wired | plan | V3 | comp | upstream | a/b | verdict |")
    A("|---|---|---|---|---|---|---|---|---|")
    for e in sorted(entries, key=lambda x: (x["layer"], x["repo"].lower())):
        A(
            f"| `{e['repo']}` | {e['layer']} | {'yes' if e['wired_submodule'] else '—'} "
            f"| {'yes' if e['in_research_plan'] else '—'} | {'yes' if e['in_v3_review'] else '—'} "
            f"| {'yes' if e['in_composition_map'] else '—'} "
            f"| `{e.get('upstream') or '—'}` | {e.get('ahead_behind') or '—'} | {e['verdict'] or '—'} |"
        )
    A("")
    A("## Regenerate")
    A("")
    A("```bash")
    A("python3 pmoves/scripts/gen_repo_inventory.py")
    A("```")
    A("")
    A("The generator is deterministic given the same scratchpad: same fingerprint in, same JSON out.")
    out_md = PLANS / f"REPO_INVENTORY_{STAMP}.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")

    print(f"  {out_json}  ({len(entries)} repos)")
    print(f"  {out_md}  ({len(L)} lines)")
    print(f"  fingerprint {fp['sha256'][:16]}…  urls={fp['urls_total']}  repos={len(entries)}")
    print(f"  never analysed: {doc['totals']['never_analysed']}  ·  uncovered+unwired: {doc['totals']['uncovered_and_unwired']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
