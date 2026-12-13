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

local colorterm = (vim.env.COLORTERM or ""):lower()
if colorterm == "truecolor" or colorterm == "24bit" then
  vim.opt.termguicolors = true
end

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

local protect_group = vim.api.nvim_create_augroup("BlueProtectState", { clear = true })
vim.api.nvim_create_autocmd({ "BufReadPost", "BufNewFile" }, {
  group = protect_group,
  callback = function(ev)
    local buf = ev.buf
    local name = vim.api.nvim_buf_get_name(buf)
    if is_protected_path(name) then
      vim.bo[buf].modifiable = false
      vim.bo[buf].readonly = true
      vim.b[buf].blue_protected = true
    elseif vim.env.BLUE_READONLY == "1" and vim.bo[buf].buftype == "" then
      vim.bo[buf].modifiable = false
      vim.bo[buf].readonly = true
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
