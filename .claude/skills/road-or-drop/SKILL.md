---
name: road-or-drop
description: Use BEFORE running a shell command, check or test in PMOVES when you cannot name the sanctioned road for it (a make target, a committed tool, a Known Road) — drop the improvisation and take the road instead. Use AFTER any check you ran turns out to be void (a reused variable, a wrong path, a script edited while it was running, a filter that matched the wrong thing, a usage error read as a pass) — say so out loud, then redo it. Fail loud at squirt-gun scale. Use in any harness where the damage-control hooks are not hooked.
disable-model-invocation: false
user-invocable: true
---

# road-or-drop — name the road, or drop the command

`known-roads` answers what the damage-control guard protects and which road
is sanctioned. This skill is the half the guard cannot do for you: it only
fires where the guard is **not hooked**. In OpenCode (and any harness whose
native permission surface is not yet wired) nothing refuses a raw `docker`,
nothing catches a hand-rolled secret hand-off, and nothing notices that the
check you just ran never actually ran.

## Where this comes from

One session, 2026-12-17 (PMOVES-SPARK-OPENCODE, lane `feat/register-spark-opencode-identity`),
in a harness with the guard unhooked. Every line below was a real slip, and
each one **read like a result** until someone looked:

- A loop variable holding a script path was reused for a timestamp, so the
  launcher under test was never started — exit `127` was reported as the
  launcher's.
- A test path was guessed (`deploy/provision/tests/<x>.sh` handed to pytest);
  pytest exited `4` and "no tests ran". Exit 4 is a usage error, not a pass.
- A test script was edited while it was still executing; bash resumed at a
  stale offset and reported a syntax error on a line that was fine.
- A GraphQL field name was wrong, so three replies did not post — while the
  three thread *resolves* beside them did.
- `grep health` matched every container's `(healthy)` status; the list said
  nothing about the service being asked about.
- A mutable-copy mutation check ran from a temp dir, so every case failed for
  the wrong reason and the timeout path was never exercised.

None of these is exotic. They are what a model does when it types a command
it cannot name the road for, and then trusts the exit line.

## The rule

**Before.** If you cannot name the road — the `make -C pmoves <target>`, the
committed tool, the documented procedure — **drop the command.** Do not
rebuild a recipe inline around a missing file, an absent env var, or a
refusal. The refusal is information; the inline rebuild is how a secret ends
up in argv and how a second copy of a script starts to drift.

**After.** A check that did not run is not a result. A check that ran against
the wrong thing is not a result. When you find you have made one of these,
say so in the same breath as the finding it touched, then redo it — do not
bury it under the result that happened to survive.

## Ask first

Guessing is what the slips above have in common, and the repo already holds
the answer to "where is it / what is it called". Ask before typing:

- **The catalog and the registry.** `.claude/CATALOG.md` for ports, URLs and
  health paths; `pmoves/config/agent_registry.yaml` and PMOVES-registry for
  what exists. `make -C pmoves cipher-identity` answered a question in one
  call after two guessed paths had returned 404.
- **The tool's own definition.** A route list lives in the file that defines
  the routes. Read it; do not reconstruct it from memory of a similar API.
- **Known Roads.** `python .claude/skills/known-roads/roads.py` derives what
  is protected and which road is open. Ask it before tripping the guard.

**Load the dice before a one-shot generation.** Anything generated once — an
image, a clip, a voice take — is reproducible and attributable only through
its seed and parameters. Take them from the tool's own options and record
them first. Never hand-roll the call and reconstruct the dice afterwards.

## Before you press enter

1. **Name the road.** One sentence: which target or tool, and where it is
   committed. If the sentence needs the word "just", stop.
2. **One variable, one meaning.** Never reuse a loop or path variable for a
   time, a count, or a temp name.
3. **Paths are read, not guessed.** `ls` it, or take it from the tool's own
   `--help`.
4. **Never edit a script that is running.** Wait for it, or copy it and fix
   the copy's root explicitly.
5. **Match on the field you mean.** Filter container *names* by name; a status
   word is not an identifier.
6. **Read the exit code before the last line.** `4` from pytest is "I could
   not run that", not "nothing failed".

## After it comes back

- **Fail loud, squirt-gun scale.** Small, visible, immediate: "that check was
  void — I reused a variable — redoing it." Not a paragraph of apology, and
  never silence.
- **Redo before you report.** A report carrying a voided check is wrong even
  when its other lines are right.
- **Double check against the ghost-commands ratchet.** Anything this skill (or
  your change) names — a make target, a path — must resolve:
  `python pmoves/tools/validate_command_anchors.py`. A doc that names a make
  target is making a promise, and the ratchet fails that promise when the
  target is not there. It caught one in the first draft of this skill: an
  example written as a literal command.
- **Provenance, threefold.** Say it in the PR body, file it on the register
  with `make -C pmoves register-note`, and record it in the AGInTZ memory
  (cipher, once bound) so the next model on this node reads it instead of
  repeating it. `make -C pmoves sign-trail` signs the lane's entry.

## What not to do

- Do not source a secrets file by hand to get past a missing env var. If the
  road needs `env.shared` and your checkout has none, the checkout is the
  problem — say which checkout can run it, and wait.
- Do not pass a secret through a shell variable you built yourself because
  the Makefile "does the same thing inside". It does it without printing and
  without argv; the inline version does neither.
- Do not resolve a thread, close a lane, or merge on the strength of a check
  you have just discovered was void.

## Companions

| Piece | Role |
|---|---|
| `.claude/skills/known-roads/` | what the guard protects, and the sanctioned road for it |
| `.claude/hooks/damage-control/` | the guard itself — where it is hooked |
| `pmoves/tools/validate_command_anchors.py` | the ghost-commands ratchet (4090-Claude / Hermes, #3383) |
| `pmoves/docs/danger-room/anti-patterns.md` | `phantom-deliverable`, `exit-code-contract-drift` |
