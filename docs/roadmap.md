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
