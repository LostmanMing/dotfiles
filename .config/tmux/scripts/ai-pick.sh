#!/usr/bin/env bash
set -uo pipefail

dir="${0%/*}"; [ "$dir" = "$0" ] && dir=.
source "$dir/fzf-common.sh"

render_rows() {
    local state=$1 query=${2:-} spin
    case "$(( $(date +%s%N) / 100000000 % 10 ))" in
        0) spin=⠋ ;; 1) spin=⠙ ;; 2) spin=⠹ ;; 3) spin=⠸ ;; 4) spin=⠼ ;;
        5) spin=⠴ ;; 6) spin=⠦ ;; 7) spin=⠧ ;; 8) spin=⠇ ;; *) spin=⠏ ;;
    esac
    if [ -n "$query" ]; then
        fzf --filter="$query" --no-sort --delimiter=$'\t' --nth=3,5,7,8 < "$state/panes" || true
    else
        cat "$state/panes"
    fi | awk -F'\t' -v OFS='\t' -v home="$HOME" -v spin="$spin" -v now="$(date +%s)" \
        -v state="$state" -v collapsed="$state/collapsed" -v searching="$query" '
      function parent(path, p) {
        p = path; sub(/\/+$/, "", p); sub(/\/[^\/]*$/, "", p)
        return p == "" ? "/" : p
      }
      function display(path) {
        if (path == home) return "~"
        if (index(path, home "/") == 1) return "~" substr(path, length(home) + 1)
        return path
      }
      function indent(depth, text, i) {
        text = ""; for (i = 0; i < depth; i++) text = text "  "
        return text
      }
      function tree(path, depth, label, i, child, hidden, age, minutes, icon) {
        hidden = !searching && (path in closed)
        print "dir", path, "dir:" path, indent(depth) "\033[38;5;75m" (hidden ? "▸ " : "▾ ") label "\033[0m  (" count[path] ")"
        if (hidden) return
        for (i = 1; i <= agents[path]; i++) {
          child = agent[path, i]
          minutes = activity[child] > 0 ? int((now - activity[child]) / 60) : -1
          if (minutes < 0) age = "-"
          else if (minutes < 60) age = minutes "m"
          else if (minutes < 1440) age = int(minutes / 60) "h"
          else age = int(minutes / 1440) "d"
          if (status[child] == "wait") icon = "\033[38;5;180m⚑ 等确认"
          else if (status[child] == "idle") icon = "\033[38;5;114m✓ 已就绪"
          else icon = "\033[38;5;75m" spin " 运行中"
          print "pane", path, child, indent(depth + 1) icon "\033[0m  " location[child] "  " child "  " age "  " summary[child]
        }
        for (i = 1; i <= children[path]; i++) {
          child = children_list[path, i]
          label = substr(child, length(path == "/" ? "" : path) + 2)
          while (children[child] == 1 && agents[child] == 0 && !(child in closed)) {
            child = children_list[child, 1]
            label = substr(child, length(path == "/" ? "" : path) + 2)
          }
          tree(child, depth + 1, label)
        }
      }
      BEGIN {
        while ((getline line < collapsed) > 0) closed[line] = 1
        close(collapsed)
        while ((getline line < (state "/panes")) > 0) {
          split(line, fields, "\t")
          path = fields[7]; if (path == "") path = "/"
          if (root == "") root = path
          while (root != "/" && path != root && index(path, root "/") != 1) root = parent(root)
        }
        close(state "/panes")
      }
      $1 != "" {
        path = $7; if (path == "") path = "/"
        id = $2
        agent[path, ++agents[path]] = id
        status[id] = $1; activity[id] = $6; location[id] = $5; summary[id] = $8
        for (p = path; ; p = parent(p)) {
          count[p]++
          if (p == "/") break
          if (!(p in seen)) {
            seen[p] = 1
            upper = parent(p)
            children_list[upper, ++children[upper]] = p
          }
        }
      }
      END { if (root != "" && count[root] > 0) tree(root, 0, display(root)) }
    '
}

if [ "${1:-}" = --rows ]; then
    render_rows "$2" "${3:-}"
    exit 0
fi
if [ "${1:-}" = --move ]; then
    awk -F'\t' -v direction="$3" -v id="${4:-}" '
      { kinds[NR] = $1; if ($3 == id) current = NR }
      END {
        if (current) {
          step = direction == "next" ? 1 : -1
          for (i = current + step; i > 0 && i <= NR; i += step) {
            if (kinds[i] == "pane") { printf "pos(%d)\n", i; exit }
          }
        }
        print "ignore"
      }
    ' "$2/rows"
    exit 0
fi
if [ "${1:-}" = --tree ]; then
    state=$2 action=$3 id=${4:-} path=${5:-} query=${6:-}
    if [ "$action" = select ] && [[ "$id" == %* ]]; then
        printf 'accept\n'
        exit 0
    fi
    if [ -n "$query" ] || [ -z "$path" ]; then
        exit 0
    fi
    awk -v path="$path" '
      $0 == path { found = 1; next }
      { print }
      END { if (!found) print path }
    ' "$state/collapsed" > "$state/collapsed.tmp"
    mv "$state/collapsed.tmp" "$state/collapsed"
    render_rows "$state" > "$state/rows.tmp"
    mv "$state/rows.tmp" "$state/rows"
    printf -v rows_q '%q' "$state/rows"
    position=$(awk -F'\t' -v id="dir:$path" '$3 == id { print NR; exit }' "$state/rows")
    printf 'reload-sync(cat %s)' "$rows_q"
    [ -z "$position" ] || printf '+pos(%s)' "$position"
    printf '\n'
    exit 0
fi

fzf_require 0.59 "prefix+a" || exit 0
state=$(mktemp -d "${TMPDIR:-/tmp}/tmux-ai-pick.XXXXXX") || exit 1
chmod 700 "$state"
refresh_pid=""
cleanup() {
    if [ -n "$refresh_pid" ]; then
        kill "$refresh_pid" 2>/dev/null || true
        wait "$refresh_pid" 2>/dev/null || true
    fi
    rm -rf -- "$state"
}
trap cleanup EXIT
trap 'exit 0' HUP INT TERM

snapshot() {
    "$dir/ai-panes.sh" | awk -F'\t' -v OFS='\t' '$1 != "" {
      rank = $1 == "wait" ? 0 : ($1 == "idle" ? 1 : 2)
      print $7, rank, $6 + 0, $0
    }' | LC_ALL=C sort -t$'\t' -k1,1 -k2,2n -k3,3nr | cut -f4-
}
snapshot > "$state/panes"
[ -s "$state/panes" ] || { tmux display-message "没有正在运行的 AI 会话"; exit 0; }
: > "$state/collapsed"
render_rows "$state" > "$state/rows"
client=${AI_PICK_CLIENT:-$(tmux display-message -p '#{client_name}')}
picker=${TMUX_PANE:-}
script="${BASH_SOURCE[0]}"
printf -v script_q '%q' "$script"
printf -v state_q '%q' "$state"
printf -v rows_q '%q' "$state/rows"
printf -v insert_q '%q' "$state/insert"
live_args=()
if command -v curl >/dev/null 2>&1 && fzf --help 2>/dev/null | grep -q -- '--id-nth'; then
    export FZF_API_KEY="$$-${RANDOM}${RANDOM}-${RANDOM}"
    live_args=(--track --id-nth=3 --listen="$state/live.sock")
    (
        while [ ! -S "$state/live.sock" ]; do sleep 0.05; done
        ticks=0
        while :; do
            sleep 0.2
            [ -e "$state/insert" ] && continue
            ticks=$(( (ticks + 1) % 5 ))
            # 状态采集每秒一次；动画仍按 200ms 渲染，搜索模式保持冻结。
            if [ "$ticks" -eq 0 ]; then
                snapshot > "$state/panes.tmp" 2>/dev/null || continue
                mv "$state/panes.tmp" "$state/panes"
            fi
            render_rows "$state" > "$state/rows.live" 2>/dev/null
            mv "$state/rows.live" "$state/rows"
            # 模糊搜索时停止推送，避免刷新藏起输入光标；空快照也更新以移除已退出的 Agent。
            [ -e "$state/insert" ] && continue
            curl -s --max-time 2 -H "X-API-Key: $FZF_API_KEY" \
                --unix-socket "$state/live.sock" -XPOST http://localhost \
                -d "reload(cat $rows_q)" >/dev/null 2>&1 || break
        done
    ) &
    refresh_pid=$!
fi

vim_keys='j,k,g,G,h,l,a,i,/,q'
hint_normal='j/k Agent · C-j/k 逐行 · h/l 展开 · / 搜索 · Enter 跳转 · q 退出'
hint_insert='Esc 回浏览 · Enter 跳转'
to_insert="execute-silent(touch $insert_q)+show-input+unbind($vim_keys)+change-header($hint_insert)"
sel=$(fzf "${FZF_THEME[@]}" ${live_args[@]+"${live_args[@]}"} \
    --ansi --disabled --no-sort --delimiter=$'\t' --with-nth=4 \
    --layout=reverse-list --header-first --info=inline --no-separator --no-input \
    --prompt='搜索 ' --header="$hint_normal" \
    --bind="j:transform($script_q --move $state_q next {3})" \
    --bind="k:transform($script_q --move $state_q prev {3})" \
    --bind='ctrl-j:down,ctrl-k:up,g:first,G:last' \
    --bind="a:$to_insert" --bind="i:$to_insert" --bind="/:$to_insert" \
    --bind="change:reload-sync($script_q --rows $state_q {q})" \
    --bind="h:transform($script_q --tree $state_q toggle {3} {2})" \
    --bind="l:transform($script_q --tree $state_q toggle {3} {2})" \
    --bind="enter:transform($script_q --tree $state_q select {3} {2} {q})" \
    --bind="esc:clear-query+hide-input+rebind($vim_keys)+change-header($hint_normal)+execute-silent(rm -f $insert_q)" \
    --bind='q:abort,ctrl-c:abort' \
    --preview='case {3} in %*) tmux capture-pane -ept {3} ;; *) printf "%s\n" {2} ;; esac' \
    --preview-window='right,45%,follow' < "$state/rows") || exit 0

pane=$(printf '%s' "$sel" | cut -f3)
[[ "$pane" =~ ^%[0-9]+$ && "$picker" =~ ^%[0-9]+$ && -n "$client" ]] || exit 0
session=$(tmux display-message -pt "$pane" '#{session_id}' 2>/dev/null) || { tmux display-message "目标 Agent 已退出"; exit 0; }
socket=$(tmux display-message -p '#{socket_path}') || exit 0
# 先清理 picker 的后台刷新，再交由 server 独立执行关闭和跳转，避免模态 pane 阻挡目标焦点。
cleanup
trap - EXIT
printf -v close '%q ' env -u TMUX -u TMUX_PANE tmux -S "$socket" kill-pane -t "$picker"
printf -v switch '%q ' env -u TMUX -u TMUX_PANE tmux -S "$socket" switch-client -c "$client" -t "$session"
printf -v window '%q ' env -u TMUX -u TMUX_PANE tmux -S "$socket" select-window -t "$pane"
printf -v focus '%q ' env -u TMUX -u TMUX_PANE tmux -S "$socket" select-pane -t "$pane"
tmux run-shell -t "$pane" "$close && $switch && $window && $focus"
