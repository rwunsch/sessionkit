# Session Kit roadmap

Things to look into. Each entry says what it is, why it matters, and what is not known yet.

## Rex as Session Kit's terminal multiplexer

Robert asked for it (by phone, 2026-12-24): "We need to look into REX as multiplexer for
the terminal for SessionKit." Our reading of "REX", not confirmed with him: **Rex by
Superlogical**, a terminal emulator and multiplexer in one.

**What it is**, from third-party write-ups only (no official page was found):

- The terminal and the multiplexer are one program, not a multiplexer inside a terminal.
  A server holds the sessions and sends raw terminal output to the client.
- Sessions keep running when the window closes, and can be attached again.
- Clients for macOS and Windows; the server also runs on Linux and FreeBSD.
- A Lua config and a CLI; each terminal gets environment variables such as `REX_SESSION`
  and `REX_BLOCK`.
- Proprietary, free to use, source not public.

**Why it matters for Session Kit:**

- Session Kit is built on tmux. On native Windows the stand-in is psmux, where every
  session is its own server, pane ids repeat per server, and mouse bindings do not work.
  sessionview's frame does not run there yet. A multiplexer that is native on Windows,
  macOS and Linux alike could remove that split.
- sessiontools (`session start`, `session list`, pane state) and sessionview talk to tmux
  through its CLI and formats. Rex would need the same: start a session in a pane, list
  panes with their processes, read a pane's screen, send keys, and stable ids.

**To find out, smallest first:**

1. Confirm with Robert that Rex by Superlogical is the one meant.
2. Read Rex's CLI: can it list sessions and panes with their process ids, address a pane
   by a stable id across servers, read a pane's screen, and send keys and text?
3. Map sessiontools' tmux calls (`sessiontools/tmux.py`, `start/pane.py`, `pane_state`)
   and sessionview's onto Rex's CLI, and list what has no match.
4. Decide whether a pluggable multiplexer backend is worth it (tmux, psmux, Rex), the
   same seam the Maestro note proposes for terminals
   (docs-local/maestro-into-sessionkit/README.md).

**Open:** its licence (proprietary) fits poorly as a hard dependency of an AGPL kit; it
would be one backend among several, never the only one.

**Assessment (2026-12-24, from third-party write-ups, beta era, not the official docs):**

| Session Kit needs | tmux | psmux | Rex as reported |
|---|---|---|---|
| start a session in a pane | yes | yes | likely, not confirmed |
| list panes with their process (session list matches by process chain) | `#{pane_pid}` | yes | `rex ls --json`; pids UNKNOWN |
| stable pane ids | yes | no, they repeat per server | `-b <label-or-id>` |
| read a pane's screen | `capture-pane` | yes | `rex capture` |
| send keys and text | `send-keys` | yes | `rex send`, `rex send-key` |
| native on Windows, macOS, Linux | macOS, Linux | Windows | macOS + Windows clients, server on Linux too |

Benefit: Windows stops being the odd one out (psmux's repeating pane ids and missing mouse
are what blocks sessionview's frame there); sessions outlive a closed window; it is aimed
at agents reading and driving each other's panes. Cost and risk: proprietary and new;
whether `rex ls --json` gives each pane's process id decides whether `session list` and pane
state can work; sessionview's frame overlaps Rex's own UI; the real work is a multiplexer
backend seam in sessiontools and sessionview (with or without Rex). Verdict: worth it as an
optional backend, mainly for Windows, not as the base. Cheapest decisive step: install Rex
on the laptop (needs Robert's yes) and test the five rows above, pane process ids first.

**Tested 2026-12-24 (Robert's yes), Rex 1.0.1 for Linux amd64 in WSL**, the official
release archive (SHA-256 checked), run as an isolated foreground server (own socket and
state dir, `--restore=false`, CLI with `--autostart=false`), then stopped and removed:

| Need | Rex command | Result (n=1 each) |
|---|---|---|
| start a session with a program | `rex new NAME --cwd DIR -- bash` | works; `--json` gives session, window and block ids |
| stable, unique ids | `block:<uuid>` | unique across sessions (psmux's ids repeat per server) |
| a pane's process | not in `rex block ls --json`; `rex block call -b ID process` | gives the foreground process with its pid (matched the shell's pid); every process in a block also carries `REX_BLOCK=<id>` in its environment |
| read the screen | `rex capture -b ID --trim` | works, UTF-8 intact |
| send text and keys | `rex send -b ID TEXT`, `rex send-key -b ID enter` / `ctrl+c` | works; `--submit` (in the docs) is not in 1.0.1 |

So the decisive question is answered: Session Kit can find which block a session runs in
(one `process` call per block, or `REX_BLOCK` from the process's environment on Linux and
macOS).

**Tested on native Windows the same day**, `rex-windows-amd64.zip` 1.0.1 (SHA-256 checked;
the zip holds rex.exe and Microsoft's OpenConsole.exe; no MSI, no admin, no winget source),
an isolated foreground server on its own named pipe and state dir: `rex new ... -- pwsh`
works; block ids are UUIDs; `rex block call -b ID process` gives the foreground pid and path
(pwsh.exe); `rex send` + `send-key enter` runs a command and `rex capture` reads it back
with UTF-8 intact; `send-key ctrl+c` interrupts a running `Start-Sleep 30`. All five rows
hold on Windows too (n=1 each). It also wrote `%LOCALAPPDATA%\rex\host-id` outside the
state dir (removed). Not tested yet: mouse and UI, attaching a client, and whether a session
started through Rex keeps Claude Code's hooks and Git Bash working. Notes: `rex server install` (the default of the --user script) sets up a service
at boot, so it was not used; even with `--state-dir`, Rex wrote `~/.local/state/rex`
(host-id, machine-owner), which was removed after the test.

**Decision 2026-12-24 (Robert): optional backend only, because it is not open source.**
Rex is free but proprietary: its terms can change, there is no source to fix or fork, and it
cannot ship inside the AGPL kit. So it may be an optional backend that a person installs
themselves, never bundled and never required; the kit must run fully on open multiplexers
(tmux; psmux, MIT, on Windows). The work that makes that possible is a multiplexer backend
seam in sessiontools and sessionview; Rex would be one adapter behind it (stable block ids,
`rex block call process` for pane processes), as could another open multiplexer later.
