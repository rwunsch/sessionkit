"""Session Kit natively on Windows: install | start --agent NAME | status | stop.   (python 3.11+, Windows)

install  a venv beside the clones with the four packages (pip fetches their dependencies)
start    the five voice services as scheduled tasks, the Aukey microphone, listening on
stop     listening off, the tasks and every process of theirs gone
Settings, mail and logs are the account's own: %USERPROFILE%\\.sessionkit."""
import argparse, json, os, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# HERE is <root>/sessionkit/windows: the clones are siblings under <root>
ROOT = HERE.parents[1]
VENV, SRC, SILERO = ROOT / ".venv-win", ROOT, ROOT / "models" / "silero_vad.onnx"
PY = VENV / "Scripts" / "python.exe"
DONE = VENV / "sessionkit-installed"
SETTINGS = Path.home() / ".sessionkit" / "voice" / "settings"
# the native speech servers (speech.py); not 2022/8880, which WSL forwards
STT, TTS = "http://127.0.0.1:2122/v1", "http://127.0.0.1:8980/v1"
SERVICES = "keeper,mouth,mail,sounds"


def env() -> dict:
    """The kit's programs first on PATH, nothing by PYTHONPATH, UTF-8, and the hooks' own python."""
    e = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
    e.update(PATH=f"{VENV / 'Scripts'};{e.get('PATH', '')}", PYTHONUTF8="1", EARS_SILERO_ONNX=str(SILERO),
             SESSIONTOOLS_PYTHON=str(PY), EARS_CALLS="0", EARS_RECORD="0")
    return e


def installed() -> None:
    """Stops in words when the kit is not (wholly) here: the mark is written at the end of install."""
    if not DONE.exists():
        raise SystemExit("Session Kit is not installed here yet, or its installation did not finish.\n"
                         f"Run this first:  {Path(sys.executable).name} \"{HERE / 'kit.py'}\" install")


def run(*a, check=True) -> int:
    print(">", *a, flush=True)
    rc = subprocess.run([str(x) for x in a], env=env(), stdin=subprocess.DEVNULL).returncode
    if check and rc:
        raise SystemExit(f"stopped: that step failed (exit {rc}); the reason is above. After fixing it, run the same command again.")
    return rc


def put(name: str, **new) -> None:
    """NEW keys into a settings file, the others kept, whole or not at all."""
    SETTINGS.mkdir(parents=True, exist_ok=True)
    f = SETTINGS / name
    now = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    t = f.with_suffix(".part")
    t.write_text(json.dumps({**now, **new}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(t, f)


def install(a) -> None:
    DONE.unlink(missing_ok=True)
    if not PY.exists():
        run(sys.executable, "-m", "venv", VENV)
    pk = [SRC / p for p in ("sessionplatform", "sessiontools", "sessionmail")] + [f"{SRC / 'sessionvoice'}[capture]"]
    run(PY, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *(x for p in pk for x in ("-e", p)))
    run(PY, "-c", "import sessionplatform.shell, sessiontools, sessionmail.message, ears.services, mouth.player; print('imports ok')")
    speech(a.voice)
    DONE.write_text("ok\n", encoding="utf-8")
    status(a)


def speech(voice: str) -> None:
    """Which server speaks: without this file the mouth asks another one (seen 2026-12-24)."""
    put("mouth.json", tts={"url": TTS, "model": "kokoro"}, voice=voice)


def microphone(want: str) -> str:
    out = subprocess.run([str(PY), "-c", "from ears import winaudio; print(*(winaudio.names('input') or []), sep='\\n')"],
                         env=env(), capture_output=True, encoding="utf-8", timeout=30).stdout.splitlines()
    hit = [n for n in out if want.lower() in n.lower()]
    if len(hit) != 1:
        raise SystemExit(f"stopped: {len(hit)} microphones match {want!r}: {out}")
    return hit[0]


def start(a) -> None:
    installed()
    mic = None if a.silent else microphone(a.mic)
    put("ears.json", listen=not a.silent, record=False, final={"url": STT}, **({"input": mic} if mic else {}))
    speech(a.voice)
    try:
        run(PY, "-m", "ears.cli", "services", "install", "--only", SERVICES, "--agent", a.agent)
    except BaseException:
        stop(a)
        raise
    print(f"started: {mic} is listening for {a.agent}" if mic else f"started for {a.agent}; listening is off (--silent)")


def status(a) -> int:
    installed()
    return run(PY, "-m", "ears.cli", "services", "status", check=False)


def stop(a) -> None:
    if not PY.exists():            # else always: a half installation may have services running
        installed()
    if subprocess.run([str(PY), "-c", "import ears.services, sessionplatform.procs"], env=env(), capture_output=True).returncode:
        q = subprocess.run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout
        n = q.count("\\sessionkit\\")
        print("The installation here did not finish, so nothing of it can run." if not n else
              f"The installation here is damaged, but {n} of its scheduled tasks exist. Run install again, then stop.")
        raise SystemExit(1 if n else 0)
    if (SETTINGS / "ears.json").exists():
        put("ears.json", listen=False)
        time.sleep(3)                       # the keeper ends its listener itself
    run(PY, "-m", "ears.cli", "services", "uninstall", check=False)
    left = subprocess.run([str(PY), "-c", LEFT], env=env(), capture_output=True, encoding="utf-8", timeout=60)
    print(left.stdout.strip() or left.stderr.strip())


LEFT = """
import os, sys
from sessionplatform import procs
me, words = sys.prefix.lower(), ('ears.', 'mouth', 'ears-mail', '-sounds', 'services.supervise')
def mine():
    # started from this venv, and whatever those started (a venv's python.exe is a launcher)
    every = [q for q in procs.running() if q.pid not in (os.getpid(), os.getppid())]
    got = {q.pid for q in every if me in ' '.join(q.argv).lower() and any(w in ' '.join(q.argv) for w in words)}
    while more := {q.pid for q in every if q.ppid in got} - got: got |= more
    return got
for pid in mine():
    try: procs.end(pid, hard=True)
    except OSError: pass                    # ended with its parent
print('voice processes left:', len(mine()))
"""

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="do", required=True)
    sub.add_parser("status"); sub.add_parser("stop")
    i = sub.add_parser("install"); i.add_argument("--voice", default="am_puck")
    s = sub.add_parser("start")
    s.add_argument("--agent", required=True, help="the native session's seat: who is woken by name")
    s.add_argument("--silent", action="store_true", help="the services alone, no microphone opened")
    s.add_argument("--mic", default="Aukey"); s.add_argument("--voice", default="am_puck")
    a = p.parse_args()
    if os.name != "nt":
        raise SystemExit("this is for native Windows")
    {"install": install, "start": start, "status": status, "stop": stop}[a.do](a)
