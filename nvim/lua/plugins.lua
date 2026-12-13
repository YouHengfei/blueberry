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
      opts = function()
        local actions = require("diffview.actions")
        local function close_dv()
          local ok_sb, sb = pcall(require, "blue.sidebar")
          if ok_sb and type(sb.close_diff_and_return_board) == "function" then
            sb.close_diff_and_return_board()
          end
        end
        local function open_and_focus_diff()
          local fp_win = vim.api.nvim_get_current_win()
          local fp_buf = vim.api.nvim_win_get_buf(fp_win)
          local count_before = vim.api.nvim_buf_line_count(fp_buf)
          actions.select_entry()
          vim.schedule(function()
            if not vim.api.nvim_buf_is_valid(fp_buf) then
              return
            end
            -- If line count changed, user toggled a folder fold; stay in file panel.
            if vim.api.nvim_buf_line_count(fp_buf) ~= count_before then
              return
            end
            local diff_wins = {}
            for _, w in ipairs(vim.api.nvim_tabpage_list_wins(0)) do
              if w ~= fp_win and vim.api.nvim_win_is_valid(w) and vim.wo[w].diff then
                table.insert(diff_wins, w)
              end
            end
            -- Focus right-most diff pane (working tree / newer rev)
            if #diff_wins > 0 then
              vim.api.nvim_set_current_win(diff_wins[#diff_wins])
            end
          end)
        end
        return {
          use_icons = false,
          enhanced_diff_hl = true,
          signs = {
            fold_closed = use_ascii and "> " or "▶ ",
            fold_open = use_ascii and "v " or "▼ ",
            done = use_ascii and "v" or "✓",
          },
          keymaps = {
            view = {
              { "n", "<Tab>", actions.focus_files, { desc = "Focus Diffview file panel" } },
              { "n", "<Esc>", actions.focus_files, { desc = "Return to Diffview file panel" } },
              { "n", "q", close_dv, { desc = "Close Diffview and return to Board" } },
            },
            file_panel = {
              { "n", "<CR>", open_and_focus_diff, { desc = "Open diff and focus code pane (or toggle folder)" } },
              { "n", "<2-LeftMouse>", open_and_focus_diff, { desc = "Open diff and focus code pane" } },
              { "n", "<C-u>", function() actions.scroll_view(-0.5) end, { desc = "Scroll diff view up" } },
              { "n", "<C-d>", function() actions.scroll_view(0.5) end, { desc = "Scroll diff view down" } },
              { "n", "<Left>", actions.close_fold, { desc = "Collapse folder" } },
              { "n", "<Right>", actions.open_fold, { desc = "Expand folder" } },
              { "n", "o", actions.toggle_fold, { desc = "Toggle folder fold" } },
              { "n", "za", actions.toggle_fold, { desc = "Toggle folder fold" } },
              { "n", "<Tab>", open_and_focus_diff, { desc = "Focus diff code pane" } },
              { "n", "q", close_dv, { desc = "Close Diffview" } },
              { "n", "<Esc>", close_dv, { desc = "Close Diffview" } },
            },
            file_history_panel = {
              { "n", "<CR>", open_and_focus_diff, { desc = "Open commit diff and focus code pane" } },
              { "n", "<C-u>", function() actions.scroll_view(-0.5) end, { desc = "Scroll diff view up" } },
              { "n", "<C-d>", function() actions.scroll_view(0.5) end, { desc = "Scroll diff view down" } },
              { "n", "o", actions.toggle_fold, { desc = "Toggle commit fold" } },
              { "n", "za", actions.toggle_fold, { desc = "Toggle commit fold" } },
              { "n", "q", close_dv, { desc = "Close history" } },
              { "n", "<Esc>", close_dv, { desc = "Close history" } },
            },
          },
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
                vim.keymap.set("n", "q", function()
                  if vim.wo.diff then
                    close_dv()
                  else
                    local ok_sb, sb = pcall(require, "blue.sidebar")
                    if ok_sb then
                      sb.quit_all()
                    end
                  end
                end, map_opts)
                vim.keymap.set("n", "<Esc>", function()
                  if vim.wo.diff then
                    actions.focus_files()
                  else
                    local ok_sb, sb = pcall(require, "blue.sidebar")
                    if ok_sb then
                      sb.focus()
                    end
                  end
                end, map_opts)
                vim.keymap.set("n", "<Tab>", function()
                  if vim.wo.diff then
                    actions.focus_files()
                  else
                    local ok_sb, sb = pcall(require, "blue.sidebar")
                    if ok_sb then
                      sb.toggle_focus()
                    end
                  end
                end, map_opts)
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
        }
      end,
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
