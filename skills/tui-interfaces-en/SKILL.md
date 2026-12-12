---
name: tui-interfaces
description: Use when building a terminal UI. Decoupled domain/use-case/UI architecture plus Textual recipes: layered screens, custom animated widgets, reactive state, worker lifecycle, tests without a terminal.
version: 1.0.0
license: Apache-2.0
metadata:
  hermes:
    tags: [tui, textual, terminal-ui, rich, asyncio, python]
    related_skills: []
---

# Eye-catching TUIs: architecture + Textual recipes

Battle-tested on the stw-probbus project (f_ckbus) — a Modbus port scanner with a Matrix TUI:
katakana rain across the whole terminal and a semi-transparent progress card on top.
Full reference implementation: `stw_probbus/tui.py`; runnable skeleton: `templates/matrix_tui_skeleton.py`.

## When to use

Long CLI operations you want to look "alive" and beautiful: scanners, migrations,
deploys, builds, simulations, progress with an event log. If the operation is shorter than
a couple of seconds — you don't need a TUI, plain rich progress is enough.

## 1. Architecture: UI — a thin layer over a use case

```
domain.py     pure types: enum verdicts, frozen dataclass — no I/O, no UI
scanner.py    use case: async function, communicates via callbacks — knows neither network nor UI
transport.py  the only place with real I/O; type Probe = Callable[[Params, Item], Awaitable[Status]]
app.py        composition root: CLI (typer) + rich output
tui.py        second frontend: Textual
```

Rules:

- **Logic never imports the UI.** The interface attaches to the logic through callbacks
  `on_found(item, status)` / `on_batch_scanned(count)` — rich mode and TUI both hook into
  the same core; the `--tui/--no-tui` flag comes for free.
- **A verdict is an enum, not a bool.** "Port open" and "response received" are different facts;
  bool folds them together and data gets lost (field case: an open "silent" port).
- **The I/O function is a parameter, not an import** (Probe is injected into the use case).
  In tests it is replaced by an async stub: tests are fast and never touch the network.
- **The TUI entry point is a pure function**: `run_scan_tui(*, params, ...) -> ScanResult`;
  after `app.run()` the result is read from `app._result`. The CLI wrapper (exit code)
  layers on top without duplication.
- Everything the interface draws lives in the interface; everything that computes lives outside it.

## 2. UI wiring: callbacks in one event loop, worker, cancellation

- Scanning runs in a Textual worker: in `on_mount` →
  `self.run_worker(self._scan(), name='scan', group='scan', exclusive=True)`.
- Callbacks arrive in **the same asyncio loop** the app runs in — they only need to assign
  reactive fields, redraw happens by itself. No threads, no locks, no explicit refresh
  from business logic.
- Cancellation with a single binding for three keys:

```python
BINDINGS = [Binding('escape,ctrl+q,ctrl+c', 'cancel', 'Cancel')]

def action_cancel(self) -> None:
    self.workers.cancel_group(self, 'scan')
    self.exit()
```

- In the worker — clean cancellation: catch `asyncio.CancelledError`, write "scan aborted"
  to the log, re-raise (`raise`).
- Import the use case **inside the worker** (at the start of `_scan`), not at module top:
  this breaks the import cycle tui → scanner → app → tui.

## 3. Depth: layers instead of manual composition

The whole "animation under the card" trick is two layers in CSS, no manual positioning:

```css
Screen { layers: rain panel; align: center middle; background: #050a05; }
/* background: absolute widget covering the terminal, rain layer */
MatrixRain { layer: rain; position: absolute; width: 100%; height: 100%; }
/* card: its own panel layer, centered by the Screen itself */
StatusCards { layer: panel; width: 66; max-width: 90%; background: rgba(8, 16, 10, 0.55); }
```

- `align: center middle` on Screen centers the card; the background widget is absolute — it
  takes no part in layout.
- A semi-transparent `rgba` card background + `border: round` gives a "frosted glass" effect
  over the animation.
- Border titles: `self.border_title = 'progress'` in `on_mount`, alignment/color in CSS
  (`border-title-align: left; border-title-color: #eafff0;`).

## 4. Custom animated widget (matrix rain)

The performance secret — the widget renders itself via `render_line(y) -> Strip`, without
hundreds of child Labels. The timer is `set_interval(1 / FPS, advance)` + `self.refresh()`
once per frame.

```python
class MatrixRain(Container):
    def on_mount(self) -> None:
        self.set_interval(1 / 15, self._advance)
    def on_resize(self) -> None:
        self._drops = [self._Drop(col, rows) for col in range(self.size.width)]
    def render_line(self, y: int) -> Strip:
        ...  # assemble a Strip from Segments per column
```

Performance rules (all verified on f_ckbus):

- **Particles are a class with `__slots__`**, the head position is a `float`, moved by
  `head += speed * dt` — speed does not depend on FPS.
- **Precomputed `Style` objects** for the trail (a list of color strings built once at
  import) — don't parse colors every frame.
- **Segment coalescing**: neighboring columns with the same style merge into one `Segment` —
  the Strip stays compact, drawing is cheap.
- **`_BLANK_STYLE = Style()` is mandatory** — a `Segment` without a style breaks Textual's
  internal filters.
- **Liveness limits**: FPS ≈ 15 (smoothness vs CPU), trail length ≤ `rows/3` and ≤ 14,
  `random` (not `secrets`) for decoration — document this in the docstring with `# noqa: S311`.
- **Trail length follows window height** (live-user idea): `tail = clamp(rows // 3, 3, 14)`,
  recompute in `on_resize` — short window → short drops, tall → long drops.
  Density ≥1–2 drops/column with continuous respawn after a drop falls — a "sparse rain"
  (3 visible drops) reads as a bug to users.

The liveness units that make rain look "like in the movies": the drop head is near-white
(`#eafff0`, bold), the trail fades in a 6-shade accent gradient, trail glyphs flicker with
~35% probability, some drops start above the screen (not all enter from the top in sync).

## Theme: ask the user before writing code

One question to the user before coding (or use the default if they say "your call"):

- **Accent color**: default is matrix green (`#00ff41` family), any color works.
  The palette derives from the accent: drop head/important stuff = light shade of the accent
  (near-white), trail = fading accent gradient; warnings = yellow (don't change).
- **Background**: black (default) or colored (a dark accent tint across the whole screen).
- **Borders**: white (default, as in f_ckbus) or in the accent color.
  The combinations are independent — 2×2: {black, colored background} × {white, colored borders}.
- **Presets**: `matrix` (green / black background / white borders — f_ckbus reference),
  `holo` (cyan / colored background / colored borders), `amber` (amber / black background / white borders).
  The choice is a constant / `--accent` / env, not hardcoded; `NO_COLOR` stays top priority.
- If the task is a single-purpose utility in the f_ckbus style and the user gave no
  preference — take `matrix` and don't waste a question.

## 5. Status panel: reactive + watchers, ProgressBar, RichLog

Declare reactive fields — then only assign them from callbacks:

```python
scanned: reactive[int] = reactive(0)
found_count: reactive[int] = reactive(0)

def watch_scanned(self, scanned: int) -> None:
    self.query_one(ProgressBar).update(progress=scanned)

def watch_found_count(self, _found: int) -> None:
    self._render_stats()

def report_found(self, port: int, status: PortStatus) -> None:
    self.query_one(RichLog).write(f'[bold #eafff0]>>>[/] [bold #00ff41]{port}[/]')
    self.found_count += 1
```

- `ProgressBar(total=..., show_eta=True, show_percentage=True, gradient=Gradient(...))` —
  the fill gradient is a `Gradient` object from `textual.color`.
- `RichLog(max_lines=N, markup=True)` — ring buffer of the last N lines + rich markup in
  `write()`; the log manages itself, no manual trimming.
- Statistics (speed, counters) recompute in watchers — a single point.

## 6. TUI tests without a terminal

Textual does this out of the box — `run_test` + `pilot`:

```python
async with app.run_test(size=(80, 24)) as pilot:
    await pilot.pause(0.3)                # a couple of animation frames
    rain = app.query_one(MatrixRain)
    text = rain.render_line(5).text
    assert text.strip() and len(text) == 80
```

- **Probe stubs via DI**: `async def probe(_params, port): await asyncio.sleep(0.005); return statuses.get(port, PortStatus.CLOSED)` — the test runs the whole scenario without the network.
- **Geometry**: card centered — `region = app.query_one(StatusCards).region; abs(region.center.x - W/2) <= 1` (1-cell tolerance because of even widths).
- **Rain**: the rendered line is non-empty and spans the full width (proves the background is alive, not all spaces).
- **Worker completion**: loop `pilot.pause(0.1)` until `len(app.workers)` is 0; then check final reactive fields and the result.
- **Cancellation**: a "slow" probe (`sleep(30)`) + `await pilot.press('escape')` — the app closes without errors.

## 7. Pitfalls (paid for in blood)

1. **A `Segment` without a style breaks Textual's filters** — always use `Style()` for empty cells.
2. **Half-width katakana (U+FF71–FF9D) is exactly 1 terminal cell**; full-width ideographs
   break the grid. The terminal needs a font: Fira Code, JetBrains Mono, Sarasa Mono, any Nerd Fonts.
3. **Library noise ≠ app bug.** A scanner pounds thousands of dead ports, and pymodbus
   logs ERROR for each — thousands of junk lines in both interfaces. Fix:
   `logging.getLogger('pymodbus').setLevel(logging.CRITICAL)` in the adapter, with a comment why.
4. **Parallelism vs `RLIMIT_NOFILE`**: large batches give `EMFILE` and false "not found".
   Trim the batch with headroom for the process: `min(requested, limit - 64)`, print a yellow warning.
5. **Heavy dependencies — lazy import** (pymodbus pulls pydantic): inside the function so
   `--help` and argument validation work without them.
6. **`random` is for decoration only**, not cryptography: mark `# noqa: S311` and explain in the docstring.
7. **Don't proliferate bool flags in results**: verdicts are enums (CLOSED / OPEN / MODBUS) — extensible without pain.
8. **The Russian layout breaks Ctrl combinations** (verified by a live user on 8 projects):
   in terminals with the kitty protocol (Ghostty, Kitty, Warp) Ctrl+C arrives as `ctrl+с`,
   Ctrl+Q as `ctrl+й`, and the textual binding silently doesn't fire — bind BOTH layouts
   (`'ctrl+c,ctrl+с'`), and put `priority=True` on your ctrl+c (the default Screen binding
   `ctrl+c → copy_text` intercepts; without a selection it falls through via SkipAction).
9. **Copying from a TUI**: `copy_to_clipboard` sends OSC 52 and per Textual's docstring "does not
   work on macOS Terminal" — you need a `pbcopy` fallback; give a "copy the log" key, not only
   mouse selection (`ALLOW_SELECT`).
10. **Resize: the card needs `min-height`, not only `max-height`** — shrinking the window to a
    couple of lines breaks layout, and part of the UI disappears when the size is restored. Test:
    `app.resize((40,8))` → `app.resize((120,35))` → everything renders.
11. **Single-purpose utilities — autostart**, a "start" key / selection modal is an anti-pattern;
    Ctrl+C = quit (not "cancel"). See `references/textual-live-user-lessons.md`.
12. **`wait_for_complete([])` deadlocks** (#6812): an empty list is falsy → waits for ALL workers,
    from inside a worker it's a permanent deadlock. Pass an explicit list or `None`.
13. **Python 3.12+ changes worker timing** (#6792): `run_test()` doesn't install
    `asyncio.eager_task_factory` (unlike `run()`), so task order in tests ≠ production.
    Tests poll states, not order; `requires-python = ">=3.10"`, run on 3.10 and 3.12;
    no StrEnum/TaskGroup/tomllib for 3.10's sake.
14. **The library version matters more than the Python version**: all pitfalls are behaviors of
    Textual 8.2.8 and reproduce identically on 3.10/3.12/3.14. Known-bug database with workarounds:
    `references/textual-known-issues.md`; versions: `references/python-versions.md`.

## 8. "Why does this look cool" checklist

- [ ] Depth: a live background animation under a semi-transparent card (two layers, not a flat fill)
- [ ] Alive but cheap: FPS cap, trail-length limits, one `refresh()` per frame
- [ ] One palette: accent color + near-white "light" on the important stuff + yellow for warnings;
      the progress gradient in tone
- [ ] An event log right in the interface (RichLog), not just the final result
- [ ] Real-time statistics: counters + speed
- [ ] Cancellation with one key from anywhere: Esc / Ctrl+Q / Ctrl+C
- [ ] A no-TUI mode (`--no-tui`) — one core, two frontends
- [ ] The interface is covered by tests: `run_test` + stubs, including cancellation and geometry

## References

- `templates/matrix_tui_skeleton.py` — a runnable skeleton: rain + card + worker + cancellation.
  Copy it, replace `_work()` with your logic and callbacks — done.
- `stw_probbus/tui.py` — the reference implementation (f_ckbus project).
- TUI tests: `tests/test_tui.py` in the same project.

## Reference map (details extracted from SKILL.md — read by topic)

- `references/textual-known-issues.md` — known 8.2.8 bugs with workarounds (GitHub issues, 2026-12).
- `references/python-versions.md` — the 3.10/3.12/3.14 matrix, eager task factory, requires-python rules.
- `references/textual-live-user-lessons.md` — live-user feedback on real TUIs (layouts, copying, reviews).