#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 && ( "$1" == --check || "$1" == --apply ) ]] || {
    printf 'Usage: activate-shell.sh --check|--apply (DOTFILES_SHELL=bash|zsh)\n' >&2
    exit 2
}
MODE=${1#--}
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
[[ "${HOME:-}" == /* && -d "$HOME" ]] || exit 1
SHELL_KIND=${DOTFILES_SHELL:-${SHELL:-bash}}
SHELL_KIND=${SHELL_KIND##*/}
case "$SHELL_KIND" in bash|zsh) ;; *) printf 'FAIL select DOTFILES_SHELL=bash or zsh\n' >&2; exit 1 ;; esac
RC="$HOME/.${SHELL_KIND}rc"
MARKER='# dotfiles managed shell integration'
printf -v SOURCE '%q' "$SCRIPT_DIR/shell-integration.sh"
LINE="[[ -r $SOURCE ]] && source $SOURCE"
if grep -Fxq "$LINE" "$RC" 2>/dev/null; then
    printf 'OK managed Shell integration already configured in %s\n' "$RC"
else
    [[ ! -L "$RC" ]] || { printf 'FAIL existing linked rc must be reviewed: %s\n' "$RC" >&2; exit 1; }
    if grep -Fq "$MARKER" "$RC" 2>/dev/null; then
        printf 'FAIL existing managed block points elsewhere; preserve and review %s\n' "$RC" >&2
        exit 1
    fi
    if [[ "$MODE" == apply ]]; then
        printf '\n%s\n%s\n' "$MARKER" "$LINE" >> "$RC"
        printf 'OK appended managed Shell integration to %s without overwriting existing content\n' "$RC"
    else
        printf 'PLAN append managed Shell integration to %s\n' "$RC"
    fi
fi
printf 'SOURCE source %s\n' "$RC"
printf 'NOTE run SOURCE in the current terminal; a child process cannot change its parent Shell\n'
