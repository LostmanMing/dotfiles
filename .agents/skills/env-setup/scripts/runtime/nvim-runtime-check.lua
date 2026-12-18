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
