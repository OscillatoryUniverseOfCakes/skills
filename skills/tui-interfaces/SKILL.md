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

# Эффектные TUI-интерфейсы: архитектура + рецепты Textual

Проверено на проекте stw-probbus (f_ckbus) — сканере Modbus-портов с Matrix-TUI:
дождь из катаканы на весь терминал и полупрозрачная карточка прогресса поверх.
Полный референс реализации: `stw_probbus/tui.py`; запускаемый скелет — `templates/matrix_tui_skeleton.py`.

## Когда использовать

Долгие CLI-операции, которые хочется видеть «живыми» и красивыми: сканеры, миграции,
деплои, сборки, симуляции, прогресс с логом событий. Если операция короче пары секунд —
TUI не нужен, хватит plain rich-прогресса.

## 1. Архитектура: UI — тонкий слой над use case

```
domain.py     чистые типы: enum-вердикты, frozen dataclass — без I/O и UI
scanner.py    use case: async-функция, общается колбэками — не знает ни о сети, ни об UI
transport.py  единственное место с настоящим I/O; тип Probe = Callable[[Params, Item], Awaitable[Status]]
app.py        композиционный корень: CLI (typer) + rich-вывод
tui.py        второй фронтенд: Textual
```

Правила:

- **Логика не импортирует UI.** Интерфейс подключается к логике колбэками
  `on_found(item, status)` / `on_batch_scanned(count)` — и rich-режим, и TUI
  цепляются к одному ядру, флаг `--tui/--no-tui` получается бесплатно.
- **Вердикт — enum, а не bool.** «Порт открыт» и «ответ получен» — разные факты;
  bool сворачивает их, и данные теряются (полевой кейс: открытый порт-«молчун»).
- **I/O-функция — параметр, а не импорт** (Probe прокидывается в use case).
  В тестах она заменяется асинхронной заглушкой: тесты быстрые и не ходят в сеть.
- **Вход в TUI — чистая функция**: `run_scan_tui(*, params, ...) -> ScanResult`;
  после `app.run()` результат читается из `app._result`. CLI-обвязка (код возврата)
  ложится поверх без дублирования.
- Всё, что рисует интерфейс, живёт в интерфейсе; всё, что считает, — вне его.

## 2. Связь с UI: колбэки в один event loop, воркер, отмена

- Сканирование гоняется воркером Textual: в `on_mount` →
  `self.run_worker(self._scan(), name='scan', group='scan', exclusive=True)`.
- Колбэки приходят в **тот же asyncio-цикл**, где крутится приложение, —
  им достаточно присваивать reactive-поля, перерисовка произойдёт сама.
  Никаких потоков, локов и явных refresh из бизнес-логики.
- Отмена одним биндингом на три клавиши:

```python
BINDINGS = [Binding('escape,ctrl+q,ctrl+c', 'cancel', 'Отменить')]

def action_cancel(self) -> None:
    self.workers.cancel_group(self, 'scan')
    self.exit()
```

- В воркере — аккуратная отмена: ловим `asyncio.CancelledError`, пишем в лог
  «сканирование прервано», перевыбрасываем (`raise`).
- Импорт use case делай **внутри воркера** (в начале `_scan`), а не наверху модуля:
  это разрывает цикл импортов tui → scanner → app → tui.

## 3. Глубина: слои вместо ручной компоновки

Весь трюк «анимация под карточкой» — два слоя в CSS, без ручного позиционирования:

```css
Screen { layers: rain panel; align: center middle; background: #050a05; }
/* фон: абсолютный виджет на весь терминал, слой rain */
MatrixRain { layer: rain; position: absolute; width: 100%; height: 100%; }
/* карточка: отдельный слой panel, центрируется самим Screen */
StatusCards { layer: panel; width: 66; max-width: 90%; background: rgba(8, 16, 10, 0.55); }
```

- `align: center middle` на Screen центрирует карточку; фон-виджет абсолютный — он не участвует в раскладке.
- Полупрозрачный `rgba`-фон карточки + `border: round` дают эффект «матового стекла» над анимацией.
- Заголовки рамок: `self.border_title = 'progress'` в `on_mount`, выравнивание/цвет — в CSS
  (`border-title-align: left; border-title-color: #eafff0;`).

## 4. Кастомный виджет-анимация (матричный дождь)

Секрет перформанса — виджет рисует себя сам через `render_line(y) -> Strip`, без сотен
дочерних Label. Таймер — `set_interval(1 / FPS, advance)` + `self.refresh()` один раз за кадр.

```python
class MatrixRain(Container):
    def on_mount(self) -> None:
        self.set_interval(1 / 15, self._advance)
    def on_resize(self) -> None:
        self._drops = [self._Drop(col, rows) for col in range(self.size.width)]
    def render_line(self, y: int) -> Strip:
        ...  # собрать Strip из Segment'ов по колонкам
```

Правила производительности (все проверены на f_ckbus):

- **Частицы — класс с `__slots__`**, позиция головы — `float`, двигается по
  `head += speed * dt` — скорость не зависит от FPS.
- **Precomputed `Style`-объекты** для хвоста (список из строк-цветов собирается один раз
  на импорт) — не парсить цвета каждый кадр.
- **Склейка сегментов**: соседние колонки с одинаковым стилем сливаются в один `Segment` —
  Strip компактный, отрисовка дешёвая.
- **`_BLANK_STYLE = Style()` обязателен** — `Segment` без стиля ломает внутренние фильтры Textual.
- **Лимиты живости**: FPS ≈ 15 (плавность против CPU), длина хвоста ≤ `rows/3` и ≤ 14,
  `random` (не `secrets`) для декораций — задокументируй это в docstring с `# noqa: S311`.
- **Хвост — от высоты окна** (идея живого пользователя): `tail = clamp(rows // 3, 3, 14)`,
  пересчитывать в `on_resize` — низкое окно → короткие капли, высокое → длинные.
  Плотность ≥1–2 капли/колонку и непрерывный респавн после падения капли — «разреженный
  дождь» (3 видимые капли) юзер читает как баг.

Единицы живости, которые делают дождь «как в кино»: голова капли — почти белая
(`#eafff0`, bold), хвост затухает градиентом из 6 зелёных, символы хвоста мерцают
с вероятностью ~35 %, часть капель стартует выше экрана (не все входят сверху синхронно).

## Тема: спроси пользователя до написания кода

Один вопрос пользователю перед кодом (или дефолт, если он сказал «на твоё усмотрение»):

- **Акцент-цвет**: по умолчанию матричный зелёный (`#00ff41`-семейство), можно любой.
  Палитра строится от акцента: голова капли/важное = светлый оттенок акцента (почти белый),
  хвост = затухающий градиент акцента; предупреждения = жёлтый (не менять).
- **Фон**: чёрный (дефолт) или цветной (тёмный оттенок акцента на весь экран).
- **Рамки**: белые (дефолт, как в f_ckbus) или в цвет акцента.
  Комбинации независимы — 2×2: {чёрный, цветной фон} × {белые, цветные рамки}.
- **Пресеты**: `matrix` (зелёный / чёрный фон / белые рамки — эталон f_ckbus),
  `holo` (голубой / цветной фон / цветные рамки), `amber` (янтарный / чёрный фон / белые рамки).
  Выбор — константой / `--accent` / env, не хардкод; `NO_COLOR` по-прежнему в приоритете.
- Если задача — однозадачная утилита в стиле f_ckbus и пользователь не дал предпочтений —
  бери `matrix` и не трать вопрос впустую.

## 5. Панель статуса: reactive + watchers, ProgressBar, RichLog

Объявить реактивные поля — и дальше только присваивать их из колбэков:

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
  градиент заполнения задаётся объектом `Gradient` из `textual.color`.
- `RichLog(max_lines=N, markup=True)` — кольцевой буфер последних N строк + rich-разметка
  в `write()`; лог живёт сам, ручная обрезка не нужна.
- Статистика (скорость, счётчики) пересчитывается в watcher'ах — единая точка.

## 6. Тесты TUI без терминала

Textual это умеет из коробки — `run_test` + `pilot`:

```python
async with app.run_test(size=(80, 24)) as pilot:
    await pilot.pause(0.3)                # пара кадров анимации
    rain = app.query_one(MatrixRain)
    text = rain.render_line(5).text
    assert text.strip() and len(text) == 80
```

- **Probe-заглушки через DI**: `async def probe(_params, port): await asyncio.sleep(0.005); return statuses.get(port, PortStatus.CLOSED)` — тест гоняет весь сценарий без сети.
- **Геометрия**: карточка по центру — `region = app.query_one(StatusCards).region; abs(region.center.x - W/2) <= 1` (допуск 1 клетка из-за чётной ширины).
- **Дождь**: строка рендера не пустая и занимает всю ширину (видно, что фон живой, а не сплошь пробелы).
- **Завершение воркера**: крутить `pilot.pause(0.1)` в цикле, пока `len(app.workers)` не станет 0; затем проверять итоговые reactive-поля и результат.
- **Отмена**: «медленный» probe (`sleep(30)`) + `await pilot.press('escape')` — приложение закрывается без ошибок.

## 7. Питфоллы (оплачены кровью)

1. **`Segment` без стиля ломает фильтры Textual** — для пустых клеток всегда `Style()`.
2. **Полуширинная катакана (U+FF71–FF9D) — ровно 1 клетка терминала**; полноширинные иероглифы
   ломают сетку. В терминале нужен шрифт: Fira Code, JetBrains Mono, Sarasa Mono, любые Nerd Fonts.
3. **Шум библиотеки ≠ ошибка приложения.** Сканер стучится в тысячи мёртвых портов, и pymodbus
   пишет ERROR на каждый — тысячи строк мусора в оба интерфейса. Решение:
   `logging.getLogger('pymodbus').setLevel(logging.CRITICAL)` в адаптере, с комментарием почему.
4. **Параллельность против `RLIMIT_NOFILE`**: большие батчи дают `EMFILE` и ложные «не найдено».
   Урезай батч с резервом под процесс: `min(requested, limit - 64)`, печатай жёлтое предупреждение.
5. **Тяжёлые зависимости — ленивый импорт** (pymodbus тянет pydantic): внутри функции,
   чтобы `--help` и валидация аргументов работали без них.
6. **`random` — только для декораций**, не для криптографии: пометь `# noqa: S311` и объясни в docstring.
7. **Не плоди bool-флаги в результатах**: вердикт enum'ом (CLOSED / OPEN / MODBUS) — расширяется без боли.
8. **Русская раскладка ломает Ctrl-комбинации** (проверено живым пользователем на 8 проектах):
   в терминалах с kitty-протоколом (Ghostty, Kitty, Warp) Ctrl+C приходит как `ctrl+с`,
   Ctrl+Q — как `ctrl+й`, и текстовый биндинг молча не срабатывает — бинди ОБЕ раскладки
   (`'ctrl+c,ctrl+с'`), на ctrl+c ставь `priority=True` (дефолтный Screen-биндинг
   `ctrl+c → copy_text` перехватывает; без выделения он отваливается по SkipAction).
9. **Копирование из TUI**: `copy_to_clipboard` шлёт OSC 52 и по докстрингу Textual «does not
   work on macOS Terminal» — нужен fallback `pbcopy`; дай клавишу «скопировать лог», а не
   только мышиное выделение (`ALLOW_SELECT`).
10. **Resize: карточке нужен `min-height`, а не только `max-height`** — сжатие окна до пары
    строк ломает layout, при возврате размера часть интерфейса пропадает. Тест:
    `app.resize((40,8))` → `app.resize((120,35))` → всё рендерится.
11. **Однозадачные утилиты — автостарт**, клавиша «старт»/модалка выбора — антипаттерн;
    Ctrl+C = выход (не «отмена»). См. `references/textual-live-user-lessons.md`.
12. **`wait_for_complete([])` дедлочит** (#6812): пустой список falsy → ждёт ВСЕХ воркеров,
    из воркера — вечный deadlock. Передавай явный список или `None`.
13. **Python 3.12+ меняет тайминг воркеров** (#6792): `run_test()` не ставит
    `asyncio.eager_task_factory` (в отличие от `run()`), порядок задач в тестах ≠ проду.
    Тесты на polling состояний, не на порядок; `requires-python = ">=3.10"`, прогон на 3.10
    и 3.12; без StrEnum/TaskGroup/tomllib ради 3.10.
14. **Версия библиотеки важнее версии Python**: все питфоллы — поведения Textual 8.2.8,
    воспроизводятся на 3.10/3.12/3.14 одинаково. База известных багов с воркэраундами:
    `references/textual-known-issues.md`; версии: `references/python-versions.md`.

## 8. Чек-лист «почему это выглядит круто»

- [ ] Глубина: живой фон-анимация под полупрозрачной карточкой (два слоя, а не плоская заливка)
- [ ] Живо, но дешёво: FPS-кап, лимиты длины хвоста, один `refresh()` на кадр
- [ ] Единая палитра: акцентный цвет + почти белый «свет» на важном + жёлтый на предупреждениях;
      прогресс-градиент в тон
- [ ] Лог событий прямо в интерфейсе (RichLog), а не только итог в конце
- [ ] Статистика в реальном времени: счётчики + скорость
- [ ] Отмена одной клавишей из любого места: Esc / Ctrl+Q / Ctrl+C
- [ ] Есть режим без TUI (`--no-tui`) — одно ядро, два фронтенда
- [ ] Интерфейс покрыт тестами: `run_test` + заглушки, включая отмену и геометрию

## Референсы

- `templates/matrix_tui_skeleton.py` — запускаемый скелет: дождь + карточка + воркер + отмена.
  Скопируй, замени `_work()` на свою логику с колбэками — и готово.
- `stw_probbus/tui.py` — эталонная реализация (проект f_ckbus).
- Тесты TUI: `tests/test_tui.py` в том же проекте.

## Карта референсов (детали вынесены из SKILL.md — читать по теме)

- `references/textual-8-deltas.md` — поведение новых версий относительно актуального API.
- `references/textual-known-issues.md` — известные баги 8.2.8 с воркэраундами (GitHub issues, 2026-12).
- `references/python-versions.md` — матрица 3.10/3.12/3.14, eager task factory, правила requires-python.
- `references/textual-live-user-lessons.md` — фидбек пользователя по реальным TUI (раскладка, копирование, оценки).
- `references/external-tui-skills.md` — обзор внешних скиллов по TUI.