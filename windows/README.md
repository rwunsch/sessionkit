# Session Kit on Windows (experimental)

No WSL needed. Expects, under one folder: the Session Kit clones, `speech-win/` (two venvs, models, `run.py`, the two server scripts) and `models/silero_vad.onnx`. Needs psmux, Git Bash, ffmpeg and an NVIDIA GPU.

    python windows/kit.py install     once: builds .venv-win
    windows\START.cmd AGENT          speech, voice for AGENT, sessionview
    windows\STOP.cmd

Speech ports are 2122 (recogniser) and 8980 (voice). `speech-win/` is not in git yet.
