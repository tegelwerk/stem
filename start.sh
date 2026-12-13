#!/usr/bin/env bash
# Start stem on its own: Tiled and the stem voice server. Ctrl-C stops both.
# To run the editor with stem, use start_all.sh in tegelwerk/proef instead.
#
#   ./start.sh                 start with the settings below
#   ./start.sh --check         only check that everything needed is installed
#   SOME_SETTING=x ./start.sh  any setting below can be overridden this way
#
# Logs go to $LOG_DIR, one file per service.

# ============================== settings =====================================

# Python environment holding stem and tiled ("" = the active one,
# else this repo's .venv if it exists)
VENV="${VENV:-}"

# --- Tiled (storage for stem sessions, audio, transcripts, links) ---
TILED_ENABLED="${TILED_ENABLED:-1}"                    # 0 = stem keeps everything in memory instead
TILED_HOST="${TILED_HOST:-127.0.0.1}"
TILED_PORT="${TILED_PORT:-8000}"
TILED_DATA="${TILED_DATA:-$HOME/stem-data/tiled}"    # catalog.db and array data live here
TILED_API_KEY="${TILED_API_KEY:-}"                     # "" = generate once, kept in $TILED_DATA/.api_key

# --- stem voice server ---
STEM_HOST="${STEM_HOST:-127.0.0.1}"
STEM_PORT="${STEM_PORT:-8443}"
STEM_TRANSCRIBER="${STEM_TRANSCRIBER:-mlx-whisper}"   # mlx-whisper (Mac), faster-whisper (Linux/CUDA), mock
STEM_MODEL="${STEM_MODEL:-}"                          # Whisper model ("" = the backend's default)
STEM_MOCK="${STEM_MOCK:-0}"                           # 1 = mock speech (type it under Settings > Mock speech)
STEM_TOKENS="${STEM_TOKENS:-dev:dev-user}"            # bearer tokens, "token:user" comma-separated

# --- Logs ---
LOG_DIR="${LOG_DIR:-$HOME/stem-data/logs}"

# =============================================================================

set -u
REPO="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO"
PIDS=""
CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

say()  { printf '\033[1m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m%s\033[0m\n' "$*"; }
die()  { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

# ---- environment ---------------------------------------------------------------
if [ -n "$VENV" ]; then
  [ -f "$VENV/bin/activate" ] || die "VENV=$VENV has no bin/activate"
  # shellcheck disable=SC1091
  . "$VENV/bin/activate"
elif [ -z "${VIRTUAL_ENV:-}" ] && [ -z "${CONDA_PREFIX:-}" ] && [ -f "$REPO/.venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  . "$REPO/.venv/bin/activate"
fi

missing=""
for cmd in stem curl; do command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"; done
[ "$TILED_ENABLED" = "1" ] && { command -v tiled >/dev/null 2>&1 || missing="$missing tiled"; }
[ -n "$missing" ] && die "not found:$missing. Activate the environment with stem installed (pip install -e \".[dev,mlx]\") or set VENV."
[ "$CHECK_ONLY" = "1" ] && { say "Check done."; exit 0; }

# ---- helpers ----------------------------------------------------------------------
port_busy() { (exec 3<>"/dev/tcp/$1/$2") 2>/dev/null; }

kill_tree() {  # signal, pid: the process and all its descendants, children first
  local child
  for child in $(pgrep -P "$2" 2>/dev/null); do kill_tree "$1" "$child"; done
  kill "-$1" "$2" 2>/dev/null
}

stop_all() {
  trap - INT TERM EXIT
  [ -z "$PIDS" ] && exit 0
  echo
  say "Stopping"
  for pid in $PIDS; do kill_tree TERM "$pid"; done
  sleep 2
  for pid in $PIDS; do kill_tree KILL "$pid"; done
  exit 0
}
trap stop_all INT TERM EXIT

start() {  # name, log file, command...
  local name="$1" log="$2"
  shift 2
  "$@" >"$log" 2>&1 &
  PIDS="$PIDS $!"
  echo "  $name: pid $! (log: $log)"
}

wait_for() {  # name, url, seconds, log: until the url answers; fail fast if the service exits
  local i pid
  pid="${PIDS##* }"   # the service started last
  printf '  waiting for %s ' "$1"
  for i in $(seq 1 "$3"); do
    if curl -s -o /dev/null --max-time 2 "$2"; then echo " up (${i}s)"; return 0; fi
    if ! kill -0 "$pid" 2>/dev/null; then
      echo
      warn "$1 exited during start-up; last lines of $4:"
      tail -25 "$4" >&2
      exit 1
    fi
    [ $((i % 10)) -eq 0 ] && printf '%ss ' "$i" || printf '.'
    sleep 1
  done
  echo
  warn "$1 did not answer at $2 within $3 s; last lines of $4:"
  tail -25 "$4" >&2
  exit 1
}

for p in "$TILED_ENABLED:$TILED_HOST:$TILED_PORT:Tiled" "1:$STEM_HOST:$STEM_PORT:stem"; do
  IFS=: read -r on host port name <<EOF
$p
EOF
  [ "$on" = "1" ] && port_busy "$host" "$port" && die "port $port ($name) is already in use; stop that process or change the port at the top of $0"
done

mkdir -p "$LOG_DIR"

# ---- Tiled --------------------------------------------------------------------------
say "Starting services"
STEM_STORE_ARGS="--memory"
if [ "$TILED_ENABLED" = "1" ]; then
  mkdir -p "$TILED_DATA/data"
  if [ -z "$TILED_API_KEY" ]; then
    if [ -f "$TILED_DATA/.api_key" ]; then
      TILED_API_KEY="$(cat "$TILED_DATA/.api_key")"
    else
      TILED_API_KEY="$(LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 32)"
      (umask 077 && printf '%s' "$TILED_API_KEY" > "$TILED_DATA/.api_key")
    fi
  fi
  python - <<'PY' || die "Tiled is too old for the installed FastAPI: pip install -U \"tiled[server]>=0.2.23\""
import importlib.metadata as m
v = tuple(int(x) for x in m.version("tiled").split(".")[:3] if x.isdigit())
raise SystemExit(0 if v >= (0, 2, 23) else 1)
PY
  INIT=""
  [ -f "$TILED_DATA/catalog.db" ] || INIT="--init"
  start "Tiled    " "$LOG_DIR/tiled.log" tiled serve catalog "$TILED_DATA/catalog.db" $INIT \
    --write "$TILED_DATA/data" --api-key "$TILED_API_KEY" --host "$TILED_HOST" --port "$TILED_PORT"
  wait_for Tiled "http://$TILED_HOST:$TILED_PORT/api/v1/" 60 "$LOG_DIR/tiled.log"
  STEM_STORE_ARGS="--tiled-uri http://$TILED_HOST:$TILED_PORT --tiled-api-key $TILED_API_KEY"
fi

# ---- stem -----------------------------------------------------------------------
STEM_ARGS="--host $STEM_HOST --port $STEM_PORT $STEM_STORE_ARGS"
if [ "$STEM_MOCK" = "1" ]; then
  STEM_ARGS="$STEM_ARGS --mock"
else
  STEM_ARGS="$STEM_ARGS --transcriber $STEM_TRANSCRIBER"
  [ -n "$STEM_MODEL" ] && STEM_ARGS="$STEM_ARGS --model $STEM_MODEL"
fi
# shellcheck disable=SC2086
STEM_TOKENS="$STEM_TOKENS" start "stem   " "$LOG_DIR/stem.log" stem serve $STEM_ARGS
echo "  (stem loads the Whisper model before it answers; the first time this may include a download)"
wait_for stem "http://$STEM_HOST:$STEM_PORT/health" 600 "$LOG_DIR/stem.log"

URL="http://$STEM_HOST:$STEM_PORT/"
echo
say "Running. Toys at $URL"
[ "$TILED_ENABLED" = "1" ] && echo "  Tiled     http://$TILED_HOST:$TILED_PORT  (API key in $TILED_DATA/.api_key)"
echo "  stem      http://$STEM_HOST:$STEM_PORT  ($( [ "$STEM_MOCK" = "1" ] && echo mock speech || echo "$STEM_TRANSCRIBER"))"
echo "  logs      $LOG_DIR"
echo "Ctrl-C stops everything."
if [ "${OPEN_BROWSER:-0}" = "1" ]; then
  if command -v open >/dev/null 2>&1; then open "$URL"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1; fi
fi

# Stay in the foreground; if any service dies, say which and stop the rest.
while true; do
  for pid in $PIDS; do
    if ! kill -0 "$pid" 2>/dev/null; then
      warn "a service (pid $pid) stopped; see the logs in $LOG_DIR"
      stop_all
    fi
  done
  sleep 2
done
