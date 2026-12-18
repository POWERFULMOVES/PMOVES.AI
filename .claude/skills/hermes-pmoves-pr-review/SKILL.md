---
name: hermes-pmoves-pr-review
description: "PMOVES.AI Hermes Agent PR review workflow — review, fix, and merge PRs with Hermes-native capabilities."
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes-tags: "github, code-review, pull-requests, pmoves, hermes"
  hermes-related-skills: "github-code-review, github-pr-workflow"
---

# PMOVES Hermes PR Review Workflow

End-to-end PR review for the PMOVES.AI repo, combining the github-code-review
and github-pr-workflow skills with Hermes-specific capabilities (subagent
delegation, MCP tools, persistent memory, CHIT trail signing).

*Adapted from `skills/PMOVES-skills@e43f720` (`skills/github/hermes-pmoves-pr-review/SKILL.md`)
for PMOVES.AI: Phase 6 and the merge-blockers table use the guarded closeout
path, matching `.claude/skills/pmoves-pr-merge/SKILL.md`.*

## Review Ecosystem

Multiple automated reviewers operate on PMOVES.AI PRs. Know who they are:

| Reviewer | What it checks | When |
|----------|---------------|------|
| **Codex** (`chatgpt-codex-connector[bot]`) | Logic, correctness, API usage, edge cases | On PR open + `@codex review` |
| **CodeRabbit** (`coderabbitai[bot]`) | Diff quality, best practices, test coverage | On PR open (slow, ~2 min) |
| **Claude Code** (CI `claude-review`) | Repo-specific conventions, security, patterns | CI pipeline |
| **CI checks** | `python-tests`, `hardening-validation`, `merge-decision`, `submodule-gitlink-gate`, `verify`, `village-gate` | PR push |
| **Hermes Agent** (this skill) | Fleet context, CHIT compliance, cross-PR patterns, NATS/MCP wiring, profile/bootstrap correctness | Manual or delegated |

### Hermes's Unique Value Add

Hermes reviews things the bots can't:
- **Cross-PR patterns**: Has memory of what previous PRs did, catches duplication
- **Fleet bootstrap correctness**: Knows the crush-pmoves / hermes-pmoves pattern
- **CHIT trail compliance**: Can verify signing patterns match fleet conventions
- **MCP wiring**: Understands Docker MCP, Cipher MCP, NATS bridge configs
- **Profile/config consistency**: Knows HERMES_HOME resolution, Windows vs Linux paths
- **Submodule integrity**: Can run `git submodule status` and verify gitlinks
- **Session history**: Can `session_search` for past decisions on similar code

## Workflow

### Phase 1: Gather Context (batch these calls)

```bash
# PR metadata
gh pr view <N> --repo POWERFULMOVES/PMOVES.AI --json title,body,author,headRefName,baseRefName,additions,deletions,changedFiles,mergeable,mergeStateStatus,reviewDecision

# Changed files with line counts
gh api repos/POWERFULMOVES/PMOVES.AI/pulls/<N>/files --jq '.[] | "\(.status) +\(.additions) -\(.deletions) \(.filename)"'

# CI status
gh pr checks <N> --repo POWERFULMOVES/PMOVES.AI

# Existing bot reviews
# --paginate: GitHub returns 30 items per page, so long reviews span pages.
# Print the full comment body; a truncated body can hide the actual ask.
gh api --paginate repos/POWERFULMOVES/PMOVES.AI/pulls/<N>/reviews --jq '.[] | "\(.user.login): [\(.state)]"'
gh api --paginate repos/POWERFULMOVES/PMOVES.AI/pulls/<N>/comments --jq '.[] | "\(.user.login) @ \(.path):\(.line // .original_line)\n\(.body)\n"'
```

### Phase 2: Review the Diff

```bash
# Full diff
gh pr diff <N> --repo POWERFULMOVES/PMOVES.AI

# Or checkout locally for deeper analysis
gh pr checkout <N> --repo POWERFULMOVES/PMOVES.AI
git diff main...HEAD --stat
```

Apply the review checklist (see github-code-review skill):
1. **Correctness** — edge cases, error paths, null handling
2. **Security** — no secrets, input validation, auth checks
3. **PMOVES conventions** — conventional commits, submodule workflow, CHIT signing
4. **Code quality** — naming, DRY, complexity
5. **Testing** — new code paths tested?
6. **Fleet impact** — does this affect other nodes? Profile configs? MCP wiring?

### Phase 3: Cross-Reference

Use Hermes capabilities the bots don't have:
- `session_search` — "Have we seen this pattern before? Was there a decision?"
- `search_files` — "Is this duplicated elsewhere in the repo?"
- Memory — "Did we agree on a convention for this?"

### Phase 4: Fix Issues (if any)

If the review finds fixable issues, fix them directly on the PR branch:

```bash
gh pr checkout <N> --repo POWERFULMOVES/PMOVES.AI
# Apply fixes with patch/write_file
git add <files>
git commit -m "fix(<scope>): address review feedback — <what>"
git push
```

### Phase 5: Submit Review

Post a structured review comment using the template format:

```bash
gh pr comment <N> --repo POWERFULMOVES/PMOVES.AI --body "$(cat <<'EOF'
## Hermes Agent Review

**Verdict: [Approved ✅ | Changes Requested 🔴 | Reviewed 💬]**

### Findings
...

### Cross-References
- Related: #[PR numbers]
- Memory: [relevant convention or decision]

### Fleet Impact
- [Node/profile/MCP implications if any]

---
*Reviewed by Hermes Agent (pmoves-hermes-elder)*
EOF
)"
```

### Phase 6: Merge

Prerequisites (branch protection requires all):
1. All CI checks pass (`merge-decision`, `python-tests`, `hardening-validation`, `verify`, `submodule-gitlink-gate`)
2. 1 approving review, or the guarded closeout admin bypass for the expected author
3. No unresolved review threads

**For `POWERFULMOVES/PMOVES.AI`, the guarded closeout target is the only merge
route.** Generic `gh pr merge`, the admin REST `/merge` call, GitHub App
auto-merge and the generic Hermes/GitHub PR workflows are NOT used here — they
skip head pinning and the full-check audit. Those generic routes remain valid
for other repos and forks only. Do not land a PMOVES.AI PR with them.

The guarded preflight (`make -C pmoves pr-closeout-*`) rejects drafts, the
wrong base, `CHANGES_REQUESTED` and unresolved threads, pins the head sha, and
audits every Actions check. Full reference:
`pmoves/docs/operations/MERGE_MECHANICS.md` and
`.claude/skills/pmoves-pr-merge/SKILL.md`.

```bash
N=<N>
HEAD=$(gh pr view "$N" --repo POWERFULMOVES/PMOVES.AI --json headRefOid --jq .headRefOid)

AUTHOR=$(gh pr view "$N" --repo POWERFULMOVES/PMOVES.AI --json author --jq .author.login)

# Audit first — fail-closed; safe any time.
audit() {
  if [ "$AUTHOR" = "POWERFULMOVES" ]; then
    # Owner-authored PR with no approving review yet: the restricted review
    # bypass. The local audit checks only the PR author; it does NOT verify
    # who is running it. Confirm the operator yourself before using it:
    #   gh api user --jq .login   # must print POWERFULMOVES
    ADMIN_REVIEW_BYPASS=1 PR_ADMIN_AUTHOR=POWERFULMOVES \
      make -C pmoves pr-closeout-audit PR="$N" EXPECTED_HEAD="$HEAD"
  else
    # Any other author: normal audit, no bypass. A bypass request for a
    # non-owner author is itself a blocker, so an approving review is required.
    make -C pmoves pr-closeout-audit PR="$N" EXPECTED_HEAD="$HEAD"
  fi
}
audit

# If BEHIND (strict mode): update the branch, re-read the head, then review
# the new commits before trusting it -- the merge pins whatever head you pass.
gh pr update-branch "$N" --repo POWERFULMOVES/PMOVES.AI
HEAD=$(gh pr view "$N" --repo POWERFULMOVES/PMOVES.AI --json headRefOid --jq .headRefOid)
gh api "repos/POWERFULMOVES/PMOVES.AI/compare/<reviewed-sha>...$HEAD" \
  --jq '.commits[] | .sha[0:8] + " " + (.commit.message | split("\n")[0])'   # expect only the base-branch merge
audit

# Strict PR monitor for this PR only, then merge through the guarded closeout
# target. The && stops the merge if the strict monitor fails.
PR_MONITOR_REPO=POWERFULMOVES/PMOVES.AI \
  make -C pmoves pr-monitor-strict ARGS="--pr=$N" && \
make -C pmoves pr-closeout-merge PR="$N" EXPECTED_HEAD="$HEAD" \
  CONFIRM="MERGE #$N @ $HEAD"

# Confirm
gh pr view "$N" --repo POWERFULMOVES/PMOVES.AI --json state --jq .state   # expect MERGED
```

## Common Merge Blockers

| Blocker | Cause | Fix |
|---------|-------|-----|
| `DIRTY` | Merge conflict with main | `git merge origin/main`, resolve as union, push |
| `BLOCKED` | Missing review, failing CI, or unresolved threads | Resolve threads (`/pr-trim`); fix CI or waive advisory failures explicitly with `ALLOW_ADVISORY_FAILURE`; merge only through `pr-closeout-merge` once the audit passes |
| `BEHIND` | Main moved ahead (strict mode) | `gh pr update-branch <N>`, re-read `headRefOid`, re-audit |
| `submodule-gitlink-gate` fail | Submodule pointer mismatch | Run `git submodule update --init`, verify pointers |

## Hermes-Native Review Capabilities

### Delegate Deep Analysis

For large PRs, spawn a subagent to review specific files:

```
delegate_task(
  goal="Review src/auth/ changes in PR #N for security issues",
  context="PR #N adds JWT auth. Focus on token validation and injection risks. The diff is at: gh pr diff N"
)
```

### MCP-Powered Verification

Use Docker MCP and Cipher MCP tools to verify claims in the PR:
- Check if referenced Docker images exist
- Query Neo4j/Cipher for related context
- Verify Hostinger VPS configs

### Session History Integration

Before reviewing, check if similar work was done before:

```
session_search(query="auth JWT token PR", limit=3)
```

This catches patterns like "we already tried this approach and reverted it" that bots miss.

## PMOVES-Specific Review Rules

1. **Secrets**: Flag real credentials committed by accident. Never require filling tracked `YOUR_*_TOKEN_HERE` placeholders — they are intentional examples, and live values come from the secrets funnel / env tier files, not from commits
2. **Submodule pointers**: Verify `.gitmodules` branch matches actual submodule branch
3. **CHIT signing**: New scripts should resolve CHIT passphrase from secrets funnel
4. **Docker context**: Scripts using Docker should handle `DOCKER_HOST` on Windows
5. **HERMES_HOME**: Scripts must handle the profile-dir vs base-dir ambiguity
6. **Make targets**: New scripts should have a corresponding `make` target in `mcp-toolkit.mk`
7. **Conventional commits**: `feat(scope):`, `fix(scope):`, `docs(scope):` — no exceptions
8. **Cross-fleet**: Consider impact on other nodes (Spark, 5090, z890, B850, KVMs)
