#!/usr/bin/env python3
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import site
import statistics
import struct
import subprocess
import sys
import termios
import tempfile
import time

from session import PrivateTmux, Report, Unavailable, shell_command

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parents[4]
CASES = ("parsers", "lsp", "hover", "python-dap", "notifications", "plugin-notifications", "lsp-progress", "search", "editing", "theme", "quit-safety", "folds", "definitions", "diffview", "search-benchmark")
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
    "sample.txt": "Notification fixture.\n",
    "sample.lua": "local value = 42\nprint(value)\n",
    "sample.sh": '#!/usr/bin/env bash\nvalue=42\nprintf "%s\\n" "$value"\n',
    "sample.py": "value = 40\nvalue += 2\nprint(value)\n",
    "sample.c": "int main(void) {\n    int value = 42;\n    return value == 42 ? 0 : 1;\n}\n",
    "definition.c": "int meaning(void) { return 42; }\nint main(void) { return meaning(); }\n",
    "multicursor.txt": "first\nsecond\nthird\n",
    "folds.lua": "local function first()\n    local value = 42\n    return value\nend\n\nlocal function second()\n    return first()\nend\n",
    "folds.py": "def first():\n    value = 42\n    return value\n\ndef second():\n    return first()\n",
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
            with (self.directory / 'nvim-rpc-errors.log').open('a') as stream:
                stream.write(result.stderr)
            raise RuntimeError("private Neovim RPC failed; inspect nvim-rpc-errors.log")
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

    def lsp_progress(self, data):
        if not (data / 'mason/packages/pyright/mason-receipt.json').is_file():
            raise Unavailable('Pyright is not installed')
        self.session.send(b'\x1b')
        self.rpc("_G.env_verify_prepare('sample.py', 2, 0)")
        self.wait(lambda: self.rpc("(function() local c=vim.lsp.get_clients({bufnr=0,name='pyright'})[1]; return c and c.initialized and 1 or 0 end)()") == '1', 15, 'Pyright attachment')
        quiet_since = [time.monotonic()]
        def quiet():
            empty = self.rpc("(function() local c=vim.lsp.get_clients({bufnr=0,name='pyright'})[1]; return c and next(c.progress.pending)==nil and 1 or 0 end)()") == '1'
            if not empty:
                quiet_since[0] = time.monotonic()
            return empty and time.monotonic() - quiet_since[0] >= 0.5
        self.wait(quiet, 15, 'Pyright baseline progress')
        self.wait(lambda: not self.ui2('msg')['visible'], 5, 'startup progress timeout')
        try:
            self.session.send(":lua env_verify_progress('begin')\r")
            self.wait(lambda: 'PYRIGHT_BURST_20' in self.ui2('msg')['text'], 8, 'coalesced Pyright progress')
            progress = self.state()['progress']
            expected = 'lsp_' + str(progress['client_id'])
            records = progress['messages']
            if not records or any(record['id'] != expected or record['status'] != 'running' or not record['text'].startswith('PYRIGHT_BURST_20') for record in records):
                raise RuntimeError('40 progress events were not coalesced into one running message')
            count = self.rpc("(function() local n=0; for id in pairs(require('vim._core.ui2.messages').msg.ids) do if id==%s or (type(id)=='string' and id:sub(1,%d)==%s) then n=n+1 end end; return n end)()" % (json.dumps(expected), len(expected)+1, json.dumps(expected+'_')))
            if count != '1' or self.ui2('msg')['text'].count('PYRIGHT_BURST_') != 1:
                raise RuntimeError('Pyright progress still occupies multiple messages')
            self.session.capture('pyright-progress-burst')
            self.session.send(":lua env_verify_progress('partial')\r")
            self.wait(lambda: 'PYRIGHT_BURST_20' in self.ui2('msg')['text'] and len(self.state()['progress']['messages']) >= 2, 8, 'partial progress completion')
            records = self.state()['progress']['messages']
            if records[-1]['id'] != expected or records[-1]['status'] != 'running' or records[-1].get('percent') != 50:
                raise RuntimeError('remaining task lost its progress or was incorrectly marked complete')
            self.session.capture('pyright-progress-partial')
            self.session.send(":lua env_verify_progress('end')\r")
            self.wait(lambda: self.state()['progress']['messages'][-1]['status'] == 'success', 8, 'final progress completion')
            records = self.state()['progress']['messages']
            if records[-1]['id'] != expected or records[-1].get('percent') != 100:
                raise RuntimeError('final progress completion did not update the same message')
            self.session.capture('pyright-progress-complete')
            self.session.send(":lua env_verify_progress('slow_begin')\r")
            self.wait(lambda: 'PYRIGHT_SLOW' in self.ui2('msg')['text'] and '10%' in self.ui2('msg')['text'] and self.state()['progress']['messages'][-1].get('percent') == 10, 8, 'initial slow progress')
            normal = self.rpc('vim.api.nvim_get_current_win()')
            refresh_start = len(self.state()['progress']['messages'])
            started = time.monotonic()
            while time.monotonic() - started < 3.5:
                self.session.read(0.1)
                message = self.ui2('msg')
                latest = self.state()['progress']['messages'][-1]
                if not message['visible'] or 'PYRIGHT_SLOW' not in message['text'] or latest.get('percent') != 10 or latest['status'] != 'running':
                    self.session.capture('pyright-progress-pause-failed')
                    (self.directory / 'progress-pause-failure.json').write_text(json.dumps({'message': message, 'latest': latest, 'elapsed': time.monotonic() - started}))
                    raise RuntimeError('running progress disappeared or changed during a pause longer than ui2 timeout')
            refreshed = self.state()['progress']['messages'][refresh_start:]
            if len(refreshed) < 15 or len({record['text'] for record in refreshed}) < 5:
                raise RuntimeError('progress animation refresh is too slow or does not advance')
            if self.rpc('vim.api.nvim_get_current_win()') != normal:
                raise RuntimeError('progress keepalive stole focus')
            self.session.capture('pyright-progress-paused')
            self.session.send(":lua env_verify_progress('slow_message')\r")
            self.wait(lambda: 'Analyzing fixture' in self.ui2('msg')['text'], 8, 'message-only progress update')
            if self.state()['progress']['messages'][-1].get('percent') != 10:
                raise RuntimeError('message-only report erased the actual percentage')
            for phase, percentage in (('slow_report', 40), ('slow_report_later', 75)):
                self.session.send(":lua env_verify_progress(%s)\r" % repr(phase))
                self.wait(lambda: self.state()['progress']['messages'][-1].get('percent') == percentage and self.ui2('msg')['visible'] and str(percentage) + '%' in self.ui2('msg')['text'], 8, 'intermediate progress update')
                self.session.capture('pyright-progress-' + str(percentage))
            self.session.send(":lua env_verify_progress('slow_end')\r")
            self.wait(lambda: self.state()['progress']['messages'][-1]['status'] == 'success', 8, 'slow progress completion')
            completed = len(self.state()['progress']['messages'])
            self.wait(lambda: not self.ui2('msg')['visible'], 5, 'completed progress timeout')
            if len(self.state()['progress']['messages']) != completed:
                raise RuntimeError('progress refresh continued after completion')
            self.session.send(":lua env_verify_progress('unknown_begin')\r")
            self.wait(lambda: 'PYRIGHT_UNKNOWN' in self.ui2('msg')['text'], 8, 'unknown-percentage progress')
            if self.state()['progress']['messages'][-1].get('percent') is not None:
                raise RuntimeError('unknown progress was given a fabricated percentage')
            self.session.send(":lua env_verify_progress('unknown_end')\r")
            self.wait(lambda: self.state()['progress']['messages'][-1]['status'] == 'success', 8, 'unknown progress completion')
            if any(record['id'] != expected for record in self.state()['progress']['messages']):
                raise RuntimeError('progress updates created multiple message IDs')
        finally:
            self.rpc("_G.env_verify_progress('stop')")

    def ui2(self, target):
        code = """(function()
            local ui = require('vim._core.ui2')
            local win = ui.wins[%s]
            if not vim.api.nvim_win_is_valid(win) then return vim.json.encode({visible=false, text=''}) end
            local config = vim.api.nvim_win_get_config(win)
            local buffer = vim.api.nvim_win_get_buf(win)
            local groups = {}
            for _, mark in ipairs(vim.api.nvim_buf_get_extmarks(buffer, ui.ns, 0, -1, {details=true})) do
                if mark[4].hl_group then groups[#groups+1] = mark[4].hl_group end
            end
            return vim.json.encode({visible=not config.hide, text=table.concat(vim.api.nvim_buf_get_lines(buffer,0,-1,false),'\\n'), col=vim.api.nvim_win_get_position(win)[2], width=vim.api.nvim_win_get_width(win), columns=vim.o.columns, groups=groups})
        end)()""" % json.dumps(target)
        return json.loads(self.rpc(code))

    def notifications(self):
        self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")
        normal = self.rpc("vim.api.nvim_get_current_win()")
        self.session.send(" Nd")
        self.session.send(":lua vim.notify('RIGHT_UI2_PROBE', vim.log.levels.INFO, {title='UI2', id='env.ui2.right'})\r")
        self.wait(lambda: 'RIGHT_UI2_PROBE' in self.ui2('msg')['text'] and self.ui2('msg')['visible'], 8, 'right-side notification')
        message = self.ui2('msg')
        gap = message['columns'] - message['col'] - message['width']
        if message['col'] <= 0 or not 0 <= gap <= 2 or self.rpc("vim.api.nvim_get_current_win()") != normal:
            raise RuntimeError('notification is not right-aligned or stole focus')
        if '[UI2]' not in message['text']:
            raise RuntimeError('notification title was lost')
        self.session.capture('notification-right')
        self.session.send(":lua vim.notify('RIGHT_UI2_UPDATED', vim.log.levels.INFO, {title='UI2', replace='env.ui2.right'})\r")
        self.wait(lambda: 'RIGHT_UI2_UPDATED' in self.ui2('msg')['text'] and 'RIGHT_UI2_PROBE' not in self.ui2('msg')['text'], 8, 'notification replacement')
        self.session.send(":lua vim.notify('RIGHT_UI2_WARNING', vim.log.levels.WARN, {title='UI2', id='env.ui2.warning'})\r")
        self.wait(lambda: 'RIGHT_UI2_WARNING' in self.ui2('msg')['text'] and 'WarningMsg' in self.ui2('msg')['groups'], 8, 'warning notification')
        self.session.send(":lua vim.notify('RIGHT_UI2_ERROR', vim.log.levels.ERROR, {title='UI2', id='env.ui2.error'})\r")
        self.wait(lambda: 'RIGHT_UI2_ERROR' in self.ui2('msg')['text'] and 'ErrorMsg' in self.ui2('msg')['groups'], 8, 'error notification')
        self.session.capture('notification-severity')
        self.session.send(":lua vim.notify('右侧通知\\nsecond line\\nthird line',vim.log.levels.INFO,{id='env.ui2.multiline',history=false})\r")
        self.wait(lambda: '右侧通知' in self.ui2('msg')['text'] and 'third line' in self.ui2('msg')['text'], 8, 'multiline notification')
        message = self.ui2('msg')
        if not 0 <= message['columns'] - message['col'] - message['width'] <= 2:
            raise RuntimeError('multiline notification lost right alignment')
        self.session.capture('notification-multiline')
        self.session.send(":lua vim.notify('RIGHT_UI2_NO_HISTORY', vim.log.levels.INFO, {history=false})\r")
        self.wait(lambda: 'RIGHT_UI2_NO_HISTORY' in self.ui2('msg')['text'], 8, 'nonhistorical notification')
        self.session.send(" Nh")
        self.wait(lambda: self.ui2('pager')['visible'] and 'RIGHT_UI2_UPDATED' in self.ui2('pager')['text'], 8, 'notification history')
        history = self.ui2('pager')['text']
        if 'RIGHT_UI2_PROBE' not in history or 'RIGHT_UI2_NO_HISTORY' in history:
            raise RuntimeError('notification history semantics changed')
        self.session.capture('notification-history')
        self.session.send('q')
        self.wait(lambda: self.rpc("vim.api.nvim_get_current_win()") == normal, 8, 'history close')
        self.session.send(" Nd")
        self.session.send(":lua local timer=vim.uv.new_timer(); timer:start(0,0,function() timer:close(); _G.env_fast_id=vim.notify('RIGHT_UI2_FAST',vim.log.levels.INFO,{id='env.ui2.fast',history=false}) end)\r")
        self.wait(lambda: 'RIGHT_UI2_FAST' in self.ui2('msg')['text'], 8, 'fast-event notification')
        if self.rpc("_G.env_fast_id") != 'env.ui2.fast':
            raise RuntimeError('fast-event notification ID was not preserved')
        self.session.send(":lua vim.api.nvim_echo({{'UI2_PROGRESS_RIGHT'}},false,{kind='progress',id='env.ui2.progress',source='env-setup',title='UI2',status='running',percent=25})\r")
        self.wait(lambda: 'UI2_PROGRESS_RIGHT' in self.ui2('msg')['text'], 8, 'right-side progress')
        self.session.capture('notification-progress')
        self.session.send(" Nd")
        self.session.send(":lua vim.notify('RIGHT_UI2_TIMEOUT',vim.log.levels.INFO,{history=false})\r")
        self.wait(lambda: 'RIGHT_UI2_TIMEOUT' in self.ui2('msg')['text'], 8, 'timed notification')
        self.wait(lambda: not self.ui2('msg')['visible'], 5, 'notification timeout')
        self.session.send(":echomsg 'UI2_COMMAND_BOTTOM'\r")
        self.wait(lambda: 'UI2_COMMAND_BOTTOM' in self.ui2('cmd')['text'], 8, 'ordinary command message')
        if 'UI2_COMMAND_BOTTOM' in self.ui2('msg')['text'] or self.rpc("vim.api.nvim_get_current_win()") != normal:
            raise RuntimeError('ordinary command routing/focus changed')
        self.session.capture('notification-command-bottom')

    def plugin_notifications(self, data):
        for language in ('lua', 'bash'):
            if not (data / 'site/parser' / (language + '.so')).is_file():
                raise Unavailable('installed parser required for offline TSInstall: ' + language)
        if not shutil.which('tree-sitter', path=self.session.env['PATH']):
            raise Unavailable('native tree-sitter required for local installation failure')
        self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")
        normal = self.rpc('vim.api.nvim_get_current_win()')

        def right(marker, group=None):
            self.wait(lambda: marker in self.ui2('msg')['text'] and self.ui2('msg')['visible'], 8, marker)
            message = self.ui2('msg')
            if not 0 <= message['columns'] - message['col'] - message['width'] <= 2 or message['col'] < 0:
                self.session.capture('plugin-notification-alignment-failed')
                raise RuntimeError('plugin notification is not right-aligned: ' + marker)
            self.wait(lambda: marker in self.session.screen(), 5, 'visible plugin notification: ' + marker)
            command = self.ui2('cmd')
            if command['visible'] and marker in command['text']:
                self.session.capture('plugin-notification-routing-failed')
                raise RuntimeError('plugin notification duplicated in cmd: ' + marker)
            if group and group not in message['groups']:
                raise RuntimeError('plugin notification highlight was lost: ' + marker)
            if self.rpc('vim.api.nvim_get_current_win()') != normal:
                raise RuntimeError('plugin notification stole focus: ' + marker)

        self.session.send(' Nd')
        self.session.send(':TSInstall lua bash\r')
        right('Installed 2/2 languages', 'MoreMsg')
        self.session.capture('treesitter-install-summary')
        self.session.send(':TSInstall env_notification_unsupported\r')
        right('skipping unsupported language: env_notification_unsupported', 'WarningMsg')
        self.session.capture('treesitter-install-warning')
        self.rpc("vim.api.nvim_create_autocmd('User', {pattern='TSUpdate', callback=function() require('nvim-treesitter.parsers').env_notification_failure={install_info={path=vim.env.ENV_VERIFY_ROOT..'/project', revision='notification-fixture'}, tier=1} end})")
        self.session.send(':TSInstall env_notification_failure\r')
        right('Error during "tree-sitter build"', 'ErrorMsg')
        self.session.capture('treesitter-install-error')
        for level, group in (('INFO', 'DiagnosticVirtualTextInfo'), ('WARN', 'DiagnosticVirtualTextWarn'), ('ERROR', 'DiagnosticVirtualTextError')):
            marker = 'BLINK_UI2_' + level
            self.session.send(":lua require('blink.cmp.lib.utils').notify({{'%s'}},vim.log.levels.%s)\r" % (marker, level))
            right(marker, group)
            if 'blink.cmp' not in self.ui2('msg')['text']:
                raise RuntimeError('Blink notification header was lost')
            self.session.capture('blink-notification-' + level.lower())
        self.session.send(' Nh')
        self.wait(lambda: self.ui2('pager')['visible'] and 'BLINK_UI2_ERROR' in self.ui2('pager')['text'], 8, 'plugin notification history')
        history = self.ui2('pager')['text']
        if any(marker not in history for marker in ('Installed 2/2 languages', 'env_notification_unsupported', 'Error during "tree-sitter build"', 'BLINK_UI2_INFO', 'BLINK_UI2_WARN')):
            raise RuntimeError('plugin notifications missing from native history')
        self.session.capture('plugin-notification-history')
        self.session.send('q')
        self.wait(lambda: self.rpc('vim.api.nvim_get_current_win()') == normal, 8, 'plugin history close')
        self.wait(lambda: not self.ui2('msg')['visible'], 5, 'plugin notification timeout')
        self.session.send(':TSLog\r')
        self.wait(lambda: 'Installed 2/2 languages' in self.ui2('cmd')['text'], 8, 'explicit Treesitter log output')
        if self.ui2('msg')['visible']:
            raise RuntimeError('explicit Treesitter log was treated as a notification')
        self.session.capture('treesitter-log-bottom')
        self.session.send(b'\x1b')
        for command, marker in (
            (":echomsg '[nvim-treesitter] UI2_TYPED_COMMAND_BOTTOM'", 'UI2_TYPED_COMMAND_BOTTOM'),
            (":lua vim.api.nvim_echo({{' blink.cmp UI2_DIRECT_ECHO_BOTTOM'}},true,{})", 'UI2_DIRECT_ECHO_BOTTOM'),
        ):
            self.session.send(command + '\r')
            self.wait(lambda: marker in self.ui2('cmd')['text'], 8, marker)
            if marker in self.ui2('msg')['text']:
                raise RuntimeError('ordinary output was rerouted by its text prefix')
        self.session.capture('plugin-prefixed-command-bottom')
        self.session.send(b'\x1b')
        self.session.send(":lua _G.env_input_reply=vim.fn.input('UI2_INPUT_STAYS_BOTTOM: ')\r")
        self.wait(lambda: 'UI2_INPUT_STAYS_BOTTOM' in self.ui2('cmd')['text'], 8, 'native interactive prompt')
        if 'UI2_INPUT_STAYS_BOTTOM' in self.ui2('msg')['text']:
            raise RuntimeError('interactive prompt was rerouted to notifications')
        self.session.capture('interactive-input-bottom')
        self.session.send('accepted\r')
        self.wait(lambda: self.rpc('_G.env_input_reply') == 'accepted', 8, 'native interactive input acceptance')
        self.session.send(b'\x1b')
        if self.rpc('vim.api.nvim_get_current_win()') != normal:
            raise RuntimeError('interactive prompt did not restore editor focus')

    def search(self):
        self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")
        original_directory = self.rpc('vim.fn.getcwd()')
        normal = self.rpc('vim.api.nvim_get_current_win()')
        with tempfile.TemporaryDirectory(prefix='nvim-search-fixture.') as path:
            project = Path(path).resolve()
            (project / '.gitignore').write_text('ignored/\n')
            (project / 'ignored').mkdir()
            (project / 'ignored/ignored-target.txt').write_text('SEARCH_FIXTURE_NEEDLE\n')
            (project / 'visible-target.txt').write_text('SEARCH_FIXTURE_NEEDLE\n')
            (project / '.hidden-target.txt').write_text('SEARCH_FIXTURE_NEEDLE\n')
            self.rpc('vim.cmd.lcd(%s)' % json.dumps(path))

            def picker():
                return json.loads(self.rpc("(function() local p=require('telescope.actions.state').get_current_picker(vim.api.nvim_get_current_buf()); if not p or not p.manager then return '[]' end; local r={}; for e in p.manager:iter() do r[#r+1]=e.filename or e.value end; return vim.json.encode(r) end)()"))

            def close():
                self.session.send(b'\x1b')
                self.wait(lambda: self.rpc('vim.api.nvim_get_current_win()') == normal, 8, 'search cancellation restored focus')

            for repository in (False, True):
                if repository:
                    subprocess.run(['git', 'init', '-q', path], check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    (project / '.git/search-object.txt').write_text('SEARCH_FIXTURE_NEEDLE\n')
                self.session.send(' ff')
                self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'public ff picker')
                self.wait(lambda: any('visible-target.txt' in str(p) for p in picker()), 8, 'ff visible target')
                self.session.send('i' + 'target')
                self.wait(lambda: len(picker()) == 2, 8, 'ff ignores build and git metadata')
                entries = picker()
                if any('ignored/' in str(p) or '.git/' in str(p) for p in entries) or not any('.hidden-target.txt' in str(p) for p in entries):
                    raise RuntimeError('ff hidden/ignore behavior changed')
                self.session.capture('search-ff-' + ('git' if repository else 'non-git'))
                self.session.send(b'\x1b')
                close()
                self.session.send(' fg')
                self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'public fg picker')
                self.session.send('iSEARCH_FIXTURE_NEEDLE')
                self.wait(lambda: len(picker()) == 2, 8, 'fg applies the same ignore rules')
                if any('ignored/' in str(p) or '.git/' in str(p) for p in picker()):
                    raise RuntimeError('fg displayed ignored content')
                self.session.capture('search-fg-' + ('git' if repository else 'non-git'))
                self.session.send(b'\x1b')
                close()
            self.session.send(' ff')
            self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'ff acceptance picker')
            self.session.send('ivisible-target')
            self.wait(lambda: len(picker()) == 1, 8, 'ff unique selection')
            self.session.send(b'\r')
            self.wait(lambda: self.rpc('vim.api.nvim_buf_get_name(0)') == str(project / 'visible-target.txt'), 8, 'ff opens selected file')
            self.session.capture('search-file-opened')
            self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")
            self.rpc('vim.cmd.lcd(%s)' % json.dumps(original_directory))

    def editing(self):
        self.rpc("_G.env_verify_prepare('multicursor.txt', 1, 0)")
        if self.rpc("vim.fn.maparg('[C','n')") != '':
            raise RuntimeError('native previous-multicursor key is still mapped')
        self.session.send('QjQj[C')
        self.wait(lambda: self.rpc('vim.api.nvim_win_get_cursor(0)[1]') == '2', 8, 'native previous multicursor')
        self.session.capture('native-multicursor-navigation')
        self.session.send(' um')
        self.wait(lambda: self.rpc("#vim.api.nvim_buf_get_extmarks(0,vim.api.nvim_create_namespace('nvim.multicursor'),0,-1,{})") == '0', 8, 'multicursor cleanup')
        self.rpc("_G.env_verify_prepare('definition.c', 2, 24)")
        self.wait(lambda: self.rpc("(function() local c=vim.lsp.get_clients({bufnr=0,name='clangd'})[1]; return c and c.initialized and 1 or 0 end)()") == '1', 20, 'clangd definition attachment')
        command = json.loads(self.rpc("vim.json.encode(vim.lsp.get_clients({bufnr=0,name='clangd'})[1].config.cmd)"))
        if not Path(command[0]).is_absolute() or '--compile-commands-dir=build' in command:
            raise RuntimeError('clangd binary/database configuration was not corrected')
        workers = next(int(item[3:]) for item in command if item.startswith('-j='))
        if not 1 <= workers <= 8:
            raise RuntimeError('clangd workers are not bounded')
        window_count = "#vim.tbl_filter(function(w) return vim.api.nvim_win_get_config(w).relative == '' end,vim.api.nvim_tabpage_list_wins(0))"
        windows = int(self.rpc(window_count))
        self.session.send('gD')
        self.wait(lambda: int(self.rpc(window_count)) == windows + 1 and self.rpc('vim.api.nvim_win_get_cursor(0)[1]') == '1', 12, 'real gD split definition')
        self.session.capture('split-definition')
        self.session.send(b'\x17c')
        self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")

    def theme(self):
        self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")
        original = self.rpc('vim.g.colors_name')
        normal = self.rpc('vim.api.nvim_get_current_win()')
        theme_file = self.directory / 'state/nvim/theme'
        before = theme_file.read_text() if theme_file.exists() else None
        self.session.send(' T')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'theme picker')
        self.session.send('onelight')
        if self.rpc('vim.g.colors_name') != original:
            raise RuntimeError('theme picker unexpectedly previews on movement')
        self.session.send(b'\x1b')
        self.session.send(b'\x1b')
        self.wait(lambda: self.rpc('vim.api.nvim_get_current_win()') == normal, 8, 'theme cancellation focus')
        if self.rpc('vim.g.colors_name') != original or (theme_file.read_text() if theme_file.exists() else None) != before:
            raise RuntimeError('theme cancellation changed theme or persistence')
        self.session.send(' T')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'theme acceptance picker')
        self.session.send('onelight')
        self.wait(lambda: self.rpc("require('telescope.actions.state').get_selected_entry().value") == 'onelight', 8, 'filtered light theme selection')
        self.session.send(b'\r')
        self.wait(lambda: self.rpc('vim.g.colors_name') == 'onelight' and self.rpc('vim.o.background') == 'light', 8, 'accepted light theme')
        self.wait(lambda: theme_file.exists() and theme_file.read_text() == 'onelight:light', 8, 'theme persistence')
        self.wait(lambda: self.rpc("require('config.theme').palette.bg_main == ('#%06x'):format(vim.api.nvim_get_hl(0,{name='Normal',link=false}).bg) and 1 or 0") == '1', 8, 'theme surface derivation')
        self.session.capture('theme-light-statusline')
        self.session.send(' T')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'restore theme picker')
        self.session.send(original)
        self.wait(lambda: self.rpc("require('telescope.actions.state').get_selected_entry().value") == original, 8, 'filtered original theme selection')
        self.session.send(b'\r')
        self.wait(lambda: self.rpc('vim.g.colors_name') == original and self.rpc('vim.api.nvim_get_current_win()') == normal, 8, 'original theme restored')
        self.session.capture('theme-restored-statusline')
        config = json.loads(self.rpc("(function() local s=require('lualine').get_config().sections; return vim.json.encode({path=s.lualine_c[1].path,error=s.lualine_x[1].symbols.error}) end)()"))
        if config['path'] != 0 or config['error'] != 'E:':
            raise RuntimeError('statusline path/diagnostics presentation changed unexpectedly')
        if self.rpc("require('dropbar.configs').opts.sources.path.max_depth") != '2':
            raise RuntimeError('breadcrumb depth is not capped')

    def quit_safety(self):
        directory = self.directory / 'quit-check'
        directory.mkdir()
        shutil.copytree(self.directory / 'project', directory / 'project')
        (directory / 'request.json').write_text(json.dumps({'servers': [], 'skips': {}, 'parsers': []}))
        env = self.session.env.copy()
        env['ENV_VERIFY_ROOT'] = str(directory)
        command = shell_command([self.binary, '-n', '-i', 'NONE', '--listen', directory / 'nvim.sock', '--cmd', 'lua dofile(vim.env.ENV_RUNTIME_BOOTSTRAP)', '+lua dofile(vim.env.ENV_RUNTIME_DRIVER)'])
        with PrivateTmux(directory, self.session.binary, env, seconds=75) as session:
            nvim = Neovim(session, self.binary, directory)
            session.start(command, directory / 'project')
            nvim.ready(0)
            nvim.rpc("(function() _G.env_verify_prepare('sample.txt',1,0); vim.api.nvim_clear_autocmds({group='AutoSave'}); return 1 end)()")
            bad = nvim.rpc("(function() local b=vim.api.nvim_create_buf(true,false); vim.api.nvim_buf_set_name(b,vim.env.ENV_VERIFY_ROOT..'/project/missing/save.txt'); vim.api.nvim_buf_set_lines(b,0,-1,false,{'UNSAVED_FIXTURE'}); return b end)()")
            nvim.rpc("(function() for _,b in ipairs(vim.api.nvim_list_bufs()) do vim.bo[b].buflisted = b == vim.api.nvim_get_current_buf() end; return 1 end)()")
            session.send('q')
            nvim.wait(lambda: '保存失败，已取消关闭' in nvim.ui2('msg')['text'], 8, 'hidden write failure blocks quit')
            if nvim.rpc('vim.bo[%s].modified and 1 or 0' % bad) != '1':
                raise RuntimeError('hidden unsaved content was discarded')
            session.capture('quit-hidden-save-failed')
            nvim.rpc('(function() vim.api.nvim_set_current_buf(%s); vim.bo[%s].buflisted=true; return 1 end)()' % (bad, bad))
            session.send('q')
            nvim.wait(lambda: nvim.rpc('vim.api.nvim_get_current_buf()') == bad and nvim.rpc('vim.bo.modified and 1 or 0') == '1', 8, 'current write failure blocks close')
            session.send(' \tn')
            nvim.wait(lambda: nvim.rpc('vim.fn.tabpagenr("$")') == '2', 8, 'tab close fixture')
            nvim.rpc('vim.api.nvim_set_current_buf(%s)' % bad)
            session.send(' \td')
            if nvim.rpc('vim.fn.tabpagenr("$")') != '2' or nvim.rpc('vim.bo.modified and 1 or 0') != '1':
                raise RuntimeError('tab closed despite failed write')
            session.capture('quit-tab-save-failed')
            nvim.rpc("vim.api.nvim_buf_set_name(0,vim.env.ENV_VERIFY_ROOT..'/project/recovered.txt')")
            session.send(' \td')
            nvim.wait(lambda: nvim.rpc('vim.fn.tabpagenr("$")') == '1', 8, 'successful tab save and close')
            if (directory / 'project/recovered.txt').read_text() != 'UNSAVED_FIXTURE\n':
                raise RuntimeError('successful tab close did not persist content')
            nvim.rpc("(function() vim.api.nvim_set_current_buf(%s); vim.bo.readonly=true; vim.api.nvim_buf_set_lines(0,0,-1,false,{'READ_ONLY_FIXTURE'}); return 1 end)()" % bad)
            session.send('q')
            if nvim.rpc('vim.bo.modified and 1 or 0') != '1' or nvim.rpc('vim.api.nvim_get_current_buf()') != bad:
                raise RuntimeError('read-only modified file was not protected')
            session.capture('quit-readonly-preserved')
            nvim.rpc("(function() vim.bo.readonly=false; _G.env_verify_prepare('sample.txt',1,0); local b=vim.api.nvim_create_buf(false,false); vim.api.nvim_buf_set_lines(b,0,-1,false,{'UNNAMED_FIXTURE'}); _G.env_unnamed=b; for _,v in ipairs(vim.api.nvim_list_bufs()) do vim.bo[v].buflisted=v==vim.api.nvim_get_current_buf() end; return 1 end)()")
            session.send('q')
            if not Path(nvim.socket).exists() or nvim.rpc('vim.bo[_G.env_unnamed].modified and 1 or 0') != '1':
                raise RuntimeError('unnamed unsaved content was discarded')
            session.capture('quit-unnamed-preserved')
            nvim.rpc("(function() vim.bo[_G.env_unnamed].modified=false; vim.api.nvim_buf_delete(_G.env_unnamed,{}); return 1 end)()")
            session.send(b'\x1b')
            nvim.rpc("(function() _G.env_verify_prepare('sample.txt',1,0); for _,b in ipairs(vim.api.nvim_list_bufs()) do vim.bo[b].buflisted=b==vim.api.nvim_get_current_buf() end; vim.api.nvim_buf_set_lines(0,0,-1,false,{'QUIT_SUCCESS_FIXTURE'}); return 1 end)()")
            session.send('q')
            session.wait(lambda: not Path(nvim.socket).exists(), 8, 'successful final quit')
            if (directory / 'project/sample.txt').read_text() != 'QUIT_SUCCESS_FIXTURE\n':
                raise RuntimeError('final quit did not save modified file')

    def folds(self):
        def fold_state():
            return json.loads(self.rpc("vim.json.encode({method=vim.wo.foldmethod,expression=vim.wo.foldexpr,enabled=vim.wo.foldenable,level=vim.wo.foldlevel,levels=vim.tbl_map(vim.fn.foldlevel,{1,2,3,4}),closed=vim.fn.foldclosed(1),error=vim.v.errmsg})"))

        for filename in ('sample.c', 'folds.lua', 'folds.py'):
            self.rpc('_G.env_verify_prepare(%s,1,0)' % json.dumps(filename))
            before = fold_state()
            (self.directory / (filename + '.fold-state.json')).write_text(json.dumps(before, indent=2))
            if before['method'] != 'expr' or before['expression'] != 'v:lua.vim.treesitter.foldexpr()':
                raise RuntimeError('Treesitter fold options missing in ' + filename)
            if not before['enabled'] or before['closed'] != -1 or before['level'] != 99:
                raise RuntimeError('folding is not enabled with files initially expanded: ' + filename)
            self.wait(lambda: fold_state()['levels'][0] > 0, 8, 'Treesitter fold levels in ' + filename)
            self.rpc("(function() vim.v.errmsg=''; return 1 end)()")
            self.session.send('za')
            self.wait(lambda: fold_state()['closed'] == 1, 8, 'za closes function in ' + filename)
            self.session.capture('fold-closed-' + filename)
            if 'E490' in fold_state()['error']:
                raise RuntimeError('za could not find a function fold in ' + filename)
            self.session.send('za')
            self.wait(lambda: fold_state()['closed'] == -1, 8, 'za reopens function in ' + filename)
            self.session.capture('fold-open-' + filename)
        self.rpc("(function() _G.env_verify_prepare('folds.lua',5,0); vim.v.errmsg=''; return 1 end)()")
        self.session.send('za')
        if 'E490' not in self.rpc('vim.v.errmsg'):
            raise RuntimeError('native no-fold feedback was unexpectedly suppressed')
        self.session.send(b'\x1b')
        self.rpc("_G.env_verify_prepare('folds.lua',1,0)")
        window_count = '#vim.tbl_filter(function(w) return vim.api.nvim_win_get_config(w).relative == "" end,vim.api.nvim_tabpage_list_wins(0))'
        before = int(self.rpc(window_count))
        self.session.send('\\')
        self.wait(lambda: int(self.rpc(window_count)) == before + 1, 8, 'fold split')
        if fold_state()['method'] != 'expr' or not fold_state()['enabled']:
            raise RuntimeError('new split lost Treesitter folding')
        self.session.send('za')
        self.wait(lambda: fold_state()['closed'] == 1, 8, 'folding works in new split')
        self.session.send(b'\x17c')
        self.rpc("_G.env_verify_prepare('sample.txt',1,0)")

    def definitions(self):
        self.rpc("_G.env_verify_prepare('definition.c',2,24)")
        self.wait(lambda: self.rpc("(function() local c=vim.lsp.get_clients({bufnr=0,name='clangd'})[1]; return c and c.initialized and 1 or 0 end)()") == '1', 20, 'clangd definition initialization')
        self.session.send('gd')
        self.wait(lambda: self.rpc('vim.api.nvim_win_get_cursor(0)[1]') == '1', 10, 'gd LSP definition jump')
        if list((self.directory / 'cache/nvim/ctags').glob('*.jsonl')):
            raise RuntimeError('Ctags ran despite a valid LSP definition')
        self.session.capture('gd-lsp-definition')
        project = self.directory / 'project'
        (project / '.gitignore').write_text('ignored/\n')
        (project / 'ignored').mkdir()
        (project / 'ignored/skip.cpp').write_text('int fallback_value() { return 0; }\n')
        (project / 'one.cpp').write_text('int fallback_value() { return 41; }\n')
        (project / "two ; quoted'.cpp").write_text('int fallback_value() { return 42; }\n')
        (project / 'call.cpp').write_text('int main() { return fallback_value(); }\n')
        (project / 'no-build.marker').write_text('untouched\n')
        self.rpc("_G.env_verify_prepare('call.cpp',1,20)")
        normal = self.rpc('vim.api.nvim_get_current_win()')
        self.wait(lambda: self.rpc("(function() local c=vim.lsp.get_clients({bufnr=0,name='clangd'})[1]; return c and c.initialized and 1 or 0 end)()") == '1', 10, 'clangd fallback fixture attachment')

        def entries():
            return json.loads(self.rpc("(function() local p=require('telescope.actions.state').get_current_picker(vim.api.nvim_get_current_buf()); local r={}; for e in p.manager:iter() do r[#r+1]=e.filename end; return vim.json.encode(r) end)()"))

        def candidates():
            self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 15, 'Ctags candidate picker')
            self.wait(lambda: len(entries()) == 2, 8, 'two Ctags candidates')
            if any('ignored/' in name for name in entries()) or 'Ctags 候选' not in self.session.screen():
                raise RuntimeError('Ctags candidates were not labelled or ignore rules were lost')

        self.session.send('gd')
        candidates()
        self.session.capture('gd-ctags-candidates')
        caches = list((self.directory / 'cache/nvim/ctags').glob('*.jsonl'))
        if len(caches) != 1 or (caches[0].stat().st_mode & 0o777) != 0o600:
            raise RuntimeError('Ctags did not create a private project cache')
        stamp = caches[0].stat().st_mtime_ns
        self.session.send(b'\x1b')
        self.wait(lambda: self.rpc('vim.api.nvim_get_current_win()') == normal, 8, 'Ctags picker cancellation')
        self.session.send('gd')
        candidates()
        if caches[0].stat().st_mtime_ns != stamp:
            raise RuntimeError('unchanged Ctags cache was rebuilt')
        self.session.send('ione.cpp')
        self.wait(lambda: self.rpc("require('telescope.actions.state').get_selected_entry().filename") == str(project / 'one.cpp'), 8, 'Ctags candidate filtering')
        self.session.send(b'\r')
        self.wait(lambda: self.rpc('vim.api.nvim_buf_get_name(0)') == str(project / 'one.cpp'), 8, 'Ctags selected candidate opened')
        self.session.capture('gd-ctags-selected')
        self.rpc("(function() vim.api.nvim_buf_set_lines(0,0,-1,false,{'int new_fallback_value() { return 43; }'}); vim.cmd.write(); _G.env_verify_prepare('call.cpp',1,20); return 1 end)()")
        self.session.send('gd')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 15, 'Ctags cache invalidated after write')
        self.wait(lambda: len(entries()) == 1, 8, 'updated Ctags candidates')
        if caches[0].stat().st_mtime_ns == stamp:
            raise RuntimeError('saved source did not invalidate Ctags cache')
        self.session.send(b'\x1b')
        self.rpc("(function() vim.api.nvim_buf_set_lines(0,0,-1,false,{'int main() { return missing_value(); }'}); vim.cmd.write(); vim.api.nvim_win_set_cursor(0,{1,21}); return 1 end)()")
        self.session.send('gd')
        self.wait(lambda: 'LSP 与 Ctags 均未找到' in self.ui2('msg')['text'], 15, 'no-definition feedback')
        if self.rpc('vim.api.nvim_get_current_win()') != normal:
            raise RuntimeError('empty Ctags results stole focus')
        (project / 'plain-reference.txt').write_text('fallback_value\n')
        self.rpc("_G.env_verify_prepare('plain-reference.txt',1,0)")
        expired = time.time() - 301
        os.utime(caches[0], (expired, expired))
        self.rpc("(function() package.loaded['config.definition']=nil; return 1 end)()")
        self.session.send('gdl')
        started = time.monotonic()
        while time.monotonic() - started < 0.5:
            self.session.read(0.1)
        if self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1':
            raise RuntimeError('stale definition lookup stole focus after cursor movement')
        self.rpc('vim.api.nvim_win_set_cursor(0,{1,0})')
        self.session.send('gd')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'Ctags works without an attached LSP')
        self.wait(lambda: len(entries()) == 1, 8, 'single Ctags candidate still requires confirmation')
        self.session.send(b'\x1b')
        stamp = caches[0].stat().st_mtime_ns
        self.rpc("(function() package.loaded['config.definition']=nil; return 1 end)()")
        self.session.send('gd')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1', 8, 'persistent Ctags cache reuse')
        if caches[0].stat().st_mtime_ns != stamp:
            raise RuntimeError('persistent Ctags cache was unnecessarily rebuilt')
        self.session.send(b'\x1b')
        expired = time.time() - 301
        os.utime(caches[0], (expired, expired))
        self.rpc("(function() package.loaded['config.definition']=nil; return 1 end)()")
        self.session.send('gd')
        self.wait(lambda: self.rpc("vim.bo.filetype == 'TelescopePrompt' and 1 or 0") == '1' and caches[0].stat().st_mtime > expired, 15, 'expired Ctags cache rebuild')
        self.session.send(b'\x1b')
        if (project / 'no-build.marker').read_text() != 'untouched\n' or (project / 'tags').exists():
            raise RuntimeError('definition lookup modified the project index/build files')
        self.rpc("_G.env_verify_prepare('sample.txt',1,0)")

    def diffview(self):
        self.rpc("_G.env_verify_prepare('sample.txt',1,0)")
        project = self.directory / 'diffview-project'
        project.mkdir()
        source = project / 'alpha.txt'
        source.write_text('first\nsecond\nthird\nfourth\nfifth\n')
        subprocess.run(['git', 'init', '-q', str(project)], check=True, timeout=10)
        subprocess.run(['git', '-C', str(project), 'add', 'alpha.txt'], check=True, timeout=10)
        subprocess.run(['git', '-C', str(project), '-c', 'user.name=Runtime Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture'], check=True, timeout=10)
        source.write_text('first\nINITIAL_DIFF\nthird\nfourth\nfifth\n')
        original_directory = self.rpc('vim.fn.getcwd()')
        self.rpc('vim.cmd.lcd(%s)' % json.dumps(str(project)))
        self.rpc('vim.cmd.edit(%s)' % json.dumps(str(source)))
        self.session.send(' gv')
        self.wait(lambda: self.rpc("(function() local v=package.loaded['diffview.lib'] and require('diffview.lib').get_current_view(); return v and v.ready and v.initialized and 1 or 0 end)()") == '1', 15, 'Diffview public open')
        tab = self.rpc('vim.api.nvim_get_current_tabpage()')

        def view():
            return json.loads(self.rpc("(function() local v=require('diffview.lib').get_current_view(); if not v then return '{}' end; local paths={}; for _, f in v.files:iter() do paths[#paths+1]=f.path end; local windows={}; for _,w in ipairs(vim.api.nvim_tabpage_list_wins(v.tabpage)) do local b=vim.api.nvim_win_get_buf(w); if vim.api.nvim_buf_get_name(b)==%s then windows[#windows+1]={win=w,buf=b,diff=vim.wo[w].diff,modified=vim.bo[b].modified,text=table.concat(vim.api.nvim_buf_get_lines(b,0,-1,false),'\\n')} end end; return vim.json.encode({paths=paths,windows=windows}) end)()" % json.dumps(str(source))))

        self.wait(lambda: any('INITIAL_DIFF' in w['text'] for w in view().get('windows', [])), 10, 'Diffview initial working file')
        self.session.capture('diffview-initial')
        source.write_text('first\nEXTERNAL_DIFF\nthird\nfourth\nfifth\n')
        self.wait(lambda: any('EXTERNAL_DIFF' in w['text'] for w in view().get('windows', [])), 10, 'native external disk reload inside Diffview')
        if not all(w['diff'] for w in view()['windows']):
            raise RuntimeError('disk reload disabled working-file diff mode')
        self.session.capture('diffview-disk-reloaded')
        added = project / 'new-file.txt'
        added.write_text('NEW_DIFF_FILE\n')
        self.rpc("vim.api.nvim_exec_autocmds('FocusGained',{})")
        self.wait(lambda: 'new-file.txt' in view().get('paths', []), 8, 'new disk file refreshed on terminal focus')
        self.session.capture('diffview-new-file')
        working = view()['windows'][0]['buf']
        self.rpc("(function() vim.bo[%s].readonly=true; vim.api.nvim_buf_set_lines(%s,1,2,false,{'UNSAVED_DIFF_EDIT'}); vim.api.nvim_exec_autocmds('FocusGained',{}); return 1 end)()" % (working, working))
        self.wait(lambda: '暂缓自动刷新' in self.ui2('msg')['text'], 8, 'modified diff buffer pauses automatic refresh')
        if self.rpc('vim.bo[%s].modified and 1 or 0' % working) != '1' or source.read_text().splitlines()[1] != 'EXTERNAL_DIFF':
            raise RuntimeError('automatic refresh overwrote or saved unsaved diff edits')
        self.session.capture('diffview-unsaved-preserved')
        self.rpc("(function() vim.api.nvim_buf_set_lines(%s,1,2,false,{'EXTERNAL_DIFF'}); vim.bo[%s].modified=false; vim.bo[%s].readonly=false; return 1 end)()" % (working, working, working))
        source.write_text('first\nsecond\nthird\nfourth\nfifth\n')
        self.wait(lambda: 'alpha.txt' not in view().get('paths', []), 8, 'reverted disk file removed from Diffview')
        self.session.capture('diffview-reverted-file')
        subprocess.run(['git', '-C', str(project), 'add', 'new-file.txt'], check=True, timeout=10)
        self.rpc("vim.api.nvim_exec_autocmds('FocusGained',{})")
        self.wait(lambda: 'new-file.txt' in self.rpc("(function() local v=require('diffview.lib').get_current_view(); return vim.json.encode(vim.tbl_map(function(f) return f.path end,v.files.staged)) end)()"), 8, 'external stage refresh')
        self.session.capture('diffview-external-staged')
        self.session.send(' gV')
        self.wait(lambda: self.rpc('vim.api.nvim_get_current_tabpage()') != tab, 10, 'Diffview public close')
        self.rpc('vim.cmd.lcd(%s)' % json.dumps(original_directory))
        self.rpc("_G.env_verify_prepare('sample.txt',1,0)")

    def search_benchmark(self, project, repeats):
        fcntl.ioctl(self.session.fd, termios.TIOCSWINSZ, struct.pack('HHHH', 45, 160, 0, 0))
        self.wait(lambda: self.rpc('vim.o.columns') == '160', 8, 'benchmark terminal resize')
        self.rpc("_G.env_verify_prepare('sample.txt', 1, 0)")
        self.rpc("vim.cmd.lcd(%s)" % json.dumps(str(project)))
        results = {'project': str(project), 'rg': [], 'telescope': []}
        revision = subprocess.run(['git', '-C', str(project), 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=10)
        results['revision'] = revision.stdout.strip() if revision.returncode == 0 else None
        telescope = self.directory / 'data/nvim/lazy/telescope.nvim'
        revision = subprocess.run(['git', '-C', str(telescope), 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=10)
        results['telescope_revision'] = revision.stdout.strip() if revision.returncode == 0 else None

        def persist():
            (self.directory / 'search-benchmark.json').write_text(json.dumps(results, indent=2))

        def state():
            path = self.directory / 'search-state.json'
            return json.loads(path.read_text()) if path.is_file() else {}

        def run_rg(label, arguments):
            timings = []
            count = 0
            for _ in range(repeats):
                started = time.perf_counter()
                completed = subprocess.run(arguments, cwd=project, env=self.session.env, capture_output=True, timeout=30)
                timings.append((time.perf_counter() - started) * 1000)
                if completed.returncode not in (0, 1):
                    raise RuntimeError('rg benchmark failed: ' + label)
                count = len(completed.stdout.splitlines())
            results['rg'].append({'label': label, 'ms': timings, 'median_ms': statistics.median(timings), 'lines': count, 'command': arguments})
            persist()
            print('RG ' + label + ' median_ms=' + str(round(statistics.median(timings), 2)) + ' lines=' + str(count), flush=True)

        run_rg('ff.current', ['rg', '--files', '--color', 'never', '--hidden'])
        run_rg('ff.early-ignore', ['rg', '--files', '--color', 'never', '--hidden', '--glob', '!**/.git/**', '--no-require-git'])
        for query in ('include', 'msinsight', '__QODER_BENCHMARK_NO_MATCH_6B59__'):
            run_rg('fg.' + query, ['rg', '--color=never', '--no-heading', '--with-filename', '--line-number', '--column', '--smart-case', '--hidden', '--glob', '!**/.git/*', '--', query])

        def measure(key, label, query=None):
            self.rpc('_G.env_verify_search_arm(%s, "open")' % json.dumps(label))
            self.session.send(' ' + key)
            self.wait(lambda: state().get('ui_ms') is not None, 10, label + ' picker opened')
            self.wait(lambda: any(c.get('complete_ms') is not None for c in state().get('cycles', [])), 30, label + ' initial results')
            if query:
                self.session.send('i')
                self.rpc('_G.env_verify_search_arm(%s, "query")' % json.dumps(label))
                self.session.send(query)
                self.wait(lambda: any(c.get('query') == query and c.get('complete_ms') is not None for c in state().get('cycles', [])), 30, label + ' query results')
            measured = state()
            cycle = next(c for c in reversed(measured['cycles']) if c.get('query') == (query or '') and c.get('complete_ms') is not None)
            record = {'label': label, 'ui_ms': measured['ui_ms'], **cycle}
            results['telescope'].append(record)
            persist()
            if query != '__QODER_BENCHMARK_NO_MATCH_6B59__':
                self.wait(lambda: int(self.rpc("(function() local p=require('telescope.actions.state').get_current_picker(vim.api.nvim_get_current_buf()); return p and p.manager:num_results() or 0 end)()")) > 0, 8, label + ' visible results')
            self.session.capture(label)
            print('TELESCOPE ' + label + ' ui_ms=' + str(round(record['ui_ms'], 2)) + ' complete_ms=' + str(round(record['complete_ms'], 2)) + ' entries=' + str(record['entries']), flush=True)
            if query:
                self.session.send(b'\x1b')
            self.session.send(b'\x1b')
            self.wait(lambda: self.rpc("vim.bo.filetype ~= 'TelescopePrompt' and 1 or 0") == '1', 8, label + ' picker closed')

        measure('ff', 'ff.cold')
        for index in range(repeats):
            measure('ff', 'ff.warm.' + str(index))
        for index in range(repeats):
            measure('ff', 'ff.fuzzy.' + str(index), 'CMake')
        for query in ('include', 'msinsight', '__QODER_BENCHMARK_NO_MATCH_6B59__'):
            for index in range(repeats):
                measure('fg', 'fg.' + query + '.' + str(index), query)
        self.rpc("(function() local c=require('telescope.config'); for _,name in ipairs({'find_files','live_grep'}) do c.pickers[name].preview={hide_on_startup=true} end; return 1 end)()")
        for index in range(repeats):
            measure('ff', 'ff.no-preview.' + str(index))
        for index in range(repeats):
            measure('fg', 'fg.no-preview.' + str(index), 'include')
        persist()


def main():
    parser = argparse.ArgumentParser(description="Verify real Neovim UI/LSP/DAP in a private attached tmux with isolated, non-installing runtime copies.")
    parser.add_argument("--cases", default=",".join(case for case in CASES if case != 'search-benchmark'))
    parser.add_argument("--servers", default=",".join(SERVERS))
    parser.add_argument("--parsers", default=",".join(PARSERS))
    parser.add_argument("--config", type=Path, default=ROOT / ".config/nvim")
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "nvim")
    parser.add_argument("--nvim-bin", default=os.environ.get("NVIM_BIN", "nvim"))
    parser.add_argument("--tmux-bin", default=os.environ.get("TMUX_BIN", "tmux"))
    parser.add_argument("--keep-runtime", action="store_true")
    parser.add_argument("--list-cases", action="store_true")
    parser.add_argument("--search-project", type=Path)
    parser.add_argument("--search-repeats", type=int, default=3)
    parser.add_argument("--telescope-source", type=Path)
    args = parser.parse_args()
    if args.list_cases:
        print(",".join(CASES))
        return 0
    cases = names(args.cases, CASES, parser)
    if args.telescope_source and not (args.telescope_source / 'lua/telescope/init.lua').is_file():
        parser.error('--telescope-source must point to a Telescope checkout')
    if 'search-benchmark' in cases:
        if not args.search_project or not args.search_project.is_dir():
            parser.error('search-benchmark requires --search-project pointing to an existing checkout')
        if not 1 <= args.search_repeats <= 5:
            parser.error('--search-repeats must be between 1 and 5')
        if not shutil.which('rg'):
            raise Unavailable('ripgrep is required for search-benchmark')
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
    if args.telescope_source:
        telescope_copy = directory / 'data/nvim/lazy/telescope.nvim'
        shutil.rmtree(telescope_copy)
        snapshot(args.telescope_source.resolve(), telescope_copy)
    if 'search-benchmark' in cases:
        env['ENV_SEARCH_PROJECT'] = str(args.search_project.resolve())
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
            elif case == "notifications":
                report.case(case, nvim.notifications)
            elif case == "plugin-notifications":
                report.case(case, lambda: nvim.plugin_notifications(args.data))
            elif case == "lsp-progress":
                report.case(case, lambda: nvim.lsp_progress(args.data))
            elif case == 'search':
                report.case(case, nvim.search)
            elif case == 'editing':
                report.case(case, nvim.editing)
            elif case == 'theme':
                report.case(case, nvim.theme)
            elif case == 'quit-safety':
                report.case(case, nvim.quit_safety)
            elif case == 'folds':
                report.case(case, nvim.folds)
            elif case == 'definitions':
                report.case(case, nvim.definitions)
            elif case == 'diffview':
                report.case(case, nvim.diffview)
            elif case == 'search-benchmark':
                report.case(case, lambda: nvim.search_benchmark(args.search_project.resolve(), args.search_repeats))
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
