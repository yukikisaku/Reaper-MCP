"""1つの REAPER を1つの会話（reaper-mcp プロセス）だけが使うためのロック。"""

import json
import os
import subprocess
import sys
import time

import pytest

from reaper_mcp import reaper_client
from reaper_mcp.reaper_client import _claim_session, _pid_alive, _release_session
from reaper_mcp_shared.constants import Connection
from reaper_mcp_shared.error_codes import ErrorCode, ReaperMCPError


@pytest.fixture
def lock(tmp_path, monkeypatch):
    path = tmp_path / "session.lock"
    monkeypatch.setattr(Connection, "SESSION_LOCK_FILE", str(path))
    return path


def _write(path, pid, last_used):
    path.write_text(json.dumps({"pid": pid, "last_used": last_used}))


def _other_live_pid():
    # このテスト中は確実に生きている、自分以外のプロセス
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    return proc


def test_claims_a_free_lock(lock):
    _claim_session()
    data = json.loads(lock.read_text())
    assert data["pid"] == os.getpid()
    assert abs(data["last_used"] - time.time()) < 5


def test_refuses_while_another_live_conversation_holds_it(lock):
    proc = _other_live_pid()
    try:
        _write(lock, proc.pid, time.time() - 10)
        with pytest.raises(ReaperMCPError) as e:
            _claim_session()
        assert e.value.code == ErrorCode.SESSION_BUSY
        assert json.loads(lock.read_text())["pid"] == proc.pid
    finally:
        proc.kill()


def test_takes_over_after_the_idle_limit(lock, monkeypatch):
    monkeypatch.setattr(reaper_client, "_SESSION_IDLE_SECONDS", 180)
    proc = _other_live_pid()
    try:
        _write(lock, proc.pid, time.time() - 200)
        _claim_session()
        assert json.loads(lock.read_text())["pid"] == os.getpid()
    finally:
        proc.kill()


def test_takes_over_when_the_holder_process_is_gone(lock):
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    assert not _pid_alive(proc.pid)
    _write(lock, proc.pid, time.time())
    _claim_session()
    assert json.loads(lock.read_text())["pid"] == os.getpid()


def test_broken_lock_file_does_not_block(lock):
    lock.write_text("")
    _claim_session()
    assert json.loads(lock.read_text())["pid"] == os.getpid()


def test_release_removes_only_its_own_lock(lock):
    proc = _other_live_pid()
    try:
        _write(lock, proc.pid, time.time())
        _release_session()
        assert lock.exists()
        _write(lock, os.getpid(), time.time())
        _release_session()
        assert not lock.exists()
    finally:
        proc.kill()
