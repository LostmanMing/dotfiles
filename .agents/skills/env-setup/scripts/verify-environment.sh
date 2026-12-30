#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TMP=$(mktemp -d "${TMPDIR:-/tmp}/verify-env-setup.XXXXXX")
trap 'rm -rf -- "$TMP"' EXIT
fail() { printf 'FAIL %s\n' "$*" >&2; exit 1; }
pass() { printf 'OK %s\n' "$*"; }
mkdir -p "$TMP/home" "$TMP/bin" "$TMP/root/.agents/skills/env-setup/scripts"
cp "$SCRIPT_DIR/environment.sh" "$SCRIPT_DIR/activate-shell.sh" "$SCRIPT_DIR/shell-integration.sh" "$SCRIPT_DIR/complete-item.py" "$SCRIPT_DIR/run-step.sh" "$TMP/root/.agents/skills/env-setup/scripts/"
mkdir "$TMP/root/.config"
cp "$SCRIPT_DIR/../../../../.aliases" "$TMP/root/.aliases"
cp "$SCRIPT_DIR/../../../../.config/starship.toml" "$TMP/root/.config/starship.toml"
cat > "$TMP/bin/mock" <<'EOF'
#!/usr/bin/env bash
case "${0##*/}" in
    uname) printf '%s\n' "$TEST_PLATFORM" ;;
    tmux) printf 'tmux %s\n' "$TEST_TMUX_VERSION" ;;
    nvim)
        [[ "$1" == --version ]] || { printf 'unexpected editor launch\n' >> "$TEST_COMMAND_LOG"; exit 1; }
        printf 'NVIM v0.13.0\n' ;;
    fzf)
        if [[ "$1" == --version ]]; then printf '%s\n' "${TEST_FZF_VERSION:-0.74.4}"; elif [[ "$1" == --zsh ]]; then printf 'fzf-file-widget() { :; }\n'; fi ;;
    zoxide)
        if [[ "$*" == 'init zsh' ]]; then printf 'z() { :; }\n'; else printf 'zoxide 0.9.8\n'; fi ;;
    starship)
        if [[ "$*" == 'init zsh' ]]; then printf 'PROMPT="fixture> "\n'; else printf 'starship 1.0.0\n'; fi ;;
    tree-sitter) printf 'tree-sitter 0.22.6\n' ;;
    7z) printf '7-Zip 26.06\n' ;;
    fc-list) python3 -c 'print("Fixture Nerd Font\n" + "Fixture ordinary font\n" * 10000)' ;;
    xcrun) printf '%s\n' "$TEST_LLDB_DAP" ;;
    git)
        if [[ "$*" == 'config --global --get core.pager' ]]; then printf 'delta || less -FRX\n';
        elif [[ "$*" == 'config --global --get delta.side-by-side' || "$*" == 'config --global --get delta.line-numbers' || "$*" == 'config --global --get delta.navigate' ]]; then printf 'true\n';
        elif [[ "$*" == 'config --global --get delta.syntax-theme' ]]; then printf 'TwoDark\n';
        elif [[ "$*" == 'config --global --get delta.true-color' ]]; then printf 'always\n';
        else printf 'git %s\n' "$*" >> "$TEST_COMMAND_LOG"; exit 1; fi ;;
    brew|apt-get|sudo|curl) printf '%s %s\n' "${0##*/}" "$*" >> "$TEST_COMMAND_LOG"; exit 1 ;;
esac
EOF
chmod +x "$TMP/bin/mock"
for tool in uname tmux nvim fzf zoxide starship tree-sitter 7z fc-list xcrun git brew apt-get sudo curl; do ln -s mock "$TMP/bin/$tool"; done
ln -s "$TMP/bin/mock" "$TMP/fixture-lldb-dap"
export HOME="$TMP/home" PATH="$TMP/bin:$PATH" DOTFILES_BUILD_ROOT="$TMP/root/tmp_build" TEST_PLATFORM=Darwin TEST_TMUX_VERSION=3.8a TEST_COMMAND_LOG="$TMP/commands.log" TEST_LLDB_DAP="$TMP/fixture-lldb-dap"
CHECK="$TMP/root/.agents/skills/env-setup/scripts/environment.sh"
ACTIVATE="$TMP/root/.agents/skills/env-setup/scripts/activate-shell.sh"
: > "$TEST_COMMAND_LOG"
DOTFILES_SHELL=zsh bash "$CHECK" --check --module shell --tsv > "$TMP/zsh.tsv" || true
grep -Fq $'shell\tshell.autosuggestions\tmissing' "$TMP/zsh.tsv" || fail 'missing Zsh suggestions were not listed'
DOTFILES_SHELL=zsh bash "$CHECK" --check --module minimal --tsv > "$TMP/minimal.tsv" || true
for id in fzf starship; do
    grep -Fq $'minimal\tshell.'"$id"$'\tok' "$TMP/minimal.tsv" || fail "$id was not in the minimum checklist"
done
for id in aliases prompt; do
    grep -Fq $'minimal\tshell.'"$id"$'\tmissing' "$TMP/minimal.tsv" || fail "$id missing link was not reported"
done
grep -Fq $'minimal\tshell.rc\tinactive' "$TMP/minimal.tsv" || fail 'inactive rc was marked complete'
grep -Fq $'shell\tshell.rar\tok' "$TMP/zsh.tsv" || fail '7-Zip RAR extraction was not recognized'
if grep -Fq shell.ble "$TMP/zsh.tsv"; then fail 'Zsh checklist included Bash-only editor'; fi
[[ ! -s "$TEST_COMMAND_LOG" && ! -e "$HOME/.config" && ! -e "$DOTFILES_BUILD_ROOT" ]] || fail 'read-only check ran installs or wrote files'
pass 'Zsh check is read-only and distinguishes missing plugins from inactive rc'
DOTFILES_SHELL=bash bash "$CHECK" --check --module shell --tsv > "$TMP/bash.tsv" || true
grep -Fq shell.ble "$TMP/bash.tsv" || fail 'Bash line editor not listed'
if grep -Fq shell.autosuggestions "$TMP/bash.tsv"; then fail 'Bash checklist included Zsh plugins'; fi
pass 'checklists select the actual Shell'
bash "$CHECK" --check --module tmux --tsv > "$TMP/tmux.tsv" || true
grep -Fq 'tmux.yazi' "$TMP/tmux.tsv" || fail 'optional Yazi was not listed'
if grep -Eq 'tmux\.(tpm|jump|ruby)' "$TMP/tmux.tsv"; then fail 'removed plugin dependencies are still listed'; fi
TEST_TMUX_VERSION=3.8 bash "$CHECK" --check --module minimal --tsv > "$TMP/old.tsv" || true
grep -Fq $'minimal\tminimal.tmux\toutdated' "$TMP/old.tsv" || fail 'tmux 3.8 not rejected'
TEST_FZF_VERSION=0.48 bash "$CHECK" --check --module minimal --tsv > "$TMP/old-fzf.tsv" || true
grep -Fq $'minimal\tshell.fzf\toutdated' "$TMP/old-fzf.tsv" || fail 'old fzf was marked complete'
bash "$CHECK" --check --module nvim --tsv > "$TMP/nvim.tsv" || true
[[ "$(grep -c $'^nvim\tnvim.mason.' "$TMP/nvim.tsv")" == 8 ]] || fail 'Mason servers not individually listed'
[[ "$(grep -c $'^nvim\tnvim.parser.' "$TMP/nvim.tsv")" == 11 ]] || fail 'parsers not individually listed'
grep -Fq $'nvim\tnvim.tree-sitter\toutdated' "$TMP/nvim.tsv" || fail 'old tree-sitter was marked complete'
grep -Fq nvim.shellcheck "$TMP/nvim.tsv" || fail 'Bash LSP linter not listed'
grep -Fq nvim.shfmt "$TMP/nvim.tsv" || fail 'Bash LSP formatter not listed'
grep -Fq $'nvim\tnvim.lldb\tmanual' "$TMP/nvim.tsv" || fail 'native macOS lldb-dap was not marked for compatibility verification'
grep -Fq 'font installed; confirm terminal font selection' "$TMP/nvim.tsv" || fail 'font detection lost its result to an early pipe close'
bash "$CHECK" --check --module git --tsv > "$TMP/git.tsv" || true
grep -Fq $'git\tgit.config\tok' "$TMP/git.tsv" || fail 'effective Git pager was missed'
TEST_PLATFORM=Linux bash "$CHECK" --check --module nvim --tsv > "$TMP/linux.tsv" || true
grep -Fq nvim.ptrace "$TMP/linux.tsv" || fail 'container attach requirement missing'
if grep -Fq nvim.ptrace "$TMP/nvim.tsv"; then fail 'macOS checklist included Linux capability'; fi
pass 'version, OS, Git and per-server/parser checks'

DOTFILES_SHELL=zsh bash "$ACTIVATE" --check > "$TMP/activate-check.out"
[[ ! -e "$HOME/.zshrc" ]] || fail 'activation check wrote rc'
printf 'export EXISTING_RC_VALUE=preserved\n' > "$HOME/.zshrc"
DOTFILES_SHELL=zsh bash "$ACTIVATE" --apply > "$TMP/activate.out"
DOTFILES_SHELL=zsh bash "$ACTIVATE" --apply > "$TMP/activate-again.out"
[[ "$(grep -c 'dotfiles managed shell integration' "$HOME/.zshrc")" == 1 ]] || fail 'activation duplicated rc block'
grep -Fq 'export EXISTING_RC_VALUE=preserved' "$HOME/.zshrc" || fail 'activation replaced existing rc'
DOTFILES_SHELL=zsh bash "$CHECK" --check --module minimal --tsv > "$TMP/active.tsv" || true
for id in aliases prompt rc; do
    grep -Fq $'minimal\tshell.'"$id"$'\tok' "$TMP/active.tsv" || fail "$id was not activated"
done
[[ "$HOME/.aliases" -ef "$TMP/root/.aliases" && "$HOME/.config/starship.toml" -ef "$TMP/root/.config/starship.toml" ]] || fail 'shared links point to the wrong source'
mkdir -p "$TMP/collision-home/.config"
printf 'user prompt\n' > "$TMP/collision-home/.config/starship.toml"
if HOME="$TMP/collision-home" DOTFILES_SHELL=zsh bash "$ACTIVATE" --apply > "$TMP/prompt-collision.out" 2>&1; then fail 'existing prompt was replaced'; fi
[[ "$(<"$TMP/collision-home/.config/starship.toml")" == 'user prompt' && ! -e "$TMP/collision-home/.zshrc" && ! -L "$TMP/collision-home/.aliases" ]] || fail 'prompt collision partially activated shell'
printf '\n# dotfiles managed shell integration\nsource /somewhere/else\n' > "$HOME/.bashrc"
if DOTFILES_SHELL=bash bash "$ACTIVATE" --apply > "$TMP/collision.out" 2>&1; then fail 'conflicting managed block replaced'; fi
pass 'Shell activation appends once and preserves existing content/collisions'

mkdir -p "$DOTFILES_BUILD_ROOT/src/zsh-autosuggestions" "$DOTFILES_BUILD_ROOT/src/zsh-syntax-highlighting"
printf '_zsh_autosuggest_start() { :; }\n' > "$DOTFILES_BUILD_ROOT/src/zsh-autosuggestions/zsh-autosuggestions.zsh"
printf '_zsh_highlight() { :; }\n' > "$DOTFILES_BUILD_ROOT/src/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh"
if command -v zsh >/dev/null 2>&1; then
    zsh -dfi -c 'source "$HOME/.zshrc"; source "$HOME/.zshrc"; [[ "$EXISTING_RC_VALUE" == preserved && $_DOTFILES_AUTOSUGGESTIONS == 1 && $_DOTFILES_SYNTAX_HIGHLIGHTING == 1 ]] && (( $+functions[compdef] && $+functions[fzf-file-widget] && $+functions[z] ))' > "$TMP/zsh-source.out" 2>&1 || fail 'interactive Zsh integration failed'
    pass 'real interactive Zsh loads available completion/plugin fixtures without duplicating rc'
    python3 - <<'PY'
import fcntl, os, pty, select, struct, termios, time
pid, fd = pty.fork()
if pid == 0:
    os.execvp("zsh", ["zsh", "-dfi"])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
os.set_blocking(fd, False)
output = bytearray()
def wait_for(marker):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if select.select([fd], [], [], 0.1)[0]:
            try:
                output.extend(os.read(fd, 65536))
            except (OSError, BlockingIOError):
                pass
        if marker in output:
            return
    raise RuntimeError("interactive source marker absent")
try:
    os.write(fd, b'source "$HOME/.zshrc"; source "$HOME/.zshrc"; (( $+functions[compdef] && $+functions[_zsh_autosuggest_start] && $+functions[_zsh_highlight] )) && print -r -- __SOURCE_OK__\n')
    wait_for(b'\r\n__SOURCE_OK__\r\n')
    os.write(fd, b'\x1aprint -r -- __CTRLZ_OK__\n')
    wait_for(b'\r\n__CTRLZ_OK__\r\n')
    os.write(fd, b'exit\n')
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        child, status = os.waitpid(pid, os.WNOHANG)
        if child:
            assert os.waitstatus_to_exitcode(status) == 0
            pid = None
            break
        if select.select([fd], [], [], 0.1)[0]:
            try:
                os.read(fd, 65536)
            except (OSError, BlockingIOError):
                pass
    assert pid is None
finally:
    if pid is not None:
        os.kill(pid, 15)
        os.waitpid(pid, 0)
    os.close(fd)
PY
    pass 'real terminal sources managed rc and keeps Ctrl-Z reserved without suspension'
fi

RUN="$TMP/root/.agents/skills/env-setup/scripts/run-step.sh"
if bash "$RUN" failed-check -- bash -c 'printf "fixture failure\n"; exit 7' > "$TMP/run.out"; then fail 'logged failure returned success'; else result=$?; fi
[[ "$result" == 7 ]] || fail 'run-step lost exit code'
log=$(ls "$DOTFILES_BUILD_ROOT/logs/failed-check-"*.log)
grep -Fq 'fixture failure' "$log" || fail 'command stderr/stdout absent from log'
grep -Fq 'exit=7' "$log" || fail 'exit code absent from log'
if grep -Fq 'bash -c' "$log"; then fail 'logger printed command arguments'; fi
[[ "$(stat -f %Lp "$log" 2>/dev/null || stat -c %a "$log")" == 600 ]] || fail 'log permissions are not private'
bash "$RUN" successful-check -- bash -c 'printf "fixture success\n"' > "$TMP/success.out"
grep -Fq 'exit=0' "$TMP/success.out" || fail 'successful log footer missing'
grep -Fq 'elapsed=' "$TMP/success.out" || fail 'step duration missing'
if bash "$RUN" bounded-check --timeout 1 -- python3 -c 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(10)' > "$TMP/bounded.out"; then
    fail 'bounded command returned success'
else
    result=$?
fi
[[ "$result" == 124 ]] || fail 'timeout exit code was not preserved'
grep -Fq 'exit=124' "$TMP/bounded.out" || fail 'timeout log footer missing'
[[ ! -s "$TEST_COMMAND_LOG" ]] || fail 'checks or activation attempted package/network changes'
pass 'per-step logs retain real exit codes without dumping command arguments'
