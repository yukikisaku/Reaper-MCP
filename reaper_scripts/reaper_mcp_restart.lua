-- REAPER MCP サーバーを立ち上げ直す。
-- 止まったサーバーも、動いているサーバーも、この REAPER で新しく起動したサーバーに置き換わる。
-- IPC フォルダーは、この REAPER で前回サーバーが使ったもの（reaper_mcp_server.lua が記録）を使う。

-- 2回目以降に実行されたとき、確認ダイアログ（REAPER が止まる）を出さずに
-- 前回のサーバーを止めて起動し直す（1: 再実行で終了、2: 終了後に起動し直す）
if reaper.set_action_options then reaper.set_action_options(1 | 2) end

local _, script_path = reaper.get_action_context()
local dir = script_path:match("^(.*)[\\/][^\\/]+$")

local instance = reaper.GetExtState("reaper_mcp", "instance")
local ipc_dir = reaper.GetExtState("reaper_mcp", "ipc_dir")
_G.REAPER_MCP_INSTANCE = (instance ~= "") and instance or nil
_G.REAPER_MCP_IPC_DIR = (ipc_dir ~= "") and ipc_dir or nil
_G.REAPER_MCP_TAKEOVER = true

dofile(dir .. package.config:sub(1, 1) .. "reaper_mcp_server.lua")
