#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import site
import subprocess
import sys
import tempfile

from session import PrivateTmux, Report, Unavailable, shell_command

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parents[4]
CASES = ("parsers", "lsp", "hover", "python-dap")
SERVERS = {
    "lua_ls": ("lua-language-server", "sample.lua"),
    "bashls": ("bash-language-server", "sample.sh"),
    "pyright": ("pyright", "sample.py"),
    "clangd": ("clangd", "sample.c"),
    "neocmake": ("neocmakelsp", "CMakeLists.txt"),
    "marksman": ("marksman", "sample.md"),
    "jsonls": ("json-lsp", "sample.json"),
    "yamlls": ("yaml-language-server", "sample.yaml"),
}
PARSERS = ("c", "cpp", "python", "lua", "bash", "cmake", "markdown", "markdown_inline", "vim", "vimdoc", "query")
FIXTURES = {
    "sample.lua": "local value = 42\nprint(value)\n",
    "sample.sh": '#!/usr/bin/env bash\nvalue=42\nprintf "%s\\n" "$value"\n',
    "sample.py": "value = 40\nvalue += 2\nprint(value)\n",
    "sample.c": "int main(void) {\n    int value = 42;\n    return value == 42 ? 0 : 1;\n}\n",
    "CMakeLists.txt": "cmake_minimum_required(VERSION 3.15)\nproject(env_probe C)\nadd_executable(env_probe sample.c)\n",
    "sample.md": "# Runtime fixture\n\nVerified text.\n",
    "sample.json": '{"value": 42}\n',
    "sample.yaml": "value: 42\n",
    ".luarc.json": '{"runtime":{"version":"LuaJIT"}}\n',
    "pyrightconfig.json": '{"include":["sample.py"]}\n',
}


def names(value, allowed, parser):
    result = value.split(",")
    if not result or any(name not in allowed for name in result) or len(set(result)) != len(result):
        parser.error("select unique values from " + ",".join(allowed))
    return result


def snapshot(source, destination):
    if sys.platform == "darwin" and source.stat().st_dev == destination.parent.stat().st_dev:
        result = subprocess.run(["/bin/cp", "-cR", str(source), str(destination)], capture_output=True, text=True)
        if result.returncode == 0:
            return
        if destination.exists():
            shutil.rmtree(destination)
    shutil.copytree(source, destination, symlinks=True)


def prepare(directory, config, data, cases, servers, languages):
    (directory / "config").mkdir()
    shutil.copytree(config, directory / "config/nvim", ignore=shutil.ignore_patterns(".git"))
    (directory / "data/nvim").mkdir(parents=True)
    for name in ("lazy", "mason", "site"):
        source = data / name
        if source.is_dir():
            snapshot(source, directory / "data/nvim" / name)
    for name in ("home", "state", "cache", "project"):
        (directory / name).mkdir()
    project = directory / "project"
    for name, content in FIXTURES.items():
        (project / name).write_text(content)
    (project / "compile_commands.json").write_text(json.dumps([{"directory": str(project), "file": str(project / "sample.c"), "arguments": ["cc", "-c", str(project / "sample.c")]}]))
    subprocess.run(["git", "init", "-q", str(project)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    requested = []
    skips = {}
    if "lsp" in cases:
        for server in servers:
            package, file = SERVERS[server]
            if (data / "mason/packages" / package / "mason-receipt.json").is_file():
                requested.append([server, file])
            else:
                skips[server] = "Mason package unavailable: " + package
    request = {"servers": requested, "skips": skips, "parsers": languages if "parsers" in cases else []}
    (directory / "request.json").write_text(json.dumps(request))
    env = os.environ.copy()
    env["PYTHONUSERBASE"] = env.get("PYTHONUSERBASE", site.getuserbase())
    env["HOME"] = str(directory / "home")
    env["PATH"] = str(Path.home() / ".local/bin") + ":" + env.get("PATH", "")
    for kind in ("CONFIG", "DATA", "STATE", "CACHE"):
        env["XDG_" + kind + "_HOME"] = str(directory / kind.lower())
    env["ENV_VERIFY_ROOT"] = str(directory)
    env["ENV_RUNTIME_BOOTSTRAP"] = str(SCRIPTS / "nvim-runtime-bootstrap.lua")
    env["ENV_RUNTIME_DRIVER"] = str(SCRIPTS / "nvim-runtime-check.lua")
    return env


class Neovim:
    def __init__(self, session, binary, directory):
        self.session = session
        self.binary = binary
        self.directory = directory
        self.socket = str(directory / "nvim.sock")

    def rpc(self, code):
        result = subprocess.run([self.binary, "--server", self.socket, "--remote-expr", "luaeval(" + json.dumps(code) + ")"], env=self.session.env, capture_output=True, text=True, timeout=5)
        if result.returncode:
            raise RuntimeError("private Neovim RPC failed")
        return result.stdout.strip()

    def state(self):
        path = self.directory / "nvim-result.json"
        return json.loads(path.read_text()) if path.is_file() else {}

    def wait(self, predicate, seconds, label):
        def check():
            if self.state().get("phase") == "error":
                raise RuntimeError("runtime callback failed; inspect nvim-result.json")
            return predicate()
        self.session.wait(check, seconds, label)

    def ready(self, count):
        self.wait(lambda: self.state().get("phase", "starting") != "starting", 10, "runtime driver startup")
        self.wait(lambda: self.state().get("phase") == "ready", 8 + count * 16, "LSP fixture initialization")
        self.session.capture("initialized")

    def parser(self, language, data):
        installed = (data / "site/parser" / (language + ".so")).is_file() or (data / "lazy/nvim-treesitter/parser" / (language + ".so")).is_file()
        if not installed:
            raise Unavailable("parser not installed: " + language)
        if self.state().get("parsers", {}).get(language) is not True:
            raise RuntimeError("language.add failed: " + language)

    def lsp(self, server):
        state = self.state()
        if server in state.get("skips", {}):
            raise Unavailable(state["skips"][server])
        if not state.get("servers", {}).get(server, {}).get("initialized"):
            raise RuntimeError("expected LSP did not initialize/attach: " + server)

    def hover(self, data):
        if not (data / "mason/packages/lua-language-server/mason-receipt.json").is_file():
            raise Unavailable("Lua language server is not installed")
        self.rpc("_G.env_verify_prepare('sample.lua', 2, 1)")
        self.wait(lambda: self.rpc("(function() local c = vim.lsp.get_clients({bufnr=0, name='lua_ls'})[1]; return c and c.initialized and 1 or 0 end)()") == "1", 15, "Lua hover attachment")
        self.session.send("K")
        self.wait(lambda: int(self.rpc("#vim.tbl_filter(function(w) return vim.api.nvim_win_get_config(w).relative ~= '' and vim.bo[vim.api.nvim_win_get_buf(w)].filetype == 'markdown' end, vim.api.nvim_list_wins())")) > 0, 10, "hover float")
        if "print" not in self.session.screen():
            raise RuntimeError("hover content absent from real screen")
        self.session.capture("hover")
        self.session.send(b"\x1b")
        self.rpc("_G.env_verify_prepare('sample.py', 2, 0)")
        self.wait(lambda: int(self.rpc("#vim.tbl_filter(function(w) return vim.api.nvim_win_get_config(w).relative ~= '' and vim.bo[vim.api.nvim_win_get_buf(w)].filetype == 'markdown' end, vim.api.nvim_list_wins())")) == 0, 8, "hover close")

    def python_dap(self):
        python = shutil.which("python3", path=self.session.env["PATH"])
        if python is None or subprocess.run([python, "-c", "import debugpy"], env=self.session.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise Unavailable("debugpy unavailable in the configured python3")
        self.rpc("_G.env_verify_prepare('sample.py', 2, 0)")
        self.session.send(" db")
        self.wait(lambda: self.rpc("package.loaded.dap ~= nil and 1 or 0") == "1", 8, "public DAP breakpoint key")
        self.rpc("_G.env_verify_dap()")
        self.session.send(" dc")
        self.wait(lambda: "file:args" in self.session.screen(), 10, "Python configuration selector")
        self.session.capture("python-selector")
        self.session.send("1\r" if "Type number" in self.session.screen() else b"\r")
        self.wait(lambda: self.state().get("dap", {}).get("stopped"), 25, "Python breakpoint")
        self.wait(lambda: self.rpc("require('dap').session() and require('dap').session().current_frame and require('dap').session().current_frame.line or 0") == "2", 10, "Python breakpoint frame")
        self.session.capture("python-breakpoint")
        self.session.send(" dc")
        self.wait(lambda: self.state().get("dap_terminated", False), 20, "Python continue and termination")
        self.session.capture("python-complete")


def main():
    parser = argparse.ArgumentParser(description="Verify real Neovim UI/LSP/DAP in a private attached tmux with isolated, non-installing runtime copies.")
    parser.add_argument("--cases", default=",".join(CASES))
    parser.add_argument("--servers", default=",".join(SERVERS))
    parser.add_argument("--parsers", default=",".join(PARSERS))
    parser.add_argument("--config", type=Path, default=ROOT / ".config/nvim")
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "nvim")
    parser.add_argument("--nvim-bin", default=os.environ.get("NVIM_BIN", "nvim"))
    parser.add_argument("--tmux-bin", default=os.environ.get("TMUX_BIN", "tmux"))
    parser.add_argument("--keep-runtime", action="store_true")
    parser.add_argument("--list-cases", action="store_true")
    args = parser.parse_args()
    if args.list_cases:
        print(",".join(CASES))
        return 0
    cases = names(args.cases, CASES, parser)
    servers = names(args.servers, SERVERS, parser)
    languages = names(args.parsers, PARSERS, parser)
    if not shutil.which(args.nvim_bin) or not shutil.which(args.tmux_bin) or not (args.config / "init.lua").is_file():
        raise Unavailable("Neovim/tmux and a valid configuration are required")
    lock = args.config / "lazy-lock.json"
    if not lock.is_file():
        raise Unavailable("pinned lazy-lock.json is required; do not bootstrap during verification")
    before = hashlib.sha256(lock.read_bytes()).hexdigest()
    for plugin in json.loads(lock.read_text()):
        if Path(plugin).name != plugin or plugin in (".", ".."):
            raise RuntimeError("invalid plugin name in lockfile")
        if not (args.data / "lazy" / plugin / ".git").exists():
            raise Unavailable("plugin is not installed: " + plugin)
    build = Path(os.environ.get("DOTFILES_BUILD_ROOT", str(ROOT / "tmp_build")))
    if not build.is_absolute():
        raise RuntimeError("build root must be absolute")
    build.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    directory = Path(tempfile.mkdtemp(prefix="verify-nvim.", dir=str(build)))
    print("ARTIFACTS " + str(directory), flush=True)
    report = Report(directory)
    env = prepare(directory, args.config.resolve(), args.data.resolve(), cases, servers, languages)
    count = len(json.loads((directory / "request.json").read_text())["servers"])
    command = shell_command([args.nvim_bin, "-n", "-i", "NONE", "--listen", directory / "nvim.sock", "--cmd", "lua dofile(vim.env.ENV_RUNTIME_BOOTSTRAP)", "+lua dofile(vim.env.ENV_RUNTIME_DRIVER)"])
    with PrivateTmux(directory, args.tmux_bin, env, seconds=220) as session:
        session.start(command, directory / "project")
        nvim = Neovim(session, args.nvim_bin, directory)
        report.case("runtime-ready", lambda: nvim.ready(count))
        if report.results[-1]["status"] != "pass":
            report.case("lockfile-preserved", lambda: check_lock(lock, before))
            return report.exit_code()
        for case in cases:
            if case == "parsers":
                for language in languages:
                    report.case("parser." + language, lambda language=language: nvim.parser(language, args.data))
            elif case == "lsp":
                for server in servers:
                    report.case("lsp." + server, lambda server=server: nvim.lsp(server))
            elif case == "hover":
                report.case(case, lambda: nvim.hover(args.data))
            elif case == "python-dap":
                report.case(case, nvim.python_dap)
        try:
            nvim.rpc("package.loaded.dap and package.loaded.dap.terminate()")
        except (RuntimeError, subprocess.SubprocessError):
            pass
    report.case("lockfile-preserved", lambda: check_lock(lock, before))
    result = report.exit_code()
    if result == 0 and not args.keep_runtime:
        for name in ("config", "data", "cache", "home"):
            shutil.rmtree(directory / name)
    return result


def check_lock(lock, before):
    if hashlib.sha256(lock.read_bytes()).hexdigest() != before:
        raise RuntimeError("source lockfile changed during verification; it was not restored or overwritten")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Unavailable as error:
        print("SKIP " + str(error), file=sys.stderr)
        raise SystemExit(2)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print("FAIL " + str(error), file=sys.stderr)
        raise SystemExit(1)
