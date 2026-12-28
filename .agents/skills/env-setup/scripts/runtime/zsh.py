#!/usr/bin/env python3
import argparse
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import sys
import tempfile
import termios
import time


class Terminal:
    def __init__(self, limit, shell="zsh"):
        self.deadline = time.monotonic() + limit
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ.pop("TMUX", None)
            os.environ.pop("TMUX_PANE", None)
            os.environ["TERM"] = "xterm-256color"
            os.environ.pop("STARSHIP_SHELL", None)
            options = ["-dfi"] if shell == "zsh" else ["--noprofile", "--norc", "-i"]
            os.execvp(shell, [shell, *options])
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 110, 0, 0))
        os.set_blocking(self.fd, False)
        self.output = bytearray()

    def send(self, data):
        os.write(self.fd, data.encode() if isinstance(data, str) else data)

    def read(self, timeout=0.15):
        if not select.select([self.fd], [], [], timeout)[0]:
            return False
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return False
        if not data:
            raise RuntimeError("test Shell exited unexpectedly")
        self.output.extend(data)
        return True

    def settle(self):
        deadline = min(time.monotonic() + 3, self.deadline)
        while time.monotonic() < deadline and self.read():
            pass

    def wait(self, marker, seconds=15):
        deadline = min(time.monotonic() + seconds, self.deadline)
        while time.monotonic() < deadline:
            self.read(0.1)
            plain = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", self.output)
            if marker in plain:
                return
        raise RuntimeError("terminal check timed out: " + marker.decode().strip())

    def reset(self):
        self.send(b"\x03")
        self.settle()
        self.output.clear()

    def probe(self, marker):
        self.send(b"\x18\x14")
        self.wait(marker)
        self.settle()

    def close(self):
        os.close(self.fd)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            child, _ = os.waitpid(self.pid, os.WNOHANG)
            if child:
                return
            select.select([], [], [], 0.1)
        os.kill(self.pid, signal.SIGKILL)
        os.waitpid(self.pid, 0)


def verify_minimum(terminal, shell):
    terminal.send(f'''source "$HOME/.{shell}rc"; source "$HOME/.{shell}rc"; unset HISTFILE; [[ ${{STARSHIP_SHELL:-}} == {shell} && $(alias gs) == *'git status'* && $(printf '%s\\n' one env-fzf-target | fzf --filter=env-fzf-target) == env-fzf-target ]] && printf '%s\\n' __MINIMUM_OK__\n''')
    terminal.wait(b"\r\n__MINIMUM_OK__\r\n", 25)
    terminal.wait(" ".encode())
    terminal.wait("❯ ".encode())
    print("OK real prompt renders the shared Starship theme; fzf and shared aliases work", flush=True)
    terminal.settle()


def main(shell="zsh"):
    parser = argparse.ArgumentParser(description=f"Verify actual {shell} in an isolated PTY; never print rc, history or raw screen contents.")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--minimum", action="store_true")
    if shell == "zsh":
        modes.add_argument("--full", action="store_true")
    args = parser.parse_args()
    if not shutil.which(shell) or not (Path.home() / f".{shell}rc").is_file():
        raise RuntimeError(f"{shell} and an activated ~/.{shell}rc are required")
    if shell == "bash":
        terminal = Terminal(35, shell)
        try:
            verify_minimum(terminal, shell)
            terminal.send(b"\x1aprintf '%s\\n' __CTRLZ_OK__\n")
            terminal.wait(b"\r\n__CTRLZ_OK__\r\n")
            print("OK Ctrl-Z does not suspend Bash", flush=True)
            print("NOTE parent terminal unchanged; run source ~/.bashrc there", flush=True)
        finally:
            terminal.close()
        return
    with tempfile.TemporaryDirectory(prefix="verify-zsh.") as temp:
        Path(temp, "completion-target").mkdir()
        terminal = Terminal(35 if args.minimum else 90)
        try:
            verify_minimum(terminal, shell)
            terminal.send('fc -p; bindkey -e; precmd_functions=(); (( $+functions[_zsh_autosuggest_start] )) && precmd_functions+=(_zsh_autosuggest_start); PROMPT="probe> "; RPROMPT=""; print -s -- \'print -r -- __env_suggestion_probe__\'; (( $+functions[_zsh_autosuggest_start] )) && ZSH_AUTOSUGGEST_IGNORE_WIDGETS+=(_env_probe); _env_probe() { local b=$BUFFER s=$POSTDISPLAY; zle -I; [[ $s == probe__ ]] && print -r -- __SUGGESTION_OK__; [[ $b == \'print -r -- __env_suggestion_probe__\' && -z $s ]] && print -r -- __ACCEPT_OK__; [[ $b == *completion-target* ]] && print -r -- __TAB_OK__; [[ -z $b ]] && print -r -- __EMPTY_OK__; }; zle -N _env_probe; bindkey \'^X^T\' _env_probe; (( $+functions[compdef] )) && print -r -- __SOURCE_OK__\n')
            terminal.wait(b"\r\n__SOURCE_OK__\r\n", 25)
            terminal.settle()
            terminal.output.clear()
            print("OK actual rc sources twice; native completion available", flush=True)
            if args.full:
                terminal.send("print -r -- __env_suggestion_")
                terminal.settle()
                terminal.probe(b"\r\n__SUGGESTION_OK__\r\n")
                print("OK history suggestion displayed", flush=True)
                terminal.output.clear()
                terminal.send(b"\x1b[C")
                terminal.settle()
                terminal.probe(b"\r\n__ACCEPT_OK__\r\n")
                print("OK Right Arrow accepts full suggestion", flush=True)
                terminal.reset()
                terminal.send("__env_invalid_command__")
                terminal.settle()
                styles = re.findall(rb"\x1b\[([0-9;]+)m", terminal.output)
                if not any(style == b"31" or b"31;" in style or b"38;5;1" in style for style in styles):
                    raise RuntimeError("invalid-command color was not observed")
                print("OK syntax highlighting renders invalid command red", flush=True)
                terminal.reset()
                terminal.send("builtin cd -- " + temp + "/comp")
                terminal.settle()
                terminal.send(b"\t")
                terminal.settle()
                terminal.probe(b"\r\n__TAB_OK__\r\n")
                print("OK Tab completes existing directory", flush=True)
            terminal.reset()
            terminal.send(b"\x12")
            terminal.wait(b"__env_suggestion_probe__")
            terminal.settle()
            terminal.send("__env_suggestion_probe__")
            terminal.settle()
            terminal.send(b"\r")
            terminal.settle()
            terminal.output.clear()
            terminal.probe(b"\r\n__ACCEPT_OK__\r\n")
            print("OK fzf history selection", flush=True)
            terminal.reset()
            terminal.send(b"\x12")
            terminal.wait(b"__env_suggestion_probe__")
            terminal.settle()
            terminal.send(b"\x1b")
            terminal.settle()
            terminal.output.clear()
            terminal.probe(b"\r\n__EMPTY_OK__\r\n")
            print("OK Escape cancels fzf", flush=True)
            terminal.reset()
            terminal.send(b"\x1a")
            terminal.settle()
            terminal.send("print -r -- __CTRLZ_OK__\n")
            terminal.wait(b"\r\n__CTRLZ_OK__\r\n")
            print("OK Ctrl-Z does not suspend Zsh", flush=True)
            print("NOTE parent terminal unchanged; run source ~/.zshrc there", flush=True)
        finally:
            terminal.close()


if __name__ == "__main__":
    try:
        main(globals().get("SHELL_KIND", "zsh"))
    except (OSError, RuntimeError) as error:
        print("FAIL " + str(error) + "; raw terminal output withheld", file=sys.stderr)
        raise SystemExit(1)
