"""The GitHub Actions runner compose contract: one stable runner name per slot.

Until 2026-12-26 both files under ``pmoves/docker/runner/`` set
``RANDOM_RUNNER_SUFFIX: "true"``. The image entrypoint
(myoung34/docker-github-actions-runner, ``entrypoint.sh``) then derives the name
as ``${RUNNER_NAME_PREFIX:-github-runner}-<13 random characters>`` and registers
it, so every restart registered a NEW runner and nothing removed the previous
one. Measured 2026-12-26 through ``gh api repos/<owner>/PMOVES.AI/actions/runners``:
22 registrations, 18 of them offline ``pmoves-b850-<random>`` rows left behind by
one machine.

Every row rests on three facts about that entrypoint:

* ``_RUNNER_NAME=${RUNNER_NAME:-...}``: a non-empty ``RUNNER_NAME`` is taken
  verbatim, whatever ``RANDOM_RUNNER_SUFFIX`` says.
* the random fallback is used only when ``RANDOM_RUNNER_SUFFIX`` is ``true``.
* ``config.sh --name "${_RUNNER_NAME}" ... --replace``: a re-registration under
  the same name replaces the existing entry instead of adding one.

The static rows read the files raw (templates, not interpolated). The rendered
rows go through ``docker compose config``, which starts nothing, because there
the interpolation itself is what is under test.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
import yaml

PMOVES = Path(__file__).resolve().parents[1]
RUNNER_DIR = PMOVES / "docker" / "runner"
GENERIC = "docker-compose.runner.yml"          # cross-node, RUNNER_NODE-parameterized
LAPTOP = "docker-compose.4090.yml"             # the hardcoded 4090 twin
FILES = (GENERIC, LAPTOP)
SLOTS = ("runner-1", "runner-2")
SUFFIX_KNOB = "${RUNNER_RANDOM_SUFFIX:-false}"
# The opt-in, as an environment: a non-empty RUNNER_NAME beats the suffix flag,
# so the slot names must be emptied for the random suffix to come back.
OPT_IN = {"RUNNER_RANDOM_SUFFIX": "true", "RUNNER_NAME_1": "", "RUNNER_NAME_2": ""}


def _doc(name: str) -> dict:
    """One runner compose file, parsed but NOT interpolated."""
    return yaml.safe_load((RUNNER_DIR / name).read_text(encoding="utf-8"))


def _shared_env(name: str) -> dict[str, str]:
    """The `x-runner-env` anchor that both services merge into their environment."""
    return {k: str(v) for k, v in _doc(name)["x-runner-env"].items()}


def _svc(name: str, service: str) -> dict:
    """One runner service, with the anchor merged in (YAML `<<:` is resolved)."""
    return _doc(name)["services"][service]


def _slot(service: str) -> str:
    """`runner-2` -> `2`, the slot index the override variable is numbered by."""
    return service.rsplit("-", 1)[1]


# --------------------------------------------------------------------------
# static rows
# --------------------------------------------------------------------------

@pytest.mark.parametrize("f", FILES)
def test_the_random_suffix_is_off_unless_asked_for(f):
    """The shared anchor leaves the suffix off; only the opt-in turns it on."""
    # entrypoint: the random fallback applies only when RANDOM_RUNNER_SUFFIX == "true"
    assert _shared_env(f)["RANDOM_RUNNER_SUFFIX"] == SUFFIX_KNOB


@pytest.mark.parametrize("f", FILES)
@pytest.mark.parametrize("service", SLOTS)
def test_every_slot_names_itself_explicitly(f, service):
    """Each service sets RUNNER_NAME itself, on top of the shared anchor."""
    # entrypoint: _RUNNER_NAME=${RUNNER_NAME:-...}; RUNNER_NAME is used verbatim
    assert "RUNNER_NAME" in _svc(f, service)["environment"]


@pytest.mark.parametrize("f", FILES)
@pytest.mark.parametrize("service", SLOTS)
def test_the_slot_name_is_the_container_name(f, service):
    """The default name is the container_name of the service, behind slot override N."""
    # entrypoint: config.sh --name "${_RUNNER_NAME}" --replace, so a restart that
    # re-registers lands on the SAME GitHub-side entry. Naming the runner exactly
    # like its container keeps `docker ps` and the GitHub runner list in agreement.
    svc = _svc(f, service)
    expected = "${RUNNER_NAME_%s-%s}" % (_slot(service), svc["container_name"])
    assert svc["environment"]["RUNNER_NAME"] == expected


@pytest.mark.parametrize("f", FILES)
@pytest.mark.parametrize("service", SLOTS)
def test_the_name_override_keeps_an_empty_value(f, service):
    """The override uses `${VAR-default}`, so an EMPTY override survives."""
    # Compose interpolation: `${VAR-default}` substitutes only when VAR is UNSET,
    # `${VAR:-default}` also when it is EMPTY. The opt-in hands over an EMPTY
    # override, and that value must survive, so the template needs the single dash.
    value = _svc(f, service)["environment"]["RUNNER_NAME"]
    var = "RUNNER_NAME_%s" % _slot(service)
    assert value.startswith("${%s-" % var)
    assert "${%s:-" % var not in value


def test_both_files_expose_the_same_shared_knobs():
    """The 4090 file is the hardcoded twin of the cross-node file: same knobs."""
    # consistency: the 4090 file is the hardcoded twin of the cross-node file, so
    # the anchor must offer the same settings in both (values may differ)
    assert set(_shared_env(GENERIC)) == set(_shared_env(LAPTOP))


# --------------------------------------------------------------------------
# rendered rows: the interpolation itself
# --------------------------------------------------------------------------

def compose_argv(project: str, *args: str) -> list[str]:
    """A compose argv pinned to a throwaway project (never the live `pmoves`)."""
    if not re.fullmatch(r"pmoves-test-[0-9a-f]{8}", project):
        raise ValueError("tests may only address a pmoves-test-<hex> project")
    return ["docker", "compose", "-p", project, *args]


def _compose_available() -> bool:
    """Read-only probe, project-pinned like every other compose call here."""
    if shutil.which("docker") is None:
        return False
    argv = compose_argv(f"pmoves-test-{uuid.uuid4().hex[:8]}", "version")
    return subprocess.run(argv, capture_output=True, timeout=60).returncode == 0


needs_compose = pytest.mark.skipif(
    not _compose_available(), reason="docker compose (the CLI plugin) is not available")


def _render(name: str, tmp_path: Path, **knobs: str) -> dict[str, dict]:
    """Render `name` through `docker compose config` with only `knobs` set.

    Nothing starts. Every RUNNER_* variable is dropped first so a developer's
    shell cannot leak into the render, and HOME points at the temp dir because
    the compose files bind-mount a path under `${HOME}`.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("RUNNER_")}
    env["HOME"] = str(tmp_path)
    knobs = {"RUNNER_ACCESS_TOKEN": "", **knobs}       # the 4090 file has no default for it
    env.update(knobs)
    argv = compose_argv(f"pmoves-test-{uuid.uuid4().hex[:8]}",
                        "-f", str(RUNNER_DIR / name), "config", "--format", "json")
    r = subprocess.run(argv, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["services"]


def _names(services: dict[str, dict]) -> dict[str, str]:
    """`{service: RUNNER_NAME}` of a rendered project."""
    return {s: v["environment"]["RUNNER_NAME"] for s, v in services.items()}


@needs_compose
@pytest.mark.parametrize("f", FILES)
def test_rendered_names_are_stable_across_restarts(f, tmp_path):
    """Two starts of the same node render the same names: nothing is random."""
    first = _render(f, tmp_path, RUNNER_NODE="b850")
    second = _render(f, tmp_path, RUNNER_NODE="b850")
    assert _names(first) == _names(second)
    # the 4090 file is the hardcoded twin: it ignores RUNNER_NODE
    node = "pmoves-b850" if f == GENERIC else "pmoves-4090"
    assert _names(first) == {"runner-1": f"{node}-runner-1", "runner-2": f"{node}-runner-2"}
    for svc in first.values():
        assert svc["environment"]["RANDOM_RUNNER_SUFFIX"] == "false"


@needs_compose
@pytest.mark.parametrize("f", FILES)
def test_rendered_opt_in_restores_the_random_suffix(f, tmp_path):
    """The documented opt-in empties the names and turns the suffix on."""
    node = {"RUNNER_NODE": "b850"} if f == GENERIC else {}
    services = _render(f, tmp_path, **node, **OPT_IN)
    assert _names(services) == {"runner-1": "", "runner-2": ""}
    for svc in services.values():
        assert svc["environment"]["RANDOM_RUNNER_SUFFIX"] == "true"


@needs_compose
@pytest.mark.parametrize("f", FILES)
def test_rendered_half_set_opt_in_keeps_the_stable_name(f, tmp_path):
    """The suffix flag alone changes nothing: a non-empty name still wins.

    This is the fail-safe direction. An operator who sets only
    RUNNER_RANDOM_SUFFIX=true keeps the stable names rather than going back to
    minting a runner on every restart.
    """
    node = {"RUNNER_NODE": "b850"} if f == GENERIC else {}
    services = _render(f, tmp_path, **node, RUNNER_RANDOM_SUFFIX="true")
    expected = {s: v["container_name"] for s, v in services.items()}
    assert _names(services) == expected == {
        "runner-1": "pmoves-b850-runner-1" if f == GENERIC else "pmoves-4090-runner-1",
        "runner-2": "pmoves-b850-runner-2" if f == GENERIC else "pmoves-4090-runner-2",
    }
