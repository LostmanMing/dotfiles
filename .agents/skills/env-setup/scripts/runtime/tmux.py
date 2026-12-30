#!/usr/bin/env python3
import argparse
import base64
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from session import PrivateTmux, Report, Unavailable, shell_command

CASES = ("navigation", "clipboard", "path", "yazi", "jump", "status", "ai")
ROOT = Path(__file__).resolve().parents[5]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def navigation(session, _):
    initial = session.pane
    session.send(b"\x1a\\")
    session.wait(lambda: len(session.panes()) == 2, 10, "horizontal split")
    right = session.active()
    require(right != initial, "split did not focus the new pane")
    session.send(b"\x1ah")
    session.wait(lambda: session.active() == initial, 8, "left navigation")
    session.send(b"\x1al")
    session.wait(lambda: session.active() == right, 8, "right navigation")
    session.tx("kill-pane", "-t", right)
    session.tx("set-buffer", 'printf "\\n__PASTE_OK__\\n"\n')
    session.send(b"\x1ap")
    session.wait(lambda: any(line.strip() == "__PASTE_OK__" for line in session.screen().splitlines()), 8, "prefix paste")
    session.capture("navigation-paste")


def clipboard(session, _):
    marker = 'TMUX_CLIPBOARD_FIXTURE'
    copied = session.directory / 'clipboard.txt'
    for attempt in ('keyboard', 'mouse'):
        if copied.exists():
            copied.unlink()
        session.output.clear()
        if attempt == 'keyboard':
            session.send(b'\x1a\r')
            session.wait(lambda: session.tx('display-message', '-p', '-t', session.pane, '#{pane_in_mode}') == '1', 5, 'copy-mode entry')
            session.send('gg0v$y')
        else:
            session.send(b'\x1b[<0;1;1M')
            session.send(('\x1b[<32;%d;1M' % len(marker)).encode())
            session.send(('\x1b[<0;%d;1m' % len(marker)).encode())
        session.wait(lambda: copied.is_file() and copied.read_text() == marker, 8, attempt + ' clipboard pipe')
        require(session.tx('save-buffer', '-') == marker, attempt + ' did not fill tmux buffer')
        session.wait(lambda: base64.b64encode(marker.encode()) in session.output, 5, attempt + ' OSC 52 forwarding')
        expected = '1' if attempt == 'keyboard' else '0'
        require(session.tx('display-message', '-p', '-t', session.pane, '#{pane_in_mode}') == expected, attempt + ' copy-mode behavior changed')
        session.capture('clipboard-' + attempt)
        if attempt == 'keyboard':
            session.send('q')
    tool = session.directory / 'bin/pbcopy'
    tool.write_text('#!/bin/sh\nexit 1\n')
    tool.chmod(0o700)
    session.tx('set-buffer', 'previous-buffer-sentinel')
    session.send(b'\x1a\r')
    session.wait(lambda: session.tx('display-message', '-p', '-t', session.pane, '#{pane_in_mode}') == '1', 5, 'copy-mode entry')
    session.send('gg0v$y')
    require(session.tx('save-buffer', '-') == marker, 'failed clipboard tool lost tmux buffer')
    require(session.tx('display-message', '-p', '-t', session.pane, '#{pane_in_mode}') == '1', 'failed clipboard tool exited copy-mode')
    session.send('q')
    session.tx('set-option', '-g', '@clipboard_cmd', '')
    session.tx('set-option', '-s', 'copy-command', '')
    session.tx('set-buffer', 'previous-buffer-sentinel')
    session.output.clear()
    session.send(b'\x1a\r')
    session.wait(lambda: session.tx('display-message', '-p', '-t', session.pane, '#{pane_in_mode}') == '1', 5, 'fallback copy-mode entry')
    session.send('gg0v$y')
    require(session.tx('save-buffer', '-') == marker, 'OSC 52-only fallback lost tmux buffer')
    session.wait(lambda: base64.b64encode(marker.encode()) in session.output, 5, 'OSC 52-only fallback forwarding')
    session.send('q')


def path_picker(session, project):
    if not shutil.which("fzf") or not shutil.which("rg"):
        raise Unavailable("fzf and ripgrep are required")
    popup, original = session.popup("f", lambda screen: "路径搜索" in screen)
    session.send("visible-path")
    session.wait(lambda: "visible-path.txt" in session.screen(popup), 8, "filtered path")
    session.capture("path-selected", popup)
    session.send(b"\r")
    session.wait(lambda: {pane[0] for pane in session.panes()} == original, 8, "path popup close")
    require(session.tx("save-buffer", "-") == str(project / "visible-path.txt"), "selected path was not copied")
    copied = session.directory / 'clipboard.txt'
    session.wait(lambda: copied.exists() and copied.read_text() == str(project / 'visible-path.txt'), 8, 'path local clipboard fallback')
    session.tx("set-buffer", "cancel-sentinel")
    popup, original = session.popup("f", lambda screen: "路径搜索" in screen)
    session.send("no-such-path-fixture")
    session.capture("path-empty-query", popup)
    session.send(b"\x1b")
    session.wait(lambda: {pane[0] for pane in session.panes()} == original, 8, "path cancellation")
    require(session.tx("save-buffer", "-") == "cancel-sentinel", "cancellation overwrote the clipboard buffer")
    require(copied.read_text() == str(project / 'visible-path.txt'), 'path cancellation overwrote the external clipboard')


def yazi(session, project):
    if not session.env.get("VERIFY_YAZI"):
        raise Unavailable("Yazi is not installed")
    popup, original = session.popup("y", lambda screen: "beta.txt" in screen and "alpha" in screen)
    session.send("l")
    session.wait(lambda: "child.txt" in session.screen(popup), 8, "Yazi child directory")
    session.capture("yazi-child", popup)
    session.send("q")
    session.wait(lambda: {pane[0] for pane in session.panes()} == original, 8, "Yazi quit")
    cwd = session.directory / "yazi-cwd.txt"
    require(cwd.read_text().strip() == str(project / "alpha"), "Yazi did not enter the selected directory")
    popup, original = session.popup("y", lambda screen: "beta.txt" in screen)
    session.send("l")
    session.send("h")
    session.send("q")
    session.wait(lambda: {pane[0] for pane in session.panes()} == original, 8, "Yazi return and quit")
    require(cwd.read_text().strip() == str(project), "Yazi did not return to its parent directory")


def jump(session, _):
    def state(fmt):
        return session.tx("display-message", "-p", "-t", session.pane, fmt)

    def move(keys, x, y, label):
        session.send(keys)
        session.wait(lambda: state("#{copy_cursor_x},#{copy_cursor_y}") == f"{x},{y}", 5, label)

    session.send(b"\x1a\r")
    session.wait(lambda: state("#{pane_mode}") == "copy-mode", 5, "prefix Enter enters copy mode")
    move("gg0", 0, 0, "first fixture line")
    move("fx", 4, 0, "native forward character jump")
    move(";", 8, 0, "repeat character jump")
    move(",", 4, 0, "reverse repeat")
    move("0$Fx", 8, 0, "native backward character jump")
    move(b"/jump_marker\r", 2, 1, "forward search across lines")
    move("n", 4, 2, "next search match")
    move("N", 2, 1, "previous search match")
    session.capture("jump-copy-mode")
    session.send(b"\x1b")
    session.wait(lambda: state("#{pane_in_mode}") == "0", 8, "exit copy mode")


def status(session, project):
    target = project / "o'reilly project"
    target.mkdir()
    session.output.clear()
    session.send(shell_command(['cd', target]) + '\r')
    session.wait(lambda: b"o'reilly project" in session.output, 8, 'quoted directory in attached status bar')
    (session.directory / 'status-output.txt').write_text(session.output.decode(errors='replace'))
    require(session.tx('show-options', '-gwv', 'pane-border-style') == 'fg=#5c6370', 'inactive pane border is not muted')
    require(session.tx('show-options', '-gv', 'pane-active-border-style') == 'fg=#61afef,bold', 'active pane border lost its accent')
    session.capture('status-quoted-path')


def ai(session, _):
    popup, original = session.popup('a', lambda screen: 'QoderFixture' in screen and '运行中' in screen)
    samples = session.directory / 'picker-samples.txt'
    before = len(samples.read_text())
    frames = set()
    started = time.monotonic()
    while time.monotonic() - started < 2.4:
        session.read(0.1)
        frames.add(session.screen(popup))
    count = len(samples.read_text()) - before
    require(1 <= count <= 3, 'Agent state is not sampled at the intended one-second interval')
    require(len(frames) >= 3, 'Agent animation stopped refreshing')
    session.capture('ai-sampling-and-animation', popup)
    session.send('/')
    session.send('Qoder')
    before = len(samples.read_text())
    started = time.monotonic()
    while time.monotonic() - started < 1.2:
        session.read(0.1)
    require(len(samples.read_text()) == before, 'Agent sampling did not pause while searching')
    session.send(b'\x1b')
    session.send('q')
    session.wait(lambda: {pane[0] for pane in session.panes()} == original, 8, 'Agent picker cancellation')


def run_case(name, directory, config, binary, deadline):
    if time.monotonic() >= deadline:
        raise RuntimeError("suite deadline exceeded")
    directory.mkdir()
    if name == 'ai':
        config_copy = directory / 'tmux-config'
        shutil.copytree(config.parent, config_copy)
        original_script = config_copy / 'scripts/ai-panes-source.sh'
        shutil.copy2(config_copy / 'scripts/ai-panes.sh', original_script)
        (config_copy / 'scripts/ai-panes.sh').write_text('#!/bin/bash\n[ -z "${VERIFY_PICKER_SAMPLE:-}" ] || printf x >> ' + shell_command([directory / 'picker-samples.txt']) + '\nexec ' + shell_command([original_script]) + '\n')
        picker = config_copy / 'scripts/ai-pick.sh'
        picker.write_text(picker.read_text().replace('"$dir/ai-panes.sh" | awk', 'VERIFY_PICKER_SAMPLE=1 "$dir/ai-panes.sh" | awk'))
        config = config_copy / config.name
    home = directory / "home"
    (home / ".config").mkdir(parents=True)
    (home / ".config/tmux").symlink_to(config.parent, target_is_directory=True)
    project = directory / "project"
    project.mkdir()
    (project / "visible-path.txt").write_text("path picker fixture\n")
    (project / "alpha").mkdir()
    (project / "alpha/child.txt").write_text("child fixture\n")
    (project / "beta.txt").write_text("file fixture\n")
    env = os.environ.copy()
    env["HOME"] = str(home)
    wrappers = directory / "bin"
    wrappers.mkdir()
    if name in ('clipboard', 'path'):
        wrapper = wrappers / 'pbcopy'
        wrapper.write_text('#!/bin/sh\nexec /bin/cat > ' + shell_command([directory / 'clipboard.txt']) + '\n')
        wrapper.chmod(0o700)
        env['PATH'] = str(wrappers) + ':' + env.get('PATH', '')
    yazi_binary = shutil.which("yazi")
    if yazi_binary:
        wrapper = wrappers / "yazi"
        wrapper.write_text("#!/bin/sh\nexec " + shell_command([yazi_binary, "--cwd-file", directory / "yazi-cwd.txt"]) + ' "$@"\n')
        wrapper.chmod(0o700)
        env["PATH"] = str(wrappers) + ":" + env.get("PATH", "")
        env["VERIFY_YAZI"] = yazi_binary
    text = {
        "clipboard": "TMUX_CLIPBOARD_FIXTURE",
        "jump": "abc x   x   end\n  jump_marker first\n    jump_marker second",
    }.get(name, str(project / "visible-path.txt"))
    title = shell_command(['printf', '%s', '\x1b]0;QoderFixture | Working\x07']) + '; ' if name == 'ai' else ''
    command = title + shell_command(["printf", "%s\n", text]) + "; exec /bin/sh -i"
    with PrivateTmux(directory, binary, env, seconds=min(75, max(1, deadline - time.monotonic()))) as session:
        session.start(command, project, config)
        {"navigation": navigation, "clipboard": clipboard, "path": path_picker, "yazi": yazi, "jump": jump, "status": status, "ai": ai}[name](session, project)
        require(session.active() == session.pane, "test did not restore the original pane")


def main():
    parser = argparse.ArgumentParser(description="Drive real tmux prefix keys on attached private servers; preserve the default server.")
    parser.add_argument("--cases", default=",".join(CASES))
    parser.add_argument("--config", type=Path, default=ROOT / ".config/tmux/tmux.conf")
    parser.add_argument("--tmux-bin", default=os.environ.get("TMUX_BIN", "tmux"))
    parser.add_argument("--list-cases", action="store_true")
    args = parser.parse_args()
    if args.list_cases:
        print(",".join(CASES))
        return 0
    selected = args.cases.split(",")
    if not selected or any(name not in CASES for name in selected) or len(set(selected)) != len(selected):
        parser.error("select unique cases from " + ",".join(CASES))
    if not shutil.which(args.tmux_bin) or not args.config.is_file():
        raise Unavailable("tmux binary and selected configuration are required")
    build = Path(os.environ.get("DOTFILES_BUILD_ROOT", str(ROOT / "tmp_build")))
    if not build.is_absolute():
        raise RuntimeError("build root must be absolute")
    build.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    directory = Path(tempfile.mkdtemp(prefix="verify-tmux.", dir=str(build)))
    print("ARTIFACTS " + str(directory), flush=True)
    report = Report(directory)
    deadline = time.monotonic() + 140
    for name in selected:
        report.case(name, lambda name=name: run_case(name, directory / name, args.config.resolve(), args.tmux_bin, deadline))
    return report.exit_code()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Unavailable as error:
        print("SKIP " + str(error), file=sys.stderr)
        raise SystemExit(2)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print("FAIL " + str(error), file=sys.stderr)
        raise SystemExit(1)
