-- Main entry module for Blueberry's isolated Neovim cockpit (blue-ui).

local coord = require("blue.coord")
local sidebar = require("blue.sidebar")

local M = {}

local config = {
  repo_dir = nil,
  nvim_dir = nil,
  root = nil,
}

local function active_workspace_dir()
  local root = config.root or coord.resolve_root()
  local t = sidebar.get_selected_task()
  local ws = coord.resolve_workspace(root, t and t.workspace or "")
  return ws.path
end

function M.statusline()
  local st = sidebar.get_state()
  local t = sidebar.get_selected_task()
  local task_str = t and (t.task .. " (rev: " .. (t.board_revision or ""):sub(1, 8) .. ")") or "no task"
  local ro = coord.is_readonly() and " [RO]" or ""
  local wrap_tag = vim.wo.wrap and " [WRAP]" or ""
  return string.format(
    " Blue%s%s | %s | CAS: %s | Tab: pane | ?: help | q: close %%=%%l:%%c / %%L ",
    ro,
    wrap_tag,
    task_str,
    st.cas_status or "OK"
  )
end

function M.quote_visual_to_handoff()
  local start_line = vim.fn.line("'<")
  local end_line = vim.fn.line("'>")
  if start_line > end_line then
    start_line, end_line = end_line, start_line
  end
  local bufname = vim.api.nvim_buf_get_name(0)
  if not bufname or bufname == "" then
    vim.notify("blue: current buffer has no file path", vim.log.levels.WARN)
    return
  end
  local ws_dir = active_workspace_dir()
  local norm_file = vim.fs.normalize(vim.fn.fnamemodify(bufname, ":p"))
  local rel = norm_file
  if norm_file:sub(1, #ws_dir + 1) == ws_dir .. "/" then
    rel = norm_file:sub(#ws_dir + 2)
  end
  local range = start_line == end_line and ("L" .. start_line) or ("L" .. start_line .. "-L" .. end_line)
  sidebar.open_handoff_for_task(nil, string.format("%s:%s — ", rel, range))
end

function M.pick_files()
  local cwd = active_workspace_dir()
  local ok_mini, mini_pick = pcall(require, "mini.pick")
  if ok_mini then
    mini_pick.builtin.files(nil, { source = { cwd = cwd } })
    return
  end
  local ok_fzf, fzf = pcall(require, "fzf-lua")
  if ok_fzf then
    fzf.files({ cwd = cwd })
    return
  end
  local res = vim.system({ "git", "-C", cwd, "ls-files" }, { text = true }):wait()
  if res.code ~= 0 then
    vim.notify("blue: git ls-files failed in " .. cwd, vim.log.levels.WARN)
    return
  end
  local files = vim.split(vim.trim(res.stdout or ""), "\n", { plain = true, trimempty = true })
  vim.ui.select(files, { prompt = "Files (" .. vim.fn.fnamemodify(cwd, ":t") .. "):" }, function(choice)
    if choice then
      vim.cmd("edit " .. vim.fn.fnameescape(cwd .. "/" .. choice))
    end
  end)
end

function M.grep_files()
  local cwd = active_workspace_dir()
  local ok_mini, mini_pick = pcall(require, "mini.pick")
  if ok_mini then
    mini_pick.builtin.grep_live(nil, { source = { cwd = cwd } })
    return
  end
  local ok_fzf, fzf = pcall(require, "fzf-lua")
  if ok_fzf then
    fzf.live_grep({ cwd = cwd })
    return
  end
  vim.ui.input({ prompt = "git grep: " }, function(query)
    if not query or vim.trim(query) == "" then
      return
    end
    local res = vim.system({ "git", "-C", cwd, "grep", "-n", "--no-color", query }, { text = true }):wait()
    local lines = vim.split(vim.trim(res.stdout or ""), "\n", { plain = true, trimempty = true })
    if #lines == 0 then
      vim.notify("blue: no matches for '" .. query .. "'", vim.log.levels.INFO)
      return
    end
    local qf = {}
    for _, line in ipairs(lines) do
      local f, lnum, text = line:match("^([^:]+):(%d+):(.*)$")
      if f and lnum then
        table.insert(qf, { filename = cwd .. "/" .. f, lnum = tonumber(lnum), text = text })
      end
    end
    vim.fn.setqflist(qf, "r")
    vim.cmd("copen")
  end)
end

function M.setup(opts)
  opts = opts or {}
  config.repo_dir = opts.repo_dir or vim.env.BLUE_REPO_DIR
  config.nvim_dir = opts.nvim_dir
  coord.configure({ repo_dir = config.repo_dir })

  vim.opt.statusline = "%!v:lua.require('blue').statusline()"

  vim.api.nvim_create_user_command("BlueOpen", function(cmd_opts)
    local root = coord.resolve_root(cmd_opts.args ~= "" and cmd_opts.args or nil)
    config.root = root
    sidebar.open(root, vim.env.BLUE_INITIAL_TASK)
  end, { nargs = "?", complete = "dir" })

  vim.api.nvim_create_user_command("BlueClose", function()
    sidebar.close()
  end, {})

  vim.api.nvim_create_user_command("BlueRefresh", function()
    sidebar.refresh()
  end, {})

  vim.api.nvim_create_user_command("BlueSync", function()
    local ok_lazy = pcall(require, "lazy")
    if ok_lazy then
      vim.cmd("Lazy! restore")
    else
      vim.notify("blue: plugin layer not installed; pure-Lua core mode active", vim.log.levels.INFO)
    end
  end, {})

  vim.keymap.set("v", "<leader>h", function()
    vim.cmd("normal! \27")
    M.quote_visual_to_handoff()
  end, { silent = true, desc = "Blue: Quote lines to Handoff" })

  vim.keymap.set("n", "<leader>ff", M.pick_files, { silent = true, desc = "Blue: Find files" })
  vim.keymap.set("n", "<leader>fg", M.grep_files, { silent = true, desc = "Blue: git grep" })
  vim.keymap.set("n", "<leader>b", sidebar.focus, { silent = true, desc = "Blue: Focus sidebar" })
  vim.keymap.set("n", "<Tab>", sidebar.toggle_focus, { silent = true, desc = "Blue: Toggle sidebar/right pane" })
  vim.keymap.set("n", "<C-q>", sidebar.quit_all, { silent = true, desc = "Blue: Quit cockpit" })
  vim.keymap.set("n", "<leader>w", function()
    local next_wrap = not vim.wo.wrap
    vim.wo.wrap = next_wrap
    if next_wrap then
      vim.wo.linebreak = true
      vim.wo.breakindent = true
    end
    vim.notify("blue: " .. (next_wrap and "[WRAP ON]" or "[WRAP OFF]"), vim.log.levels.INFO)
  end, { silent = true, desc = "Blue: Toggle line wrap" })
  vim.keymap.set("n", "<leader>?", sidebar.open_help, { silent = true, desc = "Blue: Open help cheatsheet" })
end

return M
