#!/bin/sh
# Waits until no deliberation is running, so a redeploy does not cut one off.
#
#   deploy/wait-for-idle.sh && docker compose up -d --build
#
# A deliberation runs inside the API process for 5-10 minutes, and restarting
# that process kills it. The API marks such runs as interrupted afterwards
# (app/services/run_liveness.py), so deploying anyway is safe, just wasteful.
# Exits non-zero if runs are still going after the limit (default 15 minutes),
# leaving the decision to deploy anyway to you.
set -eu

limit=${1:-900}
waited=0

while :; do
  running=$(docker compose exec -T api python -c \
    "from app.repositories.decisions import count_running; print(count_running())")
  if [ "$running" = 0 ]; then
    echo "No deliberations running."
    exit 0
  fi
  if [ "$waited" -ge "$limit" ]; then
    echo "$running deliberation(s) still running after ${limit}s." >&2
    echo "Deploying now interrupts them; users will see them as interrupted." >&2
    exit 1
  fi
  echo "$running deliberation(s) running; checking again in 15s."
  sleep 15
  waited=$((waited + 15))
done
