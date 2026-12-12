# Textual 8.2.8 — known bugs and workarounds (GitHub issues survey, 2026-12)

Status: **8.2.8 is the latest release** (PyPI 2026-06-30), half a year without releases;
fixes merged to main after 8.2.8 did NOT make it into a release (e.g. #6637 — hang in
`run_test()` on `ModalScreen.dismiss()` via `call_after_refresh`).

## Workers / cancellation
- **#6812**: `wait_for_complete([])` waits for ALL workers (an empty list is falsy →
  `workers or self`) and deadlocks from inside a worker. Don't pass `[]` — an explicit
  list or `None`. Verified in the sources: `[worker.wait() for worker in (workers or self)]`.
- **#6799**: `queue.join()` in a cancellable worker + cancellation = app exit blocks forever.
  Don't route work through a queue with `join` on the cancellation path.
- #6766: writing to Log/widgets from a worker before mount → `WorkerFailed` (NoActiveAppError).
  Write to the UI only after `on_mount`.
- #6692: `App.suspend()` without try/finally → deadlock when the body raises.
- Doc lesson #6514: **thread workers can't be interrupted**; long tasks — async workers
  with cancellable steps.

## Keyboard (kitty protocol, modifyOtherKeys)
- **#6746** (8.2.8 regression): input-thread crash on Kitty sub-parameters
  (`key:shifted:base`) — `ValueError: int()`.
- **#6815** (open): modifyOtherKeys `CSI 27;mod;cp~` for named keys turns Shift+Enter
  into `shift+\r` (a control character). No workaround yet.
- #6663/#6378: Alt is lost on named keys (Alt+Enter arrives as enter) — test Alt
  bindings on a real TTY.
- #6721: Kitty messages >32 chars break IME commits (CJK).
- #6745: `Pilot.press()` doesn't send Unicode chars with multi-word names (🙂, €, accents) —
  verify Cyrillic bindings manually in tests.
- Cyrillic/Russian layout: NO upstream tickets. Our fix (bind both layouts — `ctrl+с`,
  `ctrl+й`) stays empirical and correct.

## Clipboard
- OSC 52: no open issues — it's a terminal-support limitation (macOS Terminal can't do it).
  Our pbcopy fallback stands. #5378: the clipboard API docs are incomplete.

## Resize / layout
- **#6797**: an anchored container's scrollbar thumb isn't repainted when the terminal gets
  shorter → `refresh()` on the Resize event.
- **#6785**: vertical scrollbar (2 cells) appearing/disappearing → re-layout every frame,
  forever. Fix the width or hide `scrollbar-vertical: none`.
- #6783: a new widget gets no Resize/Show if its region is read before the first layout.

## Rendering / transparency / screenshots
- Transparency: #3676 (overlapping composited layers), #5155 (component-class background
  blends with the wrong color), #5145 (`text-style: dim` + `opacity: 0` — text stays visible),
  #6634 (`text-opacity` rasterizes ANSI colors into a fallback theme). They confirm our
  conclusion: don't promise "glass" through a custom background.
- `export_screenshot`: no open bugs — the render is honest; our expectations about alpha
  are what aren't.

## run_test / pilot
- **#6792**: `run_test()` doesn't install `eager_task_factory` → on Python 3.12+ task order
  in tests ≠ production (details in `python-versions.md`).
- #4998: `run_test()` conflicts with `asyncio.run`/pytest fixtures — own loop instead of
  `asyncio.run`.
- #6637 (closed, not in a release): `ModalScreen.dismiss()` via `call_after_refresh` hung
  `run_test()`.