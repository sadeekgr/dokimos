# DOKIMOS

A research lab for trading ideas: an idea in plain words becomes a strategy, backtests on information as it was known at each moment, and comparisons. The design is `archive/PLAN.md`; read the section a task touches before working on it. Build order: stages 0 to 7 (PLAN §9).

## Where things live

- `research/`: what is still undecided or being researched (the stage 1 prototype in `research/prototype/`, strategies, sweeps, notebooks). Prototype there.
- `development/`: what is decided and only has to be implemented. A part moves here once its design is settled.
- `development/` holds only the product itself, laid out flat: no placeholder code, no empty folders. One exception, asked for on 2026-11-11: the folders of `development/pipeline/` exist before their files (PLAN D99). A file is created only when it is written, one at a time. Setup and build files (configs for tools, hooks, toolchain pins) go in `archive/infrastructure/`.
- `archive/infrastructure/`: the one environment `.venv/`, `requirements.txt` (exact versions), `.env` (keys, git-ignored), `.env.example` (names only). No other venv or `.env` is used.
- `archive/data/` (git-ignored): `raw/` as downloaded; `refined/sp500/`, the set being built; `refined/us_sp500/`, the old set, a reference only; `gold/`, for a later, cleaner set. Data files only: no logs, run outputs or check folders. The data pipeline that builds the refined set from raw lives in `development/pipeline/` (PLAN D89, D99).
- `archive/docs/dokimos_explained.md`: the explanation of what DOKIMOS is and how and why it works, with visuals. It is written for readers outside the project and stands on its own: no references to the plan, no build status or log. A layer gets its chapter when it is built.

## Current work

The refined dataset comes first, before the stage 1 prototype (decided 2026-11-10; named "refined" on 2026-11-11): S&P 500 members and SPY, one-minute and daily bars, 2021-01-04 to 2026-03-31, rebuilt from `raw/` by the data pipeline (extract, transform, load), written step by step, one file at a time (PLAN §7.3, D87 to D99). Its complete plan is `archive/refined-dataset-plan.md`; read the part a task touches before working on it. It judges each case from what the sources show and carries no rule fixed in advance about single cases. Its extract step, the collectors that download raw data, comes later. The old set in `refined/us_sp500/` stays only as a reference until the new one replaces it. A cleaner gold dataset, made with more data, is later work.

## Commands

- Python: `archive/infrastructure/.venv/Scripts/python.exe`
- Libraries: `... -m pip install -r archive/infrastructure/requirements.txt`; a library is added only when code uses it, pinned there with its exact version.

## Conventions

- Rust for what runs millions of times and whose meaning is settled; Python for downloads, features, models, metrics, reports (PLAN §8.3).
- Polars, not pandas (pandas only where a library needs it). Sort explicitly before anything depends on row order.
- Time is integer nanoseconds in UTC. Every record carries `known_at`; nothing reads a value before it was known.
- Data is corrected in place with the change logged; nothing doubtful is silently fixed or dropped.
- No linters or type checkers (D57).
- Checks inform, they never gate: no pre-frozen pass/fail tolerances.
- Docs in plain words, short sentences; numbers with their source.

## Working rules (PLAN §7.11)

1. Implement the note literally. Turn every ambiguity into a parameter or variant with a default and a range; ask only when that is not possible. Store the note with the strategy.
2. Record where every parameter value came from.
3. Build from existing components; add missing capabilities as plugins with their tests; never edit the core to make a strategy work.
4. Read data only through the information layer.
5. Record every run in the backtest store.
6. Report results plainly, with the baselines, uncertainty bands and unknowable-case counts.

## Git

Never commit or push; stage files only when asked.
