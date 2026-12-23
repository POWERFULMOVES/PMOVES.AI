#!/usr/bin/env bash
# wger_boot_check.sh -- prove a built wger image BOOTS, not just builds.
#
# Why: on 2026-12-21 the wger fork sync merge (Pmoves-Health-wger PR #9 @
# 8a0a3621) built with exit 0 while Django could not start: the overlay's
# wger/observability/signals.py imported a model module upstream had deleted,
# and ObservabilityConfig.ready() imports signals. A Docker build never runs
# Django's app registry, so "build green" said nothing about "boot green".
#
# What it runs, each in a throwaway container (`docker run --rm`, no network,
# throwaway sqlite, nothing published, nothing pushed, no compose):
#   1. manage.py check                       (settings.main on sqlite)
#   2. manage.py migrate --plan              (every migration graph resolves)
#   3. manage.py test <TESTS> --noinput      (settings.ci; default wger.observability)
#
# Usage:
#   bash pmoves/scripts/wger_boot_check.sh <image> [tests-label]
#   make -C pmoves wger-boot-check WGER_IMAGE=<image> [WGER_BOOT_TESTS=wger.observability]
#
# Exit: 0 every step passed / 1 a step failed / 3 could not measure (docker
# unreachable, image absent). Could-not-measure is never a pass.
# The real exit code is also printed as `WGER_BOOT_CHECK_EXIT=<n>` because make
# collapses every nonzero recipe exit to 2.
set -uo pipefail

IMAGE="${1:-}"
TESTS="${2:-wger.observability}"

finish() {
  echo "WGER_BOOT_CHECK_EXIT=$1"
  exit "$1"
}

if [ -z "$IMAGE" ]; then
  echo "usage: $0 <image> [tests-label]" >&2
  finish 3
fi
if ! command -v docker >/dev/null 2>&1; then
  echo "COULD-NOT-MEASURE: docker CLI not found" >&2
  finish 3
fi
if ! docker info >/dev/null 2>&1; then
  echo "COULD-NOT-MEASURE: docker daemon unreachable" >&2
  finish 3
fi
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "COULD-NOT-MEASURE: image not present locally: $IMAGE (build it first; this script never pulls or pushes)" >&2
  finish 3
fi

# Throwaway, offline container. settings.main reads its DB from the
# environment; point it at a sqlite file inside the container's own /tmp.
run_step() {
  local label="$1" settings="$2" tail_n="$3"
  shift 3
  echo "--- $label"
  local log rc
  log=$(mktemp)
  docker run --rm --network none --pull never \
    -e DJANGO_SETTINGS_MODULE="$settings" \
    -e DJANGO_DB_ENGINE=django.db.backends.sqlite3 \
    -e DJANGO_DB_DATABASE=/tmp/wger-boot-check.sqlite \
    -e DJANGO_DEBUG=False \
    --entrypoint python3 \
    "$IMAGE" manage.py "$@" >"$log" 2>&1
  rc=$?
  tail -n "$tail_n" "$log"
  unlink "$log"
  echo "--- $label: exit $rc"
  return $rc
}

# 125 = docker could not run the container, 126 = entrypoint not executable,
# 127 = entrypoint not found. Those are harness failures, not a verdict on the
# app: report COULD-NOT-MEASURE rather than a boot failure.
failed=0
unmeasured=0
step() {
  run_step "$@"
  local rc=$?
  case "$rc" in
    0) ;;
    125|126|127) unmeasured=1 ;;
    *) failed=1 ;;
  esac
}
step "manage.py check" settings.main 15 check
step "manage.py migrate --plan" settings.main 5 migrate --plan
step "manage.py test $TESTS (settings.ci)" settings.ci 15 test "$TESTS" --noinput

if [ "$failed" -ne 0 ]; then
  echo "BOOT CHECK: FAILED ($IMAGE)"
  finish 1
fi
if [ "$unmeasured" -ne 0 ]; then
  echo "BOOT CHECK: COULD-NOT-MEASURE ($IMAGE): the container did not start (docker exit 125/126/127)"
  finish 3
fi
echo "BOOT CHECK: PASSED ($IMAGE)"
finish 0
