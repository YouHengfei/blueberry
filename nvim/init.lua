-- Isolated Neovim 0.10+ entry point for Blueberry (NVIM_APPNAME=blue).
-- Loaded via `NVIM_APPNAME=blue nvim -u <repo>/nvim/init.lua` without overriding XDG_CONFIG_HOME.

local init_source = debug.getinfo(1, "S").source
if init_source:sub(1, 1) == "@" then
  init_source = init_source:sub(2)
end
local repo_nvim_dir = vim.fn.fnamemodify(init_source, ":p:h")
local repo_dir = vim.fn.fnamemodify(repo_nvim_dir, ":h")

vim.opt.rtp:prepend(repo_nvim_dir)

-- Core ergonomic options
vim.g.mapleader = " "
vim.g.maplocalleader = " "
vim.opt.mouse = "a"
vim.opt.updatetime = 300
vim.opt.timeoutlen = 400
vim.opt.splitright = true
vim.opt.splitbelow = true
vim.opt.number = true
vim.opt.signcolumn = "yes"
vim.opt.wrap = false
vim.opt.hidden = true
vim.opt.autoread = true
vim.opt.fillchars = { eob = " ", vert = "│" }
vim.opt.scrolloff = 3
vim.opt.mousemodel = "extend"
vim.opt.background = "dark"

local colorterm = (vim.env.COLORTERM or ""):lower()
if colorterm == "truecolor" or colorterm == "24bit" then
  vim.opt.termguicolors = true
end

-- Cohesive dark-series palette (truecolor + 256-color tmux; eliminates harsh white/reverse highlights)
local function apply_dark_palette()
  local palette = {
    StatusLine = { fg = "#c0caf5", bg = "#1f2335", ctermfg = 252, ctermbg = 236, cterm = {} },
    StatusLineNC = { fg = "#737aa2", bg = "#16161e", ctermfg = 244, ctermbg = 234, cterm = {} },
    CursorLine = { bg = "#24283b", ctermbg = 236, cterm = {} },
    Visual = { fg = "#c0caf5", bg = "#2e3c64", ctermfg = 255, ctermbg = 24, cterm = {} },
    NormalFloat = { fg = "#c0caf5", bg = "#1a1b26", ctermfg = 252, ctermbg = 235 },
    FloatBorder = { fg = "#565f89", bg = "#1a1b26", ctermfg = 242, ctermbg = 235 },
    FloatTitle = { fg = "#7aa2f7", bg = "#1a1b26", ctermfg = 111, ctermbg = 235, bold = true },
    FloatFooter = { fg = "#737aa2", bg = "#1a1b26", ctermfg = 244, ctermbg = 235 },
    WinSeparator = { fg = "#3b4261", bg = "NONE", ctermfg = 238, ctermbg = "NONE" },
    Pmenu = { fg = "#c0caf5", bg = "#1f2335", ctermfg = 252, ctermbg = 236, cterm = {} },
    PmenuSel = { fg = "#ffffff", bg = "#33467c", ctermfg = 255, ctermbg = 24, bold = true, cterm = { bold = true } },
    RenderMarkdownH1Bg = { fg = "#89b4fa", bg = "#1e2436", ctermfg = 111, ctermbg = 236, bold = true, cterm = { bold = true } },
    RenderMarkdownH2Bg = { fg = "#7dcfff", bg = "#1b2630", ctermfg = 117, ctermbg = 235, bold = true, cterm = { bold = true } },
    RenderMarkdownH3Bg = { fg = "#bb9af7", bg = "#221f33", ctermfg = 141, ctermbg = 235, bold = true, cterm = { bold = true } },
    RenderMarkdownH4Bg = { fg = "#9ece6a", bg = "#1d2524", ctermfg = 114, ctermbg = 235 },
    RenderMarkdownH5Bg = { fg = "#9ece6a", bg = "#1d2524", ctermfg = 114, ctermbg = 235 },
    RenderMarkdownH6Bg = { fg = "#9ece6a", bg = "#1d2524", ctermfg = 114, ctermbg = 235 },
    RenderMarkdownCode = { fg = "#c0caf5", bg = "#1f2335", ctermfg = 252, ctermbg = 236, cterm = {} },
    RenderMarkdownCodeInline = { fg = "#c0caf5", bg = "#1f2335", ctermfg = 252, ctermbg = 236, cterm = {} },
    RenderMarkdownTableHead = { fg = "#89b4fa", ctermfg = 111, bold = true, cterm = { bold = true } },
    RenderMarkdownTableRow = { fg = "#a9b1d6", ctermfg = 250 },
    RenderMarkdownTableFill = { bg = "NONE", ctermbg = "NONE" },
    DiffAdd = { fg = "#9ece6a", bg = "#1e2b24", ctermfg = 114, ctermbg = 22, cterm = {} },
    DiffChange = { fg = "#c0caf5", bg = "#1f2638", ctermfg = 252, ctermbg = 236, cterm = {} },
    DiffDelete = { fg = "#f7768e", bg = "#2d1f26", ctermfg = 210, ctermbg = 52, cterm = {} },
    DiffText = { fg = "#7dcfff", bg = "#293954", ctermfg = 117, ctermbg = 24, bold = true, cterm = { bold = true } },
  }
  for name, spec in pairs(palette) do
    vim.api.nvim_set_hl(0, name, spec)
  end
end

apply_dark_palette()
local theme_group = vim.api.nvim_create_augroup("BlueDarkPalette", { clear = true })
vim.api.nvim_create_autocmd({ "ColorScheme", "UIEnter" }, {
  group = theme_group,
  callback = apply_dark_palette,
})
vim.api.nvim_create_autocmd("FileType", {
  group = theme_group,
  pattern = "markdown",
  callback = function()
    vim.schedule(apply_dark_palette)
  end,
})

-- Native Neovim 0.10+ OSC 52 clipboard over SSH (skip in headless mode)
if (vim.env.SSH_CONNECTION or vim.env.SSH_TTY) and #vim.api.nvim_list_uis() > 0 then
  local ok_osc, osc52 = pcall(require, "vim.ui.clipboard.osc52")
  if ok_osc then
    vim.g.clipboard = {
      name = "OSC 52",
      copy = {
        ["+"] = osc52.copy("+"),
        ["*"] = osc52.copy("*"),
      },
      paste = {
        ["+"] = osc52.paste("+"),
        ["*"] = osc52.paste("*"),
      },
    }
  end
end

-- Read-only protection on all 4 coord-managed files + runs/** logs (Isolation Boundary #2)
local function is_protected_path(path)
  if not path or path == "" then
    return false
  end
  local norm = vim.fs.normalize(vim.fn.fnamemodify(path, ":p"))
  if norm:match("/COWORKERS%.md$") then
    return true
  end
  if norm:match("/%.coworkers/shared/README%.md$") then
    return true
  end
  if norm:match("/%.coworkers/tasks/README%.md$") then
    return true
  end
  if norm:match("/%.coworkers/tasks/[^/]+/state%.md$") then
    return true
  end
  if norm:match("/%.coworkers/tasks/[^/]+/runs/.+") then
    return true
  end
  return false
end

local function bind_readonly_return_keys(buf)
  local map_opts = { buffer = buf, silent = true, nowait = true }
  local function back_to_sidebar()
    local ok, sb = pcall(require, "blue.sidebar")
    if ok then
      sb.focus()
    end
  end
  vim.keymap.set("n", "q", back_to_sidebar, map_opts)
  vim.keymap.set("n", "<Esc>", back_to_sidebar, map_opts)
end

local function enable_soft_wrap(buf, win)
  if win and vim.api.nvim_win_is_valid(win) then
    vim.wo[win].wrap = true
    vim.wo[win].linebreak = true
    vim.wo[win].breakindent = true
  end
  local map_opts = { buffer = buf, silent = true }
  vim.keymap.set({ "n", "x" }, "j", "gj", map_opts)
  vim.keymap.set({ "n", "x" }, "k", "gk", map_opts)
  vim.keymap.set({ "n", "x" }, "<Down>", "g<Down>", map_opts)
  vim.keymap.set({ "n", "x" }, "<Up>", "g<Up>", map_opts)
end

local protect_group = vim.api.nvim_create_augroup("BlueProtectState", { clear = true })
vim.api.nvim_create_autocmd({ "BufReadPost", "BufNewFile" }, {
  group = protect_group,
  callback = function(ev)
    local buf = ev.buf
    local name = vim.api.nvim_buf_get_name(buf)
    if is_protected_path(name) then
      vim.bo[buf].swapfile = false
      vim.bo[buf].modifiable = false
      vim.bo[buf].readonly = true
      vim.b[buf].blue_protected = true
      bind_readonly_return_keys(buf)
      if vim.fs.normalize(vim.fn.fnamemodify(name, ":p")):match("/%.coworkers/tasks/[^/]+/runs/.+") then
        enable_soft_wrap(buf, vim.api.nvim_get_current_win())
      end
    elseif vim.env.BLUE_READONLY == "1" and vim.bo[buf].buftype == "" then
      vim.bo[buf].swapfile = false
      vim.bo[buf].modifiable = false
      vim.bo[buf].readonly = true
      bind_readonly_return_keys(buf)
    end
  end,
})

local ft_ux_group = vim.api.nvim_create_augroup("BlueFiletypeUX", { clear = true })
vim.api.nvim_create_autocmd("FileType", {
  group = ft_ux_group,
  pattern = { "markdown", "text", "log", "diff", "lua", "c", "vim" },
  callback = function(ev)
    local ft = ev.match
    local win = vim.api.nvim_get_current_win()
    if ft == "markdown" or ft == "text" or ft == "log" or ft == "diff" then
      enable_soft_wrap(ev.buf, win)
    end
    if ft == "markdown" and vim.api.nvim_win_is_valid(win) then
      vim.wo[win].conceallevel = 2
      vim.wo[win].concealcursor = "nc"
    end
    if ft == "markdown" or ft == "diff" or ft == "lua" or ft == "c" or ft == "vim" then
      pcall(vim.treesitter.start, ev.buf)
    end
  end,
})

if vim.env.BLUE_READONLY == "1" then
  vim.opt.readonly = true
end

-- Offline-safe optional plugin layer (Stage 2B adds nvim/lua/plugins.lua + lazy-lock.json)
if vim.env.BLUE_NO_PLUGINS ~= "1" then
  local ok_plugins, plugins = pcall(require, "plugins")
  if ok_plugins and type(plugins) == "table" and type(plugins.setup) == "function" then
    pcall(plugins.setup, repo_nvim_dir)
  end
end

-- Optional user-local overrides (~/.config/blue/local.lua)
local local_cfg = vim.fn.stdpath("config") .. "/local.lua"
if vim.uv.fs_stat(local_cfg) then
  pcall(dofile, local_cfg)
end

require("blue").setup({
  repo_dir = repo_dir,
  nvim_dir = repo_nvim_dir,
})
