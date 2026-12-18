#!/usr/bin/env bash
set -uo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 1
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../../../.." && pwd -P) || exit 1
[[ $# -ge 3 && "$1" =~ ^[A-Za-z0-9_.-]+$ ]] || exit 2
STEP=$1
shift
LIMIT=0
if [[ "${1:-}" == --timeout ]]; then
    [[ $# -ge 4 && "$2" =~ ^[1-9][0-9]*$ ]] || exit 2
    LIMIT=$2
    shift 2
fi
[[ $# -ge 2 && "$1" == -- ]] || {
    printf 'Usage: run-step.sh STEP_NAME [--timeout SECONDS] -- COMMAND [ARGUMENT ...]\n' >&2
    exit 2
}
shift
if (( LIMIT )); then
    command -v python3 >/dev/null 2>&1 || { printf 'FAIL python3 is required for bounded execution\n' >&2; exit 1; }
fi
LOG_DIR="${DOTFILES_BUILD_ROOT:-$ROOT/tmp_build}/logs"
[[ "$LOG_DIR" == /* ]] || exit 2
umask 077
mkdir -p "$LOG_DIR" || exit 1
LOG_FILE="$LOG_DIR/$STEP-$(date +%Y%m%d-%H%M%S)-$$.log"
(set -o noclobber; : > "$LOG_FILE") || exit 1
printf '[START] %s step=%s log=%s\n' "$(date -u +%FT%TZ)" "$STEP" "$LOG_FILE" | tee -a "$LOG_FILE"
# 不记录参数或环境变量，命令输出仍可能敏感，分享前必须检查日志。
SECONDS=0
if (( LIMIT )); then
    python3 -u -c '
import os, signal, subprocess, sys
process = subprocess.Popen(sys.argv[2:], start_new_session=True)
try:
    result = process.wait(timeout=int(sys.argv[1]))
except subprocess.TimeoutExpired:
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    print("FAIL step exceeded its time limit", flush=True)
    result = 124
sys.exit(result if result >= 0 else 128 - result)
' "$LIMIT" "$@" 2>&1 | tee -a "$LOG_FILE"
    statuses=("${PIPESTATUS[@]}")
else
    "$@" 2>&1 | tee -a "$LOG_FILE"
    statuses=("${PIPESTATUS[@]}")
fi
RESULT=${statuses[0]}
(( statuses[1] == 0 )) || RESULT=1
printf '[END] %s step=%s exit=%s elapsed=%ss log=%s\n' "$(date -u +%FT%TZ)" "$STEP" "$RESULT" "$SECONDS" "$LOG_FILE" | tee -a "$LOG_FILE"
exit "$RESULT"
