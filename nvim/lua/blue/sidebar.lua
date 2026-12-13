-- Multi-task sidebar scratch buffer, extmarks, responsive width, and floating Markdown composer.

local coord = require("blue.coord")
local watch = require("blue.watch")

local M = {}

local NS = vim.api.nvim_create_namespace("blue_sidebar")

local ui = {
  root = nil,
  buf = nil,
  win = nil,
  data = nil,
  selected_task = nil,
  attention_only = false,
  closed_expanded = false,
  claims_expanded = false,
  line_map = {},
  cas_status = "OK",
  resize_augroup = nil,
}

local function use_ascii()
  return vim.env.BLUE_ASCII == "1"
end

local function icons()
  if use_ascii() then
    return {
      down = "v",
      right = ">",
      ptr = "*",
      branch = "`-",
      rule = "-",
      ellip = "...",
    }
  end
  return {
    down = "▼",
    right = "▶",
    ptr = "▸",
    branch = "└─",
    rule = "─",
    ellip = "…",
  }
end

local function truncate(text, max_len)
  text = tostring(text or "")
  if max_len <= 0 then
    return ""
  end
  if vim.fn.strdisplaywidth(text) <= max_len then
    return text
  end
  local ellip = icons().ellip
  local el_w = vim.fn.strdisplaywidth(ellip)
  local target = math.max(1, max_len - el_w)
  local out = text
  while #out > 0 and vim.fn.strdisplaywidth(out) > target do
    out = out:sub(1, #out - 1)
  end
  return out .. ellip
end

function M.sidebar_width(total_cols)
  total_cols = total_cols or vim.o.columns
  if total_cols >= 120 then
    return 34
  elseif total_cols >= 90 then
    return 26
  end
  return 20
end

function M.setup_highlights()
  local defs = {
    BlueHeader = { bold = true, fg = "#7aa2f7", ctermfg = 12 },
    BlueSection = { bold = true, fg = "#bb9af7", ctermfg = 13 },
    BlueAttention = { bold = true, fg = "#f7768e", ctermfg = 9 },
    BlueRunning = { bold = true, fg = "#7dcfff", ctermfg = 14 },
    BlueReview = { bold = true, fg = "#e0af68", ctermfg = 11 },
    BlueReady = { fg = "#9ece6a", ctermfg = 10 },
    BlueClosed = { fg = "#737aa2", ctermfg = 8 },
    BlueMuted = { fg = "#737aa2", ctermfg = 8 },
    BlueStale = { bold = true, fg = "#f7768e", ctermfg = 9 },
  }
  for name, spec in pairs(defs) do
    spec.default = true
    vim.api.nvim_set_hl(0, name, spec)
  end
end

local function state_badge(st)
  local low = vim.trim(st or ""):lower()
  if low == "blocked" then
    return "[BLK]", "BlueAttention"
  elseif low == "review" then
    return "[REV]", "BlueReview"
  elseif low == "running" then
    return "[RUN]", "BlueRunning"
  elseif low == "ready" then
    return "[RDY]", "BlueReady"
  elseif low == "done" then
    return "[DON]", "BlueClosed"
  elseif low == "cancelled" then
    return "[CAN]", "BlueClosed"
  end
  return "[???]", "BlueMuted"
end

--- Pure deterministic renderer (also called directly by headless tests).
function M.build_render(data, ui_state, width)
  width = width or M.sidebar_width()
  ui_state = ui_state or {}
  local ic = icons()
  local lines = {}
  local highlights = {}
  local line_map = {}

  local function push(text, hl, meta)
    table.insert(lines, text)
    local lnum = #lines
    if hl then
      table.insert(highlights, { line = lnum - 1, col = 0, end_col = #text, hl = hl })
    end
    if meta then
      line_map[lnum] = meta
    end
    return lnum
  end

  local active_count = #(data.attention or {}) + #(data.active or {})
  local flags = ""
  if coord.is_readonly() then
    flags = flags .. " [RO]"
  end
  if ui_state.attention_only then
    flags = flags .. " [ATTN]"
  end
  push(truncate(string.format(" Blue (%d active)%s", active_count, flags), width), "BlueHeader")
  push(" " .. string.rep(ic.rule, math.max(8, width - 2)), "BlueMuted")

  local function push_task(t, show_detail)
    local badge, badge_hl = state_badge(t.state)
    local is_sel = (ui_state.selected_task == t.task)
    local prefix = is_sel and (" " .. ic.ptr .. " ") or "   "
    local avail = math.max(6, width - vim.fn.strdisplaywidth(prefix) - #badge - 1)
    local label = truncate(t.task, avail)
    local text = prefix .. badge .. " " .. label
    local lnum = push(text, nil, { kind = "task", task = t })
    local b_start = #prefix
    table.insert(highlights, { line = lnum - 1, col = b_start, end_col = b_start + #badge, hl = badge_hl })
    if show_detail then
      local detail = vim.trim(t.blocked or "")
      if detail == "" and t.attention_reasons and #t.attention_reasons > 0 then
        detail = table.concat(t.attention_reasons, ", ")
      end
      if detail ~= "" then
        local d_prefix = "       " .. ic.branch .. " "
        local d_avail = math.max(6, width - vim.fn.strdisplaywidth(d_prefix))
        push(d_prefix .. truncate(detail, d_avail), "BlueMuted", { kind = "task", task = t })
      end
    end
  end

  -- ATTENTION
  local attn = data.attention or {}
  push(truncate(string.format(" %s ATTENTION (%d)", ic.down, #attn), width), "BlueAttention")
  if #attn == 0 then
    push("   (none)", "BlueMuted")
  else
    for _, t in ipairs(attn) do
      push_task(t, true)
    end
  end

  -- ACTIVE
  if not ui_state.attention_only then
    local act = data.active or {}
    push(truncate(string.format(" %s ACTIVE (%d)", ic.down, #act), width), "BlueSection")
    if #act == 0 then
      push("   (none)", "BlueMuted")
    else
      for _, t in ipairs(act) do
        push_task(t, false)
      end
    end
  end

  -- CLOSED (collapsible)
  if not ui_state.attention_only then
    local closed = data.closed or {}
    local c_ic = ui_state.closed_expanded and ic.down or ic.right
    local c_hint = ui_state.closed_expanded and "" or " [c]"
    push(truncate(string.format(" %s CLOSED (%d)%s", c_ic, #closed, c_hint), width), "BlueClosed", { kind = "toggle_closed" })
    if ui_state.closed_expanded then
      for _, t in ipairs(closed) do
        push_task(t, false)
      end
    end
  end

  -- CLAIMS (collapsible)
  local claims = data.claims or {}
  local cl_ic = ui_state.claims_expanded and ic.down or ic.right
  local cl_hint = ui_state.claims_expanded and "" or " [C]"
  push(truncate(string.format(" %s CLAIMS (%d)%s", cl_ic, #claims, cl_hint), width), "BlueSection", { kind = "toggle_claims" })
  if ui_state.claims_expanded then
    if #claims == 0 then
      push("   (none)", "BlueMuted")
    else
      for _, c in ipairs(claims) do
        local is_stale = c.stale_hints and #c.stale_hints > 0
        local tag = is_stale and "[STALE?] " or ""
        local res_str = table.concat(c.resources or {}, ",")
        local text = "   " .. truncate(tag .. c.task .. " " .. res_str, math.max(6, width - 3))
        push(text, is_stale and "BlueStale" or "BlueMuted", { kind = "claim", claim = c })
      end
    end
  end

  -- Footer
  push(" " .. string.rep(ic.rule, math.max(8, width - 2)), "BlueMuted")
  push(truncate(" <CR> state   s stage/README", width), "BlueMuted")
  push(truncate(" d diff  l log  p copy prompt", width), "BlueMuted")
  push(truncate(" h/D/S act  a attn  r ref  q", width), "BlueMuted")

  return { lines = lines, highlights = highlights, line_map = line_map }
end

function M.get_state()
  return ui
end

function M.get_selected_task()
  if not ui.data then
    return nil
  end
  for _, t in ipairs(ui.data.all_tasks or {}) do
    if t.task == ui.selected_task then
      return t
    end
  end
  if ui.data.attention and ui.data.attention[1] then
    return ui.data.attention[1]
  end
  if ui.data.active and ui.data.active[1] then
    return ui.data.active[1]
  end
  if ui.data.closed and ui.data.closed[1] then
    return ui.data.closed[1]
  end
  return nil
end

local function item_under_cursor()
  if not ui.win or not vim.api.nvim_win_is_valid(ui.win) then
    return nil
  end
  local lnum = vim.api.nvim_win_get_cursor(ui.win)[1]
  return ui.line_map[lnum]
end

local function ensure_right_win()
  local wins = vim.api.nvim_tabpage_list_wins(0)
  for _, w in ipairs(wins) do
    if w ~= ui.win and vim.api.nvim_win_is_valid(w) then
      local cfg = vim.api.nvim_win_get_config(w)
      if cfg.relative == "" then
        return w
      end
    end
  end
  vim.api.nvim_set_current_win(ui.win)
  vim.cmd("rightbelow vsplit")
  return vim.api.nvim_get_current_win()
end

local function open_in_right_pane(filepath, tail_log)
  if not filepath or not vim.uv.fs_stat(filepath) then
    vim.notify("blue: file not found: " .. tostring(filepath), vim.log.levels.WARN)
    return
  end
  local rwin = ensure_right_win()
  vim.api.nvim_set_current_win(rwin)
  vim.cmd("edit " .. vim.fn.fnameescape(filepath))
  if tail_log then
    local buf = vim.api.nvim_get_current_buf()
    watch.attach_log_tail(buf, rwin)
    local last = vim.api.nvim_buf_line_count(buf)
    pcall(vim.api.nvim_win_set_cursor, rwin, { last, 0 })
  end
end

function M.open_composer(opts)
  if coord.is_readonly() then
    vim.notify("blue-ui is in --readonly mode", vim.log.levels.WARN)
    return
  end
  local title = opts.title or "Blue Entry"
  local buf = vim.api.nvim_create_buf(false, true)
  vim.bo[buf].buftype = "nofile"
  vim.bo[buf].bufhidden = "wipe"
  vim.bo[buf].filetype = "markdown"
  vim.bo[buf].swapfile = false
  if opts.prefill and opts.prefill ~= "" then
    vim.api.nvim_buf_set_lines(buf, 0, -1, false, vim.split(opts.prefill, "\n", { plain = true }))
  end

  local width = math.min(72, math.max(40, vim.o.columns - 8))
  local height = 6
  local row = math.max(1, math.floor((vim.o.lines - height) / 2) - 1)
  local col = math.max(1, math.floor((vim.o.columns - width) / 2))

  local win = vim.api.nvim_open_win(buf, true, {
    relative = "editor",
    width = width,
    height = height,
    row = row,
    col = col,
    style = "minimal",
    border = "rounded",
    title = " " .. title .. " ",
    title_pos = "left",
    footer = " <C-s> submit · q/<Esc> cancel · 0/1024 ",
    footer_pos = "right",
  })
  vim.wo[win].wrap = true
  vim.wo[win].linebreak = true

  local function update_counter()
    if not vim.api.nvim_win_is_valid(win) or not vim.api.nvim_buf_is_valid(buf) then
      return
    end
    local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
    local joined = coord.normalize_entry_text(lines)
    local count = joined and #joined or 0
    local warn = count > 1024 and " [OVER LIMIT]" or ""
    pcall(vim.api.nvim_win_set_config, win, {
      footer = string.format(" <C-s> submit · q/<Esc> cancel · %d/1024%s ", count, warn),
      footer_pos = "right",
    })
  end

  vim.api.nvim_create_autocmd({ "TextChanged", "TextChangedI" }, {
    buffer = buf,
    callback = update_counter,
  })
  update_counter()

  local function close_float()
    if vim.api.nvim_win_is_valid(win) then
      vim.api.nvim_win_close(win, true)
    end
  end

  local function submit()
    local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
    local text, err = coord.normalize_entry_text(lines)
    if err then
      vim.notify("blue: " .. err, vim.log.levels.ERROR)
      return
    end
    close_float()
    if opts.on_submit then
      opts.on_submit(text)
    end
  end

  vim.keymap.set({ "n", "i" }, "<C-s>", submit, { buffer = buf, silent = true })
  vim.keymap.set("n", "q", close_float, { buffer = buf, silent = true })
  vim.keymap.set("n", "<Esc>", close_float, { buffer = buf, silent = true })
  vim.cmd("startinsert!")
end

local function handle_mutation_result(res, success_msg)
  if res.ok then
    ui.cas_status = "OK"
    vim.notify("blue: " .. success_msg, vim.log.levels.INFO)
    M.refresh()
  elseif res.exit_code == 3 then
    ui.cas_status = "STALE"
    vim.notify("blue: CAS conflict / guard (exit 3): " .. res.error .. " — refreshing board", vim.log.levels.WARN)
    M.refresh()
  elseif res.exit_code == 4 then
    ui.cas_status = "BUSY"
    vim.notify("blue: coordination lock busy (exit 4); retry in a moment", vim.log.levels.WARN)
  else
    vim.notify("blue: " .. res.error, vim.log.levels.ERROR)
  end
end

function M.open_handoff_for_task(task_item, prefill, new_state)
  task_item = task_item or M.get_selected_task()
  if not task_item then
    vim.notify("blue: no task selected", vim.log.levels.WARN)
    return
  end
  local label = new_state and ("Handoff [" .. new_state .. "]: " .. task_item.task) or ("Handoff: " .. task_item.task)
  M.open_composer({
    title = label,
    prefill = prefill or "",
    on_submit = function(msg)
      coord.handoff(ui.root, {
        task = task_item.task,
        expected = task_item.board_revision,
        state = new_state,
        msg = msg,
      }, function(res)
        handle_mutation_result(res, "handoff recorded on " .. task_item.task)
      end)
    end,
  })
end

function M.open_decide_for_task(task_item)
  task_item = task_item or M.get_selected_task()
  if not task_item then
    vim.notify("blue: no task selected", vim.log.levels.WARN)
    return
  end
  M.open_composer({
    title = "Decide: " .. task_item.task,
    on_submit = function(msg)
      coord.decide(ui.root, {
        task = task_item.task,
        expected = task_item.board_revision,
        msg = msg,
      }, function(res)
        handle_mutation_result(res, "decision recorded on " .. task_item.task)
      end)
    end,
  })
end

function M.open_diff_for_task(task_item)
  task_item = task_item or M.get_selected_task()
  local ws = coord.resolve_workspace(ui.root, task_item and task_item.workspace or "")
  if ws.warning then
    vim.notify("blue: " .. ws.warning, vim.log.levels.WARN)
  end
  local ok_dv = pcall(require, "diffview")
  if ok_dv then
    vim.cmd("DiffviewOpen -C=" .. vim.fn.fnameescape(ws.path))
  else
    local rwin = ensure_right_win()
    vim.api.nvim_set_current_win(rwin)
    vim.cmd("enew | terminal git -C " .. vim.fn.shellescape(ws.path) .. " diff --color=always")
  end
end

local function find_latest_run_file(root, task_id)
  local runs_dir = root .. "/.coworkers/tasks/" .. task_id .. "/runs"
  if not vim.uv.fs_stat(runs_dir) then
    return nil
  end
  local newest_path, newest_mtime = nil, -1
  local function walk(dir)
    local h = vim.uv.fs_scandir(dir)
    if not h then
      return
    end
    while true do
      local name, ftype = vim.uv.fs_scandir_next(h)
      if not name then
        break
      end
      local full = dir .. "/" .. name
      local st = vim.uv.fs_stat(full)
      if st then
        if st.type == "directory" or ftype == "directory" then
          walk(full)
        elseif st.type == "file" then
          local mt = st.mtime and st.mtime.sec or 0
          if mt > newest_mtime then
            newest_mtime = mt
            newest_path = full
          end
        end
      end
    end
  end
  walk(runs_dir)
  return newest_path
end

function M.render()
  if not ui.buf or not vim.api.nvim_buf_is_valid(ui.buf) or not ui.data then
    return
  end
  local width = (ui.win and vim.api.nvim_win_is_valid(ui.win)) and vim.api.nvim_win_get_width(ui.win) or M.sidebar_width()
  local rendered = M.build_render(ui.data, ui, width)
  ui.line_map = rendered.line_map

  vim.bo[ui.buf].modifiable = true
  vim.api.nvim_buf_set_lines(ui.buf, 0, -1, false, rendered.lines)
  vim.bo[ui.buf].modifiable = false

  vim.api.nvim_buf_clear_namespace(ui.buf, NS, 0, -1)
  for _, h in ipairs(rendered.highlights) do
    pcall(vim.api.nvim_buf_set_extmark, ui.buf, NS, h.line, h.col, {
      end_col = h.end_col,
      hl_group = h.hl,
    })
  end
end

function M.refresh(cb)
  if not ui.root then
    return
  end
  coord.fetch_status(ui.root, function(parsed, err)
    if err then
      vim.notify("blue: " .. err, vim.log.levels.ERROR)
      if cb then
        cb(false)
      end
      return
    end
    ui.data = parsed
    if not ui.selected_task then
      local first = M.get_selected_task()
      ui.selected_task = first and first.task or nil
    end
    M.render()
    if cb then
      cb(true)
    end
  end)
end

local function bind_keymaps(buf)
  local opts = { buffer = buf, silent = true, nowait = true }

  vim.keymap.set("n", "<CR>", function()
    local item = item_under_cursor()
    if not item then
      return
    end
    if item.kind == "toggle_closed" then
      ui.closed_expanded = not ui.closed_expanded
      M.render()
      return
    elseif item.kind == "toggle_claims" then
      ui.claims_expanded = not ui.claims_expanded
      M.render()
      return
    elseif item.kind == "task" then
      ui.selected_task = item.task.task
      M.render()
      open_in_right_pane(ui.root .. "/.coworkers/tasks/" .. item.task.task .. "/state.md", false)
    end
  end, opts)

  vim.keymap.set("n", "s", function()
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    if not t then
      return
    end
    ui.selected_task = t.task
    M.render()
    local stage = vim.trim((t.stage or ""):gsub("`", ""))
    local stage_path = ui.root .. "/.coworkers/tasks/" .. t.task .. "/stages/" .. stage .. ".md"
    if stage ~= "" and stage:lower() ~= "single_stage" and vim.uv.fs_stat(stage_path) then
      open_in_right_pane(stage_path, false)
    else
      open_in_right_pane(ui.root .. "/.coworkers/tasks/" .. t.task .. "/README.md", false)
    end
  end, opts)

  vim.keymap.set("n", "d", function()
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    if t then
      ui.selected_task = t.task
      M.render()
    end
    M.open_diff_for_task(t)
  end, opts)

  vim.keymap.set("n", "l", function()
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    if not t then
      return
    end
    local latest = find_latest_run_file(ui.root, t.task)
    if not latest then
      vim.notify("blue: no runs/ files found for " .. t.task, vim.log.levels.INFO)
      return
    end
    open_in_right_pane(latest, true)
  end, opts)

  vim.keymap.set("n", "p", function()
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    if not t then
      return
    end
    local prompt = coord.build_pickup_prompt(t)
    pcall(vim.fn.setreg, "+", prompt)
    pcall(vim.fn.setreg, '"', prompt)
    vim.notify("blue: copied pickup prompt for " .. t.task, vim.log.levels.INFO)
  end, opts)

  vim.keymap.set("n", "h", function()
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    M.open_handoff_for_task(t)
  end, opts)

  vim.keymap.set("n", "D", function()
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    M.open_decide_for_task(t)
  end, opts)

  vim.keymap.set("n", "S", function()
    if coord.is_readonly() then
      vim.notify("blue-ui is in --readonly mode", vim.log.levels.WARN)
      return
    end
    local item = item_under_cursor()
    local t = (item and item.kind == "task") and item.task or M.get_selected_task()
    if not t then
      return
    end
    vim.ui.select({ "ready", "running", "blocked", "review" }, {
      prompt = "Move " .. t.task .. " to state:",
    }, function(choice)
      if choice then
        M.open_handoff_for_task(t, "", choice)
      end
    end)
  end, opts)

  vim.keymap.set("n", "x", function()
    if coord.is_readonly() then
      vim.notify("blue-ui is in --readonly mode", vim.log.levels.WARN)
      return
    end
    local item = item_under_cursor()
    if not item or item.kind ~= "claim" then
      vim.notify("blue: move cursor onto a claim row under CLAIMS to release", vim.log.levels.INFO)
      return
    end
    local c = item.claim
    local prompt = string.format(
      "Confirm job is stopped and release claim %s?\nTask: %s | Session: %s\nResources: %s | Job: %s",
      (c.claim or ""):sub(1, 8), c.task, c.session, table.concat(c.resources or {}, ", "), c.job or "-"
    )
    local choice = vim.fn.confirm(prompt, "&Cancel\n&Release", 1)
    if choice == 2 then
      coord.release_claim(ui.root, c, function(res)
        handle_mutation_result(res, "released claim " .. (c.claim or ""):sub(1, 8))
      end)
    end
  end, opts)

  vim.keymap.set("n", "a", function()
    ui.attention_only = not ui.attention_only
    M.render()
  end, opts)

  vim.keymap.set("n", "c", function()
    ui.closed_expanded = not ui.closed_expanded
    M.render()
  end, opts)

  vim.keymap.set("n", "C", function()
    ui.claims_expanded = not ui.claims_expanded
    M.render()
  end, opts)

  vim.keymap.set("n", "r", function()
    M.refresh()
  end, opts)

  vim.keymap.set("n", "q", function()
    M.close()
  end, opts)
end

function M.open(root, initial_task)
  M.setup_highlights()
  ui.root = root
  if initial_task and initial_task ~= "" then
    ui.selected_task = initial_task
  end

  if ui.win and vim.api.nvim_win_is_valid(ui.win) then
    vim.api.nvim_set_current_win(ui.win)
    M.refresh()
    return
  end

  if not ui.buf or not vim.api.nvim_buf_is_valid(ui.buf) then
    ui.buf = vim.api.nvim_create_buf(false, true)
    vim.bo[ui.buf].buftype = "nofile"
    vim.bo[ui.buf].bufhidden = "hide"
    vim.bo[ui.buf].swapfile = false
    vim.bo[ui.buf].filetype = "blue_sidebar"
    vim.bo[ui.buf].modifiable = false
    bind_keymaps(ui.buf)
  end

  vim.cmd("topleft vsplit")
  ui.win = vim.api.nvim_get_current_win()
  vim.api.nvim_win_set_buf(ui.win, ui.buf)
  vim.api.nvim_win_set_width(ui.win, M.sidebar_width())
  vim.wo[ui.win].winfixwidth = true
  vim.wo[ui.win].number = false
  vim.wo[ui.win].relativenumber = false
  vim.wo[ui.win].signcolumn = "no"
  vim.wo[ui.win].wrap = false
  vim.wo[ui.win].cursorline = true

  ui.resize_augroup = vim.api.nvim_create_augroup("BlueSidebarResize", { clear = true })
  vim.api.nvim_create_autocmd("VimResized", {
    group = ui.resize_augroup,
    callback = function()
      if ui.win and vim.api.nvim_win_is_valid(ui.win) then
        vim.api.nvim_win_set_width(ui.win, M.sidebar_width())
        M.render()
      end
    end,
  })

  watch.start(root, function()
    M.refresh()
  end)
  M.refresh()
end

function M.close()
  watch.stop()
  if ui.resize_augroup then
    pcall(vim.api.nvim_del_augroup_by_id, ui.resize_augroup)
    ui.resize_augroup = nil
  end
  if vim.env.BLUE_STANDALONE == "1" then
    pcall(vim.cmd, "qa")
    return
  end
  if ui.win and vim.api.nvim_win_is_valid(ui.win) then
    pcall(vim.api.nvim_win_close, ui.win, true)
  end
  ui.win = nil
end

function M.focus()
  if ui.win and vim.api.nvim_win_is_valid(ui.win) then
    vim.api.nvim_set_current_win(ui.win)
  end
end

return M
