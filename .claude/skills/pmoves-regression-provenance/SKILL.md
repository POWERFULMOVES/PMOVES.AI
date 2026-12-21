---
name: pmoves-regression-provenance
description: Root-cause a red check before anyone calls it "pre-existing" or "unrelated" - exact error, the PR that introduced the failing line and its purpose, a one-variable A/B (code vs host vs env), then a verdict class and disposition. Use in Three-Body review (pmoves-pair-review, pr-closeout-audit) whenever a failure is about to be waived, or when the operator asks "it worked before - what broke?". Feeds the finding into the FlOO$ review sweep.
disable-model-invocation: false
user-invocable: true
---

# pmoves-regression-provenance

"Fails the same without my change" proves only that **this** diff did not cause
it. It does not say what did, and a failure nobody explains becomes a permanent
waiver. This skill turns "pre-existing" from a dismissal into a finding.

Originated 2026-12-07 on #3549. Seven `test_cipher_service_key_check` tests
failed identically with and without the diff, and the review was about to move
on. The operator's question ("it worked before, what broke?") found the real
cause in four steps: Volta's default node became 22.22.2, which asserts a secure
RNG at startup. On Windows that needs `SYSTEMROOT`, and the PATH-only env from
#3433 (written to emulate a Linux container) drops it. That was host drift
meeting a test-env assumption, with no code regression and no production impact.

## When to invoke

- A check is red and the draft says "pre-existing", "flaky", "unrelated" or
  "fails on main too".
- `ALLOW_ADVISORY_FAILURE` is about to be used on a `pr-closeout-merge`.
- The operator (Three-Body Control) asks "it worked before, what broke?".
- The same test passes in CI and fails on one node, or the reverse.

**Do NOT invoke** for a failure the diff obviously caused (fix it), or a CI
infrastructure signature (startup_failure, disk, cancel); use `ci-expedition`.

## The four steps (stop only when the cause is actually settled)

### 1. The exact error, not the summary line

```bash
python -m pytest -q "<file>::<one failing test>" 2>&1 | tail -40
```

Read what failed and **where**. Check whether the test body ran at all: an
assert inside the test is not the same as a child process that aborted before
the test's code ran (exit 134 / a native stack trace / `ImportError`).

### 2. Provenance of the failing line: which PR, what purpose

```bash
git log --format="%h %ad %an | %s" --date=short -S'<exact failing line>' -- <file>
gh api "repos/POWERFULMOVES/PMOVES.AI/commits/$(git rev-parse <sha>)/pulls" \
  --jq '.[]|"PR #\(.number) merged=\(.merged_at) | \(.title)"'
git show <sha> --format=%B --stat | head -30     # the stated purpose
```

Write down the **intent**. A fix that defeats the line's purpose is not a fix.
#3433's stripped env existed to prove no host value leaks into the in-container
script, so the repair has to keep that property.

Also: `git log -3 --date=short -- <file>` for the test file **and every file it
executes or asserts against** (the module under test, fixtures, compose/config
files). An unchanged test file is a clue, not a verdict: a changed dependency or
configuration can still break it. For example, `test_cipher_service_key_check.py`
imports `pmoves/tools/cipher_service_key_check.py` and asserts against the
Compose files, so a change in any of those can fail an unchanged test. Before
concluding the cause is outside the code, inspect the executed dependencies or
compare the complete last-passing revision.

**Search for precedent before designing a fix.** Grep the repo (and the
submodule's fork and upstream) for the symptom and its likely variable. In the
originating case, `grep -rn SystemRoot pmoves/tests` found the same class of
failure already bisected and fixed in #3445 (`test_secrets_bundle_map_gap.py`:
pass `SystemRoot` alone, keep the env minimised) and documented in
`test_runbook_drift_root.py`. The right fix was to apply that precedent, not
invent a new one. Check both kinds of docs as well: the repo's own docs and the
submodule's dossier, since the submodule's docs can be newer than the pin.

### 3. A/B one variable at a time

Hold the code fixed and vary one thing per row. Run it **the way the test runs
it** (same launcher, same env construction): Git Bash `env -i` and Python
`subprocess(env=...)` gave different answers in the originating case.

| Vary | How |
|---|---|
| code | `git stash` / the parent commit, same host |
| tool version | every installed binary on PATH (`which -a`, `volta list`, `uv python list`) |
| env | the test's env, then that env plus one variable, then the full env |
| host | the same commit in CI (Linux) vs this node |

The row that flips the result is the cause. Record the table; it is the evidence.

**Known env trap on SPARK (measured 2026-12-21, funnel-pr-rebase lane):** the
session env carries `PMOVES_REPO_ROOT=/home/powerfulmoves/agent-zero/PMOVES.AI`
— the MAIN checkout. Repo-root-honouring tests and tools
(`pmoves/tools/install_tools.py`, `pmoves/tools/tests/test_pmoves_launcher_generator.py`,
`pmoves/tools/tests/test_claude_pmoves_launch.py`, anything reading
`PMOVES_REPO_ROOT` or deriving repo root from env) silently measure the wrong
repo when run from a git worktree. This produced two false test failures before
being caught. The A/B row that catches it is the env row: run the failing test
once with `PMOVES_REPO_ROOT=<worktree-root>`. VS Code already re-pins it to
`${workspaceFolder}` (`.vscode/settings.json` terminal env,
`.vscode/tasks.json` `options.env`).

### 4. Verdict class and disposition

| Class | Meaning | Disposition |
|---|---|---|
| code regression | a merged change broke it | issue + fix PR, link the introducing PR |
| host drift | node tool/OS/version changed | fix the node or make the test portable; note it in the node's sitrep |
| test-env assumption | the test encodes one platform's facts | portable fix that **keeps the line's purpose** (step 2) |
| real flake | non-deterministic, reproduced with evidence | issue with repro rate; only then waive |
| production impact? | answer separately, always | does the shipped code path hit the same condition? |

Only after a class is assigned may the check be waived on the PR at hand, and the
waiver names the class and the follow-up (issue or PR number), not "pre-existing".

## Output

1. A short finding in the review, or as a PR comment: error, introducing PR and
   purpose, A/B table, class, production impact, follow-up.
2. The follow-up (an issue, or a separate small PR). Do not fold an unrelated fix
   into the PR under review.
3. Into the FlOO$ trail: run `/chit:review-sweep` so the learning is encoded with
   the other review findings, and sign with `pmoves-chit-sign`.

## Anti-patterns

- "Same failures on main, so not mine" as the end of the analysis.
- Treating an unchanged test file as proof the cause is outside the code — check its executed dependencies and configuration first.
- A/B in a different launcher than the test uses.
- A fix that removes the test's isolation to make it pass. Read the intent first.
- Waiving with `ALLOW_ADVISORY_FAILURE` and no named class or follow-up.

## Related

- `pmoves-pair-review`: Three-Body review; this is its "red check" sub-step
- `pmoves-pr-merge`: the closeout audit whose waivers this skill justifies
- `ci-expedition`: CI-infrastructure failure signatures
- `/chit:review-sweep`: FlOO$ review-findings pipeline
