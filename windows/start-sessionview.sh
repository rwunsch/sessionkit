#!/bin/bash
# Open sessionview in this terminal, from the clones beside this repository.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PATH="$root/.venv-win/Scripts:$PATH"
export SESSIONTOOLS_PYTHON="$root/.venv-win/Scripts/python.exe"
export SESSIONVIEW_PYTHON="$SESSIONTOOLS_PYTHON"
unset TMUX TMUX_PANE PSMUX PSMUX_SESSION
exec "$root/sessionview/bin/sessionview" "$@"
