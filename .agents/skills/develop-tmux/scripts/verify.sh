#!/usr/bin/env bash
set -u

usage() {
    printf 'Usage: %s [--config PATH] [--interactive]\n' "$0"
}

source_path=${BASH_SOURCE[0]}
while [ -L "$source_path" ]; do
    source_dir=$(cd -P "$(dirname "$source_path")" >/dev/null 2>&1 && pwd)
    source_path=$(readlink "$source_path")
    [[ $source_path != /* ]] && source_path="$source_dir/$source_path"
done
script_dir=$(cd -P "$(dirname "$source_path")" >/dev/null 2>&1 && pwd)
root=$(cd "$script_dir/../../../.." >/dev/null 2>&1 && pwd)
config="$root/.config/tmux/tmux.conf"
interactive=0

while [ "$#" -gt 0 ]; do
    case $1 in
        --config)
            [ "$#" -ge 2 ] || { usage >&2; exit 2; }
            config=$2
            shift 2
            ;;
        --interactive)
            interactive=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            usage >&2
            exit 2
            ;;
    esac
done

[ -f "$config" ] || { printf 'FAIL  config not found: %s\n' "$config" >&2; exit 2; }
command -v tmux >/dev/null 2>&1 || { printf 'FAIL  tmux not found\n' >&2; exit 2; }
tmux_bin=$(command -v tmux)
config=$(cd "$(dirname "$config")" >/dev/null 2>&1 && printf '%s/%s' "$PWD" "$(basename "$config")")
config_dir=$(dirname "$config")

fail=0
shell_files=()
while IFS= read -r -d '' file; do
    shell_files+=("$file")
done < <(find "$config_dir/scripts" -maxdepth 1 -type f -name '*.sh' -print0 2>/dev/null)
for file in "${shell_files[@]}"; do
    if ! bash -n "$file"; then
        printf 'FAIL  shell syntax: %s\n' "$file"
        fail=1
    fi
done
[ "$fail" -eq 0 ] || exit 1
printf 'OK    shell syntax (%d scripts)\n' "${#shell_files[@]}"

tmp=$(mktemp -d)
socket="$tmp/tmux.sock"
home="$tmp/home"
mkdir -p "$home/.config" "$home/.tmux/plugins/tpm"
ln -s "$config_dir" "$home/.config/tmux"
printf '#!/usr/bin/env sh\nexit 0\n' > "$home/.tmux/plugins/tpm/tpm"
chmod +x "$home/.tmux/plugins/tpm/tpm"

cleanup() {
    HOME="$home" env -u TMUX "$tmux_bin" -S "$socket" kill-server 2>/dev/null || true
    rm -rf "$tmp"
}
trap cleanup EXIT INT TERM

tx() {
    HOME="$home" env -u TMUX "$tmux_bin" -S "$socket" "$@"
}

if ! tx -f /dev/null new-session -d -x 120 -y 40 -s verify 'while :; do sleep 3600; done'; then
    printf 'FAIL  could not start isolated tmux server\n' >&2
    exit 1
fi
if ! tx source-file "$config" || ! tx source-file "$config"; then
    printf 'FAIL  tmux configuration did not load twice\n' >&2
    exit 1
fi
printf 'OK    configuration loaded twice on isolated server %s\n' "$(tx display-message -p '#{version}')"

assert_equal() {
    local label=$1 expected=$2 actual=$3
    if [ "$actual" = "$expected" ]; then
        printf 'OK    %s=%s\n' "$label" "$actual"
    else
        printf 'FAIL  %s: expected %s, got %s\n' "$label" "$expected" "$actual"
        fail=1
    fi
}

assert_binding() {
    local key=$1 marker=$2 output
    output=$(tx list-keys -T prefix 2>/dev/null | awk -v key="$key" '$1 == "bind-key" && $2 == "-T" && $3 == "prefix" && $4 == key')
    if [[ $output == *"$marker"* ]]; then
        printf 'OK    prefix + %s\n' "$key"
    else
        printf 'FAIL  prefix + %s missing %s\n' "$key" "$marker"
        fail=1
    fi
}

assert_equal prefix C-z "$(tx show-options -gv prefix)"
assert_equal set-clipboard on "$(tx show-options -gv set-clipboard)"
assert_equal copy-command "$(tx show-options -gqv @clipboard_cmd)" "$(tx show-options -sqv copy-command)"
assert_equal status-justify absolute-centre "$(tx show-options -gv status-justify)"
assert_binding R source-file
assert_binding c config-pick.sh
assert_binding f path-pick.sh
if [ "$(tx display-message -p '#{>=:#{version},3.8a}')" = 1 ]; then
    for key in a c f y '?'; do
        assert_binding "$key" 'new-pane -'
    done
else
    assert_binding a split-window
    for key in c f y '?'; do
        assert_binding "$key" display-popup
    done
fi
assert_binding p paste-buffer
for key in n P; do
    output=$(tx list-keys -T prefix | awk -v key="$key" '$1 == "bind-key" && $2 == "-T" && $3 == "prefix" && $4 == key')
    assert_equal "prefix-$key-binding" "" "$output"
done
assert_binding y yazi
assert_binding '?' tldr-popup.sh

features=$(tx show-options -gv terminal-features 2>/dev/null || true)
feature_count=$(printf '%s\n' "$features" | grep -Fo 'xterm*:RGB:usstyle' | wc -l | tr -d ' ')
assert_equal terminal-features-custom-count 1 "$feature_count"

if [ "$(tx display-message -p '#{&&:#{>=:#{version},3.3},#{<:#{version},3.8a}}')" = 1 ]; then
    assert_equal popup-border-lines rounded "$(tx show-options -gv popup-border-lines)"
fi

if command -v fzf >/dev/null 2>&1; then
    tree_state="$tmp/tree"
    mkdir "$tree_state"
    : > "$tree_state/collapsed"
    printf '%s\n' \
        $'wait\t%21\twork\t\twork:1.1\t1\t/projects/api\t权限确认' \
        $'busy\t%22\tdev\t\tdev:1.2\t2\t/projects/api\t修改鉴权' \
        $'idle\t%23\twork\t\twork:2.1\t3\t/projects/api/src\t测试完成' \
        $'busy\t%24\tweb\t\tweb:1.1\t4\t/projects/web\t前端任务' > "$tree_state/panes"
    "$config_dir/scripts/ai-pick.sh" --rows "$tree_state" > "$tree_state/rows"
    tree_ids=$(cut -f3 "$tree_state/rows")
    assert_equal tree-directory-and-agent-order $'dir:/projects\ndir:/projects/api\n%21\n%22\ndir:/projects/api/src\n%23\ndir:/projects/web\n%24' "$tree_ids"
    "$config_dir/scripts/ai-pick.sh" --tree "$tree_state" toggle dir:/projects/api /projects/api > "$tree_state/action"
    assert_equal tree-collapsed-ids $'dir:/projects\ndir:/projects/api\ndir:/projects/web\n%24' "$(cut -f3 "$tree_state/rows")"
    "$config_dir/scripts/ai-pick.sh" --rows "$tree_state" '测试完成' > "$tree_state/search"
    assert_equal tree-search-retains-parents $'dir:/projects\ndir:/projects/api\ndir:/projects/api/src\n%23' "$(cut -f3 "$tree_state/search")"
    "$config_dir/scripts/ai-pick.sh" --rows "$tree_state" 'no-such-agent' > "$tree_state/search"
    assert_equal tree-empty-search "" "$(<"$tree_state/search")"
    "$config_dir/scripts/ai-pick.sh" --tree "$tree_state" toggle dir:/projects/api /projects/api > "$tree_state/action"
    assert_equal tree-reexpanded-ids "$tree_ids" "$(cut -f3 "$tree_state/rows")"
    "$config_dir/scripts/ai-pick.sh" --tree "$tree_state" toggle %21 /projects/api > "$tree_state/action"
    assert_equal tree-leaf-toggle-parent $'dir:/projects\ndir:/projects/api\ndir:/projects/web\n%24' "$(cut -f3 "$tree_state/rows")"
    "$config_dir/scripts/ai-pick.sh" --tree "$tree_state" toggle dir:/projects/api /projects/api > "$tree_state/action"
    assert_equal tree-parent-toggle-reopens "$tree_ids" "$(cut -f3 "$tree_state/rows")"
    assert_equal tree-next-from-root 'pos(3)' "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" next dir:/projects)"
    assert_equal tree-next-skips-directory 'pos(6)' "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" next %22)"
    assert_equal tree-prev-skips-directory 'pos(4)' "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" prev %23)"
    assert_equal tree-first-agent-boundary ignore "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" prev %21)"
    assert_equal tree-last-agent-boundary ignore "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" next %24)"
    "$config_dir/scripts/ai-pick.sh" --tree "$tree_state" toggle dir:/projects/api /projects/api > "$tree_state/action"
    assert_equal tree-next-skips-collapsed-agents 'pos(4)' "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" next dir:/projects)"
    "$config_dir/scripts/ai-pick.sh" --tree "$tree_state" toggle dir:/projects /projects > "$tree_state/action"
    assert_equal tree-no-visible-agents ignore "$("$config_dir/scripts/ai-pick.sh" --move "$tree_state" next dir:/projects)"
    assert_equal tree-leaf-enter accept "$("$config_dir/scripts/ai-pick.sh" --tree "$tree_state" select %21 /projects/api)"
fi

for tool in fzf tldr nvim rg yazi ruby; do
    command -v "$tool" >/dev/null 2>&1 || printf 'WARN  optional command not found: %s\n' "$tool"
done

[ "$fail" -eq 0 ] || exit 1
printf 'PASS  isolated tmux verification\n'

if [ "$interactive" -eq 1 ]; then
    python3 "$root/.agents/skills/env-setup/scripts/verify-runtime.py" tmux --config "$config" --tmux-bin "$tmux_bin"
fi
