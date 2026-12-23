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
local search = { cycles = {} }
local function search_save()
    local temporary = root .. "/search-state.tmp"
    local descriptor = assert(vim.uv.fs_open(temporary, "w", 384))
    assert(vim.uv.fs_write(descriptor, vim.json.encode(search), 0))
    assert(vim.uv.fs_close(descriptor))
    assert(vim.uv.fs_rename(temporary, root .. "/search-state.json"))
end
local function search_ms(started)
    return (vim.uv.hrtime() - started) / 1e6
end
_G.env_verify_search_arm = function(label, phase)
    search.label = label
    search.armed = phase
    if phase == "open" then
        search.cycles = {}
        search.ui_ms = nil
        search.started = nil
    end
    search_save()
    return 1
end
if vim.env.ENV_SEARCH_PROJECT then
    vim.on_key(function(_, typed)
        if search.armed and typed ~= "" then
            if search.armed == "open" then search.started = vim.uv.hrtime()
            else search.query_started = vim.uv.hrtime() end
            search.armed = nil
        end
    end, vim.api.nvim_create_namespace("env.search.benchmark"))
    vim.api.nvim_create_autocmd("User", {
        pattern = "TelescopePreviewerLoaded",
        callback = function()
            local cycle = search.current
            if cycle and not cycle.preview_loaded_ms then
                cycle.preview_loaded_ms = search_ms(cycle.query ~= "" and search.query_started or search.started)
                search_save()
            end
        end,
    })
end
_G.env_verify_search_attach = function(prompt)
    local picker = require("telescope.actions.state").get_current_picker(prompt)
    search.ui_ms = search_ms(assert(search.started))
    search_save()
    local jobs = package.loaded["telescope.async_job"] or require("telescope._")
    if not search.spawn_hooked then
        search.spawn_hooked = true
        local spawn = jobs.spawn
        jobs.spawn = function(opts)
            local cycle = search.current
            local started = cycle.query ~= "" and search.query_started or search.started
            cycle.spawn_ms = search_ms(started)
            cycle.command = vim.list_extend({ opts.command }, opts.args or {})
            local job = spawn(opts)
            local close = job.close
            job.close = function(self, force)
                if force == false then
                    cycle.rg_exit_observed_ms = search_ms(started)
                    search_save()
                end
                return close(self, force)
            end
            return job
        end
    end
    local finder = picker.finder
    picker.finder = setmetatable({ close = function() finder:close() end }, {
        __call = function(_, query, process_result, process_complete)
            local started = query ~= "" and search.query_started or search.started
            local cycle = { label = search.label, query = query, entries = 0 }
            search.cycles[#search.cycles + 1] = cycle
            search.current = cycle
            return finder(query, function(entry)
                if not cycle.first_result_ms then
                    cycle.first_result_ms = search_ms(started)
                    search_save()
                end
                cycle.entries = cycle.entries + 1
                return process_result(entry)
            end, function()
                cycle.finder_done_ms = search_ms(started)
                search_save()
                return process_complete()
            end)
        end,
    })
    picker:register_completion_callback(function(completed)
        local cycle = search.current
        cycle.complete_ms = search_ms(cycle.query ~= "" and search.query_started or search.started)
        cycle.processed = completed.stats.processed
        cycle.filtered = completed.stats.filtered
        cycle.native_fzf = package.loaded.fzf_lib ~= nil
        cycle.previewed = completed.stats.previewed
        cycle.preview_enabled = completed.previewer ~= nil
        search_save()
    end)
    return true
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
