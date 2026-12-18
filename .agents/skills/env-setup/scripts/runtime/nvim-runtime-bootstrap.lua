local plugins = vim.fn.stdpath("data") .. "/lazy/"
for _, name in ipairs({ "lazy.nvim", "mason.nvim", "mason-lspconfig.nvim", "nvim-lspconfig", "nvim-treesitter" }) do
    local path = plugins .. name
    if vim.fn.isdirectory(path) == 1 then vim.opt.rtp:append(path) end
end
vim.opt.swapfile = false
vim.opt.modeline = false
vim.opt.exrc = false
local lazy = require("lazy")
local setup = lazy.setup
lazy.setup = function(spec, opts)
    opts = opts or {}
    opts.install = vim.tbl_extend("force", opts.install or {}, { missing = false })
    opts.checker = { enabled = false }
    opts.change_detection = { enabled = false, notify = false }
    return setup(spec, opts)
end
local treesitter = require("nvim-treesitter")
treesitter.install = function() return nil end
local mason = require("mason-lspconfig")
local mason_setup = mason.setup
mason.setup = function(opts)
    opts = opts or {}
    opts.ensure_installed = {}
    return mason_setup(opts)
end
