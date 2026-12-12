# Live user: verified on 8 TUI projects (2026-12-11)

Rules from real user feedback on 8 identical TUI scanners (Textual 8.2.8,
macOS, Russian keyboard layout). If you're building a TUI — go through this list before shipping.

## Keyboard: the Russian layout breaks Ctrl combinations
- In terminals with the kitty/enhanced keyboard protocol (Ghostty, Kitty, Warp, WezTerm, iTerm2
  with the option) the key name = the character of the active layout: Ctrl+C arrives as `ctrl+с`,
  Ctrl+Q as `ctrl+й`. **textual.keys has no Cyrillic normalization** — a `ctrl+c` binding silently
  doesn't fire (no cancel, no quit, no copy). Verified: the user pressed Ctrl+C/Ctrl+Q —
  "doesn't work" in all 8 projects; in a `script` PTY (plain bytes \x03/\x11) the same bindings work.
- Fix: bind both layouts — `Binding('ctrl+c,ctrl+с', 'quit')`, `'ctrl+q,ctrl+й'`,
  `'super+c,super+с'`. Cheap, harmless, cross-layout.
- Even on a regular terminal: the default Screen binding `ctrl+c → copy_text` has priority;
  without a selection it raises `SkipAction` and falls through, but to guarantee
  quit/cancel — set `priority=True` on your ctrl+c (exp01/exp06/exp08 do this).
- `Ctrl+C` in a single-purpose utility = QUIT, not "cancel the scan": cancel-without-quit
  reads as "doesn't work" to the user (pressed it, nothing happened).

## Copying text
- Mouse selection: `ALLOW_SELECT = True` (Textual 8 default); copying by default is
  `super+c`/`ctrl+c` on a selection. But `App.copy_to_clipboard` sends **OSC 52** — per Textual's
  docstring it "does not work on macOS Terminal" (Terminal.app ignores it). User: "impossible
  to copy text, Cmd+C doesn't work" — that's why.
- Fix: your own copy action with a `subprocess.run(['pbcopy'], input=text, text=True)` fallback
  on macOS; plus a separate "copy the log" key (e.g. `y`), not only mouse selection.
- There's no ready-made "copy the whole screen" — do it yourself (log in memory → pbcopy/OSC52).

## Start and mouse
- Single-purpose utility (scanner, deploy, migration): **autostart on launch**. A separate
  "start" key and selection modals are an anti-pattern: the user already did everything
  (ran the command). Repeat with `r`/`enter` AFTER completion/cancellation.
- Mouse users expect buttons: a footer with actionable buttons is a plus, but doesn't replace autostart.

## Resize
- Give the card `min-height`/`min-width` (not only `max-height`): shrinking the window to 1–2 lines
  breaks composition, and part of the UI disappears when the size comes back (a real exp02 bug —
  the user caught it by max vertical compression).
- Resize test: `app.resize((40,8))` → `app.resize((120,35))` → the card and log render.

## Background/rain (weak spots a live user finds)
- Don't thin out spawning "for aesthetics": `spawn_chance=0.04` → 3 visible drops on screen
  ("brewed tea while waiting — almost no rain"). Density ≥1–2 drops/column, continuous respawn
  after a drop falls.
- Line-shift animations (scrolling line/log) look "jumpy" — a drop must be its own particle
  with a float position.
- Trails of 3–5 cells read as "stripes"; the benchmark is `rows/3`, max 14.
- ANSI `green` is almost black: main text is lighter (`#33ff66` range), otherwise the user
  complains about contrast. Dark green is only OK for the background/decoration.
- Rain speed — an argument/constant (`--speed`), not hardcoded: tastes differ.
- "Glass" transparency through the card doesn't composite in a live terminal (see 8.x deltas) —
  don't promise it to the user: design a dark panel + animation around it.

## Interface review methodology (experiment)
- An LLM judge with the same model that built the UI smooths everything toward 8.2–8.8;
  the live user spread the same projects 4–10. Judge with: a different model + forced ranking +
  the live-user checklist (layout, copying, mouse resize, mouse/buttons, autostart, background density, contrast).
- An agent rationalizes its own feedback ("frames drifted" → "rasterization artifact" after
  zooming into a downscaled PNG, while the user sees a real defect): verify anything suspicious
  on the originals, not on downscaled copies.