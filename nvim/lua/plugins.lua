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
        ignore = function(buf)
          if not buf or not vim.api.nvim_buf_is_valid(buf) then
            return false
          end
          if vim.api.nvim_buf_get_name(buf):match("^diffview://") then
            return true
          end
          for _, w in ipairs(vim.fn.win_findbuf(buf)) do
            if vim.api.nvim_win_is_valid(w) and vim.wo[w].diff then
              return true
            end
          end
          return false
        end,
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
        hooks = {
          diff_buf_win_enter = function(bufnr, winid)
            if type(_G.BlueApplyDiffWindowOpts) == "function" then
              _G.BlueApplyDiffWindowOpts(winid)
              vim.schedule(function()
                _G.BlueApplyDiffWindowOpts(winid)
              end)
            else
              vim.wo[winid].wrap = true
              vim.wo[winid].linebreak = true
              vim.wo[winid].breakindent = false
              vim.wo[winid].foldenable = false
              vim.wo[winid].conceallevel = 0
              vim.wo[winid].number = true
              vim.wo[winid].relativenumber = false
              vim.wo[winid].signcolumn = "no"
              vim.wo[winid].statuscolumn = ""
            end
            local ok_rm, rm = pcall(require, "render-markdown")
            if ok_rm and type(rm.buf_disable) == "function" then
              pcall(rm.buf_disable, bufnr)
            end
            if bufnr and vim.api.nvim_buf_is_valid(bufnr) then
              local map_opts = { buffer = bufnr, silent = true, nowait = true }
              local function close_dv()
                local ok_sb, sb = pcall(require, "blue.sidebar")
                if ok_sb and type(sb.close_diff_and_return_board) == "function" then
                  sb.close_diff_and_return_board()
                end
              end
              vim.keymap.set("n", "q", close_dv, map_opts)
              vim.keymap.set("n", "<Esc>", close_dv, map_opts)
              vim.keymap.set("n", "g", function()
                local ok_sb, sb = pcall(require, "blue.sidebar")
                if ok_sb and type(sb.pick_diff_scope) == "function" then
                  sb.pick_diff_scope()
                end
              end, map_opts)
              vim.keymap.set("n", "H", function()
                local ok_sb, sb = pcall(require, "blue.sidebar")
                if ok_sb and type(sb.open_diff_for_task) == "function" then
                  sb.open_diff_for_task(nil, "history")
                end
              end, map_opts)
            end
          end,
        },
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
