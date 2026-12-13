-- Optional offline-safe pinned plugin layer for Blueberry (blue-ui Stage 2B).
-- Uses lazy.nvim with an explicit repo lockfile (nvim/lazy-lock.json) and never
-- performs network operations unless invoked via `blue-ui --sync` (BLUE_SYNC=1).

local M = {}

function M.setup(repo_nvim_dir)
  if vim.env.BLUE_NO_PLUGINS == "1" then
    return
  end

  local lazypath = vim.fn.stdpath("data") .. "/lazy/lazy.nvim"
  local is_sync = (vim.env.BLUE_SYNC == "1")

  if not vim.uv.fs_stat(lazypath) then
    if not is_sync then
      return
    end
    vim.fn.mkdir(vim.fn.fnamemodify(lazypath, ":h"), "p")
    local res = vim.system({
      "git",
      "clone",
      "--filter=blob:none",
      "--branch=stable",
      "https://github.com/folke/lazy.nvim.git",
      lazypath,
    }, { text = true }):wait()
    if res.code ~= 0 then
      error("blue-ui --sync: failed to clone lazy.nvim: " .. vim.trim(res.stderr or ""))
    end
  end

  vim.opt.rtp:prepend(lazypath)

  local ok_lazy, lazy = pcall(require, "lazy")
  if not ok_lazy then
    return
  end

  local has_cc = (vim.fn.executable("gcc") == 1 or vim.fn.executable("cc") == 1)
  local use_ascii = (vim.env.BLUE_ASCII == "1")

  local specs = {
    {
      "MeanderingProgrammer/render-markdown.nvim",
      ft = { "markdown" },
      opts = {
        render_modes = { "n", "c", "t" },
        heading = { enabled = true },
        checkbox = { enabled = true },
        sign = { enabled = false },
        pipe_table = {
          preset = "round",
          style = "full",
          cell = "trimmed",
        },
        anti_conceal = { enabled = true },
      },
    },
    {
      "sindrets/diffview.nvim",
      cmd = { "DiffviewOpen", "DiffviewClose", "DiffviewFileHistory" },
      opts = {
        use_icons = false,
        enhanced_diff_hl = true,
      },
    },
    {
      "echasnovski/mini.pick",
      lazy = true,
      config = function()
        require("mini.pick").setup()
      end,
    },
    {
      "nvim-treesitter/nvim-treesitter",
      branch = "main",
      event = "BufReadPost",
      config = function()
        local ok_ts, ts = pcall(require, "nvim-treesitter")
        if ok_ts and type(ts.setup) == "function" then
          pcall(ts.setup, {})
        end
      end,
    },
  }

  lazy.setup(specs, {
    lockfile = repo_nvim_dir .. "/lazy-lock.json",
    install = { missing = is_sync },
    checker = { enabled = false },
    change_detection = { enabled = false },
    rocks = { enabled = false },
    performance = {
      rtp = {
        -- CRITICAL: keep repo_nvim_dir on rtp so require("blue") resolves after lazy.setup
        reset = false,
      },
    },
  })
end

return M
