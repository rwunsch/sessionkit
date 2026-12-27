"""The two native speech servers: start | stop | status.

They live in <root>/speech-win (venv-stt, venv-tts, models, run.py and the
two server scripts)."""
import os, subprocess, sys, time, urllib.request
from pathlib import Path

HOME = Path(__file__).resolve().parents[2] / "speech-win"
SERVERS = {   # name: (port, venv, extra env, arguments)
    "stt": (2122, "venv-stt", {},
            ["faster-whisper-server.py", "--port", "2122", "--model", "small", "--device", "cuda"]),
    "tts": (8980, "venv-tts", {"ONNX_PROVIDER": "CUDAExecutionProvider"},
            ["kokoro-onnx-server.py", "--host", "127.0.0.1", "--port", "8980",
             "--model-dir", "models/kokoro", "--require-gpu"]),
}
MINE = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and "
        "$_.CommandLine -match 'run\\.py (faster-whisper|kokoro-onnx)-server' }")


def up(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def start() -> int:
    for name, (port, venv, extra, args) in SERVERS.items():
        if up(port):
            print(f"{name}: already up on {port}")
            continue
        log = open(HOME / f"{name}.log", "w")
        subprocess.Popen([str(HOME / venv / "Scripts" / "python.exe"), "run.py", *args], cwd=HOME,
                         env={**os.environ, "PYTHONUTF8": "1", **extra}, stdin=subprocess.DEVNULL,
                         stdout=log, stderr=subprocess.STDOUT,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
        print(f"{name}: starting on {port}")
    end = time.monotonic() + 300          # the first load can take two minutes
    while time.monotonic() < end:
        if all(up(s[0]) for s in SERVERS.values()):
            print("speech servers ready")
            return 0
        time.sleep(3)
    print(f"speech servers not ready; see the .log files in {HOME}")
    return 1


def stop() -> int:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    MINE + " | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"])
    print("speech servers stopped")
    return 0


def status() -> int:
    for name, (port, *_) in SERVERS.items():
        print(f"{name} {port}: {'up' if up(port) else 'down'}")
    return 0


if __name__ == "__main__":
    do = {"start": start, "stop": stop, "status": status}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    sys.exit(do() if do else print(__doc__) or 2)
