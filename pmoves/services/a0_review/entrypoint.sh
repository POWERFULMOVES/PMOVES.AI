#!/usr/bin/env bash
# Entry for the a0-reviewer instance. The instances are IMAGE-ONLY (no build
# stanza), so this file and server.py are bind-mounted read-only from the repo
# at /opt/a0-review (see docker-compose.a0-instances.yml, service a0-reviewer).
#
# It reproduces the stock image's own entrypoint line for the supervisor and
# leaves it in the background, then runs the pmoves.review.v1 server in the
# foreground. When the server exits, the supervisor is stopped with it.
set -u
/usr/local/bin/init-a0.sh 2>/dev/null || true
/opt/venv-a0/bin/python /git/agent-zero/prepare.py --dockerized=true 2>/dev/null || true
export PYTHONPATH=/app:/app/services:${PYTHONPATH:-}
/opt/venv-a0/bin/python /app/services/agent-zero/main.py &
SUP=$!
trap 'kill $SUP 2>/dev/null' EXIT
exec /opt/venv-a0/bin/python /opt/a0-review/server.py
