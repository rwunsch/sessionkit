"""A fake Linux for install.sh, --check and the install: a scratch system root,
stub tools and calls.log, as tests/_fakemac.py is for the Mac.

On Linux the script reads four paths, each under its LINUX_ROOT:
/etc/os-release, /proc/version, /mnt/wslg and /run/systemd/system (and
looks for ldconfig under /sbin and /usr/sbin when it is not on PATH). The
copy under test points LINUX_ROOT at a scratch folder: the one line it
changes, as the fake Mac's copy changes BREW_PATHS.

Every command the check runs is a stub that appends its argv to calls.log.
PATH holds the stubs and a few real read-only utilities, linked one by one
(READ_ONLY_UTILS), and nothing else: no /usr/bin, so no real systemctl,
apt, sudo or tmux of the machine running the tests can answer. The linked
utilities are the ones the script and the stubs need to read, to print and to
write inside the scratch folder (cp, mkdir, touch, sh, bash); none of them
reaches the system's state, and none is a package manager, a service manager
or sudo.

Stubs named sudo, apt and apt-get are on PATH, and log. The sudo stub runs
the command it is given, so `sudo apt install -y X` shows in calls.log as
`sudo apt install -y X` and then as the apt stub's own `apt install -y X`:
the order of a run is the order of that log. The apt stub "installs" a
package by putting its tool stub on PATH (or, for PortAudio, setting the
portaudio flag); the apt_fails flag makes it exit 100, as apt does when its
lists are empty. SESSIONKIT_SYSTEMCTL and SESSIONPLATFORM_SYSTEMCTL, the
systemctl seams, name the stub systemctl as well. No test here ever reaches
the real systemctl: the machine running them may have live user services.

The kit's own tools (claude, sessionkit, ears, pager, settled) are the fake
Mac's stubs; `ears services` is its own here: install writes the `services`
flag, status prints the three jobs a Linux runs and says the speech server is
skipped, as sessionvoice 0.4.x's services_systemd does.

Shared by tests/test_install_linux.py and tests/test_doctor.py.
"""

from __future__ import annotations

import hashlib
import os
import pty
import re
import select
import shutil
import subprocess
import time
from pathlib import Path

from _fakemac import (
    BASH,
    HOOKS_FILE,
    HOOKS_ON_TEXT,
    INSTALLERS,
    LOG,
    MIC_ENV,
    SOURCE,
    SYSTEM_PATH,
    Result,
    _exe,
)
from _fakemac import TOOL_STUBS as MAC_TOOL_STUBS

# The real utilities the script and the stubs need, and no more. None of them
# is a package manager, a service manager or sudo.
READ_ONLY_UTILS = (
    "cat",
    "grep",
    "basename",
    "dirname",
    "head",
    "tr",
    "awk",
    "sed",
    "fold",
    "sh",
    "bash",
    "cp",
    "mkdir",
    "touch",
)

UBUNTU = 'PRETTY_NAME="Ubuntu 24.04.1 LTS"\nNAME="Ubuntu"\nVERSION_ID="24.04"\nID=ubuntu\nID_LIKE=debian\n'
FEDORA = 'NAME="Fedora Linux"\nVERSION_ID=41\nID=fedora\n'
WSL_VERSION = (
    "Linux version 6.6.87.2-microsoft-standard-WSL2 (root@x) (gcc (GCC) 11.2.0) #1 SMP\n"
)
PLAIN_VERSION = "Linux version 6.8.0-49-generic (buildd@lcy02) (gcc 13.2.0) #49-Ubuntu SMP\n"

SYSTEM_STUBS = {
    "uname": LOG
    + """case "$1" in
  -s) cat "$S/os" 2>/dev/null || echo Linux ;;
  -m) echo x86_64 ;;
  *) echo Linux ;;
esac
""",
    "id": LOG
    + """case "$1" in
  -u) cat "$S/uid" 2>/dev/null || echo 1000 ;;
  *) echo "user" ;;
esac
""",
    # systemctl --user, read-only: show-environment answers when the user's
    # manager is reachable (the user_bus flag), as a real one does.
    "systemctl": LOG
    + """if [ "$*" = "--user show-environment" ] && [ -f "$S/user_bus" ]; then
  echo "HOME=/home/user"; exit 0
fi
echo "Failed to connect to bus: No medium found" >&2
exit 1
""",
    # ldconfig -p, as glibc prints it: the C++ binding is always there, the
    # library itself only with the portaudio flag.
    "ldconfig": LOG
    + """echo "1234 libs found in cache \\`/etc/ld.so.cache'"
printf '\\tlibportaudiocpp.so.0 (libc6,x86-64) => /lib/x86_64-linux-gnu/libportaudiocpp.so.0\\n'
if [ -f "$S/portaudio" ]; then
  printf '\\tlibportaudio.so.2 (libc6,x86-64) => /lib/x86_64-linux-gnu/libportaudio.so.2\\n'
fi
""",
    # sudo runs what it is given, and logs: the call, then the command's own.
    # The sudo_fails flag is a wrong password: it runs nothing.
    "sudo": LOG
    + """[ -f "$S/sudo_fails" ] && { echo "sudo: 3 incorrect password attempts" >&2; exit 1; }
exec "$@"
""",
    # apt "installs" by putting the package's tool stub on PATH.
    "apt": LOG
    + """[ -f "$S/apt_fails" ] && { echo "E: Unable to locate package $4" >&2; exit 100; }
[ "$1" = install ] || exit 1
shift
for n in "$@"; do
  case "$n" in
    -y) ;;
    libportaudio2) touch "$S/portaudio" ;;
    pulseaudio-utils) cp "$STUB_TOOLS/pactl" "$STUB_BIN/pactl" ;;
    *) cp "$STUB_TOOLS/$n" "$STUB_BIN/$n" ;;
  esac
done
""",
    "apt-get": LOG + "exit 1\n",
    # The two installers' downloads; nothing else is on the network here.
    "curl": LOG
    + """url=""
for a in "$@"; do case "$a" in http*) url=$a ;; esac; done
case "$url" in
  *astral.sh/uv/install.sh) cat "$STUB_TOOLS/uv-installer" ;;
  *claude.ai/install.sh) cat "$STUB_TOOLS/claude-installer" ;;
  *) exit 22 ;;
esac
""",
}

TOOL_STUBS = {
    "uv": LOG
    + """case "$1 $2" in
  "--version "*) echo "uv 0.13.13 (stub)" ;;
  "python find")
    if [ -f "$S/python" ]; then echo "$STUB_TOOLS/python3.14"; exit 0; fi
    echo "error: No interpreter found for Python >=3.11 in managed installations or search path" >&2
    exit 2 ;;
  "tool list") if [ -f "$S/kit" ]; then echo "sessionkit v0.3.1"; echo "- sessionkit"; else echo "No tools installed"; fi ;;
  "tool install")
    [ -f "$S/kit_fails" ] && { echo "error: your requirements are unsatisfiable" >&2; exit 1; }
    touch "$S/kit" "$S/python"; mkdir -p "$HOME/.local/bin"
    cp "$STUB_TOOLS/sessionkit" "$STUB_TOOLS/ears" "$STUB_TOOLS/pager" "$STUB_TOOLS/settled" "$HOME/.local/bin/" ;;
esac
""",
    "python3.14": LOG + 'echo "Python 3.14.0"\n',
    "tmux": LOG + 'echo "tmux 3.4"\n',
    "ffmpeg": LOG + 'echo "ffmpeg version 6.1.1"\n',
    "notmuch": LOG + 'echo "notmuch 0.38.3"\n',
    "pactl": LOG + 'echo "pactl 16.1"\n',
    "git": LOG + 'echo "git version 2.43.0"\n',
    "settled": LOG,
    # The kit's own tools are the fake Mac's.
    "claude": MAC_TOOL_STUBS["claude"],
    "sessionkit": MAC_TOOL_STUBS["sessionkit"],
    "pager": MAC_TOOL_STUBS["pager"],
    # ears services, as a Linux answers: the jobs a Linux runs, and the speech
    # server skipped (sessionvoice's services_systemd, docs/linux.md).
    "ears": LOG
    + MIC_ENV
    + """case "$*" in
  backends)
    echo "nemotron  ok"
    if [ -f "$S/ears_model" ]; then echo "silero    ok: /cache/silero_vad.onnx"; else echo "silero    no model: ears install"; fi ;;
  install) touch "$S/ears_model"; echo done ;;
  "services status")
    if [ -f "$S/services" ]; then
      printf 'mouth  running, pid 11\\nkeeper running, pid 12\\nmail   running, pid 13\\n'
    else
      printf 'mouth  not installed\\nkeeper not installed\\nmail   not installed\\n'
    fi
    printf 'speech skipped on Linux: mlx-audio runs on Apple silicon (macOS) only\\n'
    exit 0 ;;
  "services install "*)
    [ -f "$S/services_fails" ] && { echo "ears services: systemd --user cannot be reached" >&2; exit 2; }
    touch "$S/services"
    echo "speech skipped on Linux: mlx-audio runs on Apple silicon (macOS) only; not installed" ;;
esac
""",
}

# What a whole Linux has: each system tool on PATH.
ALL_TOOLS = ("uv", "tmux", "ffmpeg", "notmuch", "pactl", "git")
# The kit's own tools, as `uv tool install` and the installers put them in
# ~/.local/bin.
KIT_TOOLS = ("claude", "sessionkit", "ears", "pager", "settled")
# The plan's apt line, at its longest, and the package set it holds.
APT_REQUIRED = ("tmux", "ffmpeg", "libportaudio2", "pulseaudio-utils", "git")
APT_LINE = "sudo apt install -y " + " ".join(APT_REQUIRED)


class FakeLinux:
    def __init__(self, root: Path):
        self.root = root
        self.home = root / "home"
        self.sysroot = root / "sysroot"
        self.sys = root / "sys"
        self.bin = root / "bin"
        self.utils = root / "utils"
        self.state = root / "state"
        self.tools = root / "tools"
        self.calls = root / "calls.log"
        self.mic_env = root / "mic-env.log"
        self.extra_env: dict[str, str] = {}
        self.local_bin_on_path = False
        for d in (self.home, self.state, self.bin, self.utils, self.sysroot / "etc", self.sysroot / "proc"):
            d.mkdir(parents=True, exist_ok=True)
        for name, text in SYSTEM_STUBS.items():
            _exe(self.sys / name, "#!/bin/bash\n" + text)
        for name, text in TOOL_STUBS.items():
            _exe(self.tools / name, "#!/bin/bash\n" + text)
        for name, text in INSTALLERS.items():
            (self.tools / name).write_text(text, encoding="utf-8")
        for name in READ_ONLY_UTILS:
            real = shutil.which(name, path=SYSTEM_PATH)
            assert real, f"no {name} on {SYSTEM_PATH}"
            (self.utils / name).symlink_to(real)
        self.os_release(UBUNTU)
        self.proc_version(PLAIN_VERSION)
        self.script = root / "install.sh"
        self.script.write_text(
            SOURCE.replace("\nLINUX_ROOT=\n", f"\nLINUX_ROOT={self.sysroot}\n"),
            encoding="utf-8",
        )

    # --- what the machine has ------------------------------------------------
    def flag(self, name: str, text: str = "") -> None:
        (self.state / name).write_text(text, encoding="utf-8")

    def os_release(self, text: str) -> FakeLinux:
        (self.sysroot / "etc" / "os-release").write_text(text, encoding="utf-8")
        return self

    def proc_version(self, text: str) -> FakeLinux:
        (self.sysroot / "proc" / "version").write_text(text, encoding="utf-8")
        return self

    def wsl(self, wslg: bool = True) -> FakeLinux:
        self.proc_version(WSL_VERSION)
        if wslg:
            (self.sysroot / "mnt" / "wslg").mkdir(parents=True, exist_ok=True)
        return self

    def with_systemd(self, bus: bool = True) -> FakeLinux:
        (self.sysroot / "run" / "systemd" / "system").mkdir(parents=True, exist_ok=True)
        if bus:
            self.flag("user_bus")
        return self

    def with_tools(self, *names: str) -> FakeLinux:
        for n in names:
            _exe(self.bin / n, (self.tools / n).read_text(encoding="utf-8"))
        return self

    def without(self, *names: str) -> FakeLinux:
        for n in names:
            (self.bin / n).unlink(missing_ok=True)
        return self

    def with_local(self, *names: str) -> FakeLinux:
        """Kit tools in ~/.local/bin, where their installers put them; the
        folder joins PATH, as a login shell's profile does."""
        for n in names:
            _exe(self.home / ".local" / "bin" / n, (self.tools / n).read_text(encoding="utf-8"))
        self.local_bin_on_path = True
        return self

    def with_hooks_on(self) -> FakeLinux:
        p = self.home / HOOKS_FILE
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(HOOKS_ON_TEXT + "\n", encoding="utf-8")
        return self

    def hooks_on(self) -> bool:
        p = self.home / HOOKS_FILE
        return p.is_file() and '"hooks": true' in p.read_text(encoding="utf-8")

    def system_tools(self) -> FakeLinux:
        """What apt gives, and uv and Python: the checks' system rows, found."""
        self.with_systemd().with_tools(*ALL_TOOLS)
        self.flag("portaudio")
        self.flag("python")
        return self

    def everything(self) -> FakeLinux:
        """Every row of the check found: the system's, then the kit's."""
        self.system_tools().with_local(*KIT_TOOLS).with_hooks_on()
        for f in ("kit", "setup", "plugin", "market", "ears_model", "services"):
            self.flag(f)
        return self

    # --- running it -----------------------------------------------------------
    def env(self) -> dict[str, str]:
        path = [self.sys, self.bin]
        if self.local_bin_on_path:
            path.append(self.home / ".local" / "bin")
        path.append(self.utils)
        env = {
            "HOME": str(self.home),
            "PATH": ":".join(str(d) for d in path),
            "SESSIONKIT_SYSTEMCTL": str(self.sys / "systemctl"),
            "SESSIONPLATFORM_SYSTEMCTL": str(self.sys / "systemctl"),
            "STUB_STATE": str(self.state),
            "STUB_CALLS": str(self.calls),
            "STUB_MIC_ENV": str(self.mic_env),
            "STUB_BIN": str(self.bin),
            "STUB_TOOLS": str(self.tools),
            "NO_COLOR": "1",
            "TERM": "dumb",
            "LANG": "en_US.UTF-8",
        }
        env.update(self.extra_env)
        return env

    def _calls(self) -> list[str]:
        if not self.calls.exists():
            return []
        return self.calls.read_text(encoding="utf-8").splitlines()

    def run(self, *args: str) -> Result:
        start = len(self._calls())
        p = subprocess.run(
            [BASH, str(self.script), *args],
            env=self.env(),
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            start_new_session=True,
            timeout=60,
            check=False,
        )
        return Result(p.returncode, p.stdout + p.stderr, self._calls()[start:])

    def run_stdin(self, *args: str) -> Result:
        """`curl ... | bash -s -- ARGS` with no terminal at all."""
        start = len(self._calls())
        with self.script.open("rb") as stdin:
            p = subprocess.run(
                [BASH, "-s", "--", *args],
                env=self.env(),
                cwd=self.root,
                stdin=stdin,
                capture_output=True,
                start_new_session=True,
                timeout=60,
                check=False,
            )
        out = (p.stdout + p.stderr).decode("utf-8", "replace")
        return Result(p.returncode, out, self._calls()[start:])

    def run_tty(self, *args: str, answers: tuple[str, ...] = ()) -> Result:
        """`cat install.sh | bash -s` on a terminal: stdin is the pipe, and
        each answer goes to the terminal when a question shows ([Y/n] or
        [y/N]). Result.at_prompt is calls.log as it stood at the first question."""
        start = len(self._calls())
        pid, fd = pty.fork()
        if pid == 0:  # the child: its controlling terminal is the pty
            try:
                os.chdir(self.root)
                cmd = 'cat "$0" | "$1" -s -- "${@:2}"'
                os.execve(BASH, [BASH, "-c", cmd, str(self.script), BASH, *args], self.env())
            finally:
                os._exit(127)
        out = b""
        sent = 0
        at_prompt = None
        deadline = time.monotonic() + 60
        question = re.compile(rb"\[[Yy]/[Nn]\] ")
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                out += chunk
            if sent < len(answers) and len(question.findall(out)) > sent:
                if at_prompt is None:
                    at_prompt = self._calls()[start:]
                os.write(fd, answers[sent].encode() + b"\n")
                sent += 1
        os.close(fd)
        _, status = os.waitpid(pid, 0)
        text = out.decode("utf-8", "replace").replace("\r\n", "\n")
        return Result(os.waitstatus_to_exitcode(status), text, self._calls()[start:], at_prompt)

    def tree(self) -> list[tuple[str, str, str]]:
        """Every path under the scratch root but calls.log: equal before and
        after = nothing written."""
        rows = []
        for p in sorted(self.root.rglob("*")):
            if p in (self.calls, self.mic_env):
                continue
            rel = str(p.relative_to(self.root))
            mode = oct(p.lstat().st_mode)
            if p.is_symlink():
                rows.append((rel, mode, "-> " + os.readlink(p)))
            elif p.is_file():
                rows.append((rel, mode, hashlib.sha256(p.read_bytes()).hexdigest()))
            else:
                rows.append((rel, mode, "dir"))
        return rows
