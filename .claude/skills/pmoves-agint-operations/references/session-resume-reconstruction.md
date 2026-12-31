# Reconstructing a compacted session

## Why not the obvious tools

- `session_search()` with no query (browse mode) returned **0 results** on this profile even
  though a 362-message session existed on disk. Do not conclude "no history" from it — check
  the saved directory.
- `session_search(query=...)` works for topic recall across sessions, but a resume needs the
  *shape* of the whole session: every user decision plus where execution stopped. FTS5 gives
  a window around a hit, not the arc.
- `pmoves_cipher_session_recall` is the intended bootstrap (`category=agent_checkpoint`) but
  returns `hasCheckpoint:false` until someone has called `_session_save`. If it comes back
  empty, that is a finding: the last session never saved a checkpoint, and the fix is to save
  one at the end of *this* session.

## Where the transcript lives

```
~/.hermes/sessions/saved/hermes_conversation_<YYYYMMDD>_<HHMMSS>.json
```

Shape:

```json
{"model": "...", "session_id": "20261230_210444_b9e18a",
 "session_start": "2026-12-29T12:32:05", "messages": [ ... ]}
```

`content` may be a string **or** a list of parts (`{"type":"text","text":...}`,
`{"type":"tool_result",...}`). Always flatten both shapes — a naive `m["content"][:2000]`
raises on list content or prints dict reprs.

## What to extract, in order of value

1. **Preserved task lists.** Hermes re-injects
   `[Your active task list was preserved across context compression]` followed by
   `- [ ] N. <task> (pending)` lines into user messages. These survive compaction verbatim
   while surrounding prose is summarised — they are the single best artifact in the file.
   `scripts/resume_last_session.py` prints them first, and `--tasks` prints only them.
2. **All user messages.** They carry approvals, corrections, and scope changes. The dense
   ones (`"1 approved 2 bootstrap needs review 3 approved …"`) encode a numbered decision
   list — mirror that numbering back in your reply.
3. **The tail** (last ~14 messages, assistant + tool). The last tool result shows the last
   real measurement; the last assistant message shows whether a claim was made or verified.
4. **Message 0**, if it is `[CONTEXT COMPACTION — REFERENCE ONLY]`. That block is *history*,
   explicitly not instructions. Treat its "pending asks" as superseded by the latest user
   message; do not "wrap up" work it describes unless asked.

## Then measure — the transcript is intent, not state

Probes, fanned out in one turn:

```bash
git status --porcelain | cat
git branch --show-current
git rev-list --left-right --count origin/main...HEAD
git worktree list
make -C pmoves cipher-identity AGENT=<node>-<harness>
df -h /
docker ps -a --format '{{.Names}}\t{{.Status}}'
gh pr view <n> --json number,state,mergeable,title
```

Cross-check each "CLOSED" item in the transcript against a real signal. On 2026-12-31 the
transcript said "relaunch pending"; the *measurement* (`cipher-identity` → `mode per-agent`,
15 MCP servers) proved the relaunch had already happened. Reporting the stale item as pending
would have wasted the operator's time.

## Reporting shape that works for this operator

```
════ WHERE WE STOPPED ════      last artifacts, register rows, TTLs
════ WHAT IS NOW CLOSED ════    each line a measurement, not a memory
════ STILL OPEN ════            ordered by hazard, not by age
```

Then a single `clarify` with a recommendation. If it times out (common — they run concurrent
sessions), proceed with the recommended option and narrate; do not re-ask.
