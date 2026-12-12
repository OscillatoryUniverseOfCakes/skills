# Python versions: verified on 3.10 / 3.12 / 3.14 (Textual 8.2.8)

- Textual 8.2.8: `Requires-Python: >=3.9,<4.0`. The constraint is the library version,
  NOT the Python version: all our pitfalls (no `@media`, `offset` instead of `left/top`,
  no alpha compositing, RichLog wrap no-op, OSC 52, Cyrillic key names) reproduce
  identically on any supported Python.
- Test matrix (2026-12): f_ckbus 35/35 and service-scan 25/25 are green on **3.10, 3.12 and 3.14**
  (3.14 unofficially — but no bugs reported by users).

## Rules

1. **`requires-python = ">=3.10"`** in pyproject — don't narrow the range without a reason.
   Real case: an agent set `">=3.12,<3.13"` and the code stayed untested on 3.10.
2. **Run tests on at least 3.10 and 3.12**: `uv run --python 3.10 pytest -q` and
   `uv run --python 3.12 pytest -q` (separate venvs via `UV_PROJECT_ENVIRONMENT`, so the
   working `.venv` isn't recreated).
3. **Don't use syntax newer than 3.10** in the project and shared modules: no `StrEnum` (3.11+),
   `TaskGroup` (3.11+), `asyncio.timeout` (3.11+), `tomllib` (3.11+), `datetime.UTC` (3.11+),
   `typing.Self` (3.11+); pipe unions in annotations — only with `from __future__ import annotations`.

## 3.12+ changes worker timing (important for tests)

- `asyncio.eager_task_factory` is installed in `run()`/`run_async()` (PR #6102), but **NOT in
  `run_test()`** (#6792; verified in the 8.2.8 sources: `set_task_factory` only on the run path).
- Consequence: on 3.12+ tasks in tests start in a different order/time than in production;
  on 3.10/3.11 this doesn't happen. → **Don't rely on worker start/await order**: tests are
  built on state polling (looping `pilot.pause(0.1)` until a condition holds), not on
  assumptions about event sequencing.

## Upstream risks

- **#6742 (open)**: a proposal to raise the minimum to Python 3.11+ (dropping 3.9/3.10) and
  add 3.15. Keep 3.10, but watch it — it may become deprecated in new majors.
- 3.14 is not officially in Textual's CI — "works, but not officially supported".
- GC (#6381): the generational collector differs across versions — measure gen2 pauses in
  the rain (thousands of Strip objects) on the target version; `gc.freeze()` after startup
  is a cheap candidate.