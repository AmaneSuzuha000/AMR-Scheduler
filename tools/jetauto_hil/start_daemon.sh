#!/usr/bin/env bash
set -e
TOKEN="${1:?token required}"
EXTRA_ARGS="${2:-}"
BIND_HOST="${AMR_JETAUTO_BIND_HOST:-0.0.0.0}"
DIR="/home/ubuntu/jetmate/amr_hil"
PIDFILE="$DIR/daemon.pid"
LOGFILE="$DIR/daemon.log"

if [ -f "$PIDFILE" ]; then
    OLD_PID="$(cat "$PIDFILE" 2>/dev/null || true)"
    if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
        kill "$OLD_PID" 2>/dev/null || true
        sleep 0.5
    fi
    rm -f "$PIDFILE"
fi

source /home/ubuntu/jetmate/rosenv.sh

: > "$LOGFILE"
setsid python3 -u "$DIR/amr_hil_daemon.py" --host "$BIND_HOST" --port 9350 --token "$TOKEN" --max-idle-s 90 $EXTRA_ARGS </dev/null >"$LOGFILE" 2>&1 &
DAEMON_PID=$!
echo "$DAEMON_PID" > "$PIDFILE"

for _ in $(seq 1 30); do
    if grep -q "JETAUTO_HIL_READY" "$LOGFILE" 2>/dev/null; then
        cat "$LOGFILE"
        exit 0
    fi
    if ! kill -0 "$DAEMON_PID" 2>/dev/null; then
        echo "DAEMON_EXITED_EARLY"
        cat "$LOGFILE"
        exit 1
    fi
    sleep 0.2
done

echo "DAEMON_START_TIMEOUT"
cat "$LOGFILE"
exit 1
