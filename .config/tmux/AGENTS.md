# AGENTS.md — tmux

本文件供 AI Agent 配置 tmux 环境时参考。

**重要**: 先询问用户需要哪些插件/功能，按需安装对应依赖，不要一次性全装。

## Requirements

### 系统依赖

| 软件 | 用途 | 备注 |
|------|------|------|
| tmux >= 3.8a | 终端复用器 | **最低版本**，默认从官方 `3.8a` tag 源码编译（见下）。保留旧 server 配置保护，但安装与激活检查不再接受 3.8/3.8-rc 或更旧版本 |
| fzf >= 0.59 | popup/选择器界面 | Ubuntu 22.04 apt 的 0.29 太旧，安装步骤见下 |
| tldr | `prefix + ?` 命令速查 | 首次运行需 `tldr --update` 下载页面缓存 |
| yazi | `prefix + y` 浮窗文件管理器 | 可选；未安装时只显示提示，不影响其他功能。安装步骤见下 |
| Git | 拉取仓库/插件 | Phase 1 克隆 dotfiles 需要；Phase 2 安装 TPM 插件时也需要 |
| Python 3 | macOS 动画 burst | 旧 server 的状态栏和 choose-tree 动画使用标准库实现非阻塞锁与独立进程组，不需要安装 GNU setsid/flock |
| TPM | 插件管理器 | 可选；只在需要 tmux-jump 等 TPM 插件时安装：`git clone https://github.com/tmux-plugins/tpm ~/.tmux/plugins/tpm`。基础 prefix/分屏/窗口配置不依赖 TPM |
| 剪贴板工具 | 视终端而定 | 复制走**两条并行**的路：`set-clipboard on` 的 OSC 52，加上探到的本地工具（`pbcopy`/`wl-copy`/`xclip`/`clip.exe`）。终端支持 OSC 52 就不需要工具；**不支持的话就得靠 SSH X11 转发 + `xclip`**（实测有这样的机器） |

### 插件依赖（按需）

| 插件 | 依赖 | 说明 |
|------|------|------|
| tmux-jump | `ruby` | 跳转脚本用 ruby 运行，PATH 里必须有 `ruby` |
| vim-tmux-navigator | Neovim | nvim 侧装 `christoomey/vim-tmux-navigator`；tmux 侧是 tmux.conf 原生绑定，不依赖 TPM |

### 基础环境安装（tmux 最低 3.8a）

Ubuntu 22.04 apt 的 tmux 3.2a 不满足要求。统一使用 bootstrap 的源码安装脚本，默认从官方 `3.8a` tag 构建 tmux，并同时准备 Neovim 最小环境。源码、构建缓存和安装产物保留在仓库 `tmp_build/`（Git 忽略），可执行文件链接到 `/usr/local/bin`；不覆盖已有系统文件或无关链接。

```bash
bash ~/dotfiles/.agents/skills/env-setup/scripts/install.sh --check
bash ~/dotfiles/.agents/skills/env-setup/scripts/install.sh --apply
# 环境恢复时仅重建可执行文件链接，不重新编译。
bash ~/dotfiles/.agents/skills/env-setup/scripts/install.sh --link-only
```

新版 client 可连接现有旧 server，但 `tmux -V` 只显示 client 版本；服务端版本用 `tmux display-message -p '#{version}'`。不要为了升级强杀仍有工作的 server：现有会话全部自然结束后，下次启动会使用新 binary；`--source-active-tmux` 也要求 server >= 3.8a。

- **ruby**: `apt install ruby` / `brew install ruby`

## Installation

空机器或 clone 后的基础激活统一调用 `/env-setup`。它会先检查碰撞，只创建缺失的 `~/.config/tmux` 链接，用私有 socket 连续加载配置并验证 `prefix=C-z`；只有用户明确许可时才 source 活跃 server，绝不 kill/restart。无 skill host 时直接运行：

```bash
~/dotfiles/.agents/skills/env-setup/scripts/bootstrap.sh --check
~/dotfiles/.agents/skills/env-setup/scripts/bootstrap.sh --apply
```

不要在这里手写 `ln -sfn` 或默认-socket 验证命令替代脚本。基础 prefix/分屏/窗口/pane 导航不依赖 TPM、fzf、tldr、ruby 或 yazi。

需要插件和 popup 工具时再按需安装：

```bash
[ -d ~/.tmux/plugins/tpm ] || git clone https://github.com/tmux-plugins/tpm ~/.tmux/plugins/tpm
# 在 tmux 内按 prefix + I 拉取插件（prefix = Ctrl+z）

command -v ruby || echo "请先安装 ruby"
chmod +x ~/.config/tmux/scripts/*.sh

# prefix + a 和 prefix + ? 需要 fzf >= 0.59；Ubuntu 22.04 的 apt 版本过旧。
curl -fsSL https://github.com/junegunn/fzf/releases/download/v0.74.2/fzf-0.74.2-linux_amd64.tar.gz \
  | tar xz -C /usr/local/bin fzf && fzf --version

apt-get install -y tldr
tldr --update

# prefix + y 的 yazi 可选；从官方 Releases 安装匹配架构的 yazi 和 ya 到 ~/.local/bin。
# 不要使用旧命令 `cargo install yazi-fm yazi-cli`。
```

### 开发与隔离验证

修改 tmux 配置时使用 `/develop-tmux`。先运行隔离验证，不要把用户正在工作的 server 当测试环境：

```bash
~/dotfiles/.agents/skills/develop-tmux/scripts/verify.sh
~/dotfiles/.agents/skills/develop-tmux/scripts/verify.sh --interactive
```

第一条检查 shell 语法、配置连续加载和关键绑定；第二条调用统一的 `verify-runtime.py tmux`，自动附着私有 client 验证导航/粘贴、路径选择与取消、Yazi、tmux-jump，保存逐项报告和截图。尚未覆盖的场景需扩展维护中的测试，不临时手写驱动；缺依赖返回 2，不算通过。只有隔离验证通过后，才按用户许可 source 活跃 server。

### 版本下限

所有硬性要求集中在这里。**改动前先看这张表**，别引入更高的下限而不记一笔。

| 依赖 | 下限 | 卡在哪个特性 | 不满足会怎样 |
|------|------|------------|------------|
| tmux | **3.8a**（最低版本，官方 tag 源码构建） | `popup-border-lines rounded`、`popup-style`、`popup-border-style`、状态栏原生动画帧 `#{A/…}`（旧版退化为 burst 驱动，见动态帧一节）；旧版本兼容由服务端版本条件保护。3.8 没有 `passthrough` 选项（`tmux.conf` 有记） | 旧 server（3.2a 等）功能可用，但 popup 外框仍是方角且不能统一着色，动画走外部 burst |
| `tmux-256color` terminfo | 可选 | `default-terminal` 优先用它（有 `Smulx` undercurl 和斜体）；`if-shell` 探不到会自动退回 `xterm-256color` | 只是失去 undercurl / 斜体，其余照常 |
| fzf | **0.59**（实测装的是 0.74.2） | `--no-input` / `show-input` / `hide-input` —— `prefix+a` 与 `prefix+?` 的 vim 双模式。另外还要 `rebind`（0.30 引入）和 `change-header`（0.40 引入），都被 0.59 覆盖 | fzf 吐一句参数错误就退出、pane/popup 瞬间关掉，等于静默失败；两个脚本都有显式版本检查 |
| Claude Code | 实测 2.1.161 / 2.1.220 可用。`claude agents` 子命令的下限是 2.1.139，`sessions/*.json` 是它的后端，**推测**同批引入，未实测更早版本 | `~/.claude/sessions/<pid>.json` 的 `status` / `procStart` / `cwd` / `kind` 字段。**`kind` 缺失的记录会被整条丢弃**（照抄 Claude 自己的行为），所以更早版本若不写 `kind` 就全都不认 | Claude 的 pane 永远没图标，qodercli 不受影响 |
| 平台 | Linux | `procStart` 与 `/proc/<pid>/stat` 第 22 字段（starttime）对齐、从 `tty_nr` 解 `/dev/pts/N` | macOS 上 Claude 侧完全失效 |
| awk | mawk / gawk 均可 | 只用 POSIX 子集。但 mawk 的 `length`/`substr` 按**字节**算，所以代码里刻意不截断中文摘要、前导字形也显式列举而不用 `[^ ]` | 中文被截成半个字符 |
| ruby | 任意 | tmux-jump 插件 | `prefix + Space s` 报 `returned 127` |

### 剪贴板互通

本地机器 ↔ 远程 tmux ↔ 远程 nvim 三方互通。复制走**两条并行**的路，谁通算谁的；tmux buffer 当内部中转站：

```
  nvim yank ─┬─OSC52──→ tmux 截获入 buffer ──转发──→ 支持 OSC 52 的终端
             └─工具───→ xclip/pbcopy/...（给不支持 OSC 52 的终端兜底）
  tmux 按 y ─┬────────→ tmux buffer ──→ nvim 的 p 读 `tmux save-buffer -`
             └─工具───→ 同上
```

实测依据（都在隔离 socket 上用 `script` 录终端输出流验过）：

| 验证项 | 结果 |
|--------|------|
| `set-clipboard on` 时内层程序发的 OSC 52 | **被 tmux 截获写进自己 buffer** |
| `set-clipboard external` 时 | 只透传，**不入 buffer** —— nvim ↔ tmux 那条腿会断，**所以不能改成 external** |
| `copy-selection`（不带 pipe） | 既入 buffer **又**往外发 OSC 52 |
| `copy-pipe` 到一个必然失败的命令 | buffer **照样被填**、也照样留在 copy-mode —— 所以挂工具是纯增量，零代价 |
| 某台机器的本地终端 | **不接受 OSC 52**，`printf '\033]52;...'` 到本地按 Cmd+V 拿不到东西 |

**远程复制不到本地时，优先检查 SSH 是否漏了 `-X`**：依赖 X11 转发 + `xclip` 的环境应使用 `ssh -X <目标主机>`（或已有 `ForwardX11 yes` 配置），并在实际 tmux pane 内确认 `DISPLAY` 非空、本地 X server 已启动且开启剪贴板同步。未开启 X11 转发时，`xclip` 无法写入本地剪贴板；不要先认定是 tmux/nvim 配置问题。OSC 52 是独立通路，不依赖 `-X`，仍需保留。

路径选择器的 load-buffer -w 也必须并行调用已检测的本地工具，不能只依赖 OSC 52；取消时两条通路都不改写。status-left 中 pane_current_path 必须用 tmux 的 q 转义，不手工拼单引号。非活动 pane-border-style 为 #5c6370，活动边框保留 #61afef,bold。

`copy-command` 必须同步为 `@clipboard_cmd` 的检测结果（无工具时清空），让默认 MouseDragEnd/DoubleClick/TripleClick 的无参数 copy-pipe 使用同一工具；仅给 y 传命令会漏掉鼠标复制。保持默认鼠标退出行为，y 仍留在 copy-mode。

**为什么 `@clipboard_cmd` 探测必须留着**：曾经删过一次，理由是「`copy-selection` 单独就能发 OSC 52，外部工具多余」。结果那台终端不认 OSC 52 的机器**直接复制不出去**——它一直靠 SSH X11 转发 + `xclip`。**不要再删，也不要按 SSH 排除**（远程恰恰是最需要这条兜底的场景）。

判断上唯一要小心的是：**别拿 `DISPLAY` 做二选一**。以前 nvim 侧看到 `DISPLAY` 有值就只走 `xclip`、不发 OSC 52，那样两头都可能落空。现在两条并行，不再二选一。

**`terminal-features` 必须先 `-gu` 再 `-as`**：`-as` 是追加，每次 `prefix + R` / `tmux source` 都再加一份，实测不加 `-gu` 连按两次就攒到 5 条（`terminal-overrides` 同理，历史上攒到过 `xterm*:Tc` ×19）。`-gu` 会恢复 tmux 自带的两条默认（`xterm*:clipboard:...` 和 `screen*:title`，其中 `clipboard` 正是 OSC 52 外发所需），要留着。

**本地 → 远程方向的限制**：normal 模式 `p` 拿不到本地剪贴板，那需要 OSC 52 **读**，绝大多数终端出于安全默认拒绝。用终端的 Cmd+V 即可（shell 和 nvim 插入模式正常）。nvim 侧刻意**不用** `vim.ui.clipboard.osc52` 的 `paste`——它等终端回应，runtime 源码里写死先等 1s 再等 9s，每次 `p` 都会卡住。

### AI 状态指示与选择器

四个脚本，一条数据流：

| 脚本 | 谁调 | 干什么 |
|------|------|--------|
| `scripts/ai-panes.sh` | 下面两个 | **唯一的判定逻辑**：遍历所有 pane，判定哪些在跑 AI、什么状态，输出 TSV。纯数据，不排版 |
| `scripts/ai-status.sh` | `status-right` 的 `#()`，每 `status-interval`（2s） | 把三态计数写进 `@ai_wait`/`@ai_busy`/`@ai_idle`（**不输出 stdout**），把状态写进 `@ai_state`（pane）与 `@ai_sess`（会话）；busy>0 时用 `flock -n` 拉起 ai-spin.sh |
| `scripts/ai-spin.sh` | 被 ai-status.sh 按需拉起 | busy 动画 burst：~10Hz 更新 `@ai_spin` 并 `refresh-client -S` 强制重绘状态栏；一轮 ~2.5s 后自己退出 |
| `scripts/ai-pick.sh` | `prefix + a`；`--rows` 被它自己的 reload 循环周期调用 | fzf 界面 + 跳转；列表靠 `--listen` 周期重渲染保活 |

三段计数为什么不从脚本 stdout 输出：**`#()` 的输出按 `status-interval` 缓存**，busy 图标要 10Hz 的刷新只能走「选项 + format」，因为 format 在每次状态栏重绘时都会重新展开，而 `#()` 不会（见下）。

**两个 CLI 都零配置**，不需要在 Claude 或 qodercli 里挂任何 hook。

状态来源：

- **qodercli** 原生把状态写在 `pane_title` 里，后缀是 `| Working` / `| Action Required` / `| Ready`（还带任务摘要）
- **Claude Code** 不写 title，但维护 `~/.claude/sessions/<pid>.json`，这是它 fleetview 用的同一份数据。两个字段的处理都**照抄 Claude bundle 里它自己的逻辑**，别自己发明：

  | 字段 | 全集 | 我们怎么处理 |
  |------|------|------------|
  | `status` | `["busy","shell","idle","waiting"]` | 只有 `idle` 和 `waiting` 是特例，**其余一律算「进行中」**（含 `shell`，即在 Claude 里跑 shell）。抄的是它的 `e==="idle"?"idle":e==="waiting"?"waiting":"busy"`。这样将来新增状态只会退化成进行中，不会整个 pane 没图标——`shell` 就曾这么漏掉过 |
  | `kind` | `["interactive","bg","daemon","daemon-worker"]` | 只收 `interactive` 和**没有 `jobId` 的 `bg`**；`daemon` / `daemon-worker` 和**缺 `kind` 字段**的记录都丢。抄的是它列 agents 时的 `if (d.kind !== "interactive" && d.kind !== "bg") continue; if (d.kind === "bg" && d.jobId) continue;` |

  不过滤 `kind` 的后果：一个 busy 的后台进程只要 tty 落在同一个 pane 上，就会盖掉那个 pane 里已经答完的交互会话——我们是按最严重聚合的。

**铁律：我们绝不写 `pane_title`。** 曾经给 Claude 合成过标题，结果 Claude 自己也在写标题（设置项 `terminalTitleFromRename`），运行时每渲染一次就覆盖掉，我们每 2 秒抢回来 —— 底部标签的图标就一闪一闪。现在标题完全归 CLI 所有，我们只写自己的 `@ai_state`，没人能覆盖。tmux 的 format 也一律读 `@ai_state`，不读 `pane_title`。代价是图标最多滞后一个 `status-interval`。

**busy 图标是动态帧**：`⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏` 圆点 spinner（U+28xx，East Asian Width = N；10 帧、100ms 一帧、1s 一圈；比实心象限 ⣾⣽⣻⢿ 小巧）。帧值有两个来源，tmux.conf 用 `if-shell -F '#{>=:#{version},3.8}'` 按服务端版本二选一（**两份都留着**，运行中的旧 server 重载也不能坏）：**3.8+ 原生 `#{A/…}`**（状态行自绘、零外部进程）；**旧版 `@ai_spin`**（burst 写帧 + `refresh-client -S` 重绘）。下面几条实测结论改动前先读：

1. **`status-interval` 最小 1s**（0.5 直接报 value is invalid），所以「靠 interval 换帧」的动画上限就是 1 帧/秒，观感卡；`refresh-client -S` 可以把重绘提到 ~10Hz。
2. **`refresh-client -S` 会立即重新展开 format，但不会重跑 `#()`**（实测：10Hz -S 下 `date` 探针仍只按 interval 执行）。所以聚合脚本的节奏（2s）和动画刷新（100ms）互不拖累，但也意味着 **busy 计数不能放在脚本 stdout 里**——`#()` 输出按 interval 缓存，必须由脚本写选项、format 读选项渲染。附带效应：每次 -S 的状态栏重绘还会顺带重建当前窗口里可见的 mode（见第 5 条），choose-tree 的动画就挂在这条路上。
3. **`#{A/count:frame,frame,…}` 是 3.8 的状态行原生动画**：每 count×100ms 换一帧（count 省略即 1）；**只要状态行里出现 A 修饰符，tmux 自己每 100ms 重绘**（3.8-rc2 隔离实测：10 帧/秒连转、4s 仅 ~1 jiffy CPU；`window-status-format` 里同样可用）。**但 man 限定它只出现在状态行和 `pane-border-format`**——`choose-tree -F` 和 fzf 都用不了，这是下面两处 picker 不能借它的原因。
4. **busy burst 是短命进程 + 非阻塞锁，不是守护进程**：Linux 用 `setsid flock -n <每 server 一把>/ai-spin.sh`；macOS 用 Python 3 的 `os.setsid()` 与 `fcntl.flock()`，Python 父进程在 burst 结束前持锁。一轮 ~2.5s 覆盖 2s 的 interval 后自己退出，期间每 0.8s 查 `@ai_busy` 归零提前收工。三个约束都不能省：
   - `setsid`：burst 必须脱离 `#()` job 的进程组，否则 job 结束被一并回收；
   - 三路重定向 `/dev/null`：burst 若继承 job 的输出管道，tmux 会一直认为该 `#()` 没跑完；
   - `flock -n`：每个客户端的 status-right 都会跑聚合脚本，没锁会起一堆 burst。
   帧由 **100ms 时间片取模**（不是自增，10 帧 = 1s 一圈），所以 burst 接力时不会跳帧。**拉起条件按版本分**：3.8+ 只在「busy 且该 server 有 tree-mode 的 pane」时才拉（状态行已不需要它；检测花一次 list-panes、仅在 busy>0 时发生）；旧 server 仍是 busy>0 就拉。旧路径的代价（~10 次 tmux 调用/秒 ≈ 单核 2.5%）只在旧 server 或 3.8 开着 picker 时出现，空闲时零开销。
5. `choose-tree` 的 `-F` 与 `ai-pick.sh` 的列表图标**都会转**，但走的是两条完全不同的路（别把 picker 当"快照界面"，这里踩过一次误判）：
   - **choose-tree（prefix+s/w）**：读 @ai_spin（A 不能用于 -F）。tmux 在给客户端重绘状态栏时，会顺带对当前窗口里可见的每个 mode 跑一遍 update 钩子（`server-client.c` 的 `server_client_check_modes` → `window_tree_update` → `mode_tree_build`），整份 `-F` 在那时重新展开——burst 的 `refresh-client -S` 每 100ms 触发一次，选择器开着时行首帧以 ~10Hz 更新（3.7c 隔离 server 实测：tree 行首的帧序列连续推进）。3.8 上 burst 由 tree-open 触发（≤2s 就位，3.8-rc2 实测）；没有 burst 时退回按 status-interval 重绘，帧每 2s 变一次——busy 行才显示帧，实际观感无差。
   - **fzf 列表（prefix+a）**：fzf 没有行级更新，借不到上面那条路；列表是 `--listen`（unix socket）+ 后台每秒采集一次状态、每 200ms 把**预生成的行文件** `cat` 进 fzf（async `reload`，命令瞬时所以无竞态）重渲染出来的，**帧在脚本里按 100ms 时间片本地取模**（不读 @ai_spin——3.8 起 burst 只在 tree 打开时跑，读选项会拿到冻帧）。光标必须 `--track --id-nth=3` 按 pane_id 跟踪，否则排序一变（等确认置顶、age 变化）按行号停的光标就选错会话（实测重排后光标跟着 pane_id 走、查询词保留）。**insert（搜索）态暂停 reload**：fzf 每次 reload 重绘输入行都会把终端光标藏一下（实测：慢命令窗口 38ms、纯 cat 仍 19ms；30ms 采样 3s 能捕到 8~16 次），肉眼就是「搜索框一直闪」；a/i// 的绑定 touch 标记文件、esc 的绑定删掉，搜索时列表冻结（回浏览自动继续），修复后实测 0/100 次隐藏。老 fzf 没有 `--id-nth` 时整体退化成静态快照（少一个循环），功能不受损。
6. 帧字形同样受「East Asian Width = N」约束，换帧集时先确认宽度，别引入 emoji 变体字形。

`@ai_state` 是 pane 作用域选项，但在 **window 作用域会解析到该窗口的活动 pane**，所以 `window-status-format` 直接读得到。会话行读不到（只会解析到活动 pane，对「另一个窗口在等确认」的会话会报错状态），所以会话聚合由 `ai-status.sh` 预先算好写进 `@ai_sess`。

**Claude 的 pid 怎么对上 pane**：`sessions/<pid>.json` 里的 `procStart` 实测就是 `/proc/<pid>/stat` 第 22 字段（starttime），拿它挡 pid 复用——进程没了或 starttime 不匹配就是陈文件。连接键是 tty，直接从 stat 的 `tty_nr` 纯算术解出 `/dev/pts/N`，再和 `#{pane_tty}` join，不 fork `readlink`。

**为什么不用 hooks**：hook 有已证实的覆盖漏洞——按 `Esc` 打断、拒绝提问、关掉权限弹窗，这几种都不触发任何事件，状态会永久卡在 `⚑`。`sessions/*.json` 是 Claude UI 状态的镜像，没有事件缺口。

**AI 选择器的目录树与模态 pane**：3.8a+ 的 `prefix+a` 使用 90% × 80% 模态浮动 pane（`-O -K -C`，不加 `-D`，Esc 留给搜索模式），旧 server 保留满屏 split。目录按真实 cwd 建树并合并连续单分支；同目录内按状态/窗口活动排序，Agent 行保留会话位置、pane ID 和摘要。j/k 仅在可见 Agent 行之间移动，Ctrl-j/Ctrl-k 逐行移动包含目录；h/l 都切换收起/展开（Agent 行切换所在目录），目录 Enter 切换，Agent Enter 跳转；搜索只过滤 Agent，保留父路径且临时忽略收起状态。第 3 列为稳定行 ID（Agent 的 %pane_id 或目录的 dir:<path>）。

`new-pane -e` 不展开 format，入口通过 run-shell 与 q 转义传递调用 client；选择器退出前清理刷新进程和私有目录，再以目标 pane 为上下文执行同步 run-shell，先关闭自身、再切换指定 client 和目标窗口/pane。不能改成异步 run-shell，否则自身会先自然退出，kill-pane 报找不到目标；后续 tmux 命令显式指定 socket、不继承已删除 picker 的 TMUX/TMUX_PANE。不得把摘要拼进 Shell 或改写真实 Agent 的 pane_title。

**选择器的 vim 双模式**（两个坑都实测过）：

- `--no-input` 隐藏输入区、让按键只触发绑定，这就是 normal 模式；但**必须再配 `unbind`/`rebind`**——进 insert 后若 `j`/`k` 还绑着 `down`/`up`，就打不出 `j` 这个字符了。上游 CHANGELOG 的 0.59.0 示例正是这么写的。
- `esc` 的动作顺序里 **`clear-query` 必须排在 `hide-input` 之前**。反了的话输入区一藏起来，查询变更就不再触发重新过滤，回到 normal 时列表还停在过滤后的结果上。
- 列表行的可见内容拼成**一个** TSV 字段再 `--with-nth=4`。用多个字段会被 fzf 用原始分隔符拼回去，tab 按 8 列制表位展开，宽度全被吃掉、列也对不齐。第 3 列（pane_id）同时是 `--id-nth` 的身份字段，reload 时跟踪光标靠它，位置不能动。

### 3.8 适配（2026-09）与配置侧决策

以下取舍源自此前 tmux 3.8-rc2 的隔离验证；当前安装与激活最低要求为 3.8a，改相关部分前先看：

- 状态行动画切到原生 `#{A/…}`，旧版分支经 `if-shell` 保留——**所有机器重启完之前两份 format 都要在**，不能只删旧分支
- `theme terminal`（3.8+ 才有）：3.8 默认探测终端明暗并启用内置主题，会改变未显式配色的部件（copy-mode 选择、消息行、菜单）；整套 AtomOneDark 是钉死的，terminal = 与旧版观感一致。想试新主题改成 detect
- `tree-mode-selection-style "bg=#3e4451"`：choose-tree 选中行（3.8 起样式覆盖整行）钉成与 window-status-current 同款高亮
- 新默认绑定落在 prefix 表：`Tab`/`BTab` = 新浮动面板 + switch-mode 快切（`new-pane -E …`）、`g` 系（浮动面板操作）、`T`（改 pane 标题）——本配置没占用这些键，无冲突（3.8-rc2 实测）
- `passthrough` 选项在 3.8 仍不存在（conf 注释已记）；`terminal-features` 支持 `@` 后缀禁用单个特性（如 `linux*:AX@`）

### 统一 fzf 层与 TLDR popup

`prefix + c/f/y/?` 在 server >= 3.8a 时全部使用居中模态浮动 pane（`new-pane -O -K`），保持原尺寸、OneDark 内容色和原生单线蓝边（pane-border-lines 不支持 rounded）。`f/?` 加 `-D -C`，Esc/Ctrl-C/外部点击取消；`c/y` 不加 `-D/-C`，Esc 留给 fzf/Neovim/Yazi，防止应用或内嵌编辑器的未保存内容被强制关闭。关闭后恢复原 pane、zoom 和平铺布局。旧 server 保留 display-popup，AI 选择器的模态入口和目录树见上节；验证必须使用私有 server，不能未经许可 source 活跃会话。

`scripts/fzf-common.sh` 是四个 fzf 界面的共享层：统一版本检查、清空 `FZF_DEFAULT_OPTS`、零 margin 布局和 OneDark 配色。`config-pick.sh`、`path-pick.sh`、`tldr-popup.sh` 共享 popup 基线；`ai-pick.sh` 只共享版本/颜色，保留自己的目录树、只读预览和 `reverse-list` 布局。各工具的数据生成、键位和 preview 不要塞进公共文件。

`scripts/tldr-popup.sh` 在 `prefix + ?` 的模态浮动 pane（旧 server 为 popup）里运行单个 fzf。缓存由客户端管理，脚本不猜测内部目录、不在打开时调用 `tldr --update`；首次初始化或手动刷新用 `tldr --update`。输入时所有字符键都必须可录入；Enter 用 `reload-sync` 调脚本自己的 `--render` 模式刷新结果并隐藏输入栏。结果中 `j/k`、`g/G`、半页/整页移动，`a/i` 清空并恢复输入，`q/Esc` 退出；`[`/`]` 调 `--jump` 重新计算上一/下一空行的 `pos(N)`，不要改回依赖 fzf 临时搜索状态的写法。`y` 调 `--copy` 复制当前完整逻辑行到 tmux buffer/OSC52 和可用的本地剪贴板工具。

模式切换必须配套 `unbind`/`rebind`；否则输入栏里的 `j/k/a/i/q/y` 会被当作浏览键。查询只经 fzf `{q}` 作为单参数传给 renderer，renderer 再把空格规范化为连字符（`git stage` → `git-stage`），禁止用 `eval` 拼接用户输入。

## 排错

- **tmux-jump 报 `returned 127`**：多为 `ruby` 未安装，或插件未 `prefix + I` 安装到 `~/.tmux/plugins/tmux-jump`。先 `command -v ruby` 和 `ls ~/.tmux/plugins/tmux-jump`。
- **TPM 插件全部静默不生效**：检查 `TMUX_PLUGIN_MANAGER_PATH`。配置在 XDG 路径（`~/.config/tmux/`）时 TPM 默认装到 `~/.config/tmux/plugins/`，与实际的 `~/.tmux/plugins/` 不一致会导致全部插件不加载。本配置已在 tmux.conf 里显式指定为 `~/.tmux/plugins/`。
- **`git status` 里出现 tmux 插件文件**：老机器上若在显式指定 `TMUX_PLUGIN_MANAGER_PATH` 之前装过插件，`.config/tmux/plugins/` 会留下残留；而 `.config/tmux` 软链到本仓库，于是这些文件出现在 `git status` 里，并可能被 `ga`（`git add --all`）误提交。这些插件从未进入仓库历史，属于纯本地残留，直接删即可：`rm -rf <dotfiles>/.config/tmux/plugins`。仓库 `.gitignore` 已加 `.config/tmux/plugins/` 兜底。
- **AI 状态图标不显示**：format 读的是 `@ai_state`，它由 `ai-status.sh` 每 2 秒写入；qodercli 那一侧的输入仍是 `pane_title` 里的 `| Working` / `| Action Required` / `| Ready`，它若在未来版本改了这个格式，所有 qodercli pane 都会被判为非 AI，四处**静默**退回原样（不报错，所以不容易察觉）。排查顺序：
  1. `~/.config/tmux/scripts/ai-panes.sh` —— 第一列该是 `wait`/`busy`/`idle`，全空说明判定挂了
  2. `tmux list-panes -a -F '#{pane_title}'` —— 看 qodercli 的格式是否还是 `<图标> <摘要> | <状态>`
  3. `tmux list-panes -a -F '#{pane_id} #{@ai_state}'` —— 看选项有没有被写进去
  4. `tmux list-windows -a -F '#{E:window-status-format}'` —— 看 format 是否还认得这个值
  5. `~/.config/tmux/scripts/ai-status.sh` —— 看计数输出

  Claude 那一侧单独查：`ls ~/.claude/sessions/` 应该有活着的 `<pid>.json`，且 `status` 是 `busy|shell|idle|waiting` 之一。

  若 `status-right` 显示 `<'...' not ready>`，说明聚合脚本卡住了（它里面不该有 `sleep`/网络/`tmux wait-for`）。注意：从一次性 CLI 客户端求值 `#()`（如 `tmux display -p '#{E:status-right}'`）**永远**返回 `not ready`，那是正常的——`#()` 的结果按客户端缓存，必须在真实附着的客户端上看。
- **`prefix + a` 没反应**：会弹一条 `display-message` 说明原因 —— 没装 fzf、fzf 版本低于 0.59（apt 的 0.29 就是），或确实没有 AI 在跑。若提示「没有正在运行的 AI 会话」但明明有，按上一条查 `ai-panes.sh`。
- **`prefix + a` 里 `j`/`k` 打出字符而不是移动**：说明 `rebind` 没生效，多半是 fzf 版本不对，`fzf --version` 确认走的是 `/usr/local/bin` 那个而不是 `/usr/bin` 的 0.29。
- **快捷键/配置改动**：`tmux source ~/.config/tmux/tmux.conf` 重载；部分选项（`set-clipboard`、`default-terminal`）对已存在 pane 不完全生效，可新开 pane 或 `tmux kill-server` 重启。

## 配置文档

用法、快捷键详见 `README.md`。
