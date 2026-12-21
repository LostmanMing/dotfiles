local root = vim.env.ENV_VERIFY_ROOT
local request = vim.json.decode(table.concat(vim.fn.readfile(root .. "/request.json")))
local state = { phase = "starting", parsers = vim.empty_dict(), servers = vim.empty_dict(), skips = request.skips or vim.empty_dict() }
local function save()
    local temporary = root .. "/nvim-result.tmp"
    vim.fn.writefile({ vim.json.encode(state) }, temporary)
    assert(vim.uv.fs_rename(temporary, root .. "/nvim-result.json"))
end
local function schedule(callback, delay)
    vim.defer_fn(function()
        local ok, err = xpcall(callback, debug.traceback)
        if not ok then
            state.phase = "error"
            state.error = tostring(err)
            save()
        end
    end, delay)
end
local function open(file)
    vim.cmd.edit(vim.fn.fnameescape(root .. "/project/" .. file))
end
local function check_server(index)
    local case = request.servers[index]
    if not case then
        state.phase = "ready"
        save()
        return
    end
    local name, file = case[1], case[2]
    state.phase = "opening-" .. name
    save()
    local ok, err = pcall(open, file)
    if not ok then
        state.servers[name] = { initialized = false, error = tostring(err) }
        save()
        schedule(function() check_server(index + 1) end, 150)
        return
    end
    local buf = vim.api.nvim_get_current_buf()
    local attempts = 0
    local function check()
        attempts = attempts + 1
        for _, client in ipairs(vim.lsp.get_clients({ bufnr = buf })) do
            if client.name == name and client.initialized then
                state.servers[name] = { initialized = true }
                save()
                schedule(function() check_server(index + 1) end, 150)
                return
            end
        end
        if attempts >= 75 then
            state.servers[name] = { initialized = false, filetype = vim.bo[buf].filetype }
            save()
            schedule(function() check_server(index + 1) end, 150)
        else
            schedule(check, 200)
        end
    end
    check()
end
_G.env_verify_prepare = function(file, line, column)
    open(file)
    vim.api.nvim_win_set_cursor(0, { line, column })
    return 1
end
_G.env_verify_dap = function()
    local dap = package.loaded.dap
    assert(dap, "breakpoint key did not load DAP")
    state.dap = vim.empty_dict()
    state.dap_terminated = false
    dap.listeners.after.event_stopped.env_verify = function()
        state.dap.stopped = true
        save()
    end
    dap.listeners.after.event_terminated.env_verify = function()
        state.dap_terminated = true
        save()
    end
    return 1
end
local original_echo = vim.api.nvim_echo
local progress_client
_G.env_verify_progress = function(phase)
    if phase == "stop" then
        vim.api.nvim_echo = original_echo
        return 1
    end
    if phase == "begin" then
        progress_client = assert(vim.lsp.get_clients({ bufnr = 0, name = "pyright" })[1])
        assert(progress_client.initialized)
        state.progress = { client_id = progress_client.id, messages = {} }
        vim.api.nvim_echo = function(chunks, history, opts)
            local text = chunks[1] and chunks[1][1] or ""
            if opts and opts.kind == "progress" and opts.source == "pyright" and text:match("^PYRIGHT_") then
                table.insert(state.progress.messages, { id = opts.id, status = opts.status, percent = opts.percent, text = text })
                save()
            end
            return original_echo(chunks, history, opts)
        end
    end
    local function emit(index, kind)
        vim.api.nvim_exec_autocmds("LspProgress", {
            pattern = kind,
            data = {
                client_id = progress_client.id,
                params = {
                    token = "env.fixture." .. index,
                    value = { kind = kind, title = "PYRIGHT_BURST_" .. index, percentage = kind ~= "end" and 50 or nil },
                },
            },
        })
    end
    if phase == "begin" then
        for index = 1, 20 do
            emit(index, "begin")
            emit(index, "report")
        end
    elseif phase == "partial" then
        for index = 1, 19 do emit(index, "end") end
    elseif phase == "end" then
        emit(20, "end")
    else
        local values = {
            slow_begin = { kind = "begin", title = "PYRIGHT_SLOW", percentage = 10 },
            slow_message = { kind = "report", message = "Analyzing fixture" },
            slow_report = { kind = "report", percentage = 40 },
            slow_report_later = { kind = "report", percentage = 75 },
            slow_end = { kind = "end" },
            unknown_begin = { kind = "begin", title = "PYRIGHT_UNKNOWN" },
            unknown_end = { kind = "end" },
        }
        local value = assert(values[phase], "unknown progress fixture phase")
        vim.api.nvim_exec_autocmds("LspProgress", {
            pattern = value.kind,
            data = { client_id = progress_client.id, params = { token = "env.fixture.slow", value = value } },
        })
    end
    save()
    return 1
end
save()
schedule(function()
    for _, language in ipairs(request.parsers) do
        local ok, loaded = pcall(vim.treesitter.language.add, language)
        state.parsers[language] = ok and loaded == true
    end
    state.phase = "checking-lsp"
    save()
    check_server(1)
end, 1200)
