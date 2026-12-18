import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shlex
import signal
import subprocess
import struct
import termios
import time


class Unavailable(RuntimeError):
    pass


class Report:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.results = []

    def case(self, name, function):
        start = time.monotonic()
        try:
            function()
            status, detail = "pass", ""
        except Unavailable as error:
            status, detail = "skip", str(error)
        except Exception as error:
            status, detail = "fail", str(error)
        elapsed = round(time.monotonic() - start, 2)
        self.results.append({"case": name, "status": status, "detail": detail, "elapsed": elapsed})
        print(status.upper() + " " + name + (": " + detail if detail else "") + " (" + str(elapsed) + "s)", flush=True)
        self.save()

    def save(self):
        temporary = self.directory / "report.tmp"
        temporary.write_text(json.dumps({"results": self.results}, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(self.directory / "report.json")

    def exit_code(self):
        if any(result["status"] == "fail" for result in self.results):
            return 1
        if any(result["status"] == "skip" for result in self.results):
            return 2
        return 0


class PrivateTmux:
    def __init__(self, directory, binary="tmux", env=None, seconds=120):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.socket = str(self.directory / "tmux.sock")
        self.binary = binary
        self.env = dict(os.environ if env is None else env)
        self.env.pop("TMUX", None)
        self.env.pop("TMUX_PANE", None)
        self.env["TERM"] = "xterm-256color"
        self.deadline = time.monotonic() + seconds
        self.pid = None
        self.fd = None
        self.output = bytearray()
        self.started = False
        self.session = "runtime-check"
        self.pane = None

    def tx(self, *arguments):
        result = subprocess.run([self.binary, "-S", self.socket, *arguments], env=self.env, capture_output=True, text=True, timeout=max(0.1, min(8, self.deadline - time.monotonic())))
        if result.returncode:
            with (self.directory / "tmux-errors.log").open("a") as stream:
                stream.write(result.stderr)
            raise RuntimeError("private tmux command failed; inspect tmux-errors.log")
        return result.stdout.strip()

    def start(self, command, cwd, config=None):
        self.started = True
        self.tx("-f", "/dev/null", "new-session", "-d", "-s", self.session, "-x", "110", "-y", "35", "-c", str(cwd), command)
        self.pane = self.tx("display-message", "-p", "-t", self.session + ":0.0", "#{pane_id}")
        if config is not None:
            self.tx("source-file", str(config))
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execvpe(self.binary, [self.binary, "-S", self.socket, "attach-session", "-t", self.session], self.env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 35, 110, 0, 0))
        os.set_blocking(self.fd, False)
        self.wait(lambda: bool(self.tx("list-clients")), 8, "attached client")
        self.settle()
        return self

    def read(self, timeout=0.1):
        if self.fd is None or not select.select([self.fd], [], [], timeout)[0]:
            return False
        try:
            data = os.read(self.fd, 65536)
        except (OSError, BlockingIOError):
            return False
        if not data:
            return False
        self.output.extend(data)
        if len(self.output) > 262144:
            del self.output[:-262144]
        return True

    def settle(self):
        deadline = min(self.deadline, time.monotonic() + 2)
        while time.monotonic() < deadline and self.read(0.15):
            pass

    def wait(self, predicate, seconds, label):
        deadline = min(self.deadline, time.monotonic() + seconds)
        while time.monotonic() < deadline:
            self.read()
            if predicate():
                return
        self.capture("timeout", self.pane)
        raise RuntimeError(label + " exceeded its deadline")

    def send(self, data):
        os.write(self.fd, data.encode() if isinstance(data, str) else data)
        self.settle()

    def panes(self):
        value = self.tx("list-panes", "-t", self.session, "-F", "#{pane_id}\t#{pane_current_command}")
        return [line.split("\t", 1) for line in value.splitlines()]

    def active(self):
        return self.tx("display-message", "-p", "-t", self.session, "#{pane_id}")

    def screen(self, pane=None):
        return self.tx("capture-pane", "-p", "-t", pane or self.pane)

    def capture(self, name, pane=None):
        try:
            screen = self.screen(pane)
        except (RuntimeError, subprocess.SubprocessError):
            return
        (self.directory / (name + ".screen.txt")).write_text(screen + "\n")

    def popup(self, prefix, ready):
        before = {pane[0] for pane in self.panes()}
        self.send(b"\x1a" + prefix.encode())
        self.wait(lambda: bool({pane[0] for pane in self.panes()} - before), 10, "popup creation")
        pane = next(iter({value[0] for value in self.panes()} - before))
        self.wait(lambda: ready(self.screen(pane)), 10, "popup readiness")
        return pane, before

    def close(self):
        if self.started:
            subprocess.run([self.binary, "-S", self.socket, "kill-server"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.pid is not None:
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                child, _ = os.waitpid(self.pid, os.WNOHANG)
                if child:
                    self.pid = None
                    break
                select.select([], [], [], 0.1)
            if self.pid is not None:
                os.kill(self.pid, signal.SIGKILL)
                os.waitpid(self.pid, 0)
                self.pid = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def shell_command(arguments):
    return shlex.join([str(argument) for argument in arguments])
