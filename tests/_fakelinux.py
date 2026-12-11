"""A fake Linux for install.sh --check: a scratch system root, stub tools and
calls.log, as tests/_fakemac.py is for the Mac.

On Linux the script reads four paths, each under its LINUX_ROOT:
/etc/os-release, /proc/version, /mnt/wslg and /run/systemd/system (and
looks for ldconfig under /sbin and /usr/sbin when it is not on PATH). The
copy under test points LINUX_ROOT at a scratch folder: the one line it
changes, as the fake Mac's copy changes BREW_PATHS.

Every command the check runs is a stub that appends its argv to calls.log.
PATH holds the stubs and a few real read-only utilities, linked one by one
(READ_ONLY_UTILS), and nothing else: no /usr/bin, so no real systemctl,
apt, sudo or tmux of the machine running the tests can answer. Stubs named
sudo, apt and apt-get are on PATH too, so a run that called one would show
it in calls.log. SESSIONKIT_SYSTEMCTL, the kit's systemctl seam, names the
stub systemctl as well. No test here ever reaches the real systemctl: the
machine running them may have live user services.

Shared by tests/test_install_linux.py and tests/test_doctor.py.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from _fakemac import BASH, LOG, SOURCE, SYSTEM_PATH, Result, _exe

# The real utilities the script and the stubs need, and no more.
READ_ONLY_UTILS = ("cat", "grep", "basename", "head", "tr")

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
    # Never to be called: a call shows in calls.log.
    "sudo": LOG + "exit 1\n",
    "apt": LOG + "exit 1\n",
    "apt-get": LOG + "exit 1\n",
}

TOOL_STUBS = {
    "uv": LOG
    + """case "$1 $2" in
  "--version "*) echo "uv 0.13.13 (stub)" ;;
  "python find")
    if [ -f "$S/python" ]; then echo "$STUB_TOOLS/python3.14"; exit 0; fi
    echo "error: No interpreter found for Python >=3.11 in managed installations or search path" >&2
    exit 2 ;;
esac
""",
    "python3.14": LOG + 'echo "Python 3.14.0"\n',
    "tmux": LOG + 'echo "tmux 3.4"\n',
    "ffmpeg": LOG + 'echo "ffmpeg version 6.1.1"\n',
    "notmuch": LOG + 'echo "notmuch 0.38.3"\n',
    "pactl": LOG + 'echo "pactl 16.1"\n',
    "git": LOG + 'echo "git version 2.43.0"\n',
    "settled": LOG,
}

# What a whole Linux has: each tool on PATH.
ALL_TOOLS = ("uv", "tmux", "ffmpeg", "notmuch", "pactl", "git")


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
        self.extra_env: dict[str, str] = {}
        for d in (self.home, self.state, self.bin, self.utils, self.sysroot / "etc", self.sysroot / "proc"):
            d.mkdir(parents=True, exist_ok=True)
        for name, text in SYSTEM_STUBS.items():
            _exe(self.sys / name, "#!/bin/bash\n" + text)
        for name, text in TOOL_STUBS.items():
            _exe(self.tools / name, "#!/bin/bash\n" + text)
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

    def everything(self) -> FakeLinux:
        self.with_systemd().with_tools(*ALL_TOOLS)
        self.flag("portaudio")
        self.flag("python")
        return self

    # --- running it -----------------------------------------------------------
    def env(self) -> dict[str, str]:
        env = {
            "HOME": str(self.home),
            "PATH": ":".join(str(d) for d in (self.sys, self.bin, self.utils)),
            "SESSIONKIT_SYSTEMCTL": str(self.sys / "systemctl"),
            "STUB_STATE": str(self.state),
            "STUB_CALLS": str(self.calls),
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

    def tree(self) -> list[tuple[str, str, str]]:
        """Every path under the scratch root but calls.log: equal before and
        after = nothing written."""
        rows = []
        for p in sorted(self.root.rglob("*")):
            if p == self.calls:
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
