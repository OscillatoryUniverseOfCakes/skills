# ruff: noqa: S311 - random is only for decorative rain, not for cryptography
"""
A runnable skeleton of a "cool" Textual TUI: matrix rain in the background,
a semi-transparent progress card on top, a cancellable worker.

Everything per the tui-interfaces skill:
- layers (rain/panel) instead of manual composition;
- a custom animated widget via render_line/Strip;
- reactive fields + watchers instead of manual management;
- work in a worker, cancellation with one binding: Esc/Ctrl+Q/Ctrl+C.

Run:
    pip install textual
    python matrix_tui_skeleton.py

Adapting to your task: replace _work() with your async logic and call
cards.report_progress() / cards.report_found() / cards.write() —
these are exactly the callbacks f_ckbus gets from the scanner.
"""

from __future__ import annotations

import asyncio
import random
import time
from typing import ClassVar

from rich.segment import Segment
from rich.style import Style
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Gradient
from textual.containers import Container, VerticalGroup
from textual.reactive import reactive
from textual.strip import Strip
from textual.widgets import Label, ProgressBar, RichLog

# --- Appearance constants -----------------------------------------------------
# Half-width katakana (1 terminal cell!) + digits + Cyrillic.
_GLYPHS = 'ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ'

# Drop trail: from the bright head to the dark trace (index grows — fades).
_TRAIL_COLORS: tuple[str, ...] = ('#c9ffd6', '#00ff41', '#00d938', '#00a62a', '#00731d', '#004a14')
_HEAD_COLOR = '#eafff0'  # drop head — near white, like in cmatrix

_RAIN_FPS = 15  # frames per second: smoothness vs CPU load
_FLICKER_CHANCE: float = 0.35  # probability a trail glyph changes per frame
_SPEED_RANGE: tuple[float, float] = (5.0, 18.0)  # drop speed, rows/sec
_LENGTH_DIVISOR = 3  # max trail length = screen height / this number
_MAX_TRAIL_LENGTH = 14

# Gradient of the filled part of the progress bar (green -> light green).
_PROGRESS_GRADIENT: Gradient = Gradient(
    (0.0, '#00ff41'),
    (0.6, '#00c85c'),
    (1.0, '#eafff0'),
)

# Ready-made rich styles: Segments need an actual Style, not a string.
_TRAIL_STYLES: tuple[Style, ...] = tuple(Style(color=color) for color in _TRAIL_COLORS)
_HEAD_STYLE: Style = Style(color=_HEAD_COLOR, bold=True)
_BLANK_STYLE: Style = Style()  # mandatory: a Segment without a style breaks Textual filters


def _random_trail_length(rows: int) -> int:
    """Random trail length: from 3 rows to a third of the screen (no longer than 14)."""
    return random.randint(3, max(4, min(rows // _LENGTH_DIVISOR, _MAX_TRAIL_LENGTH)))


class MatrixRain(Container):
    """Full-terminal background layer: falling green character drops."""

    DEFAULT_CSS = """
    MatrixRain {
        position: absolute;
        offset: 0 0;
        width: 100%;
        height: 100%;
        layer: rain;
        background: #050a05;
    }
    """

    class _Drop:
        """One drop: column, head position (rows), speed and trail length."""

        __slots__ = ('col', 'head', 'length', 'speed')

        def __init__(self, col: int, rows: int) -> None:
            self.col: int = col
            self.head: float = random.uniform(-rows, rows)  # some drops start above the screen
            self.speed: float = random.uniform(*_SPEED_RANGE)
            self.length: int = _random_trail_length(rows)

    def on_mount(self) -> None:
        """Start the animation: drops plus a frame timer."""
        self._drops: list[MatrixRain._Drop] = []
        self._last: float = time.monotonic()
        self.set_interval(1 / _RAIN_FPS, self._advance)

    def on_resize(self) -> None:
        """Rebuild drops for the new terminal width."""
        rows: int = max(self.size.height, 1)
        self._drops = [self._Drop(col, rows) for col in range(self.size.width)]

    def _advance(self) -> None:
        """Move the drops one frame and refresh the screen (one refresh per frame)."""
        now: float = time.monotonic()
        dt: float = now - self._last
        self._last = now
        rows: int = max(self.size.height, 1)
        for drop in self._drops:
            drop.head += drop.speed * dt
            if drop.head - drop.length > rows:  # drop fell past the bottom — new one on top
                drop.head = random.uniform(-rows * 0.5, 0)
                drop.speed = random.uniform(*_SPEED_RANGE)
                drop.length = _random_trail_length(rows)
        self.refresh()

    def render_line(self, y: int) -> Strip:
        """One rain line: drop heads, fading trails and glyph flicker."""
        width: int = self.size.width
        if not self._drops:
            return Strip.blank(width, _BLANK_STYLE)

        # The glyph and style for each column of the current line (None = empty cell).
        chars: list[str | None] = [None] * width
        styles: list[Style | None] = [None] * width
        for drop in self._drops:
            col: int = drop.col
            if not 0 <= col < width:
                continue
            # Is the drop head on this line?
            if y <= drop.head < y + 1:
                chars[col] = random.choice(_GLYPHS)
                styles[col] = _HEAD_STYLE
                continue
            # Trail: rows below the head, brightness fades with distance.
            dist: float = drop.head - y
            if 1 <= dist < drop.length:
                idx: int = min(int(dist * len(_TRAIL_STYLES) / drop.length), len(_TRAIL_STYLES) - 1)
                # Flicker: trail glyphs sometimes change even while the drop "sits still".
                chars[col] = (
                    random.choice(_GLYPHS)
                    if random.random() < _FLICKER_CHANCE
                    else _GLYPHS[(y * 31 + col) % len(_GLYPHS)]
                )
                styles[col] = _TRAIL_STYLES[idx]

        # Coalesce adjacent identical segments so the Strip stays compact.
        segments: list[Segment] = []
        buf = ''
        cur: Style | None = None
        for x in range(width):
            char, style = chars[x], styles[x] or _BLANK_STYLE
            glyph: str = char if char is not None else ' '
            if style is not cur and buf:
                segments.append(Segment(buf, cur))
                buf = ''
            cur = style
            buf += glyph
        if buf:
            segments.append(Segment(buf, cur))
        return Strip(segments)


class StatusCards(Container):
    """Semi-transparent card in the center: params, progress, stats, log."""

    DEFAULT_CSS = """
    StatusCards {
        layer: panel;
        width: 66;
        max-width: 90%;
        height: auto;
        max-height: 90%;
        background: rgba(8, 16, 10, 0.55);
        border: round #eafff0;
        border-title-align: left;
        border-title-color: #eafff0;
        padding: 0 2 1 2;
    }
    StatusCards .-params {
        height: auto;
        margin: 1 0 1 0;
    }
    StatusCards .-params Label {
        width: auto;
        max-width: 100%;
        height: auto;
        text-wrap: wrap;
        color: #9fd9a8;
    }
    StatusCards .-bar-row {
        height: 3;
        margin: 0 1 1 1;
    }
    StatusCards ProgressBar {
        width: 1fr;
        height: 1;
    }
    StatusCards .-stats {
        height: auto;
        margin: 0 1 1 1;
        text-wrap: wrap;
        color: #9fd9a8;
    }
    StatusCards RichLog {
        height: 12;
        border: round #eafff0;
        border-title-align: left;
        border-title-color: #eafff0;
        scrollbar-size-vertical: 0;
        background: rgba(3, 10, 5, 0.65);
        padding: 0 1;
    }
    """

    scanned: reactive[int] = reactive(0)
    found_count: reactive[int] = reactive(0)

    def __init__(self, *, params_lines: list[str], total: int, log_lines: int = 10) -> None:
        """Assemble the card; the panel contents are described by the params."""
        super().__init__()
        self._params_lines: list[str] = params_lines
        self._total: int = total
        self._log_lines: int = log_lines
        self._t0: float = time.monotonic()

    def compose(self) -> ComposeResult:
        """Params, the bar with stats, and the results log."""
        with VerticalGroup(classes='-params'):
            for line in self._params_lines:
                yield Label(content=line)
        with VerticalGroup(classes='-bar-row'):
            yield ProgressBar(
                total=self._total,
                show_eta=True,
                show_percentage=True,
                gradient=_PROGRESS_GRADIENT,
            )
        yield Label(content='', classes='-stats', id='stats')
        yield RichLog(
            max_lines=self._log_lines,
            markup=True,
            highlight=False,
            wrap=False,
            auto_scroll=True,
        )

    def on_mount(self) -> None:
        """Panel titles sit on the border frame, as in the original."""
        self.border_title = 'progress'
        self.query_one(RichLog).border_title = 'results'
        self._render_stats()

    def watch_scanned(self, scanned: int) -> None:
        """Progress changed — move the bar."""
        self.query_one(ProgressBar).update(progress=scanned)

    def watch_found_count(self, _found: int) -> None:
        """Found counter changed — refresh the stats."""
        self._render_stats()

    def _render_stats(self) -> None:
        elapsed: float = time.monotonic() - self._t0
        speed: float = self.scanned / elapsed if elapsed > 0 else 0.0
        self.query_one('#stats', Label).update(
            f'scanned {self.scanned}/{self._total} · found {self.found_count} · {speed:.0f} items/s'
        )

    def report_progress(self, scanned: int) -> None:
        """The "batch done" callback: move the bar and update the stats."""
        self.scanned = scanned
        self._render_stats()

    def report_found(self, item: str) -> None:
        """The "event found" callback: a log line + one to the counter."""
        self.query_one(RichLog).write(f'[bold #eafff0]>>>[/] [bold #00ff41]{item}[/]')
        self.found_count += 1

    def write(self, line: str) -> None:
        """Append a line to the log (rich markup allowed)."""
        self.query_one(RichLog).write(line)


class DemoApp(App[None]):
    """How to hook up your own work: on_mount starts the worker, callbacks poke the card."""

    CSS = """
    Screen {
        layers: rain panel;
        background: #050a05;
        align: center middle;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding('escape,ctrl+q,ctrl+c', 'cancel', 'Cancel'),
    ]

    def __init__(self, *, total: int = 200, batch: int = 20, delay: float = 0.02) -> None:
        super().__init__()
        self._total: int = total
        self._batch: int = batch
        self._delay: float = delay

    def compose(self) -> ComposeResult:
        """Rain over the whole screen, a status card on top."""
        yield MatrixRain()
        yield StatusCards(
            params_lines=[
                '[bold #eafff0]Demo Job[/] → [bold #00ff41]running[/]',
                f'items [bold #eafff0]{self._total}[/], batch [bold #eafff0]{self._batch}[/]',
            ],
            total=self._total,
        )

    def on_mount(self) -> None:
        """As soon as the screen is assembled — start the work in the background."""
        self.run_worker(self._work(), name='work', group='work', exclusive=True)

    async def _work(self) -> None:
        """Replace this function with your task; drive the card via callbacks."""
        cards: StatusCards = self.query_one(StatusCards)
        try:
            done = 0
            for i in range(self._total):
                await asyncio.sleep(self._delay)  # simulated work
                if i % 37 == 0:  # demo: occasionally "find" something
                    cards.report_found(f'event #{i}')
                done += 1
                if done % self._batch == 0:
                    cards.report_progress(done)
            cards.report_progress(done)
            cards.write('[bold #00ff41]done[/] [dim]· Esc — exit[/dim]')
        except asyncio.CancelledError:
            cards.write('[bold #ffcf5c]aborted[/]')
            raise

    def action_cancel(self) -> None:
        """Esc / Ctrl+Q / Ctrl+C: cancel the work and close the TUI."""
        self.workers.cancel_group(self, 'work')
        self.exit()


if __name__ == '__main__':
    DemoApp().run()