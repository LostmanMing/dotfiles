---
name: develop-neovim
description: Develop and troubleshoot this Neovim configuration, including Lua, plugins, keymaps, options, LSP, DAP, installation, and real runtime verification. Use for dotfiles-nvim or .config/nvim changes; reuses verify-nvim-config and its verifier.
argument-hint: <要开发或排查的 Neovim 功能>
---

# Neovim 配置开发

从 `<SKILL_DIR>/../..` 解析 `<DOTFILES_ROOT>`。在一个明确的 Neovim 工作树中修改配置，并通过真实 Neovim 运行结果验收。

## 定位工作树

1. 根据用户给出的路径或当前仓库选择目标；否则从 `<DOTFILES_ROOT>/.config/nvim` 与 `~/dotfiles-nvim` 中查找。
2. 若两个候选都存在且不是同一工作树，结合当前改动判断目标；仍不明确时让用户选择，不能同时修改两处。
3. 只修改选定工作树；检查并保留其已有未提交改动。
4. 读取该工作树的 `AGENTS.md`、相关 README 段落及受影响 Lua 文件。

## 安装与升级

1. 用 `type -a nvim`、`nvim --version`、配置软链和包管理器记录确认本机入口；不要把文档里的另一台机器版本当成现场事实。
2. 优先沿用现有包管理器升级，刷新元数据并核对用户指定的精确版本；只有包管理器不提供目标版本或用户选择并行安装时才使用官方 release asset，并核对平台与 SHA256。按用户要求决定是否保留旧版本，不默认更新全部插件或替换 Noice/Blink。
3. 包管理器已有 PATH 入口时直接升级该入口，不为升级默认另装一份或修改 rc。需要手动安装时先检查目标目录、链接碰撞和 PATH 优先级，创建 `~/.local/bin/nvim` 并不保证它先于 Homebrew 命中。修改 shell 启动文件前明确说明文件及 PATH 改动，并取得授权；权限拒绝后不要改用其它入口绕过。
4. 先在隔离配置、data/state/cache 和插件资源副本中测试，避免 lazy、Mason 或 parser 自动安装修改现用环境；不要 source/restart 用户的 tmux server。
5. 区分必须适配与待实测项：0.13 的 `autoread` 开关仍需保留；只有实测 watcher 和外部冲突处理后才精简 `AutoReload`。目录接管先测试 Neo-tree，不因 Netrw 被替换就直接禁用新插件。

## 修改约定

- 核心选项放 `lua/config/options.lua`，全局键位放 `lua/config/keymaps.lua`，插件行为放 `lua/plugins/<name>.lua`。
- 每个 keymap 都带 `desc`；注释只解释非显然的约束或原因。
- Lazy spec 优先使用 `keys`、`cmd`、`event`、`ft`、`opts`，不要无故改成启动时全量加载。
- 先复用 `lua/config/util.lua` 和已有插件模式，不为一次性行为新增抽象。
- 新增外部命令时做可执行文件检查，并把安装方式与版本下限写入 `AGENTS.md`。
- 影响用户用法、快捷键或插件清单时同步 README。

涉及剪贴板、buffer/tab、特殊窗口、DAP 或终端交互时，先读 `references/guardrails.md` 的对应段落。

## 交互 UI 约定

按交互语义复用现有入口，修改前先确认 provider，避免为同类场景再加一个弹窗：

- 通知用 `vim.notify → nvim_echo → ui2`，由 options.lua 的适配保留标题与消息 ID；Snacks notifier 停用。文本输入用 `vim.ui.input → Snacks Input`，普通单选用 `vim.ui.select → Snacks Picker`。
- 搜索、多选、预览和跨 tab 跳转保留 Telescope；命令行与消息历史使用原生 ui2（Noice spec 停用供试用回退），LSP 文档使用原生浮窗与 Treesitter 高亮。
- Neo-tree、Trouble、Diffview、DAP REPL、Toggleterm 是持久专用面板，不要强行改成 picker 或通知。
- 原生诊断 float、gitsigns hunk/blame、Blink completion 是轻量专用浮层，保持各自语义。
- 敏感输入与同步 `vim.fn.input`（如 LeetCode cookie、DAP 路径）先评估历史记录与异步兼容，不能直接套 Snacks Input。

## 验证

1. 读取 `<ROOT>/skills/verify-nvim-config/SKILL.md`。
2. 运行 `<ROOT>/skills/verify-nvim-config/verify.sh [受影响的 Lua 文件...]`；并行安装可通过 `NVIM_BIN` 指定目标二进制，无需先改 PATH。脚本兼容 Bash 3.2；这是语法与启动烟测，不是最终交互验证。
3. 对 keymap、UI、终端、剪贴板、LSP/DAP 或命令行为，在隔离 tmux 中启动真实 `nvim`，发送真实按键/命令并捕获 pane；验证正常路径和一个邻近边界。
4. 插件依赖需从公开 Lazy spec/命令入口触发，不能只 `require()` 内部模块。
5. 最后检查 diff；失败、环境限制和未覆盖项必须明确报告。

## 排错顺序

1. 用真实 Neovim 启动复现，而非只读代码。
2. 检查 `nvim --version`、可执行 adapter/LSP、PATH、插件是否加载及文件类型。
3. 判断问题属于配置语法、lazy-load 条件、键位冲突、外部依赖还是终端/tmux 能力。
4. 做最小修复后同时重跑 verifier 与实际交互路径。

## 安全边界

- 不删除 `lazy-lock.json` 解决插件问题，不批量升级无关插件。
- 不覆盖用户未提交改动。
- 不因 headless 通过就声称 UI、键位或调试功能可用。
- 不在缺少 `CAP_SYS_PTRACE` 的容器中把 LLDB attach 失败归咎于配置。
