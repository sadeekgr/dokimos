<div align="center">

# DOKIMOS

**Test a trading idea the way it could really have been traded.**

*δόκιμος (Greek): tested, proven, approved*

![core](https://img.shields.io/badge/core-Rust-b7410e)
![strategy side](https://img.shields.io/badge/strategy%20side-Python%203.14-3776ab)
![data](https://img.shields.io/badge/data-Arrow%20%C2%B7%20Parquet%20%C2%B7%20Polars-4b5563)
![look-ahead](https://img.shields.io/badge/look--ahead-closed%20by%20design-2e7d32)
![tests](https://img.shields.io/badge/tests-350%2B-2e7d32)

</div>

Describe an idea in plain English. Dokimos turns it into a strategy whose every vague phrase is a parameter, tests it only on information as it was known at each moment, fills its orders only where the data can prove they would have filled, and shows how the idea behaves across all its settings and market conditions. No coding needed.

---

## Why Dokimos

Most backtests look better than reality for reasons that have nothing to do with the idea being tested.

| A backtest misleads when it... | Dokimos instead... |
| --- | --- |
| uses information before it was public | stores when every value became known, and serves a strategy only what was known by its run's clock |
| fills orders at prices the order could not have had | gives an order only the first price made after it reached the broker |
| guesses what happened inside a price bar | proves when a bar cannot tell, settles it on finer data or cautiously, and counts every such case |
| ignores what trading costs | models fees, spread and slippage, on by default |
| shows one lucky setting | sweeps whole ranges of settings and judges the range |
| chooses settings with the data it is judged on | chooses every setting walk-forward, from the past only |
| reads noise as a difference | puts an uncertainty band on every number and every comparison |

---

## How you use it

You talk; Dokimos builds, checks, runs and compares.

```mermaid
flowchart LR
    idea(["Your idea<br/>in plain English"]) --> ai["Claude writes the strategy file:<br/>each vague phrase becomes<br/>a parameter with a range"]
    ai --> checks["Checks before any run:<br/>the file, new parts,<br/>a dry run on synthetic data"]
    checks --> runs["Backtests and sweeps<br/>over any setting"]
    runs --> store[("Backtest store:<br/>every run kept")]
    store --> out["Summary cards, reports,<br/>comparisons with bands"]
    out -. "change anything, run again" .-> idea
```

**Example.** *"Buy SPY when it's dropped hard for a couple of days, sell when it bounces."*

Nothing is guessed. "Dropped hard" becomes a choice between a two-day RSI below 5 to 20 and two down closes totalling 1% to 5%; "bounces" becomes a close above a 3 to 10 day average, an RSI above 50 to 90, or a target and a stop. Each has a default and a range, and each records where it came from. One short file then sweeps all of them, together with costs:

```yaml
sweep: s0004-first-look
strategy: S-0004
vary:
  entry_rule: [rsi2_below, down_closes]
  closing_rule: [close_above_sma, rsi2_above, bracket]
  broker.slippage.by_order_kind.market_percentage_of_price: [0, 0.02, 0.05, 0.1]
ranges: declared
fixed: { period: 2000-01-01..2025-12-31, capital: 25000, broker: retail_us_etf }
```

The answer comes back as a card (numbers illustrative):

```text
S-0004  Short-term mean reversion in SPY · sweep, 1,240 runs
Walk-forward, out of sample      strategy    naive    SPY    SPY risk-matched
Sharpe (±1 s.e.)               0.52 ±0.24    0.41    0.43    0.43
Max drawdown                     -24%       -29%    -55%    -18%
The range view                   median 0.58 · worst 10% 0.30 · 68% beat risk-matched SPY
Slippage                         Sharpe falls about 0.07 per 2 bps; break-even at 13 bps
Cannot tell                      2.4% of the bracket's trades, settled cautiously and listed
```

Your own data works the same way: a short declaration (below) makes any timestamped dataset readable by every strategy.

---

## What makes it different

- **Time is part of the data.** Every value carries the moment it happened and the moment it became public. Revisions are kept as new records, so a strategy can trade on how a figure was revised.
- **One gate.** A strategy reads only through the Context, which serves only the rows it declared, as they were known by the run's own clock. Code a strategy uses never holds a file, the clock or the gate.
- **Honest fills.** Three rules state exactly what a price bar can tell. Where it cannot, Dokimos says so, settles it on finer bars or cautiously, and lists it, instead of quietly taking the best case.
- **Everything that varies is a model.** Each broker behaviour is one file, found by the build, tested against a contract, chosen and swept from a settings file.
- **A map, not a number.** Results are judged across whole ranges of settings, beside the benchmark, the benchmark at the same risk, cash and the naive version of the same idea.
- **Data as evidence.** Every value says which source it came from and what is doubtful about it; nothing is dropped, filled or fixed without a record.

---

## Architecture

Data reaches a strategy only through one gate, and the loops that run millions of times are Rust.

```mermaid
flowchart TB
    subgraph DATA["Data · Python"]
        raw[("Raw downloads<br/>9 sources · 12,720 files · 76 GB")] --> pipe["Pipeline<br/>standardise · identify · reconcile · validate · load"] --> refined[("Refined sets · Parquet<br/>fingerprinted by rows")]
    end
    subgraph INFO["Information layer"]
        copy[("Working copy · Arrow<br/>memory-mapped per run")] --> ctx["Context: the only gate<br/>point-in-time index"]
    end
    subgraph STRAT["Strategy side · Python"]
        agent["LLM agent<br/>idea to strategy file"] --> runner["Strategy runner<br/>features · learner · rule · execution policy"]
    end
    subgraph CORE["Core · Rust"]
        clock["One clock per run"] --> broker["Broker<br/>17 questions, swappable models"] --> account["Account<br/>cash, lots, corporate actions"]
    end
    subgraph RESULTS["Results"]
        db[("Backtest store · DuckDB")] --> rep["Metrics · walk-forward · bands · reports"]
    end
    refined --> copy
    ctx -- "copies of rows known now" --> runner
    clock -- "asks for the next decision" --> runner
    runner -- "orders" --> broker
    copy -- "bars, through the run's clock" --> clock
    account --> db
    classDef rust fill:#fde8e0,stroke:#b7410e,color:#1f2937
    class ctx,clock,broker,account rust
```

- **Rust where it repeats, Python where it changes.** The engine, broker, account and point-in-time index are Rust; the pipeline, strategy parts, learners and reports are Python. Measured on five strategies, deciding took under 1% of a run, so the strategy side stays in Python.
- **The core never calls back.** The strategy runner holds the run and asks it for its next question; tables cross between Rust, Python, Polars and DuckDB as Apache Arrow, without copying.
- **Answers never depend on the machine.** Each run reads a memory-mapped Arrow copy of the data, so a 20 GB minute-bar set behaves as loaded on a PC with 15 GB of RAM; a test caps a process's memory and checks the rows are identical.

---

## Time: how look-ahead is closed

A run acts at each instant on what is known by then, waits for what is not, and never works anything out again. Six independent layers hold that rule:

```mermaid
flowchart LR
    A["Data<br/>every value has<br/>known_at"] --> B["Access<br/>one gate, declared<br/>reads, read-only copies"] --> C["Code<br/>parts get rows, never<br/>files or the clock"] --> D["Engine<br/>first price after the order;<br/>fills count once known"] --> E["Every run<br/>time rule checked<br/>on every fill"] --> F["Tests<br/>two worlds,<br/>planted faults"]
```

**Two worlds.** Each part that must use nothing early is run on two datasets that are identical up to a moment and different after it; a correct part behaves identically on both up to that moment. Planted faults (a peek at tomorrow's close, a centred window, a scaler fitted on the whole sample, insider trades dated at the trade instead of the filing) are kept as permanent self-tests.

**A leak found in standard data.** A daily close is the price of the closing auction, and it is often published minutes after 16:00. Most backtests treat it as known at 16:00.

```mermaid
sequenceDiagram
    participant X as Exchange
    participant N as Naive backtest
    participant K as Dokimos
    Note over X: 16:00 session ends, closing auction runs
    N->>X: reads the day's close at 16:01
    Note over N: trades toward a price nobody had yet
    X-->>K: 16:04 official close published
    Note over K: close_known_at = 16:05
    K->>X: may use the close from 16:05 only
```

In 2021 and 2022 the close showed up after the closing minute on about 30% of days, and a backtest deciding at 16:01 won about 3 trades in 4 over 2021 to 2023. Dokimos stores when each close became known, and repeats the leak test on every data build.

---

## A broker that only fills what the data can prove

An order reaches the broker at its decision's time plus the latency, and gets the first price made after that, never one already known. What a bar can tell about the order of prices inside it follows from three rules:

| Rule | Statement |
| --- | --- |
| A. Reached | a level was reached if and only if it lies between the bar's low and high |
| B. Same side | levels on the same side of the open are reached nearer first |
| C. The close | after any level, the price still has to travel to the close |

A result is knowable when every price path that fits the bar gives the same answer. When a stop-loss and a take-profit fall in the same bar and the rules cannot order them, Dokimos settles it on finer bars where they exist, otherwise by the cautious rule, and lists it. Such trades are never skipped: they cluster on volatile days, so skipping them would tilt results toward calm markets.

**Every assumption is a model.** The broker asks 17 questions, and a profile names a model for each:

| Question | Built-in models |
| --- | --- |
| order type (chosen by each order) | market, limit, stop |
| latency, data delay | fixed |
| units | whole, fractional |
| fees | by parts: per order, per unit, percentage, minimum |
| spread, slippage | fixed half-spread; slippage by order kind |
| penetration, fill probability | ticks, distance; always |
| bars that cannot tell | cautious, optimistic |
| settlement, not enough cash | at once; waits, trimmed |
| splits and waiting orders, event cash, fractions, delistings | cancelled; on the pay date, as the day starts; kept; stop the run |
| cash interest | at the rate, nothing |
| margin, borrowing, short selling, borrow fees | by percentage; sold at once; at the rate; never, always |

```json
{"name": "example",
 "fills_in": {"regular": ["market", "limit", "stop"]},
 "fees": {"by_parts": {"per_order": 1.0}},
 "slippage": {"by_order_kind": {"market_percentage_of_price": [0, 0.02, 0.05]}},
 "penetration": {"ticks": {"count": 1}},
 "resolver": "cautious"}
```

A list in place of a value means one run for each value. A new model is one Rust file in its question's folder: the build finds it, the compiler checks it against its question, and a contract test asks it hundreds of made-up questions the moment it exists. A model is handed only what is known when its answer counts, so even a wrong one cannot see the future.

---

## Biases and assumptions guarded against

| Bias | What goes wrong | How Dokimos handles it |
| --- | --- | --- |
| Look-ahead in data | fundamentals dated at quarter end, macro figures as later revised | `known_at` on every value; revisions kept as new records |
| Late official prices | the daily close treated as known at 16:00 | the minute each close appears is stored; checked every build |
| Look-ahead in code | centred windows, whole-sample scaling, tomorrow's return | parts handed only rows known now; two-worlds tests |
| Impossible fills | a fill at a price the order could not have had | first price after the order; time rule on every fill |
| Intrabar optimism | target assumed before stop in one bar | three bar rules, finer bars, cautious rule, every case listed |
| Touch fills | a limit filled on a bare touch | one tick of penetration by default; fill probability as a model |
| Ignored costs | fees and minimum fees on small accounts, spread, slippage | on by default, swept, break-even shown |
| Survivorship | testing only today's index members | point-in-time membership; delisted securities kept for their whole life |
| Corporate actions | splits and spin-offs read as gains or losses | raw prices plus events; total return built forward |
| Back-adjusted prices | the past rewritten with later dividends and splits | never stored; built only when a strategy asks |
| Ticker reuse | a ticker meaning another company | permanent security names; tickers as dated links |
| Vendor errors | one source's bad print taken as truth | value-by-value vote across sources; every doubt recorded |
| One lucky setting | the best of many runs reported | whole ranges judged; noise runs as a baseline |
| Choosing on test data | settings picked with hindsight | walk-forward choice, from the past only |
| Noise as a result | small differences read as real | bootstrap bands on every metric and difference |
| Costs chosen by results | the slippage that looks best is picked | environment settings shown per setting, never chosen |
| The AI's memory of history | a model knowing how a period ended | stated as a limit; ideas implemented literally, every value's origin recorded, runs on synthetic data and on days after the model's cutoff |

**Stated limits.** Dokimos models a retail account: no market impact or volume limits. Auction cut-off times and order-book queues are not simulated. Five years of data pins a Sharpe ratio only to about ±0.44, which is why every number carries a band.

---

## Data

**The refined S&P 500 set:** every member of 2021-01-04 to 2026-03-31 plus SPY, delisted ones included (609 securities), with 292 million one-minute bars from 04:00 to 20:00 New York time, 762,000 daily bars, splits, spin-offs, dividends, delistings and daily index membership. It is built from 9 sources by a pipeline that compares them value by value: the value most vendors agree on wins, sources of one vendor count as one, and every value names its source and its doubts.

**The macro set:** 11 US series from ALFRED with every release of each (127,371 rows), the proof that nothing here is built around prices.

**Your own data** is a declaration away:

```yaml
dataset: news.us_equities
kind: documents
source: news_vendor
subject: issuer
start_end: published_at
known_at: max(published_at, received_at)
payload: { headline: text, body: text, tickers: list }
```

Market data is not included in this repository: vendor licences do not allow it to be redistributed. Bring your own downloads, or declare any timestamped dataset you hold.

---

## Verified, not assumed

- **Against an independent vendor.** Total returns built from the set match Tiingo's adjusted series within 0.01 percentage points on 99.988% of 401,359 stock-days; the typical day agrees to 13 decimal places. Of the 49 days that differ by more, 19 are spin-offs, which every vendor values its own way, and the other 30 each trace to a vendor error or to a company's own filing.
- **Against published results.** Holding SPY through 2021 gives +28.75%, the published figure; each reference strategy is checked year by year.
- **Against references written apart.** Every read of the gate is compared, row for row, with a plain query on the files, at random moments and a nanosecond before each value becomes known.
- **Against itself.** The account is rebuilt from its fills on every run; two benchmark replays are pinned by fingerprint; the same raw data always builds the same files, byte for byte.

---

## Scale

*As of December 2026, and growing.*

| | |
| --- | --- |
| Design plan | 107,000 words, 137 numbered decisions |
| Product code | 11,900 lines (Rust 5,100 · Python 6,800) |
| Tests | 354 tests in 11,400 lines |
| Research experiments | 17, in 28,100 lines |
| Refined data | 292 million minute bars, 609 securities |
| Engine speed | 131,500 bracket orders over 5 years in about 1 second |

---

## Status

The design is complete; the build follows it stage by stage.

| Stage | What it delivers | State |
| --- | --- | --- |
| 0 | setup | built |
| 1 | the refined S&P 500 set | built |
| 2 | information layer: the Context and point-in-time index | built for what the engine reads |
| 3 | engine, broker models, account | built; moving onto one clock |
| 4 | features, learners, strategies | next |
| 5 | backtests, sweeps, walk-forward, comparisons, reports | planned |
| 6 | self-test suite | planned |
| 7 | the Claude loop and command line | planned |

---

## How it is built

- **Spec first.** One plan holds every rule and decision, each stated once; a changed decision rewrites the plan.
- **Decisions settled by experiment.** Alternatives are built side by side in `research/` and measured on real data; when a part is built, its experiment becomes its tests.
- **Small steps, each reviewed and tested.** Every step is built only once approved, and two pinned results may move only for a stated reason.
- **AI-native.** Claude Code writes much of the implementation to the plan and standing rules in `CLAUDE.md`; design, review and verification stay with the author.

---

## Getting started

Windows on an x64 PC, natively.

```powershell
# 1. Python 3.14 and Rust (pinned in rust-toolchain.toml), with Microsoft's C++ build tools
python -m venv archive/infrastructure/.venv
archive/infrastructure/.venv/Scripts/python.exe -m pip install -r archive/infrastructure/requirements.txt

# 2. Build the Rust core into the environment (from archive/infrastructure, VIRTUAL_ENV set to .venv)
.venv/Scripts/maturin.exe develop --release

# 3. Build the data sets from your raw downloads in archive/data/raw/ (from development/)
python -m pipeline.datasets.sp500
python -m pipeline.datasets.macro

# 4. Work from chat, or from the command line
dokimos new "buy SPY when it's dropped hard for a couple of days, sell when it bounces"
dokimos sweep research/sweeps/s0004-first-look.yaml
dokimos compare <run> <run>
dokimos report <sweep>
```

Every command can answer in JSON (`--json`). Tests: `pytest development/tests` and `cargo test`.

---

## References

Politis and Romano (1994), the stationary bootstrap · Ledoit and Wolf (2008), testing Sharpe differences · Pardo (2008), walk-forward analysis · Shumway (1997), delisting bias · Corwin and Schultz (2012), spreads from daily prices · Moskowitz, Ooi and Pedersen (2012), time-series momentum · Krauss, Do and Huck (2017), learning on the S&P 500 · Glasserman and Lin (2023), look-ahead bias in language models.
