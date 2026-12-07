"""`sessionkit service` on Linux: the CLI over sessionplatform's systemd --user backend.

The backend's own tests (reads, render_unit, current()) live in
sessionplatform. These run the kit's CLI and services.py against it. Every
call goes to a fake systemctl (SESSIONKIT_SYSTEMCTL, tests/_fakesystemctl.py),
and unit files live under the scratch HOME's ~/.config/systemd/user: nothing
reads or writes the real user manager.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _fakekit import FakeKit
from _fakesystemctl import FakeSystemctl
from click.testing import CliRunner

from sessionkit import launchd, services, svcmgr
from sessionkit.cli import main

L = "dev.sessionkit."

@pytest.fixture
def kit(tmp_path) -> FakeKit:
    return FakeKit(tmp_path)


@pytest.fixture
def fake(tmp_path, monkeypatch) -> FakeSystemctl:
    f = FakeSystemctl(tmp_path)
    monkeypatch.setenv("SESSIONKIT_SERVICE_MANAGER", "systemd")
    monkeypatch.setenv("SESSIONKIT_SYSTEMCTL", str(f.program))
    return f


def unit_file(kit: FakeKit, label: str, text: str) -> Path:
    return kit.raw(kit.home / ".config" / "systemd" / "user" / f"{label}.service", text)


def run(kit: FakeKit, *args: str):
    return CliRunner().invoke(main, ["service", *args], env={"HOME": str(kit.home)})


DAEMON = """[Unit]
Description=talk

[Service]
ExecStart=/usr/bin/talk --serve
Environment="DC_HOME=/x/alpha" OTHER=1
Restart=on-failure
StandardOutput=append:/tmp/talk.log
StandardError=append:/tmp/talk.err
"""


# --- Picking a backend --------------------------------------------------------


def test_no_manager_exits_3_with_one_line(kit, monkeypatch):
    monkeypatch.setenv("SESSIONKIT_SERVICE_MANAGER", "upstart")
    result = run(kit, "list")
    assert result.exit_code == 3
    assert "give launchd or systemd" in result.output


# --- Reading systemd ---------------------------------------------------------


def test_list_shows_a_running_unit_up_and_a_failed_one_down(kit, fake):
    kit.service("voice", "talk")
    kit.service("mail", "watch")
    unit_file(kit, f"{L}voice.talk", DAEMON)
    unit_file(kit, f"{L}mail.watch", "[Service]\nExecStart=/bin/w\nRestart=always\n")
    fake.unit(f"{L}voice.talk", ActiveState="active", SubState="running", MainPID="4242")
    fake.unit(f"{L}mail.watch", ActiveState="failed", SubState="failed",
              ExecMainCode="1", ExecMainStatus="3")
    result = run(kit, "list")
    assert result.exit_code == 0, result.output
    assert "● talk" in result.output and "up" in result.output
    assert "✕ watch" in result.output and "exited 3" in result.output
    shows = [c for c in fake.calls() if c[1] == "show"]
    assert shows and all(u.startswith(L) for u in shows[0][shows[0].index("--") + 1:])


def test_a_signal_is_negative_and_named_in_the_long_form(kit, fake):
    kit.service("voice", "talk")
    unit_file(kit, f"{L}voice.talk", DAEMON)
    fake.unit(f"{L}voice.talk", ActiveState="failed", ExecMainCode="2", ExecMainStatus="15")
    assert svcmgr.SystemdUser().listed(kit.home) == {f"{L}voice.talk": launchd.Listed(None, -15)}
    result = run(kit, "status", "talk")
    assert "last exit: signal 15 (Terminated)" in result.output
    assert f"unit: {kit.home}/.config/systemd/user/{L}voice.talk.service" in result.output
    assert "log: /tmp/talk.log" in result.output and "log: /tmp/talk.err" in result.output


def test_a_unit_with_no_log_path_names_journalctl(kit, fake):
    kit.service("voice", "talk")
    unit_file(kit, f"{L}voice.talk", "[Service]\nExecStart=/bin/t\nRestart=always\n")
    fake.unit(f"{L}voice.talk", ActiveState="active", SubState="running", MainPID="7")
    result = run(kit, "status", "talk")
    assert f"log: journalctl --user -u {L}voice.talk.service" in result.output
    assert "state: running" not in result.output  # state comes from the row


def test_restart_on_failure_reads_as_switched_off_and_always_as_daemon():
    on_failure = svcmgr.parse_unit(DAEMON)
    assert on_failure["KeepAlive"] == {"SuccessfulExit": False}
    assert services._switched_off(on_failure)
    always = svcmgr.parse_unit("[Service]\nRestart=always\n")
    assert always["KeepAlive"] is True and services._plist_kind(always) == "daemon"
    assert services._plist_kind(svcmgr.parse_unit("[Service]\nRestart=no\n")) == "on-demand"
    assert on_failure["EnvironmentVariables"] == {"DC_HOME": "/x/alpha", "OTHER": "1"}


def test_a_stray_unit_with_no_file_says_unit(kit, fake):
    fake.unit(f"{L}voice.ghost", ActiveState="active", MainPID="9")
    (row,) = services.survey(kit.home).rows
    assert (row.state, row.note) == ("stray", "no unit on disk")


def test_phone_bot_env_comes_from_the_unit(kit, fake):
    unit_file(kit, f"{L}phone.bot.alpha", DAEMON)
    envs, strays = services.phone_bot_envs(kit.home, loaded=[f"{L}phone.bot.beta"])
    assert envs == [{"DC_HOME": "/x/alpha", "OTHER": "1"}]
    assert strays == [f"{L}phone.bot.beta"]


def test_restart_runs_systemctl_user_restart(kit, fake):
    kit.service("voice", "talk")
    unit_file(kit, f"{L}voice.talk", DAEMON)
    fake.unit(f"{L}voice.talk", ActiveState="active", MainPID="5")
    result = run(kit, "restart", "talk")
    assert result.exit_code == 0, result.output
    assert "restarted voice.talk" in result.output
    assert ["--user", "restart", f"{L}voice.talk.service"] in fake.calls()


def test_restart_of_an_unloaded_unit_names_enable_now(kit, fake):
    kit.service("voice", "talk")
    unit_file(kit, f"{L}voice.talk", DAEMON)
    fake.unit(f"{L}voice.talk", UnitFileState="disabled")
    result = run(kit, "restart", "talk")
    assert result.exit_code == 2
    assert f"systemctl --user enable --now {L}voice.talk.service" in result.output
    assert "launchctl" not in result.output


def test_no_user_bus_is_unreachable_exit_3(kit, fake):
    fake.state["nobus"] = True
    fake.save()
    result = run(kit, "list")
    assert result.exit_code == 3
    assert "systemd --user cannot be reached" in result.output
    assert "launchd" not in result.output
