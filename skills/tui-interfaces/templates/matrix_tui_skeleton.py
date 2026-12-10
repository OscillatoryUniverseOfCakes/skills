# ruff: noqa: S311 - random только для декоративного дождя, не для криптографии
"""
Запускаемый скелет «крутого» TUI на Textual: матричный дождь фоном,
полупрозрачная карточка прогресса поверх, воркер с отменой.

Всё по скиллу tui-interfaces:
- слои (rain/panel) вместо ручной компоновки;
- кастомный виджет-анимация через render_line/Strip;
- reactive-поля + watchers вместо ручного управления;
- работа — воркером, отмена — одним биндингом Esc/Ctrl+Q/Ctrl+C.

Запуск:
    pip install textual
    python matrix_tui_skeleton.py

Адаптация под свою задачу: замени _work() на свою асинхронную логику и
вызывай cards.report_progress() / cards.report_found() / cards.write() —
это ровно те колбэки, которые f_ckbus получает от сканера.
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

# --- Константы внешнего вида -------------------------------------------------
# Полуширинная катакана (1 клетка терминала!) + цифры + кириллица.
_GLYPHS = 'ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ'

# Хвост капли: от яркой головы к тёмному следу (индекс растёт — тускнеет).
_TRAIL_COLORS: tuple[str, ...] = ('#c9ffd6', '#00ff41', '#00d938', '#00a62a', '#00731d', '#004a14')
_HEAD_COLOR = '#eafff0'  # голова капли — почти белая, как в cmatrix

_RAIN_FPS = 15  # кадров в секунду: плавность против нагрузки на CPU
_FLICKER_CHANCE: float = 0.35  # вероятность смены символа в хвосте за кадр
_SPEED_RANGE: tuple[float, float] = (5.0, 18.0)  # скорость капли, строк/сек
_LENGTH_DIVISOR = 3  # максимальная длина хвоста = высота экрана / это число
_MAX_TRAIL_LENGTH = 14

# Градиент заполненной части прогрессбара (зелёный -> светло-зелёный).
_PROGRESS_GRADIENT: Gradient = Gradient(
    (0.0, '#00ff41'),
    (0.6, '#00c85c'),
    (1.0, '#eafff0'),
)

# Готовые rich-стили: Segment'ам нужен именно Style, не строка.
_TRAIL_STYLES: tuple[Style, ...] = tuple(Style(color=color) for color in _TRAIL_COLORS)
_HEAD_STYLE: Style = Style(color=_HEAD_COLOR, bold=True)
_BLANK_STYLE: Style = Style()  # обязателен: Segment без стиля ломает фильтры Textual


def _random_trail_length(rows: int) -> int:
    """Случайная длина хвоста: от 3 строк до трети экрана (не длиннее 14)."""
    return random.randint(3, max(4, min(rows // _LENGTH_DIVISOR, _MAX_TRAIL_LENGTH)))


class MatrixRain(Container):
    """Фоновый слой на весь терминал: падающие зелёные капли символов."""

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
        """Одна капля: колонка, позиция головы (строк), скорость и длина хвоста."""

        __slots__ = ('col', 'head', 'length', 'speed')

        def __init__(self, col: int, rows: int) -> None:
            self.col: int = col
            self.head: float = random.uniform(-rows, rows)  # часть капель стартует выше экрана
            self.speed: float = random.uniform(*_SPEED_RANGE)
            self.length: int = _random_trail_length(rows)

    def on_mount(self) -> None:
        """Стартуем анимацию: капли плюс таймер кадров."""
        self._drops: list[MatrixRain._Drop] = []
        self._last: float = time.monotonic()
        self.set_interval(1 / _RAIN_FPS, self._advance)

    def on_resize(self) -> None:
        """Пересобираем капли под новую ширину терминала."""
        rows: int = max(self.size.height, 1)
        self._drops = [self._Drop(col, rows) for col in range(self.size.width)]

    def _advance(self) -> None:
        """Двигает капли на один кадр и обновляет экран (один refresh на кадр)."""
        now: float = time.monotonic()
        dt: float = now - self._last
        self._last = now
        rows: int = max(self.size.height, 1)
        for drop in self._drops:
            drop.head += drop.speed * dt
            if drop.head - drop.length > rows:  # капля ушла за низ — новая сверху
                drop.head = random.uniform(-rows * 0.5, 0)
                drop.speed = random.uniform(*_SPEED_RANGE)
                drop.length = _random_trail_length(rows)
        self.refresh()

    def render_line(self, y: int) -> Strip:
        """Одна строка дождя: головы капель, затухающие хвосты и мерцание символов."""
        width: int = self.size.width
        if not self._drops:
            return Strip.blank(width, _BLANK_STYLE)

        # Символ и стиль для каждой колонки текущей строки (None = пустая клетка).
        chars: list[str | None] = [None] * width
        styles: list[Style | None] = [None] * width
        for drop in self._drops:
            col: int = drop.col
            if not 0 <= col < width:
                continue
            # Голова капли на этой строке?
            if y <= drop.head < y + 1:
                chars[col] = random.choice(_GLYPHS)
                styles[col] = _HEAD_STYLE
                continue
            # Хвост: строки ниже головы, яркость затухает с расстоянием.
            dist: float = drop.head - y
            if 1 <= dist < drop.length:
                idx: int = min(int(dist * len(_TRAIL_STYLES) / drop.length), len(_TRAIL_STYLES) - 1)
                # Мерцание: символы хвоста иногда сменяются, даже когда капля «на месте».
                chars[col] = (
                    random.choice(_GLYPHS)
                    if random.random() < _FLICKER_CHANCE
                    else _GLYPHS[(y * 31 + col) % len(_GLYPHS)]
                )
                styles[col] = _TRAIL_STYLES[idx]

        # Склеиваем соседние одинаковые сегменты, чтобы Strip был компактным.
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
    """Полупрозрачная карточка по центру: параметры, прогресс, статистика, лог."""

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
        """Собирает карточку; содержимое панелей описывают параметры."""
        super().__init__()
        self._params_lines: list[str] = params_lines
        self._total: int = total
        self._log_lines: int = log_lines
        self._t0: float = time.monotonic()

    def compose(self) -> ComposeResult:
        """Параметры, бар со статистикой и лог результатов."""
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
        """Заголовки панелей — над рамкой, как в оригинале."""
        self.border_title = 'progress'
        self.query_one(RichLog).border_title = 'results'
        self._render_stats()

    def watch_scanned(self, scanned: int) -> None:
        """Прогресс изменился — переставляем бар."""
        self.query_one(ProgressBar).update(progress=scanned)

    def watch_found_count(self, _found: int) -> None:
        """Счётчик находок изменился — обновляем статистику."""
        self._render_stats()

    def _render_stats(self) -> None:
        elapsed: float = time.monotonic() - self._t0
        speed: float = self.scanned / elapsed if elapsed > 0 else 0.0
        self.query_one('#stats', Label).update(
            f'обработано {self.scanned}/{self._total} · найдено {self.found_count} · {speed:.0f} ед/с'
        )

    def report_progress(self, scanned: int) -> None:
        """Колбэк «батч обработан»: двинуть бар и обновить статистику."""
        self.scanned = scanned
        self._render_stats()

    def report_found(self, item: str) -> None:
        """Колбэк «найдено событие»: строка в лог +1 к счётчику."""
        self.query_one(RichLog).write(f'[bold #eafff0]>>>[/] [bold #00ff41]{item}[/]')
        self.found_count += 1

    def write(self, line: str) -> None:
        """Дописать строку в лог (rich-разметка разрешена)."""
        self.query_one(RichLog).write(line)


class DemoApp(App[None]):
    """Как подключить свою работу: on_mount стартует воркер, колбэки дёргают карточку."""

    CSS = """
    Screen {
        layers: rain panel;
        background: #050a05;
        align: center middle;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding('escape,ctrl+q,ctrl+c', 'cancel', 'Отменить'),
    ]

    def __init__(self, *, total: int = 200, batch: int = 20, delay: float = 0.02) -> None:
        super().__init__()
        self._total: int = total
        self._batch: int = batch
        self._delay: float = delay

    def compose(self) -> ComposeResult:
        """Дождь на весь экран, поверх — карточка со статусом."""
        yield MatrixRain()
        yield StatusCards(
            params_lines=[
                '[bold #eafff0]Demo Job[/] → [bold #00ff41]работаю[/]',
                f'элементов [bold #eafff0]{self._total}[/], батч [bold #eafff0]{self._batch}[/]',
            ],
            total=self._total,
        )

    def on_mount(self) -> None:
        """Как только экран собран — стартуем работу в фоне."""
        self.run_worker(self._work(), name='work', group='work', exclusive=True)

    async def _work(self) -> None:
        """Замени этой функцией свою задачу; карточку двигай колбэками."""
        cards: StatusCards = self.query_one(StatusCards)
        try:
            done = 0
            for i in range(self._total):
                await asyncio.sleep(self._delay)  # имитация работы
                if i % 37 == 0:  # demo: редко «находим» что-то
                    cards.report_found(f'событие #{i}')
                done += 1
                if done % self._batch == 0:
                    cards.report_progress(done)
            cards.report_progress(done)
            cards.write('[bold #00ff41]итог: готово[/] [dim]· Esc — выход[/dim]')
        except asyncio.CancelledError:
            cards.write('[bold #ffcf5c]прервано[/]')
            raise

    def action_cancel(self) -> None:
        """Esc / Ctrl+Q / Ctrl+C: отменить работу и закрыть TUI."""
        self.workers.cancel_group(self, 'work')
        self.exit()


if __name__ == '__main__':
    DemoApp().run()