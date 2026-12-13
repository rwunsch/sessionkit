"""install.sh on Linux: --check, read-only, and the install, one to one with the Mac's.

The fake Linux (a scratch system root, stub tools, calls.log, and a PATH
with no /usr/bin) lives in tests/_fakelinux.py; read its docstring first.
No test here reaches the real systemctl, apt or sudo.

The Linux --check and the install read the same rows, so they cannot
disagree: the rows of a --check are the installer's plan, as on the Mac.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from _fakelinux import APT_LINE, FEDORA, READ_ONLY_UTILS, FakeLinux
from _fakemac import INSTALL_VERB, SOURCE
from _printed import WIDTH, display_width

HEADER = "🩺 Checking this Linux (read-only): nothing is installed"
REPO_URL = "https://github.com/sessionkit/sessionkit"
APT_ROWS = {
    # tool on PATH (or flag), the row's prefix, the Debian/Ubuntu package
    "tmux": ("🪟 tmux:", "tmux"),
    "ffmpeg": ("🎧 ffmpeg:", "ffmpeg"),
    "pactl": ("🔉 pactl (PulseAudio or PipeWire client):", "pulseaudio-utils"),
    "git": ("🌿 git:", "git"),
}
NOTMUCH_ROW = "📨 notmuch (optional: sessionmail falls back):"
PORTAUDIO_ROW = "🔊 PortAudio (for the voice):"
SYSTEMD_ROW = "🔧 systemd --user:"
UV_ROW = "🐍 uv:"
PYTHON_ROW = "🐍 Python 3.11+ for uv:"
CLAUDE_ROW = "🤖 Claude Code:"
KIT_ROW = "📦 Session Kit:"
SETUP_ROW = "📝 Session Kit setup (your mail box, you as operator):"
PLUGINS_ROW = "🧩 Claude Code plugins:"
EARS_ROW = "🧠 Ears voice model:"
SERVICES_ROW = "👂 Ears services (mouth, keeper, mail):"
SPEECH_ROW = "💬 Speech server on port 8890:"


@pytest.fixture
def linux(tmp_path: Path) -> FakeLinux:
    return FakeLinux(tmp_path)


def lines_under(out: str, prefix: str) -> list[str]:
    lines = out.splitlines()
    (i,) = [k for k, ln in enumerate(lines) if ln.startswith(prefix)]
    under = []
    for ln in lines[i + 1 :]:
        if not ln.startswith(" "):
            break
        under.append(ln)
    return under


def row(out: str, prefix: str) -> str:
    hits = [ln for ln in out.splitlines() if ln.startswith(prefix)]
    assert len(hits) == 1, (prefix, out)
    return hits[0]


# --- The copy under test, and the harness ----------------------------------------


def test_the_copy_differs_only_in_linux_root(linux: FakeLinux):
    ours = linux.script.read_text(encoding="utf-8").splitlines()
    theirs = SOURCE.splitlines()
    diff = [(a, b) for a, b in zip(ours, theirs) if a != b]
    assert len(ours) == len(theirs)
    assert diff == [(f"LINUX_ROOT={linux.sysroot}", "LINUX_ROOT=")]


def test_the_harness_links_no_package_manager_service_manager_or_sudo(linux: FakeLinux):
    linked = sorted(p.name for p in linux.utils.iterdir())
    assert not {"apt", "apt-get", "dpkg", "sudo", "su", "systemctl", "tmux", "ffmpeg"} & set(linked)
    assert not (set(linked) - set(READ_ONLY_UTILS)), linked


def test_the_harness_never_reaches_the_real_systemctl(linux: FakeLinux):
    env = linux.env()
    dirs = env["PATH"].split(":")
    assert all(d.startswith(str(linux.root)) for d in dirs), dirs
    assert env["SESSIONKIT_SYSTEMCTL"] == str(linux.sys / "systemctl")
    linux.everything()
    r = linux.run("--check")
    systemctl = [c for c in r.calls if c.startswith("systemctl")]
    # The one read it makes, through the stub.
    assert systemctl == ["systemctl --user show-environment"], r.calls


# --- All here ----------------------------------------------------------------------


def test_everything_here_reads_found_row_by_row_and_exits_0(linux: FakeLinux):
    linux.everything()
    r = linux.run("--check")
    assert r.rc == 0, r.out
    assert r.out.splitlines()[0] == HEADER
    assert row(r.out, "🐧 Linux:") == "🐧 Linux: ubuntu 24.04"
    assert row(r.out, SYSTEMD_ROW) == f"{SYSTEMD_ROW} found"
    assert row(r.out, UV_ROW) == f"{UV_ROW} found, 0.13.13"
    assert row(r.out, PYTHON_ROW) == f"{PYTHON_ROW} found, 3.14.0"
    for prefix, _pkg in APT_ROWS.values():
        assert row(r.out, prefix) == f"{prefix} found"
    assert row(r.out, NOTMUCH_ROW) == f"{NOTMUCH_ROW} found"
    assert row(r.out, PORTAUDIO_ROW) == f"{PORTAUDIO_ROW} found"
    assert row(r.out, CLAUDE_ROW) == f"{CLAUDE_ROW} found, 2.1.310"
    assert row(r.out, KIT_ROW) == f"{KIT_ROW} found, 0.3.1"
    assert row(r.out, SETUP_ROW) == f"{SETUP_ROW} done"
    assert row(r.out, PLUGINS_ROW) == f"{PLUGINS_ROW} found"
    assert row(r.out, EARS_ROW) == f"{EARS_ROW} found"
    assert row(r.out, SERVICES_ROW) == f"{SERVICES_ROW} found"
    assert "→" not in r.out
    assert "✅ Nothing is missing: Session Kit is all here." in r.out
    assert "installs nothing on Linux" not in r.out


def test_the_rows_come_in_order(linux: FakeLinux):
    linux.everything()
    out = linux.run("--check").out
    order = [
        "🐧 Linux:",
        SYSTEMD_ROW,
        UV_ROW,
        PYTHON_ROW,
        "🪟 tmux:",
        "🎧 ffmpeg:",
        NOTMUCH_ROW,
        PORTAUDIO_ROW,
        APT_ROWS["pactl"][0],
        "🌿 git:",
        CLAUDE_ROW,
        KIT_ROW,
        SETUP_ROW,
        PLUGINS_ROW,
        EARS_ROW,
        SERVICES_ROW,
        SPEECH_ROW,
    ]
    at = [out.index(p) for p in order]
    assert at == sorted(at), out


# --- The kit's own rows: the Mac's, on Linux ----------------------------------------

KIT_REMEDIES = {
    # what to take away from a whole Linux, the row, the line under it
    "kit": (KIT_ROW, "    → uv tool install --python 3.14 sessionkit"),
    "setup": (SETUP_ROW, "    → sessionkit setup"),
    "plugin": (PLUGINS_ROW, None),
    "ears_model": (EARS_ROW, "    → ears install"),
    "services": (SERVICES_ROW, "    → ears services install --agent claude"),
}


@pytest.mark.parametrize("flag", list(KIT_REMEDIES))
def test_each_kit_row_missing_alone_exits_1_with_its_remedy(linux: FakeLinux, flag):
    linux.everything()
    (linux.state / flag).unlink()
    if flag == "kit":
        # `uv tool list` is what finds the kit; setup's dry run needs it too.
        (linux.state / "setup").unlink()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    prefix, remedy = KIT_REMEDIES[flag]
    assert f"{prefix} missing" in r.out or f"{prefix} not done" in r.out, r.out
    if remedy:
        assert remedy in lines_under(r.out, prefix), r.out
    assert "    curl -fsSL https://sessionkit.ai/install.sh | bash" in r.out
    assert not [c for c in r.calls if c.split()[0] in ("sudo", "apt", "apt-get")], r.calls


def test_claude_code_missing_alone_is_a_row_with_its_installer(linux: FakeLinux):
    linux.everything()
    (linux.home / ".local" / "bin" / "claude").unlink()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, CLAUDE_ROW) == f"{CLAUDE_ROW} missing"
    assert lines_under(r.out, CLAUDE_ROW) == ["    → curl -fsSL https://claude.ai/install.sh | bash"]


def test_the_speech_server_is_named_as_not_checked_and_the_port_is_not_asked(linux: FakeLinux):
    linux.everything()
    r = linux.run("--check")
    assert r.rc == 0, r.out
    assert row(r.out, SPEECH_ROW) == (
        f"{SPEECH_ROW} not checked (mlx-audio: Apple silicon only)"
    )
    assert "🔌" not in r.out
    # Nothing here asked for the speech server, lsof, nc or curl.
    assert {c.split()[0] for c in r.calls} <= {
        "uname", "id", "systemctl", "uv", "python3.14", "ldconfig", "claude",
        "sessionkit", "ears", "pager",
    }, r.calls


def test_with_no_systemd_the_ears_services_are_not_checked_and_do_not_count(linux: FakeLinux):
    linux.everything()
    (linux.sysroot / "run" / "systemd" / "system").rmdir()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, SERVICES_ROW) == f"{SERVICES_ROW} not checked (no systemd --user)"
    # One row missing: systemd itself.
    assert "🩺 1 row above is missing: the → line under it says what to run." in r.out
    assert "    curl -fsSL https://sessionkit.ai/install.sh | bash" not in r.out


def test_no_speech_leaves_the_ears_services_out_of_the_check(linux: FakeLinux):
    linux.everything()
    (linux.state / "services").unlink()
    r = linux.run("--check", "--no-speech")
    assert r.rc == 0, r.out
    assert row(r.out, SERVICES_ROW) == f"{SERVICES_ROW} left out (--no-speech)"


# --- A bare Ubuntu: every need missing, each with its apt line ---------------------


def test_a_bare_ubuntu_names_each_apt_line_never_runs_one_and_exits_1(linux: FakeLinux):
    before = linux.tree()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    for prefix, pkg in APT_ROWS.values():
        assert row(r.out, prefix) == f"{prefix} missing"
        assert lines_under(r.out, prefix) == [f"    → sudo apt install {pkg}"]
    assert lines_under(r.out, PORTAUDIO_ROW) == ["    → sudo apt install libportaudio2"]
    assert lines_under(r.out, NOTMUCH_ROW) == ["    → sudo apt install notmuch"]
    assert lines_under(r.out, UV_ROW) == ["    → curl -LsSf https://astral.sh/uv/install.sh | sh"]
    assert row(r.out, PYTHON_ROW) == f"{PYTHON_ROW} not checked (no uv to ask)"
    # Missing and counted: systemd, uv, tmux, ffmpeg, PortAudio, pactl, git,
    # then Claude Code, the kit, setup, the plugins and the ears' model.
    # notmuch is optional, Python is not checked and the ears' services are
    # not checked with no systemd: none of those counts.
    assert "🩺 12 rows above are missing: the → lines under each say what to run." in r.out
    assert "    curl -fsSL https://sessionkit.ai/install.sh | bash" in r.out
    # Read-only: nothing written, nothing installed, no sudo, no apt.
    assert linux.tree() == before
    assert not [c for c in r.calls if c.split()[0] in ("sudo", "apt", "apt-get")], r.calls


def test_notmuch_alone_missing_is_optional_and_exits_0(linux: FakeLinux):
    linux.everything().without("notmuch")
    r = linux.run("--check")
    assert r.rc == 0, r.out
    assert row(r.out, NOTMUCH_ROW) == f"{NOTMUCH_ROW} missing"
    assert lines_under(r.out, NOTMUCH_ROW) == ["    → sudo apt install notmuch"]


@pytest.mark.parametrize("tool", ["tmux", "ffmpeg", "pactl", "git"])
def test_each_required_tool_missing_alone_exits_1_with_its_apt_line(linux: FakeLinux, tool):
    linux.everything().without(tool)
    r = linux.run("--check")
    assert r.rc == 1, r.out
    prefix, pkg = APT_ROWS[tool]
    assert lines_under(r.out, prefix) == [f"    → sudo apt install {pkg}"]
    assert "🩺 1 row above is missing: the → line under it says what to run." in r.out


# --- Other distributions: the upstream name, and the command is theirs -------------


def test_another_distribution_names_the_upstream_package_and_no_apt(linux: FakeLinux):
    linux.os_release(FEDORA)
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, "🐧 Linux:") == "🐧 Linux: fedora 41"
    assert "apt" not in r.out
    for prefix, name in (
        ("🪟 tmux:", "tmux"),
        ("🎧 ffmpeg:", "ffmpeg"),
        (NOTMUCH_ROW, "notmuch"),
        (PORTAUDIO_ROW, "portaudio"),
        (APT_ROWS["pactl"][0], "pulseaudio's pactl"),
        ("🌿 git:", "git"),
    ):
        assert lines_under(r.out, prefix) == [
            f"    → {name}, from your distribution's packages",
            "      (the install command is your package manager's)",
        ], prefix


def test_a_debian_derivative_by_id_like_gets_the_apt_line(linux: FakeLinux):
    linux.os_release('ID=linuxmint\nID_LIKE="ubuntu debian"\nVERSION_ID="22"\n')
    r = linux.run("--check")
    assert row(r.out, "🐧 Linux:") == "🐧 Linux: linuxmint 22"
    assert lines_under(r.out, "🪟 tmux:") == ["    → sudo apt install tmux"]


def test_no_os_release_reads_unknown_and_no_apt(linux: FakeLinux):
    (linux.sysroot / "etc" / "os-release").unlink()
    r = linux.run("--check")
    assert row(r.out, "🐧 Linux:") == "🐧 Linux: unknown"
    assert "apt" not in r.out


# --- WSL ---------------------------------------------------------------------------


def test_wsl2_with_wslg_says_so(linux: FakeLinux):
    linux.everything().wsl()
    r = linux.run("--check")
    assert row(r.out, "🐧 Linux:") == "🐧 Linux: ubuntu 24.04 on WSL2 (WSLg audio)"


def test_wsl_without_wslg_says_wsl_alone(linux: FakeLinux):
    linux.everything().wsl(wslg=False)
    r = linux.run("--check")
    assert row(r.out, "🐧 Linux:") == "🐧 Linux: ubuntu 24.04 on WSL"


# --- systemd --user ----------------------------------------------------------------


def test_no_systemd_on_wsl_names_the_wsl_conf_line(linux: FakeLinux):
    linux.everything().wsl()
    (linux.sysroot / "run" / "systemd" / "system").rmdir()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, SYSTEMD_ROW) == f"{SYSTEMD_ROW} missing (systemd is not running)"
    assert lines_under(r.out, SYSTEMD_ROW) == [
        "    → in /etc/wsl.conf, under [boot]: systemd=true; then, in Windows:",
        "      wsl --shutdown",
    ]
    # No systemd: systemctl is not asked.
    assert not [c for c in r.calls if c.startswith("systemctl")], r.calls


def test_no_systemd_off_wsl_says_the_services_need_it(linux: FakeLinux):
    linux.everything()
    (linux.sysroot / "run" / "systemd" / "system").rmdir()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert lines_under(r.out, SYSTEMD_ROW) == [
        "    → the kit's services run under systemd --user: your distribution's",
        "      docs say how to boot with systemd",
    ]


def test_systemd_with_no_user_manager_reads_missing(linux: FakeLinux):
    linux.everything()
    (linux.state / "user_bus").unlink()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, SYSTEMD_ROW) == f"{SYSTEMD_ROW} missing (systemctl --user does not answer)"
    assert lines_under(r.out, SYSTEMD_ROW) == [
        "    → open a login session of your own (not su or sudo), then check:",
        "      systemctl --user show-environment",
    ]


# --- PortAudio, Python -------------------------------------------------------------


def test_the_cpp_binding_alone_is_not_portaudio(linux: FakeLinux):
    linux.everything()
    (linux.state / "portaudio").unlink()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, PORTAUDIO_ROW) == f"{PORTAUDIO_ROW} missing"
    assert "ldconfig -p" in r.calls


def test_ldconfig_off_the_path_is_found_in_sbin(linux: FakeLinux):
    linux.everything()
    sbin = linux.sysroot / "usr" / "sbin"
    sbin.mkdir(parents=True)
    (linux.sys / "ldconfig").rename(sbin / "ldconfig")
    r = linux.run("--check")
    assert row(r.out, PORTAUDIO_ROW) == f"{PORTAUDIO_ROW} found"


def test_no_ldconfig_reads_not_checked_and_does_not_count(linux: FakeLinux):
    linux.everything()
    (linux.sys / "ldconfig").unlink()
    r = linux.run("--check")
    assert r.rc == 0, r.out
    assert row(r.out, PORTAUDIO_ROW) == f"{PORTAUDIO_ROW} not checked (no ldconfig)"


def test_uv_with_no_python_names_uvs_own_install(linux: FakeLinux):
    linux.everything()
    (linux.state / "python").unlink()
    r = linux.run("--check")
    assert r.rc == 1, r.out
    assert row(r.out, PYTHON_ROW) == f"{PYTHON_ROW} missing"
    assert lines_under(r.out, PYTHON_ROW) == ["    → uv python install 3.14"]
    # uv asked read-only: no project, no download.
    assert "uv python find --no-project --no-python-downloads >=3.11" in r.calls


# --- Refusals ------------------------------------------------------------------------


def test_the_check_as_root_on_linux_refuses(linux: FakeLinux):
    linux.everything()
    linux.flag("uid", "0")
    r = linux.run("--check")
    assert r.rc == 3, r.out
    assert "🛑 Run this as yourself, without sudo." in r.out
    assert "Homebrew" not in r.out


def test_another_system_cannot_be_checked(linux: FakeLinux):
    linux.flag("os", "FreeBSD")
    r = linux.run("--check")
    assert r.rc == 3, r.out
    assert "🛑" in r.out
    assert "Linux" in r.out  # it says where the check runs


# --- The install -----------------------------------------------------------------
#
# One to one with the Mac's: it checks, lists what it will install, in order,
# asks, and installs. The system packages are apt's, and sudo's: asked, with
# the exact line printed, and run only after a yes at a terminal.

SUDO_CALLS = ("sudo", "apt", "apt-get")
# What changes this Linux, as the calls log names it. The Mac's verbs, and apt.
CHANGES = re.compile(INSTALL_VERB.pattern + r"|^(sudo|apt) ")


def changes(calls: list[str]) -> list[str]:
    return [c for c in calls if CHANGES.match(c)]


def ran_sudo(calls: list[str]) -> bool:
    return any(c.split()[0] in SUDO_CALLS for c in calls)


# What a bare Ubuntu with systemd runs, in order, answered yes and yes.
FULL_RUN = [
    APT_LINE,
    "apt install -y tmux ffmpeg libportaudio2 pulseaudio-utils git",
    "installer uv",
    "installer claude",
    "uv tool install --python 3.14 sessionkit",
    "claude plugin marketplace add sessionkit/sessionkit",
    "claude plugin install sessionkit@sessionkit",
    "ears install",
    "ears services install --agent claude",
    "sessionkit setup",
    "pager settings hooks on",
]


def steps_run(calls: list[str]) -> list[str]:
    """The calls that change this Linux, in order, the downloads left out and
    an installer's PATH note cut: what FULL_RUN lists."""
    out = []
    for c in changes(calls):
        if c.startswith("curl"):
            continue
        out.append(c.split(" PATH=")[0] if c.startswith("installer ") else c)
    return out


def bare(linux: FakeLinux) -> FakeLinux:
    """A bare Ubuntu with systemd running: nothing the kit needs is on it."""
    return linux.with_systemd()


def test_a_dry_run_lists_the_plan_in_order_and_runs_nothing(linux: FakeLinux):
    bare(linux)
    before = linux.tree()
    r = linux.run("--dry-run")
    assert r.rc == 0, r.out
    assert "🔍 Checking this Linux" in r.out
    assert "Let's install Session Kit!" in r.out
    assert "It checks this Linux, lists what it will" in r.out
    assert "📋 It will install these 9, in this order:" in r.out
    items = r.listed()
    assert [i.split(" ")[0] for i in items] == ["🐧", "🐍", "🤖", "📦", "🧩", "🎤", "👂", "📝", "📬"]
    assert items[0] == "🐧 the system packages, with apt and sudo:"
    assert f"         {APT_LINE}" in r.out
    assert "         🔐 asks for your password, and asks you again before it runs" in r.out
    assert items[3] == "📦 Session Kit: uv tool install --python 3.14 sessionkit"
    assert items[6].startswith("👂 the ears' services, as systemd --user units")
    assert "🧪 Dry run: nothing was installed." in r.out
    assert changes(r.calls) == [], r.calls
    assert not ran_sudo(r.calls), r.calls
    assert linux.tree() == before


def test_the_plan_names_what_is_left_out_and_why(linux: FakeLinux):
    bare(linux)
    out = linux.run("--dry-run").out
    assert "➖ Left out on this Linux, each with its reason:" in out
    assert "the speech server: mlx-audio runs on Apple silicon only" in out
    assert "INSTALL.md section 5" in out
    assert "notmuch (optional): sessionmail falls back without it" in out
    assert "sudo apt install notmuch" in out
    # notmuch is not in the line sudo is asked to run.
    assert "notmuch" not in APT_LINE


def test_without_systemd_the_ears_services_are_left_out_with_their_reason(linux: FakeLinux):
    r = linux.run("--dry-run")  # the default fake has no systemd running
    assert r.rc == 0, r.out
    assert "📋 It will install these 8, in this order:" in r.out
    assert not any(i.startswith("👂") for i in r.listed())
    assert "the ears' services: systemd --user is not running" in r.out
    assert "docs say how to boot with systemd" in r.out


def test_a_running_manager_that_does_not_answer_is_named_too(linux: FakeLinux):
    bare(linux)
    (linux.state / "user_bus").unlink()
    r = linux.run("--dry-run")
    assert "the ears' services: systemctl --user does not answer" in r.out
    assert "open a login session of your own (not su or sudo)" in r.out


def test_yes_with_no_terminal_refuses_before_installing_and_prints_the_line(linux: FakeLinux):
    bare(linux)
    before = linux.tree()
    r = linux.run("--yes")
    assert r.rc == 3, r.out
    assert "🛑 sudo asks for your password at a terminal:" in r.out
    assert f"    {APT_LINE}" in r.out
    assert changes(r.calls) == [], r.calls
    assert not ran_sudo(r.calls)
    assert linux.tree() == before


def test_no_terminal_and_no_yes_asks_nothing_and_installs_nothing(linux: FakeLinux):
    bare(linux)
    r = linux.run()
    assert r.rc == 3, r.out
    assert "🛑 No terminal to ask on, so nothing was installed." in r.out
    assert changes(r.calls) == []


def test_sudo_runs_only_after_a_yes_at_the_terminal_and_in_the_plans_order(linux: FakeLinux):
    bare(linux)
    r = linux.run_tty(answers=("y", "y"))
    assert r.rc == 0, r.out
    # Nothing ran at either question: the checks only.
    assert changes(r.at_prompt or []) == [], r.at_prompt
    assert steps_run(r.calls) == FULL_RUN, r.calls
    assert "✅ Session Kit is installed." in r.out
    # The order of the questions: the plan's, then sudo's.
    assert r.out.index("❓ Install these 9? yes") < r.out.index("Run it with sudo? yes")


def test_the_question_for_sudo_is_asked_even_with_yes_and_says_the_line(linux: FakeLinux):
    bare(linux)
    r = linux.run_tty("--yes", answers=("y",))
    assert r.rc == 0, r.out
    assert "❓ Install these 9? yes (--yes)" in r.out
    assert f"   {APT_LINE}" in r.out
    assert "Run it with sudo?" in r.out
    assert APT_LINE in r.calls


def test_no_to_sudo_installs_nothing_and_names_the_line(linux: FakeLinux):
    bare(linux)
    r = linux.run_tty(answers=("y", "n"))
    assert r.rc == 4, r.out
    assert "👋 Nothing was installed." in r.out
    assert f"    {APT_LINE}" in r.out
    assert changes(r.calls) == [], r.calls
    assert not ran_sudo(r.calls)


def test_a_bare_enter_at_the_sudo_question_is_no(linux: FakeLinux):
    bare(linux)
    r = linux.run_tty(answers=("y", ""))
    assert r.rc == 4, r.out
    assert not ran_sudo(r.calls)


def test_no_to_the_first_question_asks_nothing_more(linux: FakeLinux):
    bare(linux)
    r = linux.run_tty(answers=("n",))
    assert r.rc == 4, r.out
    assert "Run it with sudo?" not in r.out
    assert changes(r.calls) == []


def test_a_rerun_after_the_install_installs_nothing_and_asks_nothing(linux: FakeLinux):
    bare(linux)
    first = linux.run_tty(answers=("y", "y"))
    assert first.rc == 0, first.out
    linux.local_bin_on_path = True
    again = linux.run()
    assert again.rc == 0, again.out
    assert "Nothing to install" in again.out
    assert changes(again.calls) == [], again.calls
    assert not ran_sudo(again.calls)
    check = linux.run("--check")
    assert check.rc == 0, check.out


def test_everything_here_installs_nothing(linux: FakeLinux):
    linux.everything()
    r = linux.run()
    assert r.rc == 0, r.out
    assert "✅ Nothing to install: Session Kit is all here." in r.out
    assert changes(r.calls) == []


def test_nothing_to_install_without_systemd_still_says_what_is_left_out(linux: FakeLinux):
    linux.everything()
    (linux.sysroot / "run" / "systemd" / "system").rmdir()
    r = linux.run()
    assert r.rc == 0, r.out
    assert "✅ Nothing to install: Session Kit is all here." in r.out
    assert "the ears' services: systemd --user is not running" in r.out
    assert changes(r.calls) == []


def test_with_the_packages_here_no_sudo_is_listed_or_asked(linux: FakeLinux):
    linux.system_tools()
    r = linux.run("--yes")
    assert r.rc == 0, r.out
    assert "sudo" not in r.out
    assert not ran_sudo(r.calls)
    assert r.calls and "installer uv" not in " ".join(r.calls)  # uv is here already
    assert "uv tool install --python 3.14 sessionkit" in r.calls


def test_only_the_missing_packages_are_in_the_line(linux: FakeLinux):
    linux.system_tools().without("tmux", "git")
    r = linux.run("--dry-run")
    assert "         sudo apt install -y tmux git" in r.out
    assert "ffmpeg" not in " ".join(ln for ln in r.out.splitlines() if "apt install -y" in ln)


def test_apt_failing_stops_there_names_the_next_try_and_installs_nothing_after(linux: FakeLinux):
    bare(linux)
    linux.flag("apt_fails")
    r = linux.run_tty(answers=("y", "y"))
    assert r.rc == 1, r.out
    assert "🛑 the system packages failed (exit 100)." in r.out
    assert "Nothing after it was installed." in r.out
    assert "sudo apt update" in r.out
    assert changes(r.calls) == FULL_RUN[:2]
    assert "✅" not in r.out


def test_a_wrong_password_is_apts_failure_too(linux: FakeLinux):
    bare(linux)
    linux.flag("sudo_fails")
    r = linux.run_tty(answers=("y", "y"))
    assert r.rc == 1, r.out
    assert "🛑 the system packages failed (exit 1)." in r.out


def test_no_sudo_on_the_path_refuses_and_prints_the_line_for_root(linux: FakeLinux):
    bare(linux)
    (linux.sys / "sudo").unlink()
    r = linux.run_tty(answers=("y",))
    assert r.rc == 3, r.out
    assert "🛑 sudo is not on this Linux." in r.out
    assert "apt install -y tmux ffmpeg libportaudio2 pulseaudio-utils git" in r.out
    assert changes(r.calls) == []


def test_a_kit_failure_names_the_step_and_stops(linux: FakeLinux):
    linux.system_tools()
    linux.flag("kit_fails")
    r = linux.run("--yes")
    assert r.rc == 1, r.out
    assert "🛑 Session Kit failed (exit 1)." in r.out
    assert "Nothing after it was installed." in r.out
    assert "ears install" not in r.calls


def test_uv_and_claude_are_the_macs_installers_and_the_kit_the_same_command(linux: FakeLinux):
    linux.system_tools().without("uv")
    r = linux.run("--yes")
    assert r.rc == 0, r.out
    downloads = [c.split(" PATH=")[0] for c in r.calls if c.startswith(("curl", "installer"))]
    assert downloads == [
        "curl -LsSf https://astral.sh/uv/install.sh",
        "installer uv",
        "curl -fsSL https://claude.ai/install.sh",
        "installer claude",
    ]
    assert "uv tool install --python 3.14 sessionkit" in r.calls


# --- A distribution that is not Debian or Ubuntu: names, and no sudo -----------------


def test_another_distribution_names_the_upstream_packages_and_stops_before_sudo(linux: FakeLinux):
    linux.os_release(FEDORA).with_systemd()
    before = linux.tree()
    for args in ((), ("--yes",)):
        r = linux.run(*args)
        assert r.rc == 3, r.out
        assert "🛑 This Linux is not Debian or Ubuntu: the installer runs no apt here." in r.out
        assert "tmux, ffmpeg, portaudio, pulseaudio's pactl and git" in r.out
        assert "Nothing was installed." in r.out
        assert "apt install" not in r.out
        assert "sudo" not in r.out
        assert changes(r.calls) == [], r.calls
        assert not ran_sudo(r.calls)
    assert linux.tree() == before


def test_another_distribution_with_the_packages_here_installs_without_sudo(linux: FakeLinux):
    linux.os_release(FEDORA).system_tools()
    r = linux.run("--yes")
    assert r.rc == 0, r.out
    assert not ran_sudo(r.calls)
    assert "uv tool install --python 3.14 sessionkit" in r.calls


def test_another_distribution_dry_run_names_the_packages_and_exits_0(linux: FakeLinux):
    linux.os_release(FEDORA).with_systemd()
    r = linux.run("--dry-run")
    assert r.rc == 0, r.out
    assert "tmux, ffmpeg, portaudio, pulseaudio's pactl and git" in r.out
    assert "🧪 Dry run: nothing was installed." in r.out


def test_another_distribution_with_only_the_kit_done_still_stops_for_the_packages(linux: FakeLinux):
    linux.everything().without("tmux")
    linux.os_release(FEDORA)
    r = linux.run()
    assert r.rc == 3, r.out
    assert "tmux" in r.out
    assert "Nothing to install" not in r.out


# --- WSL ---------------------------------------------------------------------------


def test_wsl_with_wslg_notes_where_apt_runs_and_what_carries_the_audio(linux: FakeLinux):
    bare(linux).wsl()
    r = linux.run("--dry-run")
    assert r.rc == 0, r.out
    assert "🐧 Linux: ubuntu 24.04 on WSL2 (WSLg audio)" in r.out
    assert "🪟 WSL notes:" in r.out
    assert "apt and sudo act on this WSL distribution, not on Windows" in r.out
    assert "WSLg's audio gives the voice one speaker and one microphone" in r.out
    assert "Claude Code and the kit are installed inside WSL" in r.out


def test_wsl_without_wslg_says_the_voice_has_no_audio_device(linux: FakeLinux):
    bare(linux).wsl(wslg=False)
    r = linux.run("--dry-run")
    assert "no WSLg here (/mnt/wslg is missing): the voice has no audio device" in r.out
    assert "wsl --update" in r.out


def test_wsl_without_systemd_names_the_wsl_conf_line_for_the_services(linux: FakeLinux):
    linux.wsl()
    r = linux.run("--dry-run")
    assert not any(i.startswith("👂") for i in r.listed())
    assert "the ears' services: systemd --user is not running" in r.out
    assert "in /etc/wsl.conf, under [boot]: systemd=true; then, in Windows:" in r.out
    assert "wsl --shutdown" in r.out


def test_off_wsl_there_are_no_wsl_notes(linux: FakeLinux):
    r = bare(linux).run("--dry-run")
    assert "WSL notes" not in r.out


# --- --no-speech, the speech server, the end screen -----------------------------------


def test_no_speech_leaves_the_ears_services_out_and_names_them_for_later(linux: FakeLinux):
    bare(linux)
    r = linux.run("--dry-run", "--no-speech")
    assert "📋 It will install these 8, in this order:" in r.out
    assert not any(i.startswith("👂") for i in r.listed())
    assert "To run the ears' services later (the mouth, the keeper and the mail job):" in r.out
    assert "    ears services install --agent claude" in r.out


def test_the_ears_services_run_with_the_microphone_check_off(linux: FakeLinux):
    linux.system_tools().with_local("sessionkit", "ears", "pager", "claude").flag("kit")
    r = linux.run("--yes")
    assert r.rc == 0, r.out
    mic = [line for line in linux.mic_env.read_text(encoding="utf-8").splitlines() if "services install" in line]
    assert mic == ["0\tears services install --agent claude"]


def test_the_end_screen_says_no_speech_server_was_installed_and_where_to_go(linux: FakeLinux):
    linux.system_tools()
    r = linux.run("--yes")
    assert r.rc == 0, r.out
    assert "✅ Session Kit is installed." in r.out
    assert "- There is no speech server on Linux (mlx-audio runs on Apple silicon" in r.out
    assert "INSTALL.md section 5" in r.out
    assert "session start" in r.out
    assert "Port 8890" not in r.out


def test_the_end_screen_names_the_services_left_when_systemd_is_not_running(linux: FakeLinux):
    linux.system_tools()
    (linux.sysroot / "run" / "systemd" / "system").rmdir()
    r = linux.run("--yes")
    assert r.rc == 0, r.out
    assert "ears services install --agent claude" in r.out.split("✅ Session Kit is installed.")[1]
    assert "services install" not in " ".join(r.calls)


def test_the_install_as_root_refuses_and_says_sudo_is_asked_for_by_the_installer(linux: FakeLinux):
    bare(linux)
    linux.flag("uid", "0")
    r = linux.run("--dry-run")
    assert r.rc == 3, r.out
    assert "🛑 Run this as yourself, without sudo." in r.out
    assert "It asks for sudo itself, for apt alone." in r.out
    assert "🔍" not in r.out


def test_the_install_with_the_os_unknown_still_refuses(linux: FakeLinux):
    linux.flag("os", "FreeBSD")
    r = linux.run("--dry-run")
    assert r.rc == 3, r.out
    assert "🛑 Session Kit's installer is for macOS and Linux." in r.out


# --- Every line fits ------------------------------------------------------------------


@pytest.mark.parametrize(
    "dress",
    [
        lambda m: m,
        lambda m: m.everything(),
        lambda m: m.os_release(FEDORA),
        lambda m: m.wsl(),
        lambda m: (m.everything(), m.flag("uid", "0"))[0],
        lambda m: m.with_systemd().wsl(),
        lambda m: m.with_systemd().wsl(wslg=False),
        lambda m: m.with_systemd().os_release(FEDORA),
        lambda m: m.system_tools(),
    ],
    ids=[
        "bare",
        "everything",
        "fedora",
        "wsl-bare",
        "root",
        "wsl-systemd",
        "wsl-no-wslg",
        "fedora-systemd",
        "system-tools",
    ],
)
def test_every_line_a_linux_run_prints_fits_in_76_columns(linux: FakeLinux, dress):
    dress(linux)
    for args in (("--check",), ("--dry-run",), ("--dry-run", "--no-speech"), ()):
        out = linux.run(*args).out
        wide = [ln for ln in out.splitlines() if display_width(ln) > WIDTH]
        assert wide == [], (args, wide)


def test_every_line_of_an_install_at_a_terminal_fits_in_76_columns(linux: FakeLinux):
    bare(linux).wsl()
    r = linux.run_tty(answers=("y", "y"))
    assert r.rc == 0, r.out
    wide = [ln for ln in r.out.splitlines() if display_width(ln) > WIDTH]
    # What a child prints is the child's to keep in its width: the pager's
    # path is the scratch folder's, and ears says why it skips the speech job.
    wide = [ln for ln in wide if not ln.startswith(("pager settings hooks: ", "speech skipped on Linux"))]
    assert wide == [], wide
