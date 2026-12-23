# Tmux Config — LostmanMing

## Install

Use `/env-setup` for fresh-machine or post-clone activation. It collision-checks `~/.config/tmux`, creates only a missing safe link, validates this configuration repeatedly on a private socket, and sources an active server only after explicit approval. Without a skill host, run:

```bash
~/dotfiles/.agents/skills/env-setup/scripts/bootstrap.sh --check
~/dotfiles/.agents/skills/env-setup/scripts/bootstrap.sh --apply
```

This base step does not need TPM, fzf, tldr, ruby, or yazi. Without them, `prefix=C-z`, splits, windows, and pane navigation still work; only their corresponding plugins or popup tools are unavailable.

### Optional plugins and popup tools

```bash
# TPM plugin manager; install it only when tmux-jump or another TPM plugin is wanted.
[ -d ~/.tmux/plugins/tpm ] || git clone https://github.com/tmux-plugins/tpm ~/.tmux/plugins/tpm

# Press prefix + I inside tmux, then verify the tmux-jump runtime dependency.
command -v ruby || echo "tmux-jump 需要 ruby"
```

`prefix + c/f/?/a` requires `fzf >= 0.59`; `prefix + ?` also needs `tldr --update`, and `prefix + y` needs yazi. tmux 最低 **3.8a**（官方 tag 源码编译，保留在仓库 `tmp_build/`；脚本入口见 `AGENTS.md`）。See `AGENTS.md` for the full dependency list and Ubuntu 22.04 tmux/fzf installation details.

> Reload later configuration changes with `tmux source-file ~/.config/tmux/tmux.conf` after user approval.

## Prefix: `Ctrl+z`

## Plugins

| 插件 | 作用 |
|------|------|
| vim-tmux-navigator | `Ctrl+hjkl` nvim ↔ tmux 无缝导航（tmux 侧为原生绑定，不依赖 TPM；nvim 侧装 christoomey/vim-tmux-navigator） |
| tmux-jump | `prefix + Space` 再按 `s`，easymotion 式跳转光标（需 ruby） |

### 插件用法

- **tmux-jump**：`prefix + Space` 进入 `jump` 子表（状态栏左侧会显示 `jump`）→ 按 `s` → 输入一个目标字符 → 屏幕上该字符处标字母 → 按字母把光标跳过去；`Esc` 退出子表。

## Clipboard

tmux 内 nvim 通过 OSC 52 + tmux passthrough 写入系统剪贴板（服务端开 tmux 时生效）。

## Keybindings

### Pane

| 快捷键 | 功能 |
|--------|------|
| `prefix + h/j/k/l` | 面板导航（vim 风格） |
| `prefix + \` | 垂直分屏 |
| `prefix + -` | 水平分屏 |
| `prefix + ;` | 上一个面板（默认） |
| `prefix + z` | 全屏/还原面板（默认） |
| `prefix + x` | 关闭面板（默认） |

### Window

| 快捷键 | 功能 |
|--------|------|
| `prefix + t` | 新建窗口 |
| `prefix + Tab` | 原生模糊窗口切换（3.8+） |
| `prefix + 1-9` | 切到窗口 1-9 |
| `prefix + ,` | 重命名窗口 |
| `prefix + &` | 关闭窗口 |

### Session

| 快捷键 | 功能 |
|--------|------|
| `prefix + S` | 新建 session |
| `prefix + s` | session/窗口选择器（行首带 AI 状态图标） |
| `prefix + w` | 窗口选择器（行首带 AI 状态图标） |
| `prefix + a` | **AI 会话选择器** —— 跨所有会话只列正在跑的 AI，模糊搜索 + 右侧实时预览 |
| `prefix + N` | 下一个 session |
| `prefix + Shift-Tab` | 原生模糊会话切换（3.8+） |
| `prefix + .` | 重命名 session |
| `prefix + d` | detach |

### AI 状态指示

在跑 qodercli / Claude Code 的 pane 会显示状态图标：

| 图标 | 含义 |
|------|------|
| `⚑` 黄（加粗） | **等你确认** —— 在问你问题或等权限批准 |
| `⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏` 蓝（动态帧） | 进行中；10 帧每秒 1 圈（100ms 一帧），只在真有 AI 在跑时才动、跑完自动停 |
| `✓` 绿 | 已完成 / 空闲 |

四处可见：

1. **窗口名旁** —— 只反映**当前会话**，且取窗口的**活动 pane**；分屏且 AI pane 非活动时不显示
2. **`prefix + w` / `prefix + s` 选择器行首** —— 跨会话，**会话行 / 窗口行 / pane 行都有**。会话行是该会话内所有 pane 的**聚合**，取最严重的一个（等你确认 > 进行中 > 已完成），所以会话里只要有一个窗口在等你确认，`prefix + s` 折叠着也能看到 `⚑`（聚合值由 `scripts/ai-status.sh` 每 `status-interval` 写进会话选项 `@ai_sess`）；动态帧在选择器开着时跟着状态栏一起转
3. **底部状态条右侧** —— 形如 `⚑2 ⠋1 ✓3`，**跨所有会话逐 pane 统计**，是唯一不受上面两条作用域限制的视图；没有 AI pane 时不显示
4. **`prefix + a` 的 AI 会话选择器** —— 只列 AI，按工作目录树分组，同目录内 `⚑` 置顶，右侧实时预览对方屏幕；列表每 0.2s 重渲染动画，状态、age 与排序每 1s 采集一次。见下

状态来源：qodercli 把状态写在它自己的 `pane_title` 里；Claude Code 不写，但它自己维护 `~/.claude/sessions/*.json`（就是它 fleetview 用的那份）。`scripts/ai-status.sh` 每 `status-interval`（2 秒）把两边归一化后写进 pane 选项 `@ai_state`，上面四处读的都是它。两个 CLI 都**零配置**，不需要挂任何 hook。

图标最多滞后一个 `status-interval`（2 秒）；busy 的转圈动画不受它限制——**tmux 3.8+** 由状态行里的原生 `#{A/…}` 自绘（tmux 每 100ms 自动重绘换帧，零后台进程），更旧的 server 由 `scripts/ai-spin.sh` 的 burst 以 ~10Hz 独立刷新；macOS 用 Python 3 标准库启动并加锁，无需 GNU `setsid`/`flock`。**tmux 的 format 故意不直接读 `pane_title`** —— 标题是 CLI 自己的地盘（Claude 运行时会不停改写），我们插手就会互相覆盖，图标会闪。

### AI 会话选择器（`prefix + a`）

3.8a+ 在居中 90% × 80% 的模态浮动 pane 中打开，按真实工作目录分组，共用父路径合并为目录树：

```
▾ ~/proj  (4)
  ▾ api  (3)
    ⚑ 等确认  work:1.1  %3  3m   改登录流程
    ⠋ 运行中  dev:1.2   %7  0m   调整接口
    ▾ src  (1)
      ✓ 已就绪  work:2.1  %9  16h  补充测试
  ▾ web  (1)
    ⠋ 运行中  web:1.1   %12  0m  页面重构
```

目录行显示分组及其 Agent 总数，连续单分支目录合并显示。Agent 行显示状态、`会话:窗口.面板`、唯一 `%pane_id`、距上次窗口活动的时间和 CLI 摘要；同目录多开仍可区分，不同 checkout/worktree 不合并。

目录按路径排序，同目录内按**等确认 → 已就绪 → 运行中**和最近窗口活动排序。搜索匹配完整目录、会话和摘要，仅过滤 Agent，同时保留匹配项的父目录；搜索时临时展开被收起的目录，Esc 后恢复收起状态。

**vim 双模式**，进去是浏览态，不会一上来就抢你的按键：

| 按键 | 浏览（normal） | 搜索（insert） |
|------|---------------|---------------|
| `j` / `k` | 只在可见 Agent 行之间移动，跳过目录 | 输入字符 |
| `Ctrl-j` / `Ctrl-k` | 逐行移动，包含目录和 Agent | 同左 |
| `g` / `G` | 跳到首 / 尾 | 输入字符 |
| `h` / `l` | 都切换目录的收起/展开；Agent 行切换所在目录 | 输入字符 |
| `a` / `i` / `/` | **进搜索** | 输入字符 |
| `esc` | 空操作（和 vim 一致） | **回浏览**，并清掉已输入的过滤词 |
| `enter` | 目录行展开/收起，Agent 行关闭选择器后跳转 | Agent 行跳转；目录行不改变搜索结果 |
| `q` | 退出 | 输入字符 |
| `ctrl-c` | 退出 | 退出 |

只有搜索态才会出现输入行；按键提示钉在最后一行，跟着模式变。右侧只读预览所选 Agent 的真实画面；目录行显示完整路径。外部点击可关闭，取消后恢复原焦点、zoom 和平铺布局。

列表是**活**的：`进行中` 的图标跟着状态栏一起转，动画每 0.2s 重渲染，age、⚑/✓ 与排序每 1s 采集一次（帧在脚本里按 100ms 时间片本地计算，不依赖后台进程）。刷新只换内容——光标按 `pane_id` 跟踪（fzf `--track --id-nth=3`），排序变化不会把选择带走；**搜索（insert）态列表暂停刷新**（fzf 重绘会让搜索框光标闪，冻结几秒换输入绝对稳），`esc` 回浏览自动恢复。这套用 fzf 的 `--listen` 实现；fzf 太老（没有 `--id-nth`）时自动退回静态快照，其余不变。

需要 `fzf >= 0.59`（`apt` 上 Ubuntu 22.04 的 0.29 不够用，装法见 `AGENTS.md`）；列表实时刷新需要支持 `--listen`/`--id-nth` 的新版 fzf（0.74+）。

### Copy Mode

| 操作 | 快捷键 |
|------|--------|
| 进入复制模式 | `prefix + Esc` / `Enter` |
| 退出 | `i` / `a` / `q` / `Esc` / `Enter` |
| 开始选择 | `v` |
| 行选择 | `V` |
| 块选择 | `Ctrl+v` |
| 复制 | `y` —— **复制后留在 copy-mode**，滚动位置不变，可以接着选下一段 |
| 粘贴 | `prefix + p` |

### 剪贴板互通

本地机器（Mac/Win）SSH 到远程、远程开 tmux、tmux 里开 nvim，三者互通。全靠 OSC 52，tmux buffer 当中转站：

```
     nvim yank ──OSC52──┐
                        ├─→ tmux 截获入 buffer ──OSC52 转发──→ 本地机器剪贴板
     tmux 里按 y ───────┘         │
                                  └──→ nvim 里 p 读 tmux buffer
```

| 在哪复制 | 本地 Cmd+V | tmux `prefix + p` | nvim `p` |
|---------|-----------|------------------|---------|
| nvim 里 `y` | ✅ | ✅ | ✅ |
| tmux 里 `y` | ✅ | ✅ | ✅ |
| 本地机器上复制 | — | ❌ | ❌ |

**唯一的限制**：本地复制的内容，远程 normal 模式下 `p` 拿不到——那需要 OSC 52 **读**，绝大多数终端出于安全默认拒绝（iTerm2 有开关、WezTerm 可配、Windows Terminal 不支持）。直接按终端的 Cmd+V 即可，shell 和 nvim 插入模式都正常。

复制会**同时**走两条路，谁通算谁的：`set-clipboard on` 的 OSC 52，加上探到的本地剪贴板工具（`pbcopy`/`wl-copy`/`xclip`/`clip.exe`）。`copy-command` 与检测到的工具同步，鼠标拖选、双击/三击也走本地工具，不再只依赖 OSC 52；键盘 `y` 仍保留在复制模式，鼠标复制仍按默认行为退出。

- 终端支持 OSC 52（iTerm2 / WezTerm / kitty / Alacritty 等）→ 什么都不用装
- 终端**不支持**（实测有这样的机器）→ 需要 SSH X11 转发 + `xclip`，并且本地跑着 XQuartz / VcXsrv 且开了剪贴板同步

怎么判断自己属于哪种：跑 `printf '\033]52;c;%s\007' "$(printf 'TEST' | base64 | tr -d '\n')"`，然后本地按 Cmd+V。粘出 `TEST` 就是支持。

### Other

| 快捷键 | 功能 |
|--------|------|
| `prefix + ?` | 模态浮动 pane 打开 tldr 命令速查（双模式） |
| `prefix + H` | 显示所有 tmux 快捷键 |
| `prefix + R` | 重载配置 |
| `prefix + c` | 模态浮动 pane 中选择并编辑配置文件 |
| `prefix + f` | 模态浮动 pane 中模糊选择当前窗口各 pane 的可见路径并复制（3.8a+；旧 server 用 popup） |
| `prefix + y` | 模态浮动 pane 打开 yazi（未安装则提示） |

以上四个工具在 server >= 3.8a 时使用模态浮动 pane，旧 server 保留 popup。外框统一单线蓝边，前缀直传，关闭后恢复原焦点、zoom 和布局。配置选择器的 Esc 由 fzf/Neovim 处理，编辑完成用 `:q` 退出，不会因 Esc 或外部点击直接丢失修改；Yazi 的 Esc 仍取消内部操作，`q` 退出；外部点击也不强制关闭，保护它启动的编辑器。

### 路径选择器（`prefix + f`）

server >= 3.8a 时使用居中的模态浮动 pane（80% × 70%，单线蓝边），输入过滤词后按 Enter 复制路径，同时写入 tmux buffer/OSC 52 与可用的本地剪贴板工具；Esc、Ctrl-C 或点击外部取消。打开期间前缀键直传选择器，不操作底层 pane；关闭后恢复原焦点、zoom 和平铺布局。旧 server 继续使用 popup。

### TLDR 命令速查（`prefix + ?`）

顶部输入命令，下方显示查询结果；输入 `git stage` 这类多词命令会自动转换为对应的 `git-stage` 页面。进入结果后输入栏收起，让内容占满浮动 pane；`a` / `i` 可随时清空并重新查询。

| 按键 | 输入栏 | 查询结果 |
|------|--------|----------|
| `Enter` | 查询并进入结果 | — |
| `j` / `k` | 输入字符 | 下一行 / 上一行 |
| `[` / `]` | 输入字符 | 上一段 / 下一段（按空行跳转） |
| `g` / `G` | 输入字符 | 首行 / 尾行 |
| `Ctrl-u` / `Ctrl-d` | — | 上 / 下半页 |
| `Ctrl-b` / `Ctrl-f` | — | 上 / 下整页 |
| `y` | 输入字符 | 复制当前完整逻辑行 |
| `a` / `i` | 输入字符 | 清空并返回输入栏 |
| `Esc` | 退出 | 退出 |
| `q` | 输入字符 | 退出 |

页面缓存由 tldr 客户端管理；首次初始化或需要刷新时运行 `tldr --update`。选择器不猜测客户端的缓存目录，也不在打开时强制更新。fzf 选择器统一从 `scripts/fzf-common.sh` 读取 OneDark 配色与无留白布局；tmux 3.8a+ 的浮动 pane 外框统一单线蓝边，3.3 至 3.8 的旧 popup 保持圆角蓝边。

### 状态栏提示

左侧状态块随当前按键状态变化：按下 `prefix` 显示 `PREFIX`；进入自定义 key-table（如 `prefix + Space` 后的 `jump` 子表）显示该表名字；平时用柔和蓝色文字显示 session 名，并在后面用灰色显示当前 pane 路径最后几级，路径经 tmux q 转义，目录名含空格或单引号也正常。非活动分隔线为低对比灰，活动 pane 仍为加粗蓝色。中间窗口列表相对整个终端绝对居中，不会被左侧长路径或右侧 AI 计数挤偏。
