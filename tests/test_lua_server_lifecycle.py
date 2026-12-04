"""サーバーの待ち受けが止まらないこと、1つの IPC フォルダーを1つのサーバーだけが使うこと。

reaper_mcp_server.lua 全体を、記録用の reaper スタブの上で実際に動かして確かめる。
"""

import os
import time
from pathlib import Path

import pytest

lupa = pytest.importorskip("lupa")

SCRIPTS = Path(__file__).resolve().parent.parent / "reaper_scripts"
SERVER = SCRIPTS / "reaper_mcp_server.lua"

STUB = r"""
deferred = {}
console = {}
atexit_fns = {}
extstate = {}
clock = 1000
local reaper_fns = {
  defer = function(fn) deferred[#deferred+1] = fn end,
  atexit = function(fn) atexit_fns[#atexit_fns+1] = fn end,
  ShowConsoleMsg = function(m) console[#console+1] = m end,
  time_precise = function() return clock end,
  SetExtState = function(s, k, v) extstate[s .. "/" .. k] = v end,
  GetExtState = function(s, k) return extstate[s .. "/" .. k] or "" end,
  RecursiveCreateDirectory = function() return 1 end,
  AddRemoveReaScript = function() return 1 end,
}
reaper = setmetatable(reaper_fns, {
  __index = function() return function() return 0 end end,
})
function run_deferred()
  local fns = deferred
  deferred = {}
  for _, fn in ipairs(fns) do fn() end
  return #deferred
end
"""


def _server(ipc_dir: Path, takeover: bool = False):
    runtime = lupa.LuaRuntime()
    runtime.execute(STUB)
    g = runtime.globals()
    g.REAPER_MCP_IPC_DIR = str(ipc_dir)
    g.REAPER_MCP_TAKEOVER = takeover
    runtime.execute(SERVER.read_text(encoding="utf-8"))
    return runtime


def _tick(runtime, n: int = 1) -> int:
    pending = 0
    for _ in range(n):
        pending = runtime.eval("run_deferred()")
    return pending


def _console(runtime) -> str:
    return "".join(runtime.eval("console").values())


def _lock_token(ipc_dir: Path) -> str:
    return (ipc_dir / "server.lock").read_text().split()[1]


def test_loop_keeps_running_after_an_error_outside_a_command(tmp_path):
    rt = _server(tmp_path)
    rt.execute("os.remove = function() error('boom') end")
    (tmp_path / "command.json").write_text('{"command":"transport_play","id":"x"}')
    assert _tick(rt, 3) == 1
    assert "main loop error (still running)" in _console(rt)


def test_second_server_waits_while_the_first_is_alive(tmp_path):
    first = _server(tmp_path)
    owner = _lock_token(tmp_path)
    second = _server(tmp_path)
    assert "waiting until it stops" in _console(second)
    (tmp_path / "command.json").write_text('{"command":"no_such","id":"x"}')
    _tick(second, 2)
    assert (tmp_path / "command.json").exists()  # 待機中は命令を取らない
    assert _lock_token(tmp_path) == owner
    _tick(first)
    assert not (tmp_path / "command.json").exists()


def test_standby_server_takes_over_once_the_lock_goes_stale(tmp_path):
    _server(tmp_path)
    second = _server(tmp_path)
    old = int(time.time()) - 60
    (tmp_path / "server.lock").write_text(f"{old} dead-token")
    second.execute("os.time = (function(t) return function() return t() + 2 end end)(os.time)")
    _tick(second)
    assert "taking over" in _console(second)
    assert _lock_token(tmp_path) != "dead-token"


def test_restart_takes_over_and_the_old_server_stops(tmp_path):
    first = _server(tmp_path)
    second = _server(tmp_path, takeover=True)
    assert "Server restarted" in _console(second)
    first.execute("os.time = (function(t) return function() return t() + 2 end end)(os.time)")
    assert _tick(first) == 0
    assert "took over" in _console(first)
    assert _tick(second) == 1


def test_exit_releases_only_its_own_lock(tmp_path):
    first = _server(tmp_path)
    second = _server(tmp_path)  # 待機中
    for fn in second.eval("atexit_fns").values():
        fn()
    assert (tmp_path / "server.lock").exists()
    for fn in first.eval("atexit_fns").values():
        fn()
    assert not (tmp_path / "server.lock").exists()


def test_lock_starts_with_a_timestamp_for_the_python_client(tmp_path):
    _server(tmp_path)
    ts = int((tmp_path / "server.lock").read_text().split()[0])
    assert abs(ts - time.time()) < 5
    assert os.path.getmtime(tmp_path / "server.lock") > time.time() - 5


def test_standby_does_not_take_over_on_a_half_written_lock(tmp_path):
    # 持ち主が lock を書き直す途中（中身が空）に読んでも、持ち主を奪わない
    _server(tmp_path)
    second = _server(tmp_path)
    (tmp_path / "server.lock").write_text("")
    second.execute("os.time = (function(t) return function() return t() + 2 end end)(os.time)")
    _tick(second)
    assert "taking over" not in _console(second)
    # 空のまま古くなったら引き継ぐ
    second.execute("os.time = (function(t) return function() return t() + 60 end end)(os.time)")
    _tick(second)
    assert "taking over" in _console(second)
