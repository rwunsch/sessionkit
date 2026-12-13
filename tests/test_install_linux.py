"""install.sh on Linux: --check, read-only, and the install, one to one with the Mac's.

The fake Linux (a scratch system root, stub tools, calls.log, and a PATH
with no /usr/bin) lives in tests/_fakelinux.py; read its docstring first.
No test here reaches the real systemctl, apt or sudo.

The Linux --check and the install read the same rows, so they cannot
disagree: the rows of a --check are the installer's plan, as on the Mac.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _fakelinux import FEDORA, FakeLinux
from _fakemac import SOURCE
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


def test_the_install_on_linux_refuses_and_points_at_the_check(linux: FakeLinux):
    linux.everything()
    for args in ((), ("--dry-run",), ("--yes",)):
        r = linux.run(*args)
        assert r.rc == 3, r.out
        assert "🛑 Session Kit's installer is for macOS. On Linux it installs nothing." in r.out
        assert "    curl -fsSL https://sessionkit.ai/install.sh | bash -s -- --check" in r.out
        assert "sessionkit doctor" in r.out
        assert "INSTALL.md" in r.out
        assert "untested" not in r.out
        # Refused before any check: only uname was asked.
        assert {c.split()[0] for c in r.calls} <= {"uname"}, r.calls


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


# --- Every line fits ------------------------------------------------------------------


@pytest.mark.parametrize(
    "dress",
    [
        lambda m: m,
        lambda m: m.everything(),
        lambda m: m.os_release(FEDORA),
        lambda m: m.wsl(),
        lambda m: (m.everything(), m.flag("uid", "0"))[0],
    ],
    ids=["bare", "everything", "fedora", "wsl-bare", "root"],
)
def test_every_line_a_linux_check_prints_fits_in_76_columns(linux: FakeLinux, dress):
    dress(linux)
    for args in (("--check",), ()):
        out = linux.run(*args).out
        wide = [ln for ln in out.splitlines() if display_width(ln) > WIDTH]
        assert wide == [], wide

