# DOKIMOS: Project Plan

This is the plan of DOKIMOS, complete and official: what DOKIMOS is, how it is designed and why, the datasets it is built on, and how it is built. No other file holds a part of it. It states what is wanted now: when a decision changes, the plan is rewritten to say the new thing, with no account of how it was before. A step that goes against the plan is named as one, with the decision it goes against, before anything is done about it, whoever proposes it. Each rule and each decision is stated once, in the chapter it belongs to, a decision with its number (D1 to D137) beside it; other chapters point to it. A warning is kept only where a reader could really go wrong, and said once. Where a part is decided and not built yet, its chapter says so once; §25 says what is built. The questions still open are in §27.

## Contents

**Part I. What DOKIMOS is**

1. Summary
2. Goal and success criteria
3. How it works, end to end
4. Design principles
5. Scope

**Part II. The design**

6. The parts and their layers
7. Information
8. Time
9. Data: sources, the pipeline, edits and checks
10. The Context
11. Features, outcomes and learning
12. Strategies
13. The broker
14. The engine and the account
15. Backtests, sweeps and the backtest store
16. Comparisons, metrics and the viewer
17. Checks and self-tests
18. Strategies that run and create strategies
19. Interface
20. Extension points, and how anything fits
21. Technology
22. Package layout

**Part III. The datasets**

23. The refined S&P 500 set
24. The macro set

**Part IV. Building it**

25. Build plan
26. Later work
27. Decisions open
28. Risks, limitations and lessons
29. Reading list
30. Glossary

---

# Part I. What DOKIMOS is

## 1. Summary

DOKIMOS is a research lab for trading ideas of any kind:
- You describe an idea in plain words.
- Claude implements it as a strategy built from interchangeable parts. Every ambiguity in the idea becomes a parameter you can vary; nothing is frozen.
- DOKIMOS simulates it on information exactly as it could have been known at each moment, through a simulated broker that only fills what the data can support.
- You vary anything by a short declaration: the strategy's own parameters and its environment (costs, slippage, latency, fill assumptions, capital, data, test period).
- You compare any backtests side by side. Every backtest is stored with its spec, its results and the fingerprints of the datasets it read.

| | |
|---|---|
| What goes in | an idea in plain language, at any level of detail |
| What comes out | a strategy with its parameters exposed; backtests and sweeps; comparisons, summary cards and reports |
| What can be tested | anything that can be stated as "at time t, using only what was known at t, do X": rule sets, strategies that learn, reactions to events, combinations of strategies, pure forecasts |
| Data | any timestamped information: prices, fundamentals, macro data with revisions, news and other text, filings, insider and congressional trades, events, relationships between companies, the outputs of learners and pretrained models |
| First data | US-listed ETFs across asset classes and S&P 500 stocks, plus the large stocks of India, Hong Kong, China A, Australia, Singapore, the UK and the Netherlands: daily bars from each listing, one-minute bars from 1992 in the US and from 2004 elsewhere (D77); US macro series with every revision; synthetic data of every kind |
| Realism | decisions use only what was known; orders fill only where the data supports it; a fill the data cannot settle is settled by the profile's rule, cautious by default, and counted and listed (§13.8) |
| Exploration | any parameter or environment setting swept over ranges and combinations; every choice made walk-forward, out of sample, by default; results also judged across whole ranges; every run kept |
| Comparison | the same strategy in different environments, variations of one strategy, different strategies in one environment, any two backtests, aggregates; uncertainty bands throughout |
| Extensibility | every data source, feature builder, learner, strategy part, order type, broker profile, metric and report section is a plugin |
| User | a retail trader with a small account |
| Stack | Python on a Rust core; data in Parquet files, one copy per dataset, corrected in place; records in an analysis database (DuckDB); definitions in YAML or JSON, checked by classes (§21) |
| First working version | build stages 0 to 7 (§25) |
| Expected output | a map of how ideas behave: which hold up across their ranges and environments, which depend on optimistic assumptions, and how they compare |
| Not now | trading through a broker, paper or live |

---

## 2. Goal and success criteria

What DOKIMOS is for, the ways a backtest misleads and what DOKIMOS does about each, and when the platform and the research have succeeded.

### 2.1 The question DOKIMOS answers

*How does this idea behave under realistic conditions, across its parameters and environments, and how does it compare with other ideas?*

A backtest can mislead in these ways:

| Way it misleads | What DOKIMOS does |
|---|---|
| It uses information before it was known (look-ahead) | every record carries `known_at` (§7); a strategy reads only through the Context, which hands out only what is known by the run's clock (§10); automatic look-ahead tests (§17) |
| It trades in ways the data cannot support | an order gets only a price the data shows, made after the order reached the broker, and its fill counts only from the moment that price is known (§8, §13) |
| It assumes what happened inside a bar | knowability rules; finer data when available, otherwise the profile's rule, cautious by default; every such bar counted and listed (§13) |
| It ignores what trading costs | broker profiles with fees, spreads and slippage, on by default (§13.10) |
| It shows one lucky setting | sweeps over whole ranges, range metrics within each environment setting, and the full record of every run |
| It reports a choice made with the same data it is judged on | every choice is made walk-forward, from the past only (§15.3) |
| It reads noise as a difference | uncertainty bands on every metric and every comparison (§16.2) |

### 2.2 The platform succeeds when

- an idea said in chat becomes a runnable strategy with its parameters exposed, with no manual coding;
- any strategy parameter or environment setting can be swept by a short declaration, and the results line up side by side;
- any two backtests can be compared, and the comparison says what differs between them;
- buy-and-hold reproduces published returns;
- every backtest, run again from its record on the same machine and code while the data it read is unchanged, gives the very same results;
- every planted look-ahead bug either gets nothing from the future or is caught by a named check (§17.4);
- adding a data source, feature builder, learner, order type, broker profile, metric or report section means writing a new file, found by its name, never editing the core;
- no idea you can state precisely has to be bent to fit the platform.

### 2.3 The research succeeds when

you know, for each idea you have tried, how it behaves across its parameters and environments, which assumptions it depends on, and how it compares with the others.

---

## 3. How it works, end to end

The loop from an idea to runs and comparisons, and one idea taken through it.

### 3.1 The loop

```mermaid
sequenceDiagram
    actor You
    participant C as Claude
    participant D as DOKIMOS
    participant S as Stores
    You->>C: the idea, in plain words
    C->>S: related strategies already in the store
    C->>You: the strategy: restatement, parameters and variants with defaults and ranges, questions only where needed
    You->>C: answers, if any
    C->>D: build from parts, adding plugins if needed
    D->>D: pre-run checks
    You->>D: runs or sweeps: any parameters, any environment settings
    D->>S: every run, with its full spec and results
    D->>You: summary card, comparisons, reports
    You->>C: iterate: change anything, run again, compare
```

| # | Step | Who | Stored |
|---|---|---|---|
| 1 | You state the idea, at any level of detail | you | the note |
| 2 | Claude restates it precisely and turns every ambiguity into a parameter or variant with a default and a range; it asks only when it cannot | Claude | the strategy draft |
| 3 | The strategy is built from parts; anything missing is added as a plugin with its tests | Claude | the strategy (its file, and any new part) |
| 4 | Pre-run checks: the strategy runner's check of the whole file, generated tests, look-ahead tests for new parts, a review of each part written for the strategy (§17.3), a dry run on synthetic data, the declared data exists over the requested periods (§17). They report problems and block nothing | DOKIMOS | check results |
| 5 | You run backtests or sweeps: any parameter, any environment setting, any period | you | every run |
| 6 | Summary card in chat; full results in reports and the viewer | DOKIMOS, Claude | |
| 7 | You iterate freely: change anything, run again, compare with anything in the store | you | everything |

### 3.2 Worked example

You say: *"Buy SPY when it's dropped hard for a couple of days, sell when it bounces."*

Claude stores your note and builds strategy S-0004 with every ambiguity exposed:
- **"Dropped hard"**, variant `entry_rule`: `rsi2_below` (two-day RSI below a threshold, 5 to 20, default 10) or `down_closes` (two consecutive down closes totalling more than 1% to 5%, default 2%).
- **"Bounces"**, variant `closing_rule`: `close_above_sma` (window 3 to 10, default 5), `rsi2_above` (50 to 90, default 70), or `bracket` (target 1% to 5%, stop 2% to 8%).
- **Execution policy**: a market order, which gets the first price made after it (default), or a limit order 0.1% to 1% below the last close, valid for the day.
- **Out of the market**: cash, which earns nothing unless the run names a rate series (§14.8).
- **Time stop**: none (default), or after 5 to 20 sessions.

Nothing needed asking: every ambiguity became a parameter. You declare a sweep (its format: §15):

```yaml
sweep: s0004-first-look
strategy: S-0004
vary:
  entry_rule: [rsi2_below, down_closes]
  closing_rule: [close_above_sma, rsi2_above, bracket]
  execution: [market_next, limit_below_close]
  broker.slippage.by_order_kind.market_percentage_of_price: [0, 0.02, 0.05, 0.1]   # an environment setting, a percentage of the price (0 to 10 bps): shown per setting, never chosen
ranges: declared            # every other parameter over the range declared in the strategy
fixed:
  period: 2000-01-01..2025-12-31
  capital: 25000
  broker: retail_us_etf
  resolver: cautious        # the rule for bars that cannot tell
# choose: walk-forward with the defaults (§15.3): the previous 3 years (expanding from a 6-month minimum at the start), re-chosen each January, plateau centre
```

The summary card (illustrative numbers):

```text
S-0004  Short-term mean reversion in SPY · sweep, 1,240 runs
Period 2000-01 to 2025-12 · SPY daily · capital 25,000 · broker retail_us_etf (slippage 2 bps) · bars that cannot tell: cautious

Walk-forward, out of sample   2001-01 to 2025-12 · re-chosen each January from up to the previous 3 years · rule: plateau centre
                         strategy    naive    SPY    SPY risk-matched
Sharpe (±1 s.e.)       0.52 ±0.24    0.41    0.43    0.43
CAGR                      4.8%      3.9%     8.1%    4.6%
Max drawdown             -24%      -29%    -55%    -18%
Chosen over time       rsi2_below in 19 of 25 years (threshold 6 to 10); close_above_sma throughout

The range view   every setting over 2000-01 to 2025-12, at 2 bps
                         median   worst 10%   runs beating risk-matched SPY
Sharpe                     0.58      0.30       68%
Max drawdown              -26%      -38%
Best overall           rsi2_below 6 to 10 with close_above_sma; by regime and period in the report

Slippage      Sharpe falls about 0.07 per 2 bps; break-even at 13 bps
Execution     limit entries: +0.06 Sharpe against market orders; 18% of limit entries unfilled
Cannot tell   the bracket's closing orders: 2.4% of trades, settled by the cautious rule and listed
              other variants: none
```

The card has two parts, followed by one-line summaries of slippage, execution and bars that cannot tell; the last counts the trades whose bars could not tell, each settled by the profile's rule (§13.8):
- **Walk-forward**, the headline: what choosing by the rule would have earned on data it had not seen, with the settings it chose over time (§15). It starts in January 2001, the first re-choice date once the training window holds its 6-month minimum; the window grows until it holds 3 years, then rolls. The rule, window and re-choice frequency are the defaults (§15.3), and every walk-forward result states them, as this card does.
- **The range view**: every setting declared before the sweep, over the whole period, at the broker profile's own slippage. It shows how the range does as a whole, and which settings do best overall and under which conditions. The other slippage settings are in the report, and pooling them is available on request. Every run in the range counts equally, including the one at the strategy's default values.

The report and the viewer show every run, the parameter surfaces, and any comparison you choose.

---

## 4. Design principles

The principles every part of DOKIMOS follows. The chapters of Part II apply them, each to one part.

1. **Exploration first.** DOKIMOS is a lab. Anything can be run, varied and compared, as often as you like. Nothing is frozen, sealed, penalised or gated. You judge results across whole ranges, and every run is kept.
2. **Realistic about time and execution.** A run acts at each instant on what is known by then, and on nothing else: what is not known yet is waited for, and nothing that becomes known later changes what was done (§8). An order gets only a price made after it reached the broker, and its fill counts from the moment that price is known (§8.6, §13.3). Orders fill only where the data supports it. Where the data allows two readings, the one that cannot overstate a result is taken: a bar that cannot tell is settled by the profile's rule, cautious by default, and counted and listed (§13.8). Every choice DOKIMOS makes for you, of settings, learners or variants, is made walk-forward, from the past only (§15.3).
3. **Protect results from code and data errors, automatically; never restrict what you run.** Look-ahead tests, accounting checks, data-quality checks and self-tests run on their own. They report problems; you decide.
4. **Modularity and swappability everywhere.** Data sources, feature builders, learners, order types, execution policies, broker profiles, metrics and storage can each be replaced or extended without rewriting the rest. Whatever brokers do differently is a model of the broker: it can be swapped, and every number in it is a setting (§13.11).
5. **Any strategy fits.** An AI reading an idea builds it from existing parts and extension points, without changing the core.
6. **Each part knows only its own.** Only the Context knows what was known when: written code is handed rows, and never holds the Context, a file or the clock (§10.2, §17.3). Nothing but the strategy knows how the strategy decides: the engine, the broker and the Context do the same whether a fixed rule, a learner or a coin toss sent the order (§11.5). The strategy decides what to order and how, and when it decides; the engine only carries it out (§12.5). Every strategy is asked at each of its moments, and nothing is worked out ahead (§11.2).
7. **Comparability.** All strategies run on the same engine, broker models and metrics. Every comparison states what differs between the backtests compared.
8. **Parameter studies.** Any parameter, the strategy's own or its environment's, can be varied across repeated runs by a short declaration. Results are shown per environment setting by default and pooled only on request.
9. **Custom metrics.** A metric defined once is computed for every backtest, old ones included.
10. **Proportional complexity.** Simulate only the detail a strategy needs. Broker profiles range from one cost number to full detail; every parameter has a default, so a learner only has to learn the ones that matter.
11. **Reproducible.** Every backtest records what it needs to run again: its spec, its seed, any AI outputs it used, and the fingerprints of the datasets it read. Run again on the same machine and code while that data is unchanged, it gives the very same results (§15.1). A backtest that read data changed after it ran is flagged.
12. **Design first, technology last.** The information model, then the parts, then one technology stack chosen for the whole, since a tool that looks best for one part can fit the whole badly (D2). The stack is embedded and plain: libraries and files on your machine, no servers to run.
13. **General interfaces, minimal implementations.** The core is shaped for any data and any strategy from the first commit; only what a strategy needs gets built. Nothing is designed around one dataset, and a dataset may hold no time at all.
14. **Plain language in; numbers and plain language out.** A name means one thing, and says its unit where it has one (§21.5).

---

## 5. Scope

What DOKIMOS tests, who it is for, what the first working version builds, what is designed for and built later, and what is out of scope.

### 5.1 The common shape

Everything DOKIMOS tests has the same shape:
1. timestamped information;
2. decisions at chosen times, using only what was known then;
3. orders, through a simulated broker;
4. outcomes, net of costs.

Anything that fits this shape is in scope. §20 shows how very different ideas fit it.

### 5.2 Who it is for

A retail trader with a small account (D4). So market impact and volume limits are not modelled, and capital matters through per-order fees, whole shares and margin.

### 5.3 Built in the first working version

- the information model and layer: every kind of data, revisions, point-in-time access;
- daily and one-minute bars of US-listed ETFs across asset classes (equity sectors and countries, bonds, commodities, gold, real estate), of S&P 500 stocks, and of today's members of large indices in India, Hong Kong, China A, Australia, Singapore, the UK and the Netherlands (D49, D77);
- US macro series with their full revision history (ALFRED);
- synthetic data of every kind, including finer bars and ticks to test the broker;
- features, outcomes and learners, trained walk-forward;
- strategies as files that name their parts: compositions, templates driven by a learner's predictions, and combinations, with new parts where nothing existing fits. Long, short and leverage are implemented; short and leverage are off by default;
- the broker: order types, fill rules, knowability rules, costs, accounting;
- an engine and broker that handle any bar interval, intraday included (D50);
- real one-minute bars from the start: the refined S&P 500 and SPY set (2021-01-04 to 2026-03-31, 4:00 to 20:00), every security that was ever a member kept for its whole life of exchange trading in the window (§23), so every stage runs on real intraday data and a point-in-time stock universe;
- backtests, sweeps, the strategy store and the backtest store;
- walk-forward choosing, the default for every choice;
- comparisons, metrics, uncertainty bands, summary cards and reports;
- automatic checks and self-tests;
- the Claude loop.

### 5.4 Designed for from the first commit, built when a strategy needs it

Each is later work (§26):
- real data finer than one minute for the broker: bars under one minute or individual trades (E9);
- individual stocks beyond the S&P 500, with delistings and point-in-time universes (E2);
- fundamentals as filed; insider and congressional trades; news and other text, with language models; earnings and other events;
- crypto, futures, FX and options;
- strategies that hold other strategies, and strategies created during a run by an AI overseer (§18);
- forward tracking on new data;
- machine learning at scale;
- the GUI (E15).

**Off for now, noted for later (§26):** a size cap on orders relative to traded volume; market impact; order-book and queue modelling, which market making, latency arbitrage and other high-frequency ideas need; auction cut-off times; trading before and after the regular session, whose place is in the design from the start (§8.2).

### 5.5 Out of scope

Trading through a broker, paper or live; real capital; financial advice (D51). Strategy code never knows whether it is in a backtest, so a broker connection can be added later without redesign.

### 5.6 Why these first data

Why ETFs:
- clean free data with long histories;
- little survivorship bias for broad funds;
- low and well-understood costs;
- many asset classes, which gives real regime variety from a small universe. Stocks and bonds fell together in 2022 and diverged in 2008.

Why ALFRED macro data in the first version: it is free, it is not market data, and every figure is revised. If the information model handles it correctly, it is not quietly built around prices.

---

# Part II. The design

## 6. The parts and their layers

DOKIMOS is made of a few parts, each with one job, stacked in layers so that each depends only on those below. This chapter names them and the rules that hold between them; each part has its own chapter, and §25 says which are built.

### 6.1 The parts

| Part | What it does | What can be swapped |
|---|---|---|
| Data sources | fetch and normalise data; declare coverage, resolution and delays. The "data broker" is just the sources and their delays (D31) | one adapter per vendor |
| Information layer | store information as datasets, one copy each, corrected in place (§9); serve it through the Context, as it was known by the run's clock, in the two views (§7, §10). The Context is the gate: a strategy declares what it reads, and nothing else is handed out | dataset kinds |
| Feature builders and learners | feature builders turn the rows they are handed into features, pretrained models and the alignment operators among them; an outcome is a feature taken at a later moment, with no code of its own. A learner is the part of a strategy that learns, at the moments its strategy file names, and forecasts at every decision (§11) | any number, as plugins |
| Strategy | a file of settings, in sections (§12): what it reads, when it decides, its features, an optional learner, its rule, which decides what to hold, risk limits, and its execution policy, which turns what it wants to hold into orders. Each can be fixed, swept or learned | every part |
| Strategy runner | plays a strategy's file. It holds the Context, asks it at each of the strategy's moments for the rows the strategy declared, hands copies to the strategy's feature builders, rule and execution policy, and gives the engine back orders (§12.2) | |
| Broker | turn orders into fills: when, at what price, at what cost (§13); keep the account (§14) | broker profiles, and a model for each question the broker answers, order types included |
| Engine | run one spec on one clock: its loop moves the clock, the broker fills orders as their prices become known, and at each of the strategy's moments the strategy runner is asked for orders; return its results (§8, §14). It runs no learning: learning is the strategy's own (§11.5) | |
| Backtester | run many specs: sweeps, walk-forward choosing; compute metrics; save everything to the store (§15) | search methods, selection rules |
| Strategy store | each strategy: the original note, its file and any new parts, its parameters, its lineage (§12.10) | |
| Backtest store | every run: its full spec, the fingerprints of the datasets it read, its results; detailed logs made again on demand (§15.6) | |
| Metrics | compute numbers from run results, including comparisons, range metrics and uncertainty bands (§16) | every metric |
| Viewer | read the stores and present results, comparisons and aggregates; it never writes; later it grows into the GUI (§16.4) | views, report sections |
| Checks | look-ahead tests, the checks of every run, accounting checks, data-quality checks, self-tests (§17) | every check |

**The strategy and the broker are two parts.** The strategy makes the choices, its execution policy among them; the broker is the environment, the market's response to them (D28).

**The engine runs one backtest, the backtester many.** They are separate layers, since the backtester calls the metrics and the stores and so cannot sit below them (D56).

**What a strategy declares** (its `reads` and `schedule` sections, §12.3): the datasets, tables and values it reads, at what resolutions, and how far back; which securities, as a universe or by name; when it decides; and the least broker detail it needs, such as fills inside a bar, a latency or finer data. The Context hands out nothing else (§10.3).

**Market and sectors are data and groupings**, not parts of their own: index levels, sector membership as states, features across securities such as ranks within a sector (D30). If a strategy needs more detail, the AI writing it adds a feature builder, grouping or dataset as a plugin. The same route stays open for representing other real-world parties later.

Further parts, such as a scheduler or explicit real-world parties, can be added later without changing the core. §20 shows how very different ideas fit these parts, an intraday, a sector-based and a year-long one among them, and what does not fit yet.

### 6.2 Layers

Information flows up from sources to results; each layer depends only on those below.

```mermaid
flowchart BT
    core[core: time, calendars, subjects, hashing, registry]
    info[information: sources, dataset kinds, declarations, reliability, two views, the Context]
    feat[features and learning: feature builders, pretrained models, alignment operators, outcomes, learners]
    strat[strategy: strategy files and their sections, the strategy runner, intents, execution policies, parts, templates, meta-strategies]
    broker[broker: orders, fills, knowability, costs, models and profiles, the account]
    engine[engine: the clock and the loop, single runs]
    evals[metrics: metrics, baselines, comparisons, ranges, bands, Monte Carlo, regimes]
    stores[stores: strategy store, backtest store]
    bt[backtester: sweeps, walk-forward choosing, parallel runs]
    ui[interface: Claude skill, CLI, reports, viewer, GUI later]
    checks[checks: look-ahead, the time rule, accounting, quality, self-tests]
    core --> info --> feat --> broker --> engine --> strat --> evals --> stores --> bt --> ui
    checks -.tests.-> info
    checks -.tests.-> feat
    checks -.tests.-> strat
    checks -.tests.-> broker
```

Two rules hold everywhere:
1. **A lower layer never imports a higher one.**
2. **A strategy reads data only through the Context.** The strategy runner holds the Context. A written part, a feature builder, a rule that decides or an execution policy written for a strategy, most often by an AI, uses only the rows and numbers it is handed: it opens no file and reads no data by itself. It may import any library. What holds written code to this, since no check reads code, is §17.3.

---

## 7. Information

Everything DOKIMOS studies is information. This chapter states the one record every piece of it follows, the rules of that record, how each kind of data maps onto it, the shapes it is stored in, and how prices are kept.

Sketches of code in this plan are written in Python for readability; which parts of DOKIMOS are Python and which are Rust is §21.4.

### 7.1 The record

Every piece of information has these attributes (D5):

| Attribute | Meaning |
|---|---|
| value | the content: a number, a category, a text, a structure |
| reliability | how far the value can be trusted (§7.3) |
| subject | what it is about: an instrument, a company, a country, a series, a document. Resolved as of the record's date |
| start, end | when the event happened, or the period the value describes. `start = end` for an instant |
| `known_at` | when it became known: the moment it appeared in public, including any publication delay. The delay of a trader's own data feed is not part of it; that is a setting of the broker (D94) |

A decision at a moment `now` sees every record with `known_at ≤ now`, and nothing else.

`known_at` is on every record (D6). It differs from start and end for fundamentals, macro data, news, index changes, corporate actions and disclosures, and it alone tells a revision from the original. A table may state it as a column, or by a rule of its own: a one-minute bar is known as its minute ends. A table that states no time is served the same at every moment, and is said to be not point-in-time (§7.3, §10).

### 7.2 Rules

- **Records are only ever added.** Nothing is edited or closed.
- **A revision is a new record** with the same subject, the same start and end, and a later `known_at` (D7). There is no `valid_until`: strategies react to the newer information, which supersedes the old. When needed, "when was this superseded" is derived from the next revision.
- **Two views**, offered to every strategy and, through it, to its feature builders (D8):
  - *latest known revision of each fact*, the default, which almost every rule needs;
  - *all revisions*, for features built from the revisions themselves: the size and direction of a revision often moves markets.
- **A retraction** (a cancelled trade, a withdrawn article, withdrawn guidance) is a new record marking the fact withdrawn, so records stay append-only (D9). The refined set holds none: its minute bars are the record after the exchanges' cancellations of trades, and single trades with their cancellations are for the gold set (§23).
- **A correction is not a revision.** When a vendor fixes a value that was never real, such as a bad price that was never on the market, the corrected value replaces it in the dataset. Each dataset is kept as one copy, with no dataset versions, and backtests that read the corrected data are flagged (D10, §9.4). There is no per-record `ingested_at`.
- **Aggregates are information over their period.** A bar's high and low, a group of events, a fill inside a bar: start and end span the period, and `known_at` is the period's end, plus any delay.
- **Features, outcomes and predictions are information too** (D13, §11):
  - a prediction is known when it is made: its inputs' `known_at` plus compute time; its start and end are the period it predicts;
  - an outcome such as "return over the 5 days after day d" has start d, end d + 5, and `known_at` d + 5, so a strategy learning at time T can use it only once d + 5 ≤ T. It is the 5-day return as it stands on day d + 5, set beside day d: a feature taken at a later moment (§11.4);
  - a fitted state (a trained learner, a learned rule or allocation) is information known at its training time.
- **Subjects are resolved as of the record's date** (D14). Tagging a 2005 article with today's tickers or today's sector classification is a leak; resolving them as of the article's date is not. The mappings themselves (ticker to instrument, instrument to issuer, instrument to sector, index membership) are information with start, end and `known_at`.
- **Market data is stored under one identifier per security**, never per ticker (D78):
  - spellings of one security are one subject: CENT.A and CENTA, or QQQQ and later QQQ;
  - two securities of one company are two subjects: GOOG and GOOGL, BRK.A and BRK.B, a company's preferred shares;
  - which ticker each security traded under, and which company issued it, is a states dataset of its own;
  - each security has a permanent name you can read, given once and never changed or reused: its country, and the ticker and day it was first seen under in the data that first named it, as `US:FB@2021-01-04` in the refined set, which begins that day (META, under its ticker then). The current ticker is always shown beside it. Two securities cannot get the same name, because a ticker means one security on a day; a name given twice is a fault in the data or the code, and the build counts it (§23.7). Companies are named the same way, from their first ticker and first day, with SEC's CIK beside them where there is one (not built yet: the refined set carries the CIK as a column, §23.7). Why: a name as stable as CRSP's PERMNO, that a person can read (D83);
  - names come from a registry that only grows: a rebuild reads it first, matches every security it finds to its existing name, and names only securities never seen before (not built yet: it is built before a rebuild whose window starts on another day; until then the refined set's names are provisional, §23.7). Tickers, exchanges, FIGI and CIK are dated links to the name, not the name itself: a ticker with an exchange identifies a listing on a date, since tickers are renamed and reused, securities change exchange, and a US stock trades on every exchange;
  - strategies are numbered `S-0004`, with no colon, so a strategy and a security can never be confused.

### 7.3 Reliability

Reliability says how far a value can be trusted. Where a dataset has something to say of it, it says it in plain readable columns, with a legend that explains each word, and with no columns of uncertainty (D11, D97): a mark nobody can read is worth nothing. A dataset with one source and no doubts, such as the macro set, has no such column.
- **Its source:** where a value was chosen among sources, which one gave it.
- **Its doubts,** in words: such as stale, inconsistent, or disagrees with a second source. They are set by the source's declaration and by the checks of the build (§9). For the output of a pretrained model, a doubt can say that its input predates the model's training cutoff (§28.2).

Provisional and final figures need no doubt: each revision is its own record. Strategies may use reliability or ignore it. A learner's or a pretrained model's confidence, or a prediction's distribution, is part of the prediction's value (§7.4).

### 7.4 How each kind of data maps onto the record

| Information | Value | Start, end | `known_at` | Notes |
|---|---|---|---|---|
| Bar open, its first price | price | the bar's start | as its table states (§8.5) | each field of a bar is its own piece of information (D12) |
| Bar close, its last price | price | the bar's end | as its table states (§8.5) | the day's close can be published minutes after the session ends |
| Bar high, low, volume | price, quantity | the whole bar | with the last price | when inside the bar is unknown |
| Trade (tick) | price, size | the trade's time | trade time | |
| Order-book snapshot (later) | prices and sizes | the snapshot's time | the snapshot's time | |
| Income-statement item | amount | the fiscal period | filing acceptance, plus one session by default | a restatement is a new record |
| Balance-sheet item | amount | the period end, an instant | filing acceptance, plus one session by default | |
| Macro figure | value | the reference period | release time | each revision is a new record (ALFRED vintages) |
| Analyst estimate | value | the period estimated | publication of each revision | |
| Corporate action | ratio or amount | ex-date or effective date | declaration date | |
| Event: earnings, index change, rating change, insider or congressional trade | payload | when it happens or takes effect | announcement, filing or disclosure | defaults below |
| Document: news, filing text, transcript, post | text | the event it describes, or publication if none | publication, or receipt if later | |
| State: index membership, sector, ownership, supply-chain link | the relation | the period it holds; the end stays open until known | announcement | a newly announced end is a new record |
| Feature | value | as computed | its inputs' `known_at` | |
| Prediction | value, with uncertainty | the period predicted | inputs' `known_at`, plus compute time | |
| Outcome | what happened | the horizon | the horizon's end | a feature taken at the horizon's end (§11.4) |
| Snapshot-only source (a page that shows current values) | value | the snapshot time | the scrape time | usable only from the day collection began |

Where no source says when a thing became known, `known_at` stays empty: it is never made up, and the record is usable from the day it takes effect, never before. A date without a clock time counts as known at the end of that date in the market's own time zone, so it is never early (D96).

**`known_at` defaults by domain**, and the trap each avoids:

| Domain | `known_at` default | Trap it avoids |
|---|---|---|
| Market bars | each price when its table states it (§8.5): a one-minute bar at its end; the day's open and close when each was published | trading on a bar before it closes; using the day's close before it was public; a first price counted from the bar's start, before anyone had traded at it |
| Corporate actions | declaration date for decisions; ex-date for accounting | knowing about a split or dividend early |
| Fundamentals as filed (SEC EDGAR) | filing acceptance time, plus one session | dating results at quarter end; using restated values |
| Fundamentals from a vendor | the vendor's point-in-time date if it has one, otherwise the filing date plus a lag; marked with a doubt if the vendor overwrites figures with restatements | treating restated figures as what was reported |
| Analyst estimates | publication time of each revision | using the consensus as it was later revised |
| Macro | release time; each revision is its own record (ALFRED) | figures revised after the decision |
| News | publication time, or receipt time if later | headlines stamped earlier than they arrived; vendors filling in history later |
| Insider trades (Form 4) | filing acceptance time; Form 4 is due within two business days of the trade | acting on trades before they were public |
| Congressional trades | the actual disclosure date: the law allows up to 45 days after the trade, and late filings happen | dating by the trade: the largest leak in this data |
| Earnings timing | the scheduled date as known in advance; the actual time at release | defining a "delay" with information from after the fact |
| Index membership | announcement date | today's members filled back into history |
| Credit ratings | publication time | knowing a downgrade before it was published |
| Social media | post time, plus collection delay; deleted posts are missing | testing only on posts that survived |
| Outputs of learners and pretrained models | inputs' `known_at`, plus compute time | a value computed with later inputs |

The declaration validator knows these traps (not built yet: built when a strategy first needs it, §25). When a declaration falls into one, for example an insider-trade dataset whose `known_at` is the transaction date, or a facts dataset whose `known_at` is the period end, it warns and names the risk. The dataset is used as declared, and the warning travels with it into every run and report that uses it.

### 7.5 Storage shapes

All information follows the one record. For storage and access, datasets come in six shapes, each with a canonical schema, so that each is stored and read in the way natural to it (D15):

| Kind | Shape | Examples | Key |
|---|---|---|---|
| series | a value per subject per time | bars, macro series, rates, yields | subject, start (and interval), field |
| facts | values per subject per period, revisable | balance-sheet and income items, estimates, guidance | subject, period, item |
| events | discrete happenings with a payload | earnings, splits, dividends, insider and congressional trades, index changes, macro releases | event id, subjects |
| documents | text or binary payloads | news, filing text, transcripts, social posts | document id, subjects |
| states | something true over an interval | index membership, sector classification, ownership, supply-chain links | subjects, start, end |
| derived | the output of a feature builder or a learner | sentiment scores, embeddings, forecasts, signals | as its inputs |

If a dataset ever fits none of the six, a seventh shape is added as a plugin; the information layer does not change. The kinds a dataset declares today, and how each is read: §10.5.

**Adding a dataset** is a declaration: its kind, schema, subject type, how start, end and `known_at` are derived, and the doubts its rows can carry.

```yaml
dataset: fundamentals.us_xbrl
kind: facts
source: sec_edgar
subject: issuer                         # mapped to instruments as of the date
keys: [issuer, period, item]
start_end: fiscal_period
known_at: accepted_at + 1 session       # conservative: usable the session after acceptance
revisions: keep_all                     # restatements become new records
checks: [fundamentals_basic]
```

```yaml
dataset: news.us_equities
kind: documents
source: news_vendor                     # chosen in O10
subject: issuer
start_end: published_at
known_at: max(published_at, received_at)
payload: { headline: text, body: text, tickers: list }
```

### 7.6 Prices

- The store keeps raw prices and corporate actions (D16).
- A total-return index is derived from them, accumulated forward: each day's return comes from that day's raw prices, dividend and split.
- Back-adjusted price histories are never stored as truth, because they rewrite the past with future events. A "price above 5 dollars" filter on back-adjusted prices knows about dividends paid years later.
- Return-based features use the total-return index. Rules about price levels, and every fill, use raw prices.
- A strategy that asks for back-adjusted prices gets them computed at the moment it asks, from raw prices and corporate actions; the run notes that it used them (§11).

---

## 8. Time

How a run tells time: the principle every rule of time applies, the clock, when a strategy decides, when each price is known, the time rule, and what happens at one instant. Which price an order gets is the broker's (§13); the engine's parts and its checks are §14.

### 8.1 The principle

A run acts, at each instant, on what has become known by then, and on nothing else. What is not known yet is waited for. Nothing that becomes known later changes what was done (D117). Every rule of time, here and in the broker and the engine (§13, §14), is this principle applied to one thing.

An instant is a moment at which something can change in a run: a price becomes known, the strategy decides, an order reaches the broker, a split or a dividend takes effect.

### 8.2 Timestamps, calendars and sessions

**Timestamps** are stored in UTC and interpreted through each venue's calendar: sessions, holidays, early closes, markets open around the clock. Each source's timestamp conventions and time zone are set when the source is added.

**Session types.** Where a dataset states its sessions, from the exchange's calendar (§9.5), every moment has a session type: pre-market, regular, after-hours or closed (D106). A market states its sessions; one that never closes states them as always open, one session type at every moment. A dataset that is no market, such as a series of economic figures, states none: it has no session types, and no order fills on it. A strategy reads it like any other dataset, and learns from it, while its orders fill on a market (§10). A holiday is a day that is closed throughout; a half day has a shorter regular session. The type is worked out from the time and the sessions when the data is read, not stored (§10.9). What can fill in each session type is the market's side, a physical limit stated in the broker profile (§13.2). Which sessions a strategy trades in, and with which orders, is the strategy's own choice, within that limit.

### 8.3 One clock for each run

Each run has one clock. Only the engine's loop moves it, in one place, and only forward. No request for data names a time: the clock, which alone holds the bars the run fills on and the official prices it is valued at, and the Context both answer by the run's clock (§10.1, §14.1). The engine runs on it (`engine/clock.rs`).

Why:
- **A time named by the asker can be the wrong one.** A wrong time planted where the engine notes each security's last price showed the strategy a price not yet known, while every fill stayed the same, so no check of the account saw it. Where the clock holds the bars, a request names no time, and the mistake cannot be written.
- **A clock for each run, not one for the program.** A strategy may run an engine of its own inside a decision (§18). With one clock for the program, that inner run would move the outer run's clock and change what the outer run reads and fills; with one for each run, it cannot.

### 8.4 When a strategy decides, and when the broker looks

**The decision grid.** A strategy decides at the moments its schedule names (§12.3): every bar of some interval, fixed clock times, calendar rules, the moment an event becomes known, or a mix of these. A decision on every bar is made at the moment the bar becomes known, not at the next bar's start. A dataset with no calendar gives no calendar rules; its strategy names its moments. The grid can be as fine as the strategy's finest information. Event data gets a resolution by grouping (per minute, hour, day or session); the grouping is a choice to experiment with, and each group is known at its end.

**The decision time is free** (D92). The only check on it is that it is at or after the `known_at` of everything the decision uses. It can fall inside trading hours or outside them, and it is never moved to the next bar, or to the next instant the data has: moved so, it would trade at other prices than the moment the strategy chose. A delay is a length of time, never a number of bars.

**A strategy is asked once at an instant.** On the known times of real data nothing fills after its answer at the same instant, so there is nothing to ask again about. Asked again after its own order had filled at that instant, it could send an order filled at a price that fill had shown it.

**The execution grid.** For each traded security, the broker looks at its orders only as a price of the table the run fills on becomes known (§13.1), each at the moment §8.5 gives it.

**Why two grids.** One time unit cannot serve both: information finer than the traded security's prices, such as news at noon beside daily prices, cannot price a trade (D17). The decision grid is declared by the strategy; the execution grid comes from the broker's data for each security; the broker and the time rule enforce them. Sources are aligned through `known_at` and the venues' calendars.

**Resolutions.** The broker's and the engine's data may come from different sources than the strategy's, but for each security it is at the same resolution or finer, never coarser. The strategy never sees the broker's finer data, so finer data settles what a bar cannot tell without reaching the strategy (D19).

**Mixing resolutions.** A strategy can read several resolutions at once, for example weekly or hourly data to pick the day and minute data for the entry. Slower information becomes visible only once known: a daily bar's high, low and close are invisible to a 5-minute decision until the day's close is known; a quarterly figure becomes visible when it is filed.

### 8.5 When each price is known

A slot is the span of time one bar covers, whether or not a bar is there: one minute, or one day's session. It holds the trades from its start up to, and not including, its end; a slot in which nobody traded has no bar. A bar's first price is the price of the first trade made inside it, and its last price that of the last. The official close is the price of the day's closing auction, where all who want to trade at the close meet as the session ends. The bar is stamped with the moment it starts, and that is not the moment of its first trade: ERIE on 2021-03-01 trades at 9:58 and then not until the minute from 10:07, at 243.54, which is the first price of its hourly bar from 10:00. Counted from the bar's start, an order would be filled at 10:00:00 at a price nobody had traded at yet.

So each price counts from the moment its table states it is known:

| Table | Its first price is known | Its last price is known |
|---|---|---|
| one-minute bars | as the minute ends | as the minute ends |
| a longer bar built from one-minute bars | as its first minute that traded ends | as the bar ends |
| daily bars that state `open_known_at` and `close_known_at`, as the refined set's do | at `open_known_at`, which the refined set states as the end of the first minute of the session whose range holds the official open | when the official close is published (`close_known_at`): a minute after the session ends on most days, up to thirty minutes after |
| a table with nothing finer, and no such columns | as the bar ends | as the bar ends |

A bar's high, low and volume are known with its last price. The refined set stores each known time on a whole minute (§23.4).

- **The end of the minute, not its start.** One-minute bars are the finest data the refined set holds, so a trade is placed to its minute and no closer. Counted from the minute's start, the account would have a fill early, by seconds as a rule; counted from its end, late by what is left of the minute, and never early. A strategy asked inside the minute cannot learn that a trade comes, or its price, or that none comes.
- **A table with nothing finer.** Both prices of a bar count at its end, first prices before last prices; the order still gets the first price. A strategy that decides once a bar loses nothing by it. What such a strategy cannot do is act inside a bar on what happened in that bar: asked at noon, it does not yet know of the purchase made that morning.

**Bars take effect in order.** A table that orders fill on states its slots, and a deadline for each: the moment by which its bar, if it comes, is known. Deadlines rise from slot to slot. A bar takes effect, its first price and then its other prices, only once every slot before it holds a known bar or is past its deadline, and so known to be empty. A bar published while an earlier slot is still open waits until that slot holds a known bar or its deadline has passed: the clock waits on deadlines stated before the run, never on a bar that has not come, and nothing is refused for it. A part of a bar published after its slot's deadline is late: it is listed as it is published and never handed out, and nothing done is undone. A bar's other prices wait for its first price until the deadline at the latest; once it passes, the first price is known to have missed, and the bar takes effect by its last price alone: an order meets that one price, since without the first price nothing says whether the high or the low came first. A table that states no slots, or no deadline for them, cannot be filled on.
- Trades are made in time order, so an order must meet a slot's trades before the next slot's. Taken as each is published instead, an order to buy once the price rises to 101 bought at 103 in the second minute, because the first minute, which reached 102, was published later.
- An empty slot cannot be told from a bar published late until its deadline has passed. Waiting only for the earlier bars that exist takes an empty minute as known to be empty, and acts on a later bar while an earlier one could still come. Waiting for the deadline closes this, and changes nothing on the real set.
- The refined set has no bar published out of order, daily or by the minute.

**An official close takes its place in that order too.** The official close is the price a session's closing auction makes as the session ends (§13.3). As a price orders fill at, it takes its place among its security's prices in the order they were made: after the other prices of a bar that ends as it is made, once every slot before it holds a known bar or is past its deadline, and before the first price of a bar that starts then, which waits for it. Its deadline is that of the table of the days, for the refined set the end of the day's hours: a session with no closing auction is known to have none only then, and the bars after it wait until then. A close published after its deadline is late. A holding is valued at an official price from the moment it is known, whatever the bars.
- Under a profile that fills after hours, an order still waiting as the session ends meets the closing auction before the minute from 16:00, as at the exchange. Without the wait, on the 116,950 of the refined set's 761,744 daily bars whose close is published two to thirty minutes after the session, the minute from 16:00 came first, and such an order got its first price in place of the auction's.
- On the daily bars, 11 of which state their other prices as known before their first, the close comes with the bar it waited for, not at the end of the day's hours.
- The deadline of a close can come after those of the minutes that follow it: they then wait past their own deadlines, and a part of one published after its own deadline is late all the same.

**So does the end of an order, by a cancel or at its expiry.** Hourly bars, each due by the end of the hour after it: a limit to buy at 98.50 waits, the hour from ten goes no lower than 99, the hour from eleven has no bar, and the hour from twelve opens at 98. A cancel that reaches the broker at 11:30 ends the order after every price made before 11:30. Until noon a bar of the hour from eleven could still come and fill the limit, so the cancel acts at noon, and ends the order before the first price of the hour from twelve. A cancel, or an expiry at a moment, takes its place among its security's prices in the order they were made: after a bar under way at its moment, which keeps what it does, and after an official close made by then. It acts once every slot before it holds a known bar or is past its deadline, and every close before it is known or past its deadline; never before its own moment, and never where it lies past the end of the data.
- Acting at once, a cancel would stop an order that a bar still to be published fills, and the order vanishing would tell the strategy, before anyone could know it, that no trade came.

**A fill counts from the moment its price is known**, as its table states it. It is shown to the strategy then, and a sale's cash is there from then. There is no setting for it. A fill has two moments: when its trade was made, and when its price became known; no instant inside a bar is invented. Counted from the bar's start, the account would hold a trade before it was made, and a strategy asked meanwhile would learn that a trade comes, and its price. Counting from the moment the price is known changes no trade of a strategy that decides once a bar.

### 8.6 The time rule

Always on (D18, D117):
- **A decision uses only what is known at its moment:** `decision time ≥ known_at` of every input.
- **An order reaches the broker at its decision's time plus the latency, and gets the first price made after it** (§13.3). It never gets a price that was already known when it reached the broker, or that its decision was shown. So `fill time ≥ decision time + latency`, for the moment the trade was made.
- **A fill counts from the moment its price is known** (§8.5).

Every fill of every run is counted against it (§14.10). The latency is one setting of the broker profile, a time of nought or more (§13.2).

What follows:
- A decision that uses a bar's last price cannot be filled at it: that price was made before the bar was known. With no latency the order gets the next bar's first price (§13.3).
- An order that reaches the broker inside a bar gets no price of that bar that may have come before it. On daily bars, a decision on the day's first price, made once `open_known_at` has passed, gets the day's official close, made as the session ends (§13.3).
- A strategy learns of a fill at its first moment once the fill counts, that instant's own fills included (§8.8).
- Example with daily bars: the close becomes known at 16:05; the decision is made at 16:05, or at midnight; it fills at the next session's open. It does not wait for that open to be "decided" and then fill one bar later.
- A fill at the day's open or close is a fill in that auction, so its order must reach the broker by the session's open, or before its close. A decision made after the session's close never gets that close. The auctions' own cut-off times, some minutes earlier, are not simulated (§26).

### 8.7 Intervals

- An interval is n × unit, where the unit is tick, second, minute, hour, day, week or month. Custom multiples such as 3 minutes or 4 hours are allowed.
- A series never mixes intervals; the interval is part of every bar's key.
- Bars are fetched natively where a source serves the interval, otherwise built from the finest stored interval that divides it. Native daily bars are preferred over daily bars built from minutes, because official opens and closes come from auctions.
- Bars are labelled by their start; when each of their prices is known is §8.5.
- Annualisation uses bars per session × sessions per year.

### 8.8 What happens at one instant

The clock jumps from one instant to the next, since nothing can change between two, and takes at once every security with a price that became known then (D46). A broker that looks only every so often is another broker, not the same one made slower: a clock that ticks at a fixed step gives other fills unless every instant falls on one of its ticks.

At each instant, in this order:
1. The clock is moved to it.
2. The broker checks its waiting orders against the prices that became known now, in the order they were made: a bar's first price, then its last, then the official close made as that bar ends, then the first price of the bar after it. All that can trade at one of them trades before the next is looked at. A cancel or an expiry reached among them ends its order in its place (§8.5).
3. What reaches the broker now: an order joins its list, with the first bar and the first official close made after it worked out then, once (§13.3); a cancel, and an order's expiry at a moment, take their place among their security's prices (§8.5, §13.4).
4. At one price: sales first, then purchases in the order they were placed, and all of it again until a round trades nothing. A sale that closes units of a lot whose purchase trades at that same price waits for it. So a sale can pay for a purchase, and that purchase can give a later sale its units, at the same price. A purchase trades in a round only where the cash pays all of it. Once a round trades nothing, the purchase placed first among those the cash does not pay is settled as the profile's model says, refused whole by default (§13.4), and the rounds go on.
5. Holdings are valued at the official prices known now.
6. Interest is paid, as each session's day starts (§14.8).
7. What is set for this instant is done: a split, a dividend (§14.7).
8. If this is one of the strategy's moments, it is asked, once. It is shown its account as it stands, with this instant's fills.
9. A price made at this very instant, such as a first price a table states as known as its bar starts, is checked last, so that an order sent now can have it.

- **The prices known now before what reaches the broker now.** A limit to buy at 99 waits, and a cancel of it reaches the broker at 11:00, as the hour from ten, which went down to 99, becomes known. That hour was made before the cancel: the limit buys in it. Every price known now was made before now, so an order that reaches the broker now gets none of them (§13.3), and a cancel leaves them what they do.
- **First prices before last prices.** A purchase at the first price of its minute, 100, and a sale at the last price of its own minute become known at the same instant. Taken together, the sale would pay for the purchase with money that came in later in the minute than the price it buys at.
- **Again until a round trades nothing.** In a chain of orders at one instant, each purchase paid by the sale before it, the later orders trade only if the rounds go on. One round is another assumption, not an error: a setting added when wanted.

---

## 9. Data: sources, the pipeline, edits and checks

How data comes into DOKIMOS, how a set is stored, known and edited, and how it is checked, for any dataset. What is particular to each set built is in Part III: the refined S&P 500 set (§23) and the macro set (§24). How a run reads a set is §10.

### 9.1 Sources

**Each vendor is an adapter.** It fetches raw data, brings it into one canonical form, and reports what it can serve: the kinds of dataset, the subjects, the resolution, how far back its history goes, whether it is point-in-time or snapshot-only, and its delays.

```python
class DataSource(Protocol):
    name: str
    def capabilities(self) -> SourceCapabilities: ...
    def fetch(self, request: FetchRequest) -> RawFrame: ...       # vendor-specific
    def normalise(self, raw: RawFrame) -> CanonicalFrame: ...     # to a canonical schema
```

In the pipeline the two halves are two steps (§9.2): `fetch` is the source's collector, and `normalise` its declaration in standardise. The collectors are written when a strategy first needs data the raw folder does not hold (§26.1); until then the raw files are taken as downloaded.

**Synthetic data** (D123; not built yet: groundwork step 4). A part of the product, `data/synthetic.py`, writes a whole dataset from a short description and a seed. It writes it as the pipeline writes a set, with its declaration, so the Context serves it like any other (§10):
- securities, and a calendar of sessions;
- one-minute bars, with minutes that have no bar, and the daily bars built from them, so the two always agree;
- for every value, the moment it is known, drawn too: a bar's first price apart from its other prices;
- events, each with the day it became known: splits, dividends, a security that leaves;
- a list of members that changes over time;
- a series whose values are revised, and a table that states no time.

Bars only for now: single trades come beneath the minutes in stage 6, and no reader changes. It must give two things:
- **two worlds**, made on demand: two sets that are the same in everything known by a moment and differ in what is not known by then, from the same description and seed up to that moment and another seed after it. Every value known by that moment is the same in both, and so is whether a bar is there. Every part that must use nothing early is tested on such a pair (§17.2);
- **shapes nothing like the S&P 500 set:** a dataset with no calendar, or with no time at all.

It is checked so: the same seed gives the same fingerprint of rows (§9.4); the daily bars equal the minutes summed up by a plain loop; two worlds are the same, row for row, in what is known by their moment, and differ in the rest; and the Context serves the set at moments drawn by chance. The self-tests read synthetic data with effects and look-ahead faults planted in it (§17.4).

### 9.2 From raw to refined: the data pipeline

A set is built from the raw downloads by one pipeline of three steps, the standard extract, transform and load (D87):

```text
extract → raw → transform → load → refined          (gold: later, E25)
```

**Three tiers** (D80). A dataset enters a tier only when it passes that tier's checks, so research never mistakes "checked as far as we can now" for "trusted".
- **Raw:** the downloads as received, in `archive/data/raw/` (§9.3).
- **Refined**, in `archive/data/refined/`: built from raw by the pipeline, checked as far as the downloads allow, every choice recorded. For market data that means a point-in-time universe, every security that was ever in it kept for its whole life of exchange trading; every value compared with every independent source available; the source of each value and its doubts stored on its row; nothing dropped, filled or fixed without a record. The S&P 500 set is in `refined/sp500/` (§23), the macro set in `refined/macro/` (§24).
- **Gold**, in `archive/data/gold/`: a later, cleaner set, made with more data (E25; what it needs is in §26.1). It is refined, and also: every daily value agreed by at least two independent sources; every minute bar checked against a second minute source; every corporate action confirmed by two sources or by the price change; the total-return index within 0.1% of vendors' adjusted series; a third-source spot sample passed; every traded day present or its absence explained; every failed check resolved or kept flagged after review. These marks say what may be called gold. They are settled when gold is built, and stop no build (§9.6).

**Extract.** A collector for each source fetches its data and saves it as received (§9.1).

**Transform** turns the differently shaped sources into one trusted set, and reads only raw. It has four jobs: standardise each source into one common form (the adapters' `normalise`); identify what each record is about; reconcile the sources, value by value; validate the result. They are a menu, not a fixed chain: each dataset has a recipe that names its sources and runs the jobs it needs. A series with one source skips reconcile; a series that is not about a security skips identify.

**How it decides** (D88). It compares the sources value by value, and weighs them by a stated trust: sources are not equal. It holds no fixed belief about any one case: whether a value is real or an artefact is judged from what the sources show, and the answer can differ from one dataset or period to the next. Why: the truth cannot be checked beyond the sources, so the set states what each source said and how it chose, and a rule written for one case would not carry over to other kinds of data. It keeps apart when a thing happened and when it became known, and each field keeps its own nature (§8).
- Every choice is kept beside the value it decided: the source it came from, and in `doubts` whether no other vendor gave it, none agreed, or another group agreed on another value. Which other sources agreed, and their values, are not stored; whether to keep them is open (§27.2).
- Nothing is dropped, filled or fixed without a record. A row that is uncertain says so in one readable column, `doubts`.

**Records no download holds, and corrections.** A record no download holds, such as a spin-off missing from every vendor or an exit no file records, is entered by hand with its evidence, in `raw/manual/`. It is one more source, last in trust, and goes through the choice like any other. Where a company's own document shows what every source gives to be wrong, a hand-entered correction takes the place of the chosen value for that day, with no doubt. A correction is a row with its evidence, never a line of code. Such records are not derived by rule: that is more complex than it is worth. How each kind is set against the price and the witnesses is the set's (§23.10).

**Load** writes the result in the set's layout. Each file is written beside the old one and swapped in whole, so a half-written file never appears, and a file the build no longer writes is removed (D102). With the files it writes each file's fingerprint of its rows (§9.4), a record of the raw files the build read with the fingerprints of their bytes, and the set's legend: a sentence for every table, column and doubt. The build replaces its own set without asking: no old version of a set is kept when the build makes a better one of the same thing. It never changes a raw file: a raw file or a hand-entered record is changed or deleted only when you say so (D103).

**The code** is one folder, `development/pipeline/` (§22), in small steps that each do one thing. Its folders are the steps, `collect`, `standardise`, `identify`, `reconcile`, `validate` and `load`, beside `shared`, which describes the tables, and `datasets`, which holds the recipes. Inside a step, each kind of data has a folder of its own (`market`, `macro`, later `news`), and what every kind reuses sits beside those folders (D99). Every read names its columns and its period, and files are found by pattern, so a build survives raw data that grows or changes. Each step checks its own result, and one switch turns the checks off. What every set shares, written whole with its legend and the record of its build, is `load/written_set.py`; the common recipe of a market set, `MarketSet`, and the macro set's, `MacroSet`, rest on it. Two sets are coded: the refined S&P 500 set, whose recipe `SP500` adopts `MarketSet` and states the set's choices (§23), and the macro set (§24). What each job does in detail is in §23.6.

### 9.3 How a set is stored

**Files** (D61). Each dataset is a folder of Parquet files, the standard compressed format for large tables, which every data tool reads. It is kept as one copy, with no dataset versions: one dataset in place of near-identical copies, at the cost of exact reruns after an edit (§9.4).

**Data folders hold data only** (D87): no run logs, run outputs or folders of check results. The file identifiers and caches are data.

**Market data** is stored under one identifier per security, never per ticker (D78, §7.2). A market set lives in its tier's folder (`archive/data/refined/<set>/`, later `archive/data/gold/<set>/`), with the tables of the common recipe of a market set (§23.5), laid out so:

```text
archive/data/refined/<set>/
  bars_1min/month=2025-06.parquet     every security, sorted by security, then time
  bars_1day/year=2025.parquet
  securities.parquet                  one row per security: only what never changes
  ticker_history.parquet              which ticker each security had from which day to which
  ticker_details.parquet              what a source states about one ticker on one day
  splits.parquet  spin_offs.parquet  cash_dividends.parquet  stock_dividends.parquet  exits.parquet
                                      one table for each kind of corporate action
  sessions.parquet                    the market days and their hours (§9.5)
```

- **Minute bars:** one file a month holds every security, sorted by security and then by time. One security's bars sit together, so a backtest on a few securities reads small parts of each file; a question across the whole market reads whole files from start to end; a correction rewrites one month.
- **Daily bars:** one file a year.
- **Sources:** the source of each bar is a column, not a folder.
- **New data** goes into the file of its month or year.

Why: tickers are reused and renamed, and reads of a few securities and of the whole market are both fast. Names and exchanges change while a ticker stays (Coherent moved from Nasdaq to the NYSE in 2023), so a security's tickers, and what a source states of each, are tables of their own. Each kind of corporate action has its own table: in one table for every kind a column's meaning would depend on the kind, and a check could miss kinds mixed together. The refined S&P 500 set is laid out so, with its index membership and the files written beside every set (§23.5).

**Names.** Files and folders get meaningful names in the `key=value` form data tools use, such as `month=2024-06` or `year=2025`. That reads well, and it avoids the names Windows reserves (`PRN`, `CON`, `NUL` and others). A small rule escapes the characters Windows forbids in names (`/ \ : * ? " < > |`, as in some vendors' `BRK/B`), and allows for Windows treating upper and lower case as the same.

**Inside the files.** Every record (§7.1) has:
- `subject`;
- `start`, `end` and `known_at`, as moments in UTC to the nanosecond;
- its value columns;
- where it has sources to tell apart or doubts to state, its reliability (§7.3): `source`, or one for each value where values are chosen one by one, as in the refined set's daily bars, and `doubts`; the set's legend explains each word.

A set whose times are laid out otherwise says in its declaration where each value's known time comes from (§10.5).

**Raw downloads are kept as received** (D62), compressed, under `archive/data/raw/<source>/`, before they are cleaned: a cleaning step can then be fixed and rerun without downloading again, and history a vendor later changes or withdraws is not lost. Beside them sit the files made by hand, each row with its evidence: the hand-entered records in `raw/manual/` and the index membership in `raw/sp500_membership.csv` (§23). A raw file is never written again.

**Reading.** Each run or sweep reads a set through a working copy of its own, in Arrow files opened memory-mapped, and deletes it when it ends (D104, §10.6).

### 9.4 How a set is known, and how it is edited

**A set is known by its rows** (D119). A file of a set is fingerprinted by its rows: a SHA-256 of the number of its columns, their names, their kinds, the number of its rows, and then each column's values, in that order. Nothing else of the file counts. Why: a data file holds more than its rows, how they are packed and the name and version of the library that wrote it, so the same rows can get another fingerprint of their bytes. The order of the rows counts, since a set's files are written in a stated order.

What goes in of a column's values:
- which are empty, one byte a value;
- a number, a day, a moment or a length of time as the number's own bytes, from the last to the first, and true or false as one byte; an empty one as nought;
- a text as its length in bytes, and then all the letters;
- a list as its count of elements, and then all the elements as a column of their own, with which of them are empty. A list of none and an empty value give no element.

By hand: two daily bars, security `A` with a close of 10.5, and a bar empty in both. The security goes in as the bytes 0 and 1, the lengths 1 and 0, and the letter A; the close as 0 and 1, the eight bytes of 10.5, and eight of nought.

**A kind goes in under a word of the fingerprint's own:** `text`, `number, 64 bits`, `whole number, 64 bits`, `day`, `moment, ns, UTC`, `true or false`, `list of text`. So a library that comes to spell its kinds otherwise changes no fingerprint. A column of a kind with no word is refused by name: a fingerprint takes in texts, numbers, true or false, days, moments, lengths of time and lists of them, which is every column the two sets hold.

Tests hold it (`tests/pipeline/test_load.py`): five cases worked out byte by byte; the same rows written four ways (as the set writes them, again by Polars, packed another way, by another library) give four fingerprints of the file and one fingerprint of rows; each change to the rows gives another (a number's last digit, an empty value, a letter, a letter moved to the next text, a doubt moved to the next row, two rows swapped, a row left out, a column renamed, two columns swapped, a kind changed). It takes 41 seconds for the 88 files of the S&P 500 set, 293 million rows, against 4.5 seconds for their bytes.

The raw files keep the fingerprint of their bytes, a SHA-256, since they are never written again (§9.3).

**File identifiers** (D84). Every dataset folder holds `file_identifiers.parquet`, one row per file: the dataset, its table, the file, its rows and size, its fingerprint of rows (`fingerprint_of_rows`), and the moment of its build. The analysis database keeps a copy (§15.6).

**Edits** (D10). A correction (§7.2) rewrites the file that holds it, swapped in as load swaps every file (§9.2). Each run records the fingerprint of every file it read, so a run that read a file edited since it ran is flagged: it no longer reruns exactly (§15).

Who does what with fingerprints; the Context reads and works out none (§10):

| Job | Whose | When |
|---|---|---|
| Fingerprint each file of a set, by its rows | the pipeline's load | each build |
| Flag a stored run whose data changed since it ran | the run's record (§15) | stage 5 |
| Build again a set made from another set whose source changed | the pipeline | when that set is next used, not when its source changes. No set is built from another today |
| Keep a working copy from being older than its set | nobody: a copy lives only as long as the run that made it (§10.6) | |

### 9.5 Calendars and sessions

Exchange calendars supply sessions, holidays, early closes and extended hours; markets open around the clock get calendars of their own. The pipeline reads an exchange's calendar as one more source, and each market set states its sessions as a table; the package reads that table, tells each moment's session type from it (§10.9), and asks no calendar library (D109).
- **The table**, `sessions`: one row for each market day, `day, pre_market_start, session_start, session_end, after_hours_end`. They are four moments, and the end of each span is not included, so a bar that starts at the after-hours end is outside. In New York time, 2021-11-24 reads 04:00, 09:30, 16:00, 20:00; the half day 2021-11-26 reads 04:00, 09:30, 13:00, 17:00.
- **How it is built.** The days, and each day's open and close, come from the calendar library the pipeline reads as a source. They are the exchange's, not one security's: a security that is halted or opens late shows it in its own bars. The recipe states when the pre-market starts and when after hours end, with the exchange's own page as their source. For the US the pre-market starts at 04:00, and after hours end four hours after the session's close: at 20:00, and at 17:00 on a half day.
- **Why four hours, on a half day too.** The NYSE's own page says its late sessions close at 8:00 p.m., and at 5:00 p.m. on a day the market closes early (nyse.com/markets/hours-calendars), and the raw minute sources hold next to nothing later. So one rule states the end, and a half day needs none of its own.
- **How it is checked.** The build sets the table against the trading itself (check 19, §23.12).
- **Why the package asks no calendar library.** It would add 0.7 seconds to the start of every process and bring pandas into every run, and an upgrade of the library could change a day with nothing to show it. As a file of the set the calendar is data like the rest: fingerprinted, the very one the build joined its bars to, and a changed day shows like any change and flags the runs that read the old file (§9.4).

### 9.6 Quality checks

**On ingest**, by kind:
- missing sessions; non-positive prices; open, high, low and close inconsistent; jumps without a corporate action; stale repeated values; bad ticks;
- facts that break accounting identities (assets = liabilities + equity), or that jump between revisions;
- events or documents out of order, or with `known_at` earlier than their start;
- duplicates;
- disagreement with a second source on sampled series.

Errors are fixed, as corrections (§9.4), or marked as doubts (§7.3); doubts travel into every report that uses the data. Checks are added one at a time, as each is needed. They inform and never stop a build (§17.1). In the refined sets checks never change data: a correction is a hand-entered row with its evidence (§9.2). The checks of the finished S&P 500 set are §23.12's.

---

## 10. The Context

The Context is the part of the product that hands out data as it was known at a moment, by the run's clock: the gate every read of a strategy goes through. This chapter states what it is responsible for and who holds it, how it reads any dataset, and what it serves. Times and sizes are measured on the refined S&P 500 set on this PC (15.2 GB of memory, 8 cores), plugged in.

### 10.1 What it is responsible for

One thing: **what may be known, by whom, at a moment.**
- It knows what the strategy declared it reads (§10.3).
- It knows, for every value, when it became known, as the value's dataset states it (§10.5).
- It hands out rows: only declared ones, and only those known by the run's clock; with them, where a read asks, the moment each became known.
- It says who is in the universe at that moment (§10.10).
- It passes on the account, as the engine gives it (§14).

**It computes nothing:** no average, no return, no table shaped for a learner. What is worked out from rows is a feature builder's (§11): the total-return index (§10.12), back-adjusted prices, and the alignment of irregular information into decision inputs. So it serves no feature and no learner's output. Nor does it keep the strategy's own memory between decisions: that is the strategy's, handed back to it each time it is asked (§12.2).

**It reads the run's clock, and is never told a time** (D117; not built yet: groundwork step 5). Only the engine's loop moves that clock (§14). A read may limit which rows it takes (§10.8), never the moment as of which it reads. Why: a time the asker names can be wrong, and a day late it changes the strategy's answers while every fill stays honest, so no count of the engine sees it. The engine's clock holds the bars the engine fills on and answers by the same clock, and the engine reads those bars only through it, never through the Context. The one shift is a data delay the broker profile states (D94, §13): the Context reads each dataset as known up to the clock less that dataset's delay, asked once as the run starts, while the session type and the account stay at the clock.

**Every read goes through it,** so the guarantee is tested once and trusted everywhere. A question across many subjects at once, such as return on assets for every company, is a feature builder handed the rows of every subject known at the moment (§11.1). Strategies run no SQL, and the analysis database never serves one (§21.6).

**One Context for every way a strategy runs:** in a backtest, in forward tracking, and later with a broker connection; a strategy cannot tell which. The Context offers no backtest: a strategy that runs backtests of its own inside a decision runs an engine of its own on the rows it was handed, with a clock of its own (§18).

### 10.2 Who holds it

**The strategy runner holds the Context, and a written part never does** (D124; not built yet: groundwork step 5). The three kinds of code, who writes each and what each can reach, are §12.2. At each moment the runner asks the Context for the declared rows and hands copies on. A written part is a plain function of rows and numbers: it cannot ask for another moment, another security or another table, because it has nothing to ask with. Handed the Context itself, a part could still not reach a later moment or an undeclared table, but it could keep and change what it was handed, or ask row by row and make a run crawl.

**What that protects against.**
- **A mistake cannot read the future.** That is the common case, and handing only what is known closes it: a feature builder that asks for the next day's return by mistake gets nothing, since that row is not there.
- **Handing copies closes the way back** through what was handed (§10.3).
- **What handing rows cannot close:** code that opens a data file by itself, and dates written in from memory, which read no data at all. What holds them is §17.3 and §18 (D125).

### 10.3 What a strategy reads, loaded once

**A strategy declares what it reads**: its datasets, tables and values, its securities, and how far back (§12.3). The Context refuses any other read, naming what was declared (not built yet: groundwork step 5). Why: a Context closed in time but open in everything else lets a strategy read what it never declared, and nothing refuses or records it.

**The declared rows are loaded once, and cut at each moment by the clock** (not built yet: groundwork step 5). Every strategy is asked at each of its moments (§11.2), and a read that searched the files again each time would make a run several times slower. Measured in research, and measured again on the product when step 5 is built:

| | Each read searches the files | Rows loaded once |
|---|---|---|
| SPY against its 200-day average, 1,316 decisions | 0.672 s | 0.066 s |
| SPY against its 30-minute average, each minute of March 2021, 8,970 decisions | 1.495 s | 0.335 s |
| SPY against its 30-minute average, each minute of 2023, 97,140 decisions, on the product | 16.018 s | 3.607 s |
| the last 253 closes of all 609 securities, read at one moment | 31.8 thousandths of a second | 1.95 |

The runs of a sweep share one working copy (§10.6), and each loads its declared rows from it.

**How it stays safe.**
- The rows sit inside the Context. At each moment it cuts out those known then and hands over copies, which can be read and not written; a copy holds nothing else. A cut of the whole table would be quicker, but leaves a way back to the table: a feature builder that reaches one row past its cut reads a row not yet known.
- "Loaded" means opened from the run's working copy, memory-mapped (§10.6). Nothing is brought into memory before it is handed out, so a small machine still gets the same rows.

**A read can ask for the moment each value became known,** as a column (not built yet: groundwork step 5, but built for values that are revised, §10.13). So every value can say its age, and strategies and reports can see stale data.

### 10.4 Its parts, and how they connect

In `development/`:

| File | What it holds |
|---|---|
| `configs/datasets/` | one declaration for each dataset: `sp500.json`, `macro.json` (§10.5) |
| `configs/universes/` | one declaration for each universe: `sp500_members.json` (§10.10) |
| `dokimos/core/sessions.py` | the sessions a dataset states, and the session type of a moment (§10.9) |
| `dokimos/core/moments.py` | the check that a column read as moments names its time zone (§10.6) |
| `dokimos/data/declarations.py` | the shape of a dataset's declaration, and its reader (§10.5) |
| `dokimos/data/universes.py` | what a universe is, and its reader (§10.10) |
| `dokimos/information/working_copy.py` | makes a run's Arrow copy of the files it reads, and deletes it (§10.6) |
| `dokimos/information/mapped_file.rs` | opens a file of the copy so that its columns are used where the file lies (§10.7) |
| `dokimos/information/point_in_time_index.rs` | finds the rows known at a moment (§10.7) |
| `dokimos/information/context.py` | each dataset as a run has it open, and the Context over the datasets a strategy reads |

- **How they connect.** The Context opens each dataset through the run's working copy, which makes each Arrow file the first time the run uses it. The index reads the copy's columns and answers with rows, and the Context hands them out as a table.
- **The package reads a dataset as data, and imports nothing from the pipeline.** What it needs to know about a dataset is stated in that dataset's declaration, or in the dataset itself (its table of sessions, §10.9). The package's own files name no table, column or file of any dataset.

### 10.5 Any dataset, by its declaration

**The Context is built around any dataset, not around one.** Nothing in the package knows one dataset. Each dataset states its own declaration, a Context holds several, and a strategy chooses which it reads. The refined S&P 500 set (§23) and the macro set (§24) are the worked examples: a set of market data, and one with no bars, no sessions and no securities. Where a line below names their tables or columns, it describes them.

**The declaration** is a file in `development/configs/datasets/`, one for each dataset; the package holds only its shape (`data/declarations.py`). It is JSON, read into plain classes, since JSON needs no library; the definition classes, whose reader reads YAML and JSON alike, take the reading over once they are built (§21.7). It names the table and column that list the dataset's subjects; its table of sessions, where it has one (§10.9); its tick sizes by band of price, where orders fill on it (`ticks`, §13); and its tables, each of one kind:

| Kind | Key | What the declaration states |
|---|---|---|
| bars | `series` | the subject; the column that says which bar a row is, and the column of the moment a bar starts; the bar's interval; for each value, where its known time comes from: a column, a step added to it, and what serves when it is empty. Where the bars are prices: the value that is the price of one unit as a bar ends (`price_at_its_end`), from which a total return is built (§10.12); its price at the bar's start, highest and lowest, and when a bar ends, the column `end` or a `length` after its start: what a broker fills orders on (§13) |
| stays | `stays` | the subject, the first and the last day, and when each became known (§10.10) |
| events | `events` | the subject, the day an event takes effect, the column of when it became known, and the values it serves; a value with a known time of its own (`known_later`, §10.11); what an event gives the holder of one unit (`holder_gets`, §10.12, §14) |
| values that are revised | `revised` | the subject, the period a row is of, the moment the row became known, and its values (§10.13) |
| a table that states no time | `undated` | the subject and its values (§10.13) |

In the shapes of §7.5, a table of bars is a series and a table of stays a states table. Facts and documents are declared and read the same way, each when a dataset first holds it. A dataset whose subjects are securities also names the column that states each one's currency: everything of a security, its prices and its dividends, is in that currency (D121): `currency_column` in the dataset's description, `currency` in the S&P 500 set's.

**What a dataset may look like.** Its subjects are listed in a table and column it names. A table of bars is one file or a folder of files, each named by the first day it can hold, and is found by the interval it declares, not by its name. A market states its sessions (`sessions`): the name of the table of its days, or `"always open"` (§8.2). A dataset that is no market states none, and no table of it serves the session type of its rows. A dataset with no trading days, one always open or one that states no sessions, has its files all read; a day is no limit for it, no value is served from a rule of its days, and nothing is aged in its sessions. It need not hold bars, sessions or events: the macro set's declaration, `macro.json`, names its table of subjects, one revised table and one undated table, and nothing else.

**Its names are its own.** The tables the package works on hold only columns the package names itself, so a dataset may use any name, the package's own included. One name stays the package's: `session_type`, as a value of a table of bars (§10.9). No pair of columns is asked for where one serves: a table with one price for a bar is served as well as one with an open and a close. Why: a column the package added for its own use could carry a name a dataset gives a column of its own, and a table with one price for a bar has no second column to give.

**The S&P 500 set's known times.** For its minute bars, `start` plus one minute, for all six values; for its daily bars, `open_known_at` for the open and `close_known_at` for the other four, and where one is empty, the end of the day's hours (§10.8). Tests hold the declaration against the set's legend and its data (§10.14). Its slots and their deadlines (§8.5): for its minute bars, each minute of the day's hours, due as the minute ends; for its daily bars, each day's session, due by the end of the day's hours, before which every open and close of the set is known. A table states its deadline as `known_by`: a length of time after a slot ends, or the end of the day's hours; its slots are the stretches of its bars' `length`, or, where it states none, its days' sessions.
- Why the end of the day's hours for the daily bars, measured on all 761,744 of them (`research/experiments/engine_on_one_clock/by_when_each_daily_bar_is_known.py`): a deadline as the session ends would leave 761,743 closes late, and one of thirty minutes after it 16 first prices and 5 closes, those the set states no moment for; the end of the day's hours leaves none. A day's first price is known 1 minute after the session starts at the middle and 335 minutes after at the latest; its close 1 minute after the session ends at the middle and 30 at the latest.

**A new kind of table** costs a shape of declaration and a read; the working copy, the Rust index and the read the other kinds share stay as they are. So it went for the two kinds of §10.13. Not yet tried, so a first use may cost more: values keyed by an item as well as a period, as a balance sheet's are; documents; a value about several subjects; a period that is a moment; and tables of millions of revised rows, where the latest of each period is still picked from all the rows known.

### 10.6 The working copy (D104)

**It adapts to the machine, and the strategy never sees how.** A strategy, a learner included, asks for what it needs, up to the whole dataset, as if all of it were in memory: the design is not sized to one PC, and a strategy is never concerned with the computer's performance. A larger machine needs no change in any strategy or in the Context, and the Context has no memory setting to turn. Its answers never depend on how much memory the machine has: with little or much memory, the same reads give the very same rows (§10.14). Before a run the Context says, with numbers, from the machine's resources, measured or given by you, what the machine can and cannot do: the memory needed, the runs that fit side by side, the time; it decides nothing about the strategy (not built yet: stage 5).

**One way of loading, for every size.** The Parquet files stay the stored set, the one that is fingerprinted (§9.4). From them each run or sweep makes a working copy in Arrow files, the form memory itself holds, in a folder of its own, and deletes it when it ends: Arrow files take much space, and Parquet is the form for storage. The copy is opened memory-mapped: the whole set looks loaded, and the operating system brings in the parts that are touched and drops them when memory is short. So nothing in the Context depends on the machine's size, and a larger machine simply keeps more of the set in memory. Parquet alone cannot do this: it is packed, and must be unpacked into memory to be used, so a strategy would get either everything loaded or a table that behaves differently from a loaded one.

**What no way of loading can change,** and the Context says before a run: a learner that makes its own full copy of what it is given needs that much memory; and data beyond memory is read from disk when touched, which is slower, never different.

**What the copy is for** is the engine, the features and the sweeps, not a learner's own table. A strategy over all 609 securities on minute bars needs the whole set, about 20 GB as Arrow against this PC's 15.2 GB, and runs mapped where it could not load; the runs of a sweep share the one copy; and once the copy is made, a run starts in milliseconds. A learner's table is mostly far smaller than the bars: with 50 features, about 0.3 GB for the daily features of every security, and 0.2 GB for the minute features of one. It outgrows an ordinary PC only for every minute of every security at once (about 117 GB), which no way of loading helps and which is learned in pieces.

- **Whose it is.** Each run or sweep makes its own copy and deletes it when it ends; the runs of a sweep share the sweep's copy. No run reads a copy it did not make, so a copy is never older than its set (§9.4). A folder left by a run that crashed is deleted by the next run when it starts.
- **Where.** `archive/data/working_copy/`, one folder for each run or sweep under way. Inside it, a folder for each declaration the run serves, named by the dataset and a digest of the declaration, and in it one Arrow file for each Parquet file the run reads, under the set's path and name (`sp500-…/refined/sp500/bars_1min/month=2021-03.arrow`). A declaration shapes its copies, by its tables, the codes of its subjects and its sessions, so two declarations over the same files each have their own, and two of one declaration share them. It cannot lie inside the set's folder: a build removes every file there that it did not write (§9.2).
- **What it holds.** The table's rows in the set's order, by subject and then time, not compressed, so that they are used where they lie. The subjects, and every other column of text such as the sources, are stored as codes, with the names they stand for in each file; a subject's code is its place in the dataset's table of subjects. The daily bars' copy carries two more columns: the moment each open and each close is served from (§10.8). Every moment is held as nanoseconds in UTC. A column read as moments must hold times that name their zone: one stored as a date, or as a time with no zone, says no moment by itself and would be read up to a day early, so it is refused, by name, as the copy is made; so are the sessions' and the stays' moments, as they are read. The copy holds nothing the set does not.
- **When it is made.** A file's copy is made the first time the run uses the file, and is used only once it is whole. Each copy is one batch of rows, so a column lies in one piece. To make a copy the run reads two small tables of the dataset as they are: the one that lists its subjects, for the codes, and its sessions, where it states any, for the end of each day's hours. The working copy is told both, with the table's declaration, by the dataset that asks; it knows no table or file of its own. A run on the year 2024 makes twelve month files, about 4 GB.
- **Which subjects a file holds** the working copy tells from a Parquet file's column of names alone, with no copy made, and remembers for the run (`subjects_in`). So a file that holds none of the subjects a read wants is never copied (§10.7).
- **Two programs at the same time** each make their own copy of the months both read, and each deletes its own. A run tells a folder left behind from the folder of a run still under way by a locked file: each run holds a lock on a file in its folder, `in_use`, for as long as it lives, and the system frees the lock when the program ends, however it ends. A run that starts deletes every folder whose lock it can take and leaves the others alone. The lock is Windows' own (D69).
- **One run at a time starts or ends.** While a run deletes folders left behind and makes its own, or deletes its own at its end, it holds a second lock, on the file `folders.lock` beside the runs' folders; another run that starts or ends at that moment waits. Without it, a run could take another's folder, just made and its `in_use` not yet locked, for one left behind. The file stays in `working_copy/`, empty.
- **A table still held does not keep a run from ending.** The Rust maps a file and closes it, so the file and its folder can be deleted while a table read from it is still held; the table still reads, and the system frees the bytes when the last such table is dropped. Mapped the way pyarrow maps, Windows refuses the deletion (error 32).
- **Making a copy takes memory; reading it does not.** To make a month's copy the run reads the Parquet file into memory: about 740 MB at its peak for one month of minute bars, with one thread. A process then keeps much of that memory it no longer uses, unless it runs with one thread and the libraries are told to give memory back at once (`POLARS_MAX_THREADS=1`, `MIMALLOC_PURGE_DELAY=0`). The memory test sets both (§10.14); a run does not.
- **Its size and speed.** A month of minute bars is about 60 MB as Parquet and 300 to 360 MB as Arrow, about 68 bytes a row; its copy is made in about half a second, and opened in about 10 thousandths of a second. All the minute bars take about 20 GB as Arrow, made one month after another in under a minute; the daily bars take 87 MB.
- **A deleted copy's space comes back only minutes later.** Runs that each copied a year of minute bars, one after another, filled this PC's disk, and the space showed again a few minutes later. So runs that make and delete large copies one after another can fill the disk, and the tests read one month of minute bars (§14.12).

### 10.7 The point-in-time index

- **The copy's order is the index.** The rows of one subject that are known at a moment lie together, one after another, and are found by halving the search. Nothing more is stored.
- **Minute bars:** the security's rows whose `start` is at or before the clock less one minute.
- **Daily bars:** the open is shown on the security's rows whose open is served from a moment at or before the clock; the other four values on the rows whose close is. The search needs each of the two moments to rise with the day within a security, with the rule of §10.8 for an empty known time, and the copy checks this when it is made. Where it does not hold, the read says so (`context.read_one_by_one`: the table, the security, the file) and looks at that security's rows of that file one by one; nothing is refused (D3). A row that is never served (no known time, on a day whose hours the set does not state) counts as out of order.
- **The limits in time** are found as the known rows are: the first of a security's bars that starts early enough, and the first that starts too late, by halving on `start`. A security's bars lie by their start, as the set's order has them, and the copy checks it when it is made: a security whose start goes back is read one by one, as for the known times; a row with no start lies nowhere in time and is refused, where the start is a column of its own. Why: an order a search relies on and nothing checks is where a fault waits, so the copy checks every order a search relies on.
- **It is Rust** (§21.3). The Rust maps the copy's files itself and hands the columns to Python as Arrow, with no copy, since the engine reads prices from the same columns. It uses `arrow`, its bridge to Python `pyo3-arrow`, and `memmap2`; `arrow`'s own bridge to Python does not fit, since it asks for an older PyO3 (0.29). A file whose columns would have to be copied to be used is refused.
- **What Python may call:** `MappedFile(path)`, one file of the copy; `column(name)`, a whole column; `codes(name)`, the codes of a column of names; `rows_known(subject column, codes, known-time column, latest)`, for each security its first row and the row after the last one known; and `rows_known_by`, how many rows of a rising column of known times are known at a moment, which the engine uses too.
- **From the newest file back.** A read starts at the newest file that can hold a bar it wants: the file of the day the clock falls in, or of the day its end falls in where that is earlier (§10.8). It goes back one file at a time while a security is short of its look-back, and no further than the file of the day its start falls in, where it has one. A file later than the clock or than the read's end is never copied, nor an earlier one no bar is wanted from, nor one that holds none of the securities still short of bars (§10.6). So a security with less history than its look-back costs a look into each earlier month, not a copy of it.
- **What it takes for granted of a set:** a bar lies in the file of its day, and no value of a day is known before that day's pre-market starts. Both hold for the S&P 500 set, and a test holds them.

### 10.8 Reading bars

**What is shown.** A value is shown once its known time is at or before the clock (§8).
- A minute bar is known whole at its minute's end: `start` plus one minute, by rule (D90).
- A daily bar's open is shown from `open_known_at`, and its close, high, low and volume from `close_known_at` (D91). Between the two, the day's row shows its open and nothing else.
- **An open or a close with no known time** is not served before the end of that day's hours (`after_hours_end`, §9.5), and the read says it used this rule (D96). So where a day's close has a known time and its open has none, the open is served after the close: at 20:00, the close at about 16:01. Each served moment still rises with the day (§10.7).

**One real day.** Disney, 2021-03-10, New York time. At 16:04:00 the newest minute bar shown is the 16:03 bar (close 195.25), and the day's row shows only its open, 197.31, known since 09:31. At 16:05:00 the 16:04 bar appears (close 195.06, 1,931,072 shares: the closing auction, in a minute that is after hours by the calendar), and with it the day's high 198.80, low 194.68, close 195.06 and volume 13,662,052.

**The read.**

```python
context.bars("1min", subjects=["US:DIS@2021-01-04"], values=("close", "volume"), lookback=390)
context.bars("1day", values=("close",), lookback=200)        # the last 200 closes of the universe's members
```

- **Which dataset answers.** One Context holds several datasets at one clock. A read is answered by the one dataset that can answer it: only one may hold bars of one minute. Where more than one can, the read names its dataset (`dataset="rates"`), and is refused with their names if it does not. A day given as a limit stands for a moment by that dataset's own sessions; `context.session_type(dataset)` works the same way.
- **A dataset as a run has it open** (`ServedDataset`): what it declares, where it lies, the code of each of its subjects, its sessions where it states any, and each file the run has read so far, mapped. A run makes one for each dataset it reads. Two threads that read one file at once share the one mapping of it.
- **It takes** the interval (`"1min"` or `"1day"`), the securities by name, the values wanted, and the limits of the read. A read that names no securities takes the universe's (§10.10). A value the table does not serve, a value asked for twice, an interval not served, a look-back that goes forward and a name that is no security of the set are refused, with what is served. A moment given to a read is a whole number of nanoseconds since the start of 1970 in UTC, or a Python moment that names its time zone.
- **Its limits.** A read takes the bars that start at or after `since` and before `until`; a daily bar starts as its session opens. Each of the two is a moment, or a day, which stands for the moment its pre-market starts, or the next session's where the day has none. A day before the dataset's first session is refused, and the limit is then given as a moment: the dataset states no hours for such a day, and taken as the first session's start it would leave out, and say nothing of, what became known between the two, such as dividends declared before the set begins. The end is not included, as with the set's sessions: `since=date(2021, 3, 8), until=date(2021, 3, 10)` is the 8th and the 9th. With no `since` the read starts before every bar; with no `until` it ends at the clock.
- **`lookback`** takes the last of those bars: a number for each security, or a length of time (`timedelta(minutes=30)`) counted back from where the read ends, which is `until`, or the clock where that is earlier. A length of time is clock time: five days back from a Wednesday holds three sessions.
- **Every limit given holds,** and a read with none takes every bar known. `lookback=390, since=date(2021, 3, 8)` is the last 390 bars, none before that Monday.
- **`until` limits which bars, never what is known.** The values are those known by the clock: at a clock of 2026-01-06, a read with `until` at 16:04 on 2021-03-10 shows Disney's daily bar of that day with its close, 195.06, which was not known at 16:04 that day.
- **A read by time knows its files** before it opens any: those of the days from its start to its end. A read by number alone does not, and goes back until each security has its bars (§10.7).
- **It returns** a Polars table: `security`, the bar's time (the `start` of a minute bar, the `day` of a daily bar), then the values in the order asked, in the set's own types, sorted by security and then time. For each security it holds the last `lookback` bars that have a wanted value known by the clock. A daily value not yet known is empty. Where nothing is known it is a table of no rows with the same columns.
- **What is the copy's and what is new memory.** The rows a read cuts are the copy's own bytes, in one piece for each security and file, so a cut as large as the data takes no memory of its own for them; what is handed on is a copy (§10.3). The `security` column is made for each read, as text, as the set holds it. A daily read that asks for the open and another value makes its values anew, to empty those not yet known.
- **`context.served_by_the_fallback`** lists every value a read served by the rule for an empty known time: the table, the security, the day and the value. **`context.read_one_by_one`** lists what a read could not find by halving (§10.7).

### 10.9 Sessions and session types

The package reads a dataset's table of sessions (§9.5) like any file of the set, in `core/sessions.py`; it holds no calendar library.
- **A session type** (§8.2) is told for a moment and for a minute bar. It is worked out from the bar's `start` when read, and never stored (D97): `session_type` can be asked for as a value of minute bars, and `context.session_type()` tells the type of the clock's moment. A bar at 13:30 on the half day 2021-11-26 is after hours, and a moment at 18:00 that day is closed.
- **The day a moment belongs to.** Where one day's hours end as the next day's begin, as in a market open round the clock, that moment begins the later day, its pre-market, as on the broker's clock (§8). A moment outside the days the table states has no session type: before the first day's pre-market start, or from the last day's after-hours end on.
- **The end of a day's hours** serves an open or a close with no known time (§10.8), and a value of an event whose known time is a day's end (§10.11).

### 10.10 Universes

**A universe is the subjects of one dataset that a strategy may consider at a moment.** A strategy declares it (§12.3), the Context is given it, and `context.universe()` returns the names at the clock's moment, in the dataset's own order. A read that names no subjects takes them: `context.bars("1day", values=("close",), lookback=200)`.
- **Two kinds.** Its members come from a table of stays of its dataset, such as an index's membership with its announcement dates, or listing and delisting dates, and are then those whose stay holds at the moment. Or it names its subjects: it is then the same at every moment. Which kind a strategy uses is its own choice: the Context neither warns about it nor refuses it.
- **Filters** read their data through the Context, from any dataset: liquidity, price, age. One is built, age: a subject is left out until its first row in a table of the dataset lies a given number of sessions back. Filters on liquidity, price or any feature need feature builders (§11), and are built when a strategy first needs one (§25).
- **Its declaration** is a file in `development/configs/universes/`: its name, its dataset, the table of stays or the names, and the age with the table that tells it; JSON, as a dataset's (§10.5). The S&P 500 set's is `sp500_members.json`: the dataset `sp500`, the stays `sp500_membership`. A dataset declares its tables of stays beside its tables of bars: the subject, the first and the last day, and when each became known.

```python
members = universe_declared_in("development/configs/universes/sp500_members.json")
context.universe()            # the names eligible at the clock's moment
context.of_unknown_age        # those let through on an age the dataset cannot tell
```

**The rules.**
1. **A stay counts from the start of its first day:** the moment that day's pre-market starts, by the dataset's own sessions. It counts until the start of the session after its last day. This is D96's "usable from the day it takes effect, never before"; its other sentence, on a date with no clock time, is about a day something became known. Organon's stay begins on 2021-06-03: at 03:59 New York time it is not a member, at 04:00 it is. Twitter last traded on 2022-10-27 and its stay ends on 2022-10-31: it is a member until 04:00 on 2022-11-01.
2. **Where the dataset says when an end became known, and that is later, the end counts from then.** A stay first known at noon on its first day counts from noon; a last day known a week late keeps the subject in until then.
3. **Before the dataset's first day a universe holds nobody.** The dataset says nothing of that time, though many stays began before it.
4. **Age is counted in the dataset's sessions**, from the day of the subject's first row in the table the universe names. One session is the least age that can be asked for: on the morning of its first day a subject has no row yet. A subject with no row is never old enough.
5. **A subject whose first row lies on the dataset's first day was there before it.** Its age cannot be told, so it is let through, and the read lists it in `context.of_unknown_age` while its count of sessions alone would not suffice. On the S&P 500 set, an age of 252 sessions so lets through the old companies throughout the set's first year, and leaves out only the securities new to the set until they are old enough.
6. **A member with no bars is still a member.** The universe says who is in the index; a read returns no bars for it. Millrose is a member from 2025-01-21 and first trades on 2025-02-07.

### 10.11 Events

**An event is a row of a table a dataset declares as events:** something that happened to a subject, with its values. The declaration names the subject, the day the event takes effect, the column of when it became known, and the values it serves (§10.5). The S&P 500 set declares five tables: `splits`, `spin_offs`, `cash_dividends` and `stock_dividends`, whose events take effect on `ex_date`, and `exits`, on `effective_date`. Each holds `known_at`; only the cash dividends fill it, most of them, so the set's splits, spin-offs and exits are served by rule 2.

**The rules.**
1. **An event is served from the moment it became known.** Agilent's dividend of 0.194 with ex-date 2021-04-05 was declared on 2021-03-17: it is seen from the end of that day in New York, 18 days before it takes effect: the declaration date for decisions, the ex-date for accounting (§7.4).
2. **Where no known time is stored, it is served from the start of the day it takes effect:** the moment that day's pre-market starts, or the next session's where the day has none (D96, read as in §10.10, rule 1). Amazon's split of 2022-06-06 is not seen at 03:59 New York time that day, and is seen at 04:00.
3. **An event that became known after its day began waits for that moment.**
4. **A day after the dataset's last session never starts,** so an event that takes effect then, with no known time, is never served.
5. **A read says which values it served by rule 2** (`context.served_by_the_fallback`), as for a daily bar (§10.8).
6. **A value of an event can have a known time of its own** (`known_later`): one known time for each value. The price of what a spin-off handed out is one. The set stores no known time for it, and served with the event it would be seen as its day's pre-market starts, hours before the open it was taken from. So it is served from the end of the hours of the day the price is of (`received_price_day`), and is empty in the event's row until then; the read says it served the price by this rule. It is never early: the legend says the price is that day's open. The price of what an exit handed out is served the same way. No such value is served before its event: an exit's price is of the security's last traded day, which comes before the exit. A value whose own known time is stored is held to the same: the copy serves it from the later of its moment and the event's, in a column of its own that the declaration names (`served_from`), and refuses a declaration that names none.

**The read.**

```python
context.events("cash_dividends", subjects=["US:A@2021-01-04"], lookback=4)    # the last four known of each security
context.events("splits", since=date(2022, 1, 1))                                 # of the universe; known since that day
```

- **It returns** a Polars table: the subject, the day the event takes effect, then the values in the order asked, in the dataset's own types, text as text. The events come by security and then by when each became known. With no values named it takes every value the table declares; with no securities named, the universe's (§10.10). When each event became known can be asked for as a column too (§10.3).
- **Its limits count from when an event became known.** `lookback` as a number takes the last known of each security, and as a length of time those that became known in it; `since` and `until` work as for bars (§10.8).
- **The day it takes effect is a column,** so a strategy that wants the dividends going ex within five days reads those known and keeps the days it wants.
- **It is the read of §10.7.** The working copy lays a table of events by subject and then by the moment each is served, where the set's own order is by subject and day, and adds that moment as a column. The index then finds the events known at a moment by halving, as it finds bars. Why: an event can become known before an earlier event of the same subject, as two dividends of the S&P 500 set did, so in the order of their days the moments they are served from would not rise.
- **A file of events is never passed over by its day,** as a file of bars is: an event can be known long before the day it takes effect, and before the dataset's first session. So a table of events cut into several files is refused: the newest file by day is not the newest by when its events became known.

### 10.12 The total-return index

**The worth of 1 put into a security, with everything its holder was given put back in.** Nothing is stored (§7.6): it is built forward from raw prices and the events that change what a holder has. The Context computes nothing (§10.1), so a feature builder builds the index from the bars and events the Context hands it, known by the clock, and the rule of what is known stays in one place (not built yet: stage 4, step 6; until then the Context works it out when read, `context.total_return_index("1day", …)`).

**A dataset states what it is built from** (§10.5). A table of bars names `price_at_its_end`: the value that is the price of one unit as the bar ends. A table of events names what it gives the holder of one unit (`holder_gets`), each as the column that states it: the units one unit becomes, the units added to each held, the cash, and the units of something else with the price of one of them. A table that gives a holder nothing names none. The S&P 500 set names the daily bars' `close`; a split's `new_shares_per_old_share` as the units one becomes; a stock dividend's `shares_paid_per_share_held` as units added; a dividend's `cash_per_share` as cash; a spin-off's `received_shares_per_share_held` with its `received_price`. Its minute bars name their `close` too. An exit gives up the unit, so the index ends at the security's last bar: Twitter's last close is 53.70, and what its holders were paid, 54.20, is the account's (§14), not the index's.

**The rules.**
1. **The index is 1 at the first bar it is built over for a security.** Only the ratio of two of its values says anything. Built from a dataset's first day, it is the worth of 1 held since that day.
2. **One unit held as a bar ends is worth, as the next ends, the units it has become at that bar's price, and the money it was given:** the cash, and what was handed out at its price. This is the arithmetic of the set's check 13 (§23.12). NVIDIA's split of 10 for 1 on 2024-06-10 leaves no jump: its close is a tenth of the close before, times ten.
3. **An event counts in the first bar that starts at or after the start of the day it takes effect:** that day's pre-market start, or the next session's (§10.11, rule 2). So an event on a day its security has no bar counts in its next bar. One before or in the first bar is not counted, nor one after the last. The bars are put in the order of their starts before an event's bar is searched for: it changes no row, and makes the search about ten times faster.
4. **Only what is known by the clock counts:** the bars whose price is known, and the events known. An event that becomes known later changes the bar it counts in from that moment: a dividend declared after its ex-date leaves that day's index as its close over the close before until it is declared, and is in it from then.
5. **A value of an event with a known time of its own counts from then** (§10.11, rule 6): a spin-off's price, from the end of the hours of the day the price is of.
6. **Where what a holder was given cannot be told, the index is empty from that bar on:** a price not yet known, or a value the dataset leaves empty. IBM handed out a fifth of a Kyndryl share on 2021-11-04. At 16:30 New York time that day's index is empty; from 20:00 it is the close of 120.85 and a fifth of 28.41, over the close before of 127.13: -0.47%, where the closes alone show a false loss of 4.9%.

**Over which bars.** Its limits are those of its bars (§10.8), and it starts at 1 on the first of them; with no securities named it takes the universe's. It is built from the bars of one interval, in the one dataset whose bars of that interval name a price. Nothing in it assumes days: the bars are any table of bars that names its price, and an event is placed by the moment its day starts. It gives the subject, the bar's time and `total_return_index`, by security and then time; where no bar is known, a table of no rows with the same columns.

**On the S&P 500 set.**
- **The fund.** SPY's index goes from 1 on 2021-01-04 to 1.8948 on 2026-03-31, where its closes alone go to 1.7634. It equals Tiingo's adjusted series on every day of the set, to 3 parts in ten million million.
- **A spin-off empties the index for a while.** On a spin-off's ex-date the index is empty from the moment its close is known until that day's hours end (20:00, or 17:00 on a half day), and longer where what was handed out is first priced on a later day: Lennar's is empty from 2025-01-21 for 13 sessions, until Millrose first traded on 2025-02-07 and that day's hours end.

### 10.13 Values that are revised, and tables that state no time

Two more kinds a dataset declares (§10.5), whose worked example is the macro set (§24):
- **A table of values that are revised** (`revised`): its subject, the period a row is of, the moment the row became known, and its values. A revision is a later row of the same subject and period (§7.2). The working copy lays its rows by subject and then by that moment, as it lays events (§10.11), so the rows known at a moment lie together, found by halving (§10.7).
- **A table that states no time** (`undated`): its subject and its values. It is read whole from its Parquet file; nothing is copied for it.

```python
context.series("observations", values=("value",), subjects=["CPIAUCSL"], lookback=13)             # the last 13 periods, each as last known
context.series("observations", subjects=["CPIAUCSL"], since=date(2020, 12, 1), revisions="all")   # every release known by the clock
context.undated("series", values=("units",), subjects=["GDP"])                                    # the same at every moment
```

1. **The latest of each period** is the default (§7.2): a period comes once, as its last release known by the clock stated it.
2. **Every revision** (`revisions="all"`): each release known by the clock is a row.
3. **Both hand out when each row became known,** as a column: a value says its age (§10.3).
4. **A release that withdrew a value leaves it empty.** The period stays, with no value.
5. **The limits choose periods:** from `since` to before `until`, and of those the last `lookback` of each subject, a number of periods.
6. **A release with no known time is never served.**
7. **A table that states no time is served at every moment, the same,** in the dataset's own order, and the Context says so: `context.not_point_in_time` lists the dataset and the table, once (§7.1). Whether to use it is the strategy's choice.
8. **One Context holds sets of both kinds at one clock.** At 16:05 on 2021-03-10 it reads Disney's close of that day, 195.06, and the latest consumer prices, January's 262.231. February's were released that morning and count from midnight.

### 10.14 How it is checked

The tests are in `development/tests/dokimos/` (`core/`, `data/`, `information/`), laid out as the product (§22), and the macro set's recipe in `tests/pipeline/`. A test on a real set is skipped, and says so, where the set is not on the machine. What they hold:

| What | How |
|---|---|
| Every read against a plain query (D108) | a read equals a plain Polars as-of query on the set's Parquet files, row for row and value for value, with no margin. The query is written once, and reads the Parquet files, not the working copy, so the same test also proves the copy. It is asked for securities, values and limits drawn by chance from a fixed seed, at moments drawn by chance and at the edges: a minute's end and a nanosecond before it, a half day, the edges of a month, a year and the data, before a security's first bar and after its last |
| Little or much memory | a process capped below the size of the data it reads returns the rows a process that is not capped returns, and one that copies the data into memory dies under the same cap, so the cap is known to bite |
| The working copy | every row and value of the Parquet files is in the copy; a column handed to Python lies in the mapped file, not in the program's own memory; a run's folder is gone when the run ends; a folder left by a run that ended is deleted by the next run, and the folder of a run still under way is left alone; a file is used only once it is whole; a file that holds none of the securities wanted, or lies after the read, is not copied |
| The declaration against the set | what it states of each table's known times is what the set's legend states, and every daily known time lies one minute after the start of a minute bar that holds its price |
| Each rule of §10.8 to §10.13 | on hand-made datasets that are no market set, to the last digit, and on the real sets |
| Datasets of other shapes | hand-made datasets that share nothing with a market set's layout (other names, bars in one file, days with no pre-market or after hours, no sessions at all) read alone, and together with a set of the market shape in one Context |

- **The memory test.** The cap is a Windows job object, a limit the system itself holds a process to, on its committed memory: the memory a copy of the data needs and a mapped file does not. A cap on the memory a process holds at one moment needs a privilege this user lacks. The process makes its working copy first, since making a copy takes memory (§10.6), and then sets its cap to what it holds plus 128 MB; it runs with one thread and the libraries told to give memory back at once. The test cannot show a machine short of memory, nor force mapped data to be read from disk: that is the operating system's part.
- **Not held by a test:** the refusal of a file whose columns would have to be copied. No writer here makes such a file.
- **The gate** (not built yet: groundwork step 5). At moments drawn by chance, and a nanosecond before each, the loaded rows give what today's read gives, which stays in the tests as the reference; a read outside what was declared is refused, for each kind of read; the memory test still gives the same rows; and the costs of §10.3 are measured again on the product.

---

## 11. Features, outcomes and learning

What a strategy computes from the rows it reads, what a learner is taught, and how a strategy learns. None of it is built yet: stage 4 builds what the reference strategies need, and the rest is built when a strategy first needs it (§25).

### 11.1 Features and feature builders

What is computed from information is information too (§7.2), and the one time rule holds for it (§8).

- **A feature** is a number a rule or a learner reads: the price over its 200-day average, the return over the last 20 days, a rank among the members.
- **A feature builder** is the code that turns the rows it is handed into a feature: the average of the last 200 closes, a return over 20 days, the swing of daily returns, a rank across members, the total-return index. Back-adjusted prices, for a strategy that asks for them, are built the same way, from raw prices and corporate actions (§7.6).
- **An outcome**, what a learner is taught to forecast, is a feature too, taken at a later moment, so it is built by the same code: there is no other kind (§11.4).

**A feature builder is only ever handed rows:** copies of the declared rows known at the moment, from the strategy runner (§10.2, §12.2). It has no way to the files, the datasets or the clock, so a feature's value at a moment uses only what was known then, by construction.

The kinds of part a strategy is made of, each serving a section of its strategy file (§12.1):

| Kind | Section | What it is | Time rule |
|---|---|---|---|
| feature builder | `features` | a deterministic function of the rows the strategy reads, or of other features, to any depth: returns, ratios, RSI, alignments, text cleaning, ratios from facts. A pretrained model (a sentiment model, a language model, a vendor's score) is a feature builder whose training cutoff may be recorded (§7.3) | its value at t uses only rows known at t, the only rows it is handed |
| outcome | `learn` | what actually happened over a horizon after a moment: the return over the 5 sessions after t, the volatility that followed, whether an event happened. A feature taken at a later moment, with no code of its own | known only at the end of its horizon, like any information |
| learner | `learn` | anything that turns experience into a fitted state: linear models, trees, neural networks, reinforcement-learning policies, adaptive rules, an allocation across strategies, a learned execution policy (§11.5) | learns at T only from rows known at T; a decision at t uses the latest state learned, at t or before |
| rules and execution policies | `decide`, `risk`, `execution` | the parts of §12: triggers, sizers, filters, templates, combinators, overlays, execution policies | a decision at t uses only what is known at t |

**A question across many subjects at once**, such as the return on assets of every company or a rank across members, is a feature too: its builder is handed the rows of every security the strategy declared, as known at the moment. Strategies do not run SQL (§21.6).

**Aligning information.** The Context hands out rows and aligns nothing (§10.1). Turning irregular information into decision inputs is the work of feature builders, and these alignments are among them:

| Operator | Turns | Into |
|---|---|---|
| `asof` | a slow or irregular series or fact | its latest known value, with its age |
| `window` | events or documents | counts, sums or means over a trailing window |
| `decay` | events | an exponentially decaying intensity |
| `group` | events or documents | groups per minute, hour, day or session, each known at its end |
| `cross_section` | values across instruments at one time | ranks, z-scores, or values neutralised within groups such as sectors |
| `resample` | a finer series | a coarser one, each bar known only when it ends |
| `event_window` | values around an event | the backward-looking part; the forward-looking part is an outcome (§11.4) |

### 11.2 Computed at each moment

**Every strategy is asked at each of its moments, and its feature builders compute then, from the rows known then** (D126). Nothing is worked out ahead: no value is computed over the whole history, and none is kept between runs.

Four ways to get a strategy's answers give the very same trades on the real set. Only the second serves every strategy and keeps the future out of reach:

| | Asked, the files searched at each read | Asked, rows loaded once | A list of answers made before the run | One feature built over the whole history, each value handed out at its moment |
|---|---|---|---|---|
| Can a mistake read the future | no | no | no | yes; held by tests alone |
| Works for a strategy that looks at its account | yes | yes | no | no |

The second is taken, for every strategy (rows loaded once: §10.3):
- A list cannot serve a strategy whose answer depends on its account, such as "sell if I am down 5%".
- In the fourth the feature builder holds the future in its hands, and ordinary mistakes of written code use it (§10.2).
- Its price: it is 3 to 10 times slower than the fourth. Five years of minute decisions on one security take about 19 s against about 2.

**Building features ahead for the whole history is later work** (§26.3), taken up when a measure asks for it, under a guard as strict as the Context's that shows the very same values.

**Speed is the system's job; the trader is never limited for it** (D85).
1. **One path works for everything.** A learner, like every part of a strategy's side, is written once, in Python (§12.2). It is handed what its strategy declared, its own account, fills and past decisions included, and learns whenever it chooses, at every moment if it wants. Its own arithmetic is compiled code under Python already, so it is no slower there. This path is always correct, and may be slow.
2. **A faster path is taken only where it gives the very same results.** Each is later work, built when a measure asks for it (§21.4, §26.3), and held to the plain path by a test. The author never chooses or writes for one.
3. **Nothing is refused.** A slow strategy runs anyway; its run reports the time spent in its Python, so you can decide whether it matters.

### 11.3 What a feature builder is made of

- **One file,** found by its file as a broker's model is (§13), with settings of any kind: each setting declares what it takes (§12.6).
- **One job:** rows and its settings in, numbers out. It keeps nothing between two moments.
- **It says what it needs:** which values, and how far back for its settings. The strategy runner checks that against what the strategy declared, and refuses a feature builder that needs more (§12.2).
- **In Python,** as the whole of a strategy's side is (§21.4).
- **It can be made of others:** one number over another. It is handed their numbers, not rows.

An RSI of the total-return index, say, takes one setting, its period: a whole number from 2 to 252, 2 by default. It says it needs the index three times its period back, and its value at a moment uses the index up to that moment only.

**The first feature builders** are only those the reference strategies need (§12.9): the total-return index, moved out of the Context with its tests (§10.12), then a return over n bars, an average, the swing of daily returns over 252 bars, and a rank across members.

**What each is held to.** Two worlds and a reference worked out apart, as every written part (§17.2, §17.6): a feature builder can be wrong without using the future, and only a reference sees that. A feature builder whose memory fades but never ends, such as an exponential average, states how many rows back it starts.

### 11.4 Outcomes

**An outcome is a feature taken at a later moment,** with no code of its own. The return over the 5 days after day d is the 5-day return as it stands on day d + 5, set beside day d. In the same way, the return over the 20 sessions after a moment is known 20 sessions after it.
- "What happened after day d" exists only for days whose "after" is already known. Nothing that looks forward exists inside a run, so a decision can never read an outcome early.
- An outcome is what a learner is taught to forecast (§11.5), and what a forecast is scored against (§16).
- The Context does not know what an outcome is: it hands out rows, and the feature builders compute.

### 11.5 Learning

**A learner** is the part of a strategy that learns from the past in place of following a fixed rule: a model trained on data, or any rule that changes itself. It can be a machine-learning, deep-learning or AI model, a hand-written rule or algorithm that changes itself, or an ensemble of any of these, in parallel or in sequence. One kind of part covers every kind of learning: fitted models, adaptive rules, an allocation across strategies, a learned execution policy (D82).

**Learning is the strategy's own** (D127). Nothing outside the strategy knows that it learns, or when: the engine, the broker and the Context do the same whether it learns or not, and none of their files holds a word about learning. There is no learning day in the design.

**A learner has two jobs, learn and forecast, and its strategy file says when it learns** (D136).
- **Learn.** Handed what it is taught, it gives what it learned. It is taught features beside the outcomes that followed them (§11.4), or the strategy's own record: its decisions, fills and worth so far, each known as it happens; or both. A strategy that ranks members by a least-squares forecast learns four weights, one for each member's return over 1, 5, 20 and 60 days.
- **Forecast.** Handed what it learned and the features of now, it gives a forecast at every decision: with those four weights, each member's forecast for the next day. The rule that decides turns the forecasts into intents (§12.4). Forecast is handed what was learned in a form it cannot change, so a learner learns in learn alone.
- **When it learns** is a part named in the `learn` section, found by its file like any part (§12.2): never, once (at its first chance or on a date), or every n decisions, n = 1 being every decision. Another rule, such as after a run of wrong forecasts, is another file. The strategy runner asks the learner to learn only when that part says so, and to forecast at every decision.
- **How it learns** is the learner's own setting: again from its whole window, or by updating what it learned with what is new since it last learned, where the learner can. To one that updates, the runner hands only the new rows.
- **What it learned** is kept in the strategy's memory, one for each run, and handed back to it each time (§12.2). A learner keeps nothing in itself between two calls; one that does is refused at its first decision.
- **At a moment it learns, it is handed only rows known then:** what came before is its past, and nothing after exists for it. A learner written for a strategy is a written part, which uses only what it is handed (D125).
- **Its forecasts are worked out on one thread,** where it adds them up from parts: added up on several threads in the order they finish, the forecasts of one forest differ in the last digit from one run to the next.

**A test period** (D137) is an optional setting of the strategy file. From its start the learner learns no more and forecasts with what it learned by then, and the run's report (§19.3) shows the results inside the period apart from the rest. Without one, nothing changes. A strategy that follows a fixed rule may state one too, and then only its report uses it. Nothing makes a strategy state one: a strategy taken as final may learn from every day there is.

**Walk-forward only, as a trader learns** (D35). A learner is fitted on the past and used on the period after it.
- At a moment T it learns, its samples are features at earlier moments t, each beside the outcome that followed t, where that outcome is known by T: t plus its horizon at or before T. No gap or purging is needed beyond that.
- A learner can learn from the strategy's own experience instead of outcomes: its decisions, fills and results so far, each known as it happens. This is how a reinforcement-learning policy, a bandit or an adaptive rule learns, and how a strategy of strategies learns its allocation (§18).
- Its settings in the strategy file say what it learns from (its features, and the outcome it is taught or its own experience), when it learns, how, and over what window (expanding, or a rolling three years). Nothing outside the strategy acts on them.
- Tuning a learner's settings is walk-forward too, inside its training window: fit on its earlier part, check on its later part.
- A learner's settings, and which learner is used, are parameters like any other: fixed, swept or learned (§12.6).
- A strategy that follows a fixed rule has no learner.
- Walk-forward choosing of a strategy's parameters across a sweep is not learning: it compares whole runs, and is the backtester's (§15.3).

**Why two jobs and a part that says when.** Four ways to build a strategy that learns were tried on the real set: its own code deciding when it learns; two jobs, with the part that says when (the way taken); a trainer run, then a trader run handed what the trainer learned; and phases stated by the run, when learning is allowed and when orders are. Told the same, all four made the very same trades.
- Only learning inside the run learns from the strategy's own account: in a phase with no orders, the account never moves.
- Where the strategy's own code decides when, a learner that forgets to stop at the date it was told learns on, with nothing to say so. With two jobs that mistake cannot be written.
- Learning again at every decision costs what the model costs. On 750 days of 31 features a run takes about 21 minutes with least squares and about 134 hours with a forest of 1,000 trees. Least squares updated by the new day gives the very same model, at about 4 s a run. Trees or networks updated by the new day give other models: a variant to try, not a shortcut.

### 11.6 What learners learn from

**Features.** A learner that wants 31 past returns for each company, or sequences of 240 days scaled in its own way, gets them from feature builders. What it is taught is an outcome (§11.4).
- **Changes, not levels** (D79). The features a learner is given are changes and ratios by default: returns over windows from the total-return index, moving-average ratios, volatility. Two securities that both rise 2% look the same to a learner, whenever their histories began. The index level is given only when a strategy asks for it.
- **The price as written.** A learner can also receive the raw price as people saw it, as text or digits, so it can learn people's biases about prices: round numbers, $99.99 against $100, shared digits. Numerically 104 and 4 are far apart; written, they share a digit.

### 11.7 The first strategy that learns

No published strategy that learns was found with code and with results inside 2021 to 2025. So this one is a test of the design, not of a number (§12.9). It takes the best-specified published setup, Krauss, Do and Huck (2017):
- **reads:** for each member, its daily closes, 990 days back;
- **features:** 31 returns for each day (over 1 to 20 days, then 40, 60 and so on to 240); **taught:** whether the next day's return was above the middle of all members;
- **learns:** a forest of 1,000 trees, fitted on 750 trading days, used for the next 250, then moved on by 250: its part that says when is every 250 decisions. On the real set, 50 such trees learned from 750 days in 24 s, so the paper's 1,000 take about 8 minutes each time and weigh about 170 MB;
- **holds:** the 10 members with the highest forecast, in equal parts, for one day. The paper also sells short the 10 lowest, which needs a broker that sells short (§14.4).

The data fits two such rounds, trading about 2024 and 2025. The forest needs one library, pinned with its exact version when the strategy is built. Through the strategy runner it must give the very same trades as a plain Python replay with the same library and the same seed, and pass its test on two worlds (§17.2).

---

## 12. Strategies

What a strategy is: the file that states it, the parts it is made of and the runner that plays it, what it reads and when it decides, how it answers the engine with orders, and the reference strategies. The strategy file, its runner and the parts the reference strategies need are built in stage 4, the other parts when a strategy first needs each, and the strategy store in stage 5.

### 12.1 A strategy is a file of settings

**A strategy is a file of settings, not code** (D81): its strategy file, YAML or JSON, names its parts and their settings, in sections that follow the decision loop. One shape serves rules, learners and combinations; every part can be swapped; and strategies are compared setting by setting. The keys are fixed here; §12.7 shows two strategy files.

| Key | Step | Holds |
|---|---|---|
| `name` | | the strategy's name; its number (`S-0004`) comes from its folder |
| `reads` | extract | what it reads (§12.3): its universe; the datasets, tables and values; the bars at the resolutions the dataset holds; how far back. The Context serves it this and nothing else; a coarser bar built from finer ones is a feature (§11) |
| `schedule` | | its decision times (§12.3) |
| `features` | transform | its features, each under a name, each from a feature builder with its settings (§11) |
| `learn` | load and learn | optional: the learner and its settings, among them how it learns; its inputs; the outcome or own record it learns from; the part that says when it learns; and over what window (§11.5) |
| `test_period` | | optional: the span from whose start the learner learns no more, and whose results the report shows apart (§11.5) |
| `decide` | decide | the rule that decides: entry and closing triggers, sizing, templates, combinators, other strategies. It uses the features, what the learner has learned and the account, and returns intents (§12.4) |
| `risk` | | portfolio limits |
| `execution` | | the execution policy, which turns intents into orders (§12.5) |
| `variants`, `parameters`, `constraints` | | structural choices; defaults, ranges and origins; rules between parameters (§12.6) |

**The loop.** At each of the strategy's moments the strategy runner asks the Context for the rows the strategy declared, known then; the feature builders compute; the learner learns, where the part that says when says so, and forecasts; the rule decides what the strategy wants; the execution policy turns that into orders, and the engine fills them (§14). The strategy sees its fills in its account the next time it is asked (§8.6).

- **Rules and learners are the same shape.** A strategy that follows a fixed rule has no `learn` section. One that learns has one, and its `decide` section turns the learner's forecasts into intents. A strategy whose decision is the learner itself, such as a reinforcement-learning policy, has a `decide` section that only reads the learner's output.
- **The features are listed once, each under a name,** and the rule names those it uses. So one feature feeds several parts, is computed once at each question, and has one address when a setting of it is swept.
- **New logic is a new part.** Logic no existing part expresses is written as a new part, found by its file and named in the strategy file like any other (§12.2). The strategy file stays the strategy's full description; where it would start growing a programming language inside it, a new part is written instead (D48).
- **Strategies are parts.** A strategy file can name other strategies, in `decide` or as inputs, so strategies hold strategies (§18).
- **A strategy can be made of two.** One reads daily bars and decides "buy today". The other is asked every minute of that day, reads the minute bars, and decides when to send the order, and of what type. They share one memory. The engine sees one strategy and asks one question at each moment.
- **Nothing else is assumed:** not long-only, not one frequency, not one asset class, not a panel of prices.
- **Identity.** A strategy is identified by its strategy file.

### 12.2 Its parts, and the strategy runner

**Three kinds of code**, and who writes each (D124):

| | What it is | Who writes it | What it can reach |
|---|---|---|---|
| the product | the Context, the engine, the broker, the strategy runner | written once, tested, not touched for a strategy | the data |
| a strategy | a file of settings: what it reads, when it decides, which parts it uses | you, or an AI from your note | nothing: it is not code |
| written parts | feature builders, learners, rules that decide, execution policies | an AI, most of the time | only the rows and numbers it is handed |

**Parts are one file each,** found by their files and checked as the broker's models are (§13.11): adding one is writing its file. Each declares what each of its settings takes (§12.6).

**What each part is handed at a moment, and what it gives:**

| Part | Is handed | Gives |
|---|---|---|
| feature builder | copies of the declared rows known then, as far back as it needs, and its settings | its numbers; it keeps nothing for the next moment (§11.3) |
| learner, to learn, when the part that says when says so | its features over the past it reads, the outcome beside each moment where that outcome is known, or the strategy's own record of its decisions, fills and worth; and what it learned before | what it learned, kept in the strategy's memory and handed back the next time (§11.5) |
| learner, to forecast, at every decision | what it learned, in a form it cannot change, and the features of now | its forecasts |
| rule that decides, and its limits | the features, the learner's forecasts, and the account as the strategy is shown it | intents (§12.4) |
| execution policy | the intents, the account as the strategy is shown it, and the strategy's own orders the broker still has | orders and cancels (§12.5) |

**A written part is a plain function of rows and numbers,** tested with numbers written by hand. It never holds the Context, a file or the clock, and cannot ask for another moment, another security or another table, because it has nothing to ask with. Handed the Context, it could still keep and change what it was handed, or ask row by row and make a run crawl. It uses only what it is handed, and every written part is reviewed for that before it is used (D125, §17).

**A strategy's side is Python** (D129): the strategy runner, the feature builders, the learners, the rules that decide and the execution policies. The engine, the broker, the account and the point-in-time index are Rust.

**The strategy runner** is the part of the product that plays a strategy's file. It holds the run and moves it forward to each of the strategy's decisions (§14.1): the next of the strategy's moments, with the account as the engine gives it. It asks the Context for the rows the strategy declared, known by the run's clock, hands copies of them to the feature builders and their numbers on to the learner, the rule and the execution policy, and hands the run back the orders and cancels they state. It keeps the strategy's memory between its moments, one for each run, and hands it back each time. The strategy runner holds the Context; a written part never does.
- **It checks the whole file before anything runs:** a name no part has, a setting a part does not take, a number out of its range, a feature builder that needs more rows than were declared, each refused with the place in the file where it stands.

Until the strategy runner is built, a strategy is a Python function of its Context, asked at each of its moments, or a table of decisions made beforehand (§14.2).

### 12.3 What a strategy reads, and when it decides

**What it reads** (`reads`; not built yet: groundwork step 5). A strategy declares:
- which datasets, tables and values it reads, and the bars at which resolutions;
- which securities, as a universe or by name;
- how far back: a number of rows, a length of time, or "everything known", said out loud;
- the least broker detail it needs, such as finer bars or a latency.

How far back is also worked out from what the feature builders need, and the two are checked against each other (§12.2). The Context serves the strategy what it declared and nothing else; any other read is refused, naming what was declared (§10).

**A strategy chooses the datasets it reads.** Where it needs a dataset of its own, the pipeline builds one (§9); a small change to what it reads is made by its own feature builders (§11). The Context neither warns about the choice nor refuses it.

**When it decides** (`schedule`): every bar, a clock time, a calendar rule, the moment an event becomes known, or a mix of these, on the decision grid of §8.4. The decision time is free, and a strategy is asked once at an instant (§8.4).

### 12.4 What it wants: intents

The rule that decides covers whichever securities of its universe it chooses, or none, and returns any of these intents, mixed across securities:
- target weights: a weight is the part of the account's worth wanted in a security, 0.6 for 60%;
- target quantities;
- explicit orders (§13.4): any number and any types, on one security or several;
- multi-leg orders (pairs, spreads, hedges), an order type built when a strategy first needs one (§13.6);
- nothing.

**Hold is the default:** a position stays until one of its closing orders fills (its stop-loss and take-profit, §13.5), a closing trigger fires, or a new target changes it. A strategy states no three independent buy, sell and hold conditions to reconcile: a part that resolves conflicts between them is a strategy combining other strategies, which meta-strategies already cover (D29). How long a signal holds is expressed with time stops, holding horizons, event windows, `confirm(k)`, or a slow signal opening a window in which a fast trigger fires (`all_of`).

### 12.5 How it answers: with orders

**A strategy answers the engine with orders, and nothing else** (§14.2); what an order states is §13.4. What it wants to hold is not an order: "60% of my account in SPY" is turned into orders by the strategy's own part, its execution policy: a sum at the market, a number of units with a limit, or something else. How to order is the strategy's choice; the broker never sees a weight.

**The execution policy** turns intents into orders: order type, limit price or offset, stop and target distances, expiry, when to switch to a market order, how to split an order. Its choices are parameters like any other, so a learner can learn which order type to use and where to place stops, targets and limits.
- **What it is handed:** the account as the strategy is shown it, with what each holding is worth and each of its lots, and the strategy's own orders the broker still has, each with its id and what it still has to trade (§14.5). How it deals with its earlier orders is its own rule. An execution that must watch the market as it waits, minute by minute, is a strategy made of two (§12.1).
- **No default.** A strategy whose rule returns weights, or other intents, names the policy that turns them into orders; nothing turns a weight into orders behind its back, and a strategy that states its own orders needs no policy at all. Each policy is a part like any other, swapped by naming another.
- **Market orders for weights** (`MarketOrdersForWeights`, in `decision/execution/market_orders_for_weights.py`), the one built. For each security it works out the units wanted: the weight times the account's worth, at the price the strategy is shown, less what is held and what the strategy's own waiting orders still have on their way. It sends a market order for the amount closest to that which the security trades in, where that comes to a step or more: 40% of the account in SPY that comes to 2.1 more units buys 2, and 2.6 buys 3. Once ordered, that is all: each decision weighs what it wants against what is held then, and nothing it could not trade is carried to the next. It cancels nothing.
  - A purchase is in whole units unless its settings ask for fractions, and spends no more than the room it will have at the prices shown: the most the account may still spend (§14.5), which is its cash where the broker lends nothing, with what the decision's closes and the strategy's waiting orders bring in or spend. Purchases are sized in the order the weights are given, and one whose closest units the room left cannot pay takes the most it can.
  - A weight above one asks for more than the account's worth, the rest borrowed: 2 is twice its worth. Where the broker does not lend that much, the purchase takes what the room pays, as weights that sum to more than one do.
  - A weight below nought asks for the security sold short: minus one is the account's whole worth. Fewer units wanted sell from the lots held first, and a short sale follows only once every lot held is closed whole; more units wanted buy back the lots sold short first, and a purchase follows only once each is bought back whole. A short sale takes no more than the account's own money carries, and nothing where its broker sells nothing short.
  - What it does not do: leave room for the price to move. A purchase sized to all the cash at the price shown is refused whole by the broker where its price comes higher (§13.4): in the three runs of step 0.1, 28 purchases in five years of SPY by the day, 2,675 in a month of SPY by the minute, and 65 in five years of 30 securities. Stated as a sum of money, a purchase buys the most units the sum pays at the price it trades at, and is never refused for a move of the price; how a weight is sized is the owner's to decide (§26.10). With a loan the same happens the other way round: an account kept at the most its broker lends buys after a rise, and its purchase is not carried where its price comes lower than the one shown. SPY kept at twice the account's worth for five years, where what the account cannot carry is trimmed: of 721 purchases, 176 are cut and 157 buy nothing (§25.6).
  - Too much held is closed from the security's lots, the oldest first or the newest as its settings say, since the engine never picks a lot (§13.5): from each lot, the amount it trades in that is closest to what is left to close, the smaller one where two are as close. A lot a waiting order already closes is left to it. A weight of nought closes every lot whole.
  - A security with no price shown, as on the first morning of a set, gets nothing but the closes of a weight of nought: its units cannot be sized.
- **Explicit orders** returned by the rule pass through it unchanged, so a strategy can also set every order itself.
- **Per security.** In a composition, `execution` names one policy, or a list in which the first matching line picks the policy for each security, by its name or by a condition on one of the strategy's features: different order types for different securities, or several for one.

```yaml
execution:
  - { when: { instruments: [XLU, XLP] }, policy: limit_offset, offset_percentage_of_price: 0.2 }
  - { when: { input: spread, above: 5 }, policy: limit_then_market, after: 2 }
  - { policy: market_next }                        # every other instrument
```

- **Separate parts.** The rule that decides and the execution policy are separate parts, so the same decisions can also be tried with different execution.
- **Checked against stricter brokers.** A learned execution policy is learned against the broker's models, so it will exploit any optimism in them: check it by rerunning it under stricter broker settings (§13).

**Order types.** A strategy names a type by its name and its settings, `{"limit": {"price": 98.0}}`. The types, how an unknown one is refused, and how each fills are §13.6.

**Orders and lots** (built in groundwork step 0.1). The engine gives each order an id, by which the strategy refers to it (§13.4), and an order that names no lot opens a lot of its own, with its closing orders (§13.5). So a strategy can:
- open a lot, with an order that names no id;
- close a number of a lot's units, by the lot's id, with an order of any type;
- state again the closing orders of a lot, by its id, since an event that changes a lot's units cancels them (§13.4), or state them as none, which removes them; stated for some of the lot's units, those units are split off as a lot of their own (§13.5): `ClosingOrders(lot=17, stop_loss=96.0, take_profit=104.0)`, with `units=4` for four of its units, in the `closing_orders` of its answer;
- cancel an order the broker still has, by its id.

### 12.6 Parameters, and from idea to strategy

**Parameters.**
- Typed and checked, with ranges and choices; conditional (a trailing-stop percentage exists only when the trailing stop is chosen); constrained (fast < slow). Each setting declares what it takes: a number with its range and its unit, a whole number, a text (`input: trend`), one name among a few, another part, or a list of parts (D120, §13.11).
- Each records where it came from: you, the literature (cited), a library default, or Claude.
- Each has a default. For each strategy, every parameter is left at its default, swept, or handed to a learner to learn. Defaults mean fewer knobs for a learner to master.
- Structural choices are parameters too, called *variants*: which closing rule, universe, data source or learner.

**From idea to strategy** (D32). Claude implements your note literally. Every ambiguity becomes a parameter or variant with a sensible default and range ("dropped hard" becomes a drop threshold with a range); Claude asks only when that is not possible. Your original note is stored with the strategy. Nothing is frozen.

### 12.7 Ways to express an idea

Every way is written as a strategy file, so any idea takes its shortest form (D48). The first five produce the same kind of object; the sixth is judged on its predictions.

| Way | For | Example |
|---|---|---|
| Composition | rule-based ideas | a YAML or JSON file assembling existing parts |
| New part | anything existing parts cannot express | a new part the strategy file names: pairs logic, state machines, custom logic |
| Learner-driven | ideas whose core is a prediction | a `learn` section, and a template turning its predictions into positions: top-k, long-short deciles, threshold, score-weighted |
| Meta | ideas about other strategies | overlays (trade X only when Y holds), ensembles, regime switching, allocation across strategies |
| Event-driven | reactions to events | decide when a filing, release or disclosure arrives; hold for a horizon |
| Forecast-only | claims that something is predictable | no orders; judged on forecast metrics (§16) |

A composition using a macro series, a structural variant and declared parameter ranges:

```yaml
name: sector-trend-curve-filtered
reads:
  universe: { set: us_sector_spdrs, filters: [ { min_age_sessions: 252 } ] }
  bars: { resolution: 1day }
  datasets: [macro.t10y2y]
schedule: { every: week, on: friday_close }
features:
  trend: { feature: sma_ratio, fast: 50, slow: 200 }
  vol:   { feature: realised_vol, window: 20 }
  curve: { feature: asof, dataset: macro.t10y2y, max_age: 10d }   # yield-curve slope, latest known value
variants:
  closing_stop:
    trailing_10: { trigger: trailing_stop, percentage: 10 }
    time_60:     { trigger: time_stop, sessions: 60 }
decide:
  entry:
    all_of:
      - { trigger: threshold_cross, input: trend, above: 1.0 }
      - { trigger: condition, input: curve, above: 0.0 }
  closing:
    any_of:
      - { trigger: threshold_cross, input: trend, below: 1.0 }
      - { variant: closing_stop }
  sizing: { rule: inverse_vol, input: vol, target_volatility_percentage: 10, max_weight: 0.25 }
risk:   { max_positions: 5, max_gross: 1.0 }
execution: { policy: market_next }
parameters:
  features.trend.fast: { default: 50, range: [20, 50, 100] }
  features.trend.slow: { default: 200, range: [100, 200, 300] }
  variants.closing_stop: { default: time_60, range: [trailing_10, time_60] }
constraints: [ "features.trend.fast < features.trend.slow" ]
```

A learner-driven strategy file: the same shape, with a `learn` section.

```yaml
name: sp500-short-term-ranker
reads:
  universe: { set: sp500_point_in_time }
  bars: { resolution: 1day }
schedule: { every: session, on: close }
features:
  r5:  { feature: return, window: 5 }
  vol: { feature: realised_vol, window: 20 }
learn:
  learner: { part: tree_regressor, depth: 4 }
  inputs: [r5, vol]
  outcome: { feature: r5, sessions_later: 5 }   # r5 as it stands 5 sessions later, set beside each day once it is known
  when: { every_n_decisions: { n: 63 } }       # about a quarter; n: 1 learns at every decision
  window: { rolling: 2y }
test_period: { from: 2025-01-02 }               # optional: no learning from here on, and its results shown apart
decide:
  sizing: { template: top_k, input: learn.forecast, k: 20 }
execution: { policy: market_next }
parameters:
  learn.learner.depth: { default: 4, range: [2, 4, 6, 8] }
```

### 12.8 The catalogue of parts: the buy and sell methods

| Kind | Decides | First library | Later |
|---|---|---|---|
| Universe filter | what may be traded | listing age, liquidity, raw price, regime filter, a condition on any feature | fundamental screens, sector caps |
| Signal | a number per security | any feature, or a feature of features | learner outputs, alternative data |
| Entry trigger | when to open or add | threshold cross, crossover, breakout (n-day high or low), band re-entry (z-score, Bollinger, RSI), top-k by rank, calendar (day of month, turn of month), a condition on any feature, arrival of an event | gap triggers using the day's open |
| Closing trigger | when to close or reduce | signal reversal, stop loss (percentage or ATR multiple), take profit, trailing stop, time stop, rank drop-out, the arrival of an event | chandelier and break-even stops, volatility stops |
| Sizer | how much | equal weight, inverse volatility, volatility target, fixed-fractional risk, score-weighted | risk parity, capped Kelly fraction, optimisers |
| Risk overlay | portfolio limits | max positions, max weight, gross and net caps, drawdown brake | correlation caps, beta targeting, sector neutrality |
| Execution policy | how to order, per security if wanted | a market order, at the first price made after it; a limit at an offset with an expiry; closing orders, a stop-loss and a take-profit; a limit, then a market order after n bars | learned placement, order splitting |
| Schedule | when to act | every bar, weekly, monthly, a fixed clock time, on an event, drift bands | |
| Template | how scores become positions | top-k, long-short deciles, threshold, score-weighted | |
| Learner | what the strategy learns, and from what | one linear learner and one of trees, learning from outcomes | neural networks, reinforcement-learning policies, bandits, learned allocation and execution |
| Combinator | how parts combine | `all_of`, `any_of`, `not`, `confirm(k)`, `overlay`, `ensemble`, `switch(regime)` | |

Combinators build compound triggers and combined strategies, so most new buy and sell methods are new combinations rather than new code. Of the first library, only the parts the reference strategies need are written first (§12.9); each other part is written when a strategy first needs it.

### 12.9 Reference strategies

**Reference strategies are one list,** shipped for testing and as benchmarks (D128). Each is checked year by year against its published result where one exists, and the engine is also checked against cases worked out and reasoned by hand (§17). These five each prove a part of the design:

| Strategy | What it proves | Years it can be checked | Needs |
|---|---|---|---|
| Holding SPY (buy-and-hold) | dividends, the account | 2021 to 2025. 2021 uses one close from the raw files (373.88 on 2020-12-31) and then gives +28.75%, the published figure | the strategy runner |
| S&P 500 Equal Weight | membership day by day; every split, spin-off and merger | 2022 to 2025 | feature builders and the strategy runner |
| S&P 500 Low Volatility | a feature, a rank, weights from a feature | 2023 to 2025 | feature builders and the strategy runner |
| S&P 500 2x Leverage Daily, and Inverse Daily | borrowing and selling short, by a stated daily formula; S&P's own figures for 2022 are −38.41% and +19.15% | 2022 to 2025 | borrowing, and selling short (not built yet: groundwork step 3, slice 3.2) |
| the strategy that learns (§11.7) | the design, for a very different kind of strategy; no published number to match | about 2024 and 2025 | a learner; selling short for its short side (groundwork step 3) |

The rest of the list: 60/40 rebalanced; SMA 50/200 trend on SPY; 12-1 sector momentum rotation; two-day RSI mean reversion; time-series momentum across asset-class ETFs, whose published result is Moskowitz, Ooi and Pedersen (2012); a trend strategy filtered by a macro series with revisions; an event strategy on synthetic events; a bracket strategy on synthetic bars and ticks, to exercise knowability; a forecast-only baseline (a simple autoregressive forecast).

### 12.10 The strategy store, and variations

**The strategy store** (D33; stage 5). Each strategy is stored with:
- your original note;
- its strategy file, and any new parts it introduced;
- its parameters, with defaults, ranges and origins;
- its lineage: the strategies it came from.

Its backtests are found through the backtest store (§15), so the strategy keeps no list of its own, and no links run both ways to be kept in step. Each strategy is a folder in the repository (§22).

**Variations** (D34): lineage, with no bookkeeping.
- New parameter values are the same strategy; each run records its values.
- Changed logic is a new version of the strategy, linked to its parent.
- A merge of several strategies records all of them as parents.
- Families are just these links; there is no other family concept.

---

## 13. The broker

The broker is the market a strategy's orders meet. It decides whether, when and at what price each order fills, and what each fill costs; the account it fills them for, and the engine it is one part of, are §14's. A broker profile configures it: for each question a broker can answer in more than one way (latency, units, fees, spread, slippage, penetration, fill probability, the rule for a bar that cannot tell, the data delay, and the rules of the account), the model that answers it and that model's settings, from minimal (one cost, orders at the market) to detailed. A model is swapped, and every setting swept, by the profile alone; a new model is one new file (§13.11).

### 13.1 When the broker checks

The broker checks its waiting orders only when a price of the table the run fills on becomes known, at the moment its dataset states (§8.5). A bar gives two such prices, its first and its last; its highest and lowest prices are looked at with its last. Nothing else is checked: on hourly bars nothing happens at 10:07, whatever was traded then.

A check is the moment the run learns what was traded, not the moment of the trade. An order that waited at 10:00:00 was filled by the first trade of the hour, whenever that came, at that trade's price; the fill counts from the moment that price is known (§8.5).

- **No fill is found ahead** (D117). Each fill is found as the price that makes it becomes known, never as its order is placed.
- **An order that could not trade, or not in full, stays on the list** and is checked again at every later price of its security, until it has traded, is cancelled or expires.
- **The broker is told the first bars an order can fill in, not the moment it arrived** (§8.8). It has no need to know how late inside a bar an order came, so it holds no moment inside a bar.

### 13.2 When the broker has an order

**Latency** (D107). A run is the past replayed on its own clock: the broker has an order at its decision's moment plus the latency, whatever time the computer took. The latency is one setting in time, nought or more, thinking and sending together, set and swept like any setting. A latency measured or estimated by the system is a model for later (§26.5); a run records whether its latency was set or measured, and no value is a special case.
- A latency kinder than real life misleads beyond one run: a strategy that learns, and every choice among settings, learns inside the simulation, and learns to rely on fills it would not get live.
- Nought is allowed, since in real life a fast order trades very close to the next bar's first price. With no latency, a decision made as a bar ends reaches the broker as the next bar starts, and gets that bar's first price (§13.3), never the last price it has just been shown, and not a bar later (D95).
- One delay, not two. The delay of an order decides which price it gets; a delay in reporting its fill changes little, and has no setting.

**Session types** (§8.2). A market open round the clock states its sessions as always open (`"always open"`), a session type the profile names in `fills_in` like any other; no order fills on a dataset that states no sessions (§8.2). A new kind of session is a new session type, which a profile names like any other. The profile states, for each session type, which order types can fill there: one table, session type by order type (`fills_in`), a physical limit, the same for every strategy. Nothing fills while the market is closed. An order fills only in the bars of a session type its type fills in; one that arrives where it cannot fill waits for the first moment it can, under the first profile (§13.11) the next regular session's first price.

### 13.3 Which price an order gets: the first price made after it

An order gets the first price made after it (D21, D117).

| The broker has the order | At the market | With a limit | With a stop |
|---|---|---|---|
| at a bar's start or before: it came before every trade of the bar | the bar's first price | the first price, where the bar opens at its level or beyond it; otherwise its own price, where the bar's lowest or highest price reached its level | the first price, where the bar opens at its level or beyond; otherwise its own price, where the bar's highest or lowest price reached it |
| after the bar's start, inside it | nothing of this bar; the next bar's first price | nothing of this bar; from the next bar on, as an order the broker had by its start | the same |
| before its session ends, with no bar of its security left in the session: inside the session's last bar, or after the last bar there is | the day's official close | the official close, where it is at its level or beyond; then from the next session on | nothing at the close, since a stop takes no part in an auction (below); from the next session on |

A limit's level is its price moved by the penetration, so a bare touch does not fill (§13.6).

**Three prices, and which of them an order meets.** The broker is told, as an order reaches it, the first bar of its security that starts then or after, and the first official close made after then (§8.8). The order meets every price of those bars, each bar's first price and then its other prices, and every one of those official closes where it takes part in the closing auction, as at an exchange: an order at the market, and a limit, which waits in the exchange's book. A limit that has waited since the morning, and that no bar of the session reached, buys or sells in the auction where the close goes through its level, at the close. A stop is in no book: as a rule the broker holds it, and sends it once a trade reaches its price, so the auction does not fill it, and only the trades of a bar set it off. Each in a session type its order type fills in; the closing auction is the regular session's.

**The official close** is the price a dataset names as `price_at_its_end` in its table of the days, the table the run is valued at (§14.6), where that table states when it became known. A close whose moment the table does not state is no closing auction: it values the account, and no order fills at it. A run valued on bars shorter than a session has no official close. A lot bought at an official close has its closing orders from the first bar that starts as the close is made, or after (§13.5).

**Worked by hand.** Hourly bars with nothing finer, so every price of an hour is known as the hour ends. The hour from ten opens at 100, goes down to 97 and up to 103, and ends at 102; the hour from eleven opens at 101 and stays between 100.50 and 101.80. One unit each:

| Sent at | At the market | Purchase with a limit at 98 | Purchase with a stop at 102.50 |
|---|---|---|---|
| 9:59, or 10:00:00 | 100, the first price of the hour from ten | 98: the hour went through it | 102.50: the hour reached it |
| 10:00:02, 10:01 or 10:30 | 101, the first price of the hour from eleven | nothing: the 97 may have come before the order, and the hour from eleven does not reach 98 | nothing, for the same reason |
| 11:00:00 | 101 | nothing | nothing |

The fills from the hour from ten are written at 11:00:00, those at the first price before the others; those from the hour from eleven at 12:00:00.

**Why.**
- An order that comes inside a bar gets nothing of it, because none of its prices can be shown to come after the order. Not its first, highest or lowest price: each may have been made before. Not its last price either: where the security did not trade again after the order, that is the last price there was, a price the market had already left. While nobody trades a security its price follows the market, and a strategy that sees the market can know it.
- The official close, the price of the closing auction, is made as the session ends, so after every order of the session. A dataset states it and when it became known. On a day with no closing auction it states no such moment, and an order gets the next session's first price. The refined set has five such days: Tiffany's last day (2021-01-07), Silicon Valley Bank (2023-03-10) and Signature Bank (2023-03-13), halted, Biogen on 2023-06-09, and Hess's last day (2025-07-18). Biogen was halted through that session, and its row states the day before's close, 308.88: an order at noon gets 319.40, the first price of the session of 2023-06-12. In its one-minute bars the closing auction falls in the minute from 16:00, so the regular session's last hourly bar ends with a trade of 15:59 and the official close is a price of its own; on its daily bars the day's last price is the official close itself.
- A dataset whose sessions are always open (§13.2) has no session's last bar and no official close: an order that comes inside a bar there gets the next bar's first price.
- Being late is the cost: an order that comes just after a bar starts waits for the next bar. Where that is too coarse, the run fills on the finest bars its dataset has.

**Never a price already shown** (D117). An order never gets a price that was already known when it reached the broker, or that its decision was shown (§8.6); this is counted on every fill of every run (§14.10). A closing order counts as decided when its order was, so one already beyond its level as its position is taken, which fills there and then (§13.5), is no such fill.

**An order that comes between a bar's prices**, such as a decision made on news at noon with daily prices, waits for the next price made. On daily bars, a buy limit at 95 placed at noon fills at the day's official close where that close reaches its level, then from the next session on as an order the broker had by the bar's start. A limit "1% below the current price" can only use the last known price. A run that fills on finer bars waits less: on one-minute bars, for the next minute's first price.

**On the minute bars**, SPY on 2021-03-10 under the first profile: an order the broker has at 10:00:00 gets the first price of the bar from 10:00; at 10:00:30, the first price of the bar from 10:01; at 15:59:30, inside the session's last bar, the day's official close, its fill counted from 16:01, when that close is known; at 16:00:00, the first price of the next day's bar from 09:30; at 08:00, the first price at 09:30, or that of the bar from 08:00 under a profile that fills before the session.

**Under a profile that fills after hours**, the bars after the session wait for its closing auction (§8.5). By hand, on hourly bars: Monday's closing auction trades at 110 at 16:00, its price published at 16:05, and the hour from 16:00 opens at 110.50. An order that comes at 15:30 gets 110, the auction's; one that comes at 16:00, as the auction is held, gets 110.50, the first price after it. Both fills count from 16:05.

### 13.4 Orders

**What an order states:** its security, or, where it closes units of a lot, that lot's id (§13.5); a number of units or a sum of money, bought above nought and sold below, and for a close a number of units; for a purchase, whether it trades in fractions (below); its type and the type's settings, at the market where it names none (§13.6); how long it waits; and its closing orders, a stop-loss and a take-profit (§13.5). An order cannot be changed once made. The engine gives it an id (below).

```python
Order(security="US:SPY@2021-01-04", units=10, order_type={"limit": {"price": 370.0}})                                    # a limit, until cancelled
Order(security="US:SPY@2021-01-04", money=5_000, order_type={"stop": {"price": 380.0}}, expires=AT_THE_END_OF_THE_DAY)  # a stop for a sum
Order(security="US:SPY@2021-01-04", units=10, stop_loss=364.0, take_profit=376.0)                                      # at the market, with its closing orders
Order(security="US:SPY@2021-01-04", units=-10, stop_loss=376.0, take_profit=364.0)                                     # sold short, where the broker sells short, with its closing orders
Order(lot=17, units=-5, order_type={"limit": {"price": 380.0}})                                                         # closes 5 units of lot 17, with a limit
```

**An order in money.** The fill's own price sets the number of units, not the last price known before it: a sum buys the most units, in its order's step (below), whose price and fee it pays, and the cash falls by what those units cost. So up to the price of one step stays as cash: in whole units some cash lies idle, and an account in whole units drifts from an index that holds fractions.

**Defaults everywhere** (D24). Order settings (type, prices, distances, expiry), set by the strategy's execution policy (§12.5), and broker settings (latency, penetration, fill probability, costs), set by the profile, all have defaults. For each strategy, each order setting is left at its default, swept or learned; broker settings are left or swept.

**How long an order waits.** Until it is cancelled, the default; until the end of the regular session of the day the broker has it, or of the next session where it arrives after that day's; or for a number of the bars it could fill in, lapsing at the end of the last. An order of nought units, and one that waits for no bars, are refused. Unlike a delay, which is a length of time (§8.4), an expiry may count the bars an order could fill in. An order lapses at its expiry, or as its security's units change (below), whether or not more bars come: while it waits, nothing says that none will. It lapses once every price made before its expiry is known or past its deadline (§8.5), so an order that waits until the end of a session takes part in its closing auction (§13.3); one whose expiry lies past the end of the data still waits as the data ends. An order at the market with no bar left to fill it waits as any order does. The strategy sees its order waiting until it ends (§14.5).

**Ids** (D135). The engine gives each order an id as the broker receives the answer: a number, one more than the last, so an id rests on nothing that comes later, and no id is used twice in a run without any being checked against those before. The ids come back with the answer, in the order the orders were given, and the strategy sees them on its orders the broker still has and on its lots; a lot's id is that of the order that opened it. The strategy names nothing: a cancel, a close and a change of a lot's closing orders each name an id, and so can never reach another order.

**Units are counted in thousandths of a unit**, as whole numbers, so every sum and difference of units is exact. That precision is fixed, not a setting. **Fractions** (D27): the profile says whether the broker trades fractions at all, and each purchase says whether it trades in fractions. A purchase trades in steps of a unit, the default, or of a thousandth where it trades in fractions; one that trades in fractions at a broker that trades whole units only is refused as it is stated. So one run can hold some lots in whole units and some in fractions. A purchase of units that are no whole number of its step is refused as it is stated: in whole units one of 2.5, in fractions one of 2.0004. The units a sum of money pays for are rounded down to their step after a billionth of a unit is added, so that a rounding in the last digit never loses a step the cash pays. The lot a purchase opens trades in its step, and a close trades in what its lot trades in (§13.5).

```python
Order(security="US:SPY@2021-01-04", money=250, fractions=True)                                                       # 250 of SPY, in thousandths of a unit
```

**An order the cash does not pay for is refused whole** (D117). An order is one lot, bought whole or not at all. With 450 of cash, one order for 10 units at 100 buys nothing, and is refused; ten orders for one unit each buy four, in the order they were placed, and the other six are refused. An order is refused when its price comes, never as it is placed: a limit waits for its price whatever the cash, and is refused there where the cash does not pay. At that price it is not refused while a sale there can still pay for it: sales go first, then the purchases the cash pays in full, round after round, and only once a round trades nothing is the purchase placed first among those the cash does not pay settled; then the rounds go on (§8.8). A refused order is listed as `refused: the cash does not pay for it`. Buying what the cash pays and dropping the rest is the other model of the question (`trimmed`, §13.11), settled at that same moment: the most steps the cash pays are bought, and the order is listed as `filled in part, the rest dropped`. Under either model a close sells the units it states, or the units left in its lot where those are fewer. Where the broker lends (§14.4), "the cash does not pay for it" becomes "the account cannot carry it": the same question is asked, with the most units the account's own money carries by its one test (§14.3), and an order it does not carry is listed as `refused: its own money does not carry it`.
- Why whole: it is what a broker does with an order the account cannot pay for, and nobody is handed a part of what they asked for. A strategy that wants what its cash pays says so itself: a sum of money no greater than its cash, which buys the most units it pays at the fill's own price (above), or several smaller orders.
- Why when its price comes, and not as it is placed: the price an order trades at is not known as it is placed, so an order that looked paid for can fall short at its price, and the refusal there is needed either way. And a sale and a purchase placed together are a sale that pays for a purchase: checked as it is placed, the purchase would be refused for money the sale brings in a moment later. The strategy is shown its cash before it decides (§14.5), and sizing its orders to it is its own part (§12.5).
- By hand: the account holds 9 units of one security and 100 of cash. At ten it sells the 9 and orders 9 of another, both at 100. The one sold has no bar until the minute from 10:04, known at 10:05. The purchase's price is known at 10:01, when the 100 does not pay for it: it is refused whole, and the 900 the sale brings in at 10:05 buys nothing. Where it is trimmed, 1 unit is bought at 10:01, and the other 8 never are.
- What it asks of a strategy: an order sized to all the cash at the last price shown is refused whenever its price comes higher, which the three runs of step 0.1 measure (§25.6).
- A sale whose fee is more than what it brings in and the cash together does not go through, under either model: it is not made, it is listed as trading nothing, and where it is a closing order the other ends with it. Where the broker lends, the rest of the fee is a loan, as far as the account's one test holds after the sale (§14.3).

**The cash of a sale can pay for a purchase at once** (`settlement`: `at_once`), since inside a minute the price moves little. How one price is shared out, sales first, a closing order's sale among them, is §8.8's. One round of checks in place of "until nothing trades" is a setting added when wanted, and a delay before a sale's money can be spent, as in the US, a model for later (§26.6).

**Cancels** (D117). A cancel is an instruction, as an order is: it reaches the broker after the latency, and ends the order after every price made before it reached the broker, once each is known or past its deadline (§8.5). A bar under way as it reaches the broker keeps what it does: a limit at 97 reached in the hour from eight stays filled when a cancel is decided at 8:59. Where the order is filled by then, the cancel is void: the order went through, and its closing orders stay.
- **Never before the order's first price,** where the order reached the broker while its market was open for it, as the profile's `fills_in` states (§13.2). Under hourly bars, an order at the market and a limit to buy at 100 reach the broker at 10:30, and both are cancelled at 10:45; the hour from eleven opens at 101 and goes down to 100. Each meets the first price of the hour from eleven before its cancel ends it: the order at the market buys at 101, and its cancel is void; the limit is not met at 101, and ends there, before the hour goes down to 100.
- **An order waiting for its market to open** is cancelled as the cancel reaches the broker: a limit sent at 8:00 under a profile that fills limits in the regular session alone, and cancelled at 8:30, ends at 8:30.
- An order a cancel stops is listed with the orders that traded nothing. One whose cancel has reached the broker, and not yet ended it as the data ends, is listed as cancelled.
- Why: in real life a market order is filled as it reaches the market, and a cancel sent after it finds nothing. Here an order that comes inside a bar waits for the next bar's first price. Could a cancel stop it in that wait, a strategy would cancel its purchases after watching the market fall, where in real life they had already traded. And a position must not lose its stop-loss to a cancel meant for an order.
- Why an order waiting for its market to open is cancelled at once: the broker holds it until the market opens, and a cancel sent meanwhile takes it back before it reaches the market, so nothing could have traded.
- What no rule of prices closes: an opposite order sent in the same wait gets the same price as the order, where in real life the two trade at two prices. The gain is small, and finer bars shrink it.

**Splits and waiting orders** (D117). A split and a dividend take effect as their day starts (§14.7). What a broker does with waiting orders as a security's units change is a model of the broker (`orders_when_units_change`). The one that is built cancels every order of the security still waiting as an event changes its units (a split, a reverse split, a stock dividend, or an event that gives the unit up), and the closing orders of units then held; the strategy is told, and states them again (§12.5). An order so cancelled counts as one that traded nothing; an order placed at that moment or after it stands. A cash dividend or a spin-off changes no order. A bar that becomes known after the split finds no order, and nothing is worked out again.
- Why: it is what Interactive Brokers and Webull do with orders that stay in force, at a split and at a reverse split alike; brokers that restate a waiting order in the new shares are another model (§26.6). Left as it was, a purchase with a limit at 99.50 that waits as its security splits two for one and trades at 50 would buy the new shares at 50.
- On the real set, NVIDIA's ten for one of 2024-06-10: ten shares bought at the open of 2024-06-03, with a stop-loss at 1,000 and a take-profit at 1,300, and a limit to buy ten more at 1,100; none is reached that week. The split cancels the limit and both closing orders, and the account holds 100 shares. Left standing, the stop-loss would fire at the open of 120.37 and sell ten of them.
- No bar of the refined set from before a split is known only after the split takes effect: a one-minute bar is known as it ends, and a day's prices before the next day starts.

**Each order ends in one outcome, written once** (D117). The part that keeps the waiting orders refuses a second ending (§14.1), and every table a run gives states its order (§14.9).

### 13.5 Lots and closing orders

**An order that names no lot opens a lot of its own** (D117). A lot is the units one order traded, and their closing orders; its id is that order's (§13.4). A purchase that names no lot opens a lot held, and a sale that names none a lot sold short, where the broker sells short (§14.4); where it does not, such a sale is refused as it is stated. A lot sold short is closed by an order that names it and buys. An order that names a lot acts on that lot alone: it closes a number of its units, all of them or some, and the lot keeps its id and its closing orders for the units left. A closing order sells its own lot and no other. The engine never picks a lot for the strategy. A lot trades in the step of the order that opened it (§13.4): a part of it is closed, or split off, in whole steps, with or without what an event left over them. So 2.78 units in whole units are closed as 1, 2, 0.78, 1.78 or all of them; a close of any other number, 0.5 or 1.5, is refused, never rounded. The strategy is shown what each lot trades in (§14.5). A purchase never adds to a lot held: it opens one of its own. A lot an event leaves with a part of its step trades from then in the finest step the broker allows (§14.7). Units an event hands out form a lot of their own, with an id the engine gives; a split changes a lot's units and keeps its id. Whether a broker lets a lot sold short stand beside a lot held of the same security is a model of the broker (`held_and_short_together`, §14.3). Why: with one holding for each security, a closing order can sell units another order bought, or find nothing to sell.

**Closing orders.** An order that opens a lot may carry a stop-loss and a take-profit. Both are placed as it fills, for the units it traded. Those of a purchase sell: the stop-loss is a stop below the purchase's price, the take-profit a limit above it. Those of a short sale buy, and lie the other way round: the stop-loss is a stop above the sale's price, the take-profit a limit below it. 10 units sold short at 100 with a stop-loss at 104 and a take-profit at 96 are bought back at 104, for a loss of 40, or at 96, for a gain of 40. An order that states the two the wrong way round for its side, a purchase with its stop-loss at or above its take-profit or a short sale with it at or below, is refused as it is written. Once one of the two is reached, both are over. A lot's closing orders can be stated again at a later decision, by the lot's id, or stated as none, which removes them (D135). Stated for only some of a lot's units, those units are split off into a lot of their own, with an id of its own handed back with the answer, and the rest keep the lot's id and its closing orders: every unit can have closing orders of its own, and a lot is always units alike in everything. Where a market trades only in board lots, a split into a number of units that is no whole number of its board lots is refused, by that market's model of units (E27). A broker that takes closing orders only on a whole lot refuses the split, by its model of the broker (§26.5). Closing orders are not two more waiting orders: they are settled one bar at a time, at its first price and then at its other prices, by the rule below (`broker/orders.rs`), and at each official close, where the take-profit, a limit in the book, takes part in the closing auction and the stop-loss, a stop, does not (§13.3). The same rule settles the closing orders of a lot sold short, with the sides turned. The core reads the side from the sign of the lot's units, below nought for a lot sold short (§14.3), and nothing else is written for a short: the rules that say what came first in a bar look only at prices (§13.7).

**Closing orders stated again** reach the broker as an order does, after the latency, and stand from their place among their security's prices, as a cancel acts from its own (§8.5, §13.4): after the bar under way as they reach the broker, which keeps the closing orders the lot had, and after an official close made by then.
- By hand: 10 units are bought at ten at 100, with a stop-loss at 95. At 10:30 a stop-loss at 98 is stated in its place. The hour from ten, under way then, keeps the stop-loss at 95; the hour from eleven goes down to 97, and the units are sold at 98.
- A take-profit stated inside a session's last bar is in the book for its closing auction; one stated as the auction is held is not.
- Each statement is given the next id after the orders decided with it, and units split off take that id as their lot's. It is listed as it ends: `closing orders stated`; `its lot is not held`, where the lot was closed before it stood; `refused`, with why, where the units it names are no whole steps of its lot or all of them; `cancelled as its security's units changed`, where the change came before it stood, since its prices are of the units as they were; `still waiting as the data ends`. The closing orders the lot had end as `stated again`, or as `removed` where none take their place.
- A statement for a lot that is not held and that no purchase still waiting opens, or for no units, is refused as it is decided, with the whole decision. Until a statement stands, the strategy is shown the lot with the closing orders it had.

**Where in the entry's bar the closing orders start.** Entered at the bar's first price, the whole bar follows. Entered where the price reached a level inside the bar, rules B and C say what follows (§13.7). Entered at the official close, nothing of the bar follows. A closing order whose level the price is at or beyond as the position is taken fills there and then, at that price, but for a stop-loss at the official close, which waits for the next session's bars; after the entry's bar, a closing order the bar opens beyond fills at that first price.

Why this rule, and not two more waiting orders: a waiting order meets only bars after the one its entry filled in. Buy 6 with a limit at 105.39 and a stop-loss at 105.38; the minute opens at 105.55 and its lowest price is 105.30. Coming down from 105.55 the price was at 105.39 before it was at 105.38, so the stop-loss was reached after the purchase, and the rule closes the position there; as a waiting order the closing order comes a minute or more later, or never where the data ends.

### 13.6 Order types

**Order types are models too** (D111), but each order chooses its own, where the profile chooses the models of the other questions. Each type is a file in `models/order_type/`, market, limit and stop first, and its settings are the order's own (a limit's price, a stop's). An order names its type as a profile names a model, `{"limit": {"price": 98.0}}`, and is at the market where it names none. The core lists the types it has, with their settings, and refuses an unknown type, setting or price at once, in plain words, naming those it knows: a new type changes nothing in how a strategy states an order. A profile's `fills_in` names the types by their models' names.

A type's model says the level the order waits for (its price, the side it waits on, and whether it waits behind the orders already at that price, so that the penetration and the fill probability apply to it) and whether its fill trades at the market, paying the spread and the slippage (§13.10). Where it fills is the core's, the same for every type (§13.3); the core's rules A to C order the events of an order and its closing orders (§13.7), and the core settles a bar that allows more than one outcome and lists it (§13.8). A stop-loss is an order of the stop type and a take-profit one of the limit type, asked as any order is. An order's level is asked of its type once, as it is placed, and its closing orders are held behind one pointer until it fills.

- **Market.** The first price made after it (§13.3), plus costs.
- **Limit.** Where the bar opens at or beyond the limit's level, a gap in the order's favour, it fills at that first price. Otherwise, where the bar's range reaches the level, it fills at the limit's price. While it waits, it takes part in each closing auction, and fills at the official close where that close goes through its level (§13.3).
  - *Penetration* (D74): the price must go through the limit by a set amount, so a buy limit's level is its price less that amount, and a sell limit's its price plus it. A bare touch may not fill, because orders already waiting at that price fill first. It counts at the first price as inside the bar: a first price a hair beyond the limit can be a print away from the exchange's book, such as a sub-penny trade, which no order waiting on the book would have got. At the first price it is asked of that price alone, since nothing later in the bar is known then, and only of a first price that reaches the order's own price, since a penetration is nought or more. The default is one of the dataset's ticks (§13.9).
  - *Fill probability*: whether a limit the bar reaches inside it fills there; switchable, with swappable logic, for example less likely the faster the price moves away after the touch. Limit orders tend to fill when the price keeps going against the trader and to miss when it touches and bounces (adverse selection), so "every touch fills" flatters strategies that trade with limits. With bars, proxies are where the bar's last price ended against the limit, and the bar's range; finer data shows it directly. It is off by default: every limit reached fills (D74).
  - Judging whether it fills with the whole bar, what came after the touch included, is legitimate for an order the broker had by the bar's start: the strategy never used that information.
- **Stop.** Triggers when the bar's range reaches its level, which is its price. Fills at its price, or at the first price where the bar opens beyond it, plus slippage, which is larger for stops because they fire into fast moves. It is in no exchange's book, so it takes no part in a closing auction (§13.3).
- **A limit or a stop needs the bars' highest and lowest prices**: a dataset states them as `price_at_its_highest` and `price_at_its_lowest`. Without them the run refuses such an order.

**Types for later**, each a further model of `order_type`, written when a strategy first needs it (§25): stop-limit, trailing stops, orders attached to a fill beyond the two closing orders, and multi-leg orders.
- *Stop-limit*: triggers like a stop, then works as a limit.
- *Trailing stop*: a stop whose level follows the price. Its model also says how its level moves inside a bar. Inside a bar it cannot be told, and is settled as every such bar is (§13.8): in one branch the dip came first and it sells at the old level; in the other the high came first, the level rises, and it sells at the raised level or stays in.
- *Orders attached to another order's fill* are settled by rules A to C, as closing orders are.
- *Multi-leg orders* fill together or leg by leg, as the profile says.
- Stop-limit and trailing stops are more than one file each. The core asks a type one thing: which single price it waits for. A stop-limit waits for one price and then for another; a trailing stop's price moves with the market. The question grows first, so that a type can keep something from one bar to the next.

### 13.7 What a bar can tell

A bar guarantees that its first price was its first trade and its last price its last, that the price touched the highest and the lowest at least once, and that it stayed between them. It never says whether the highest or the lowest came first, how many times any price in between was crossed, or where the price was at any moment. Trading halts are invisible in bars; they are modelled only with finer data.

A trade's result is *knowable* from a bar when it comes out the same for every price path that fits the bar. If two fitting paths give different results, the bar *cannot tell* at this resolution (D22). Three rules give everything a bar says about order:
- **A. Reached.** A price level was reached if and only if it lies between the lowest and the highest price.
- **B. Same side.** Levels on the same side of the first price are first reached in order of distance: nearer first.
- **C. The last price.** Once the price is at some level, it still has to travel to the last price, so every level between that one and the last price is crossed afterwards.

Anything not implied by A, B and C cannot be told inside one bar.

**Example.** The bar opens at 100. The broker has a buy limit at 98 by the bar's start, so it can fill from the bar's first price; once it fills, its closing orders are placed, a stop-loss at 96 and a take-profit at 102.

| Bar (lowest, highest, last) | Result | Knowable? | Why |
|---|---|---|---|
| 99, 101, 100 | no purchase | yes | 98 never reached (A) |
| 97, 101, 99 | bought at 98, still held | yes | neither 96 nor 102 reached (A) |
| 95, 101, 97 | bought at 98, stopped at 96 | yes | 98 and 96 are both below the first price, so 98 came first (B); 102 never reached |
| 97, 104, 103 | bought at 98, sold at 102 | yes | after 98 the price still had to reach 103, crossing 102 (C) |
| 97, 103, 100 | bought at 98; take-profit unknown | no | the highest price may have come before the purchase |
| 95, 103, 100 | bought at 98; stop-loss or take-profit | no | the stop-loss is certain after the purchase (B), but the take-profit may come first |

**A short sale** gives the same table with every price as far on the other side of the first price: a limit to sell short at 102, then a stop-loss at 104 and a take-profit at 98. A bar that goes up to 105 and ends at 103 sells at 102 and buys back at 104, since 102 and 104 are both above the first price (B); one that goes down to 97, up to 105 and ends at 100 cannot tell the stop-loss from the take-profit.

Whether a single order filled is always knowable (A). A result cannot be told only when one event must be ordered against another (a closing order against its entry, a stop-loss against a take-profit, a trailing level against a dip), both land in the same bar, and A to C do not order them.

**Finer data.** Each finer bar follows the same rules, and events in different bars are ordered by the bars. With every trade in sequence (single trades), the order of events is always known. Finer data that settles a bar of the broker's says which outcome came and at what price, never when: the fill takes effect when the broker's own bar's last price is known, as every fill at a level inside a bar does (§13.1). Whether the finer data was needed at all depends on the whole bar, later prices included, so a fill taken at its finer moment would show a decision inside the bar what that bar does after it. One thing stays unknown even then: whether a limit order resting exactly at the lowest or highest price was filled, which depends on the orders waiting ahead of it. Only order-book data shows that.

**What can be told therefore depends on** the order structure (one order, or orders that depend on each other), the geometry (the same side of the first price or not; where the last price ended), and the resolution against the distance between the order levels. SPY's daily range is often around 1%: a 1% stop-loss with a 1% take-profit on daily bars often cannot be told, a 5% stop-loss with a 10% take-profit rarely.

| Order | Knowable from one bar | Cannot be told when | Settled by |
|---|---|---|---|
| Market order | always | never | |
| Limit or stop alone, which the broker had by the bar's start | whether it filled (A) | the exact price right after a stop fires in a fast move | the slippage setting, or single trades |
| Limit resting exactly at the lowest or highest price | never | always: it depends on orders ahead of it | order-book data; otherwise penetration and fill probability |
| Several unrelated orders | each on its own (A) | when they compete for the same cash | finer data |
| Stop-limit | by the same rules: with its limit at or beyond its stop, it fills as it fires, and if it fires at the first price, everything after that counts | a buy whose limit lies below its stop, in a bar that ends above the limit (for a sale, the other way round): the price may have been at the limit only before the stop fired | finer data |
| Trailing stop moving inside the bar | never | always | finer data |
| Closing orders, a stop-loss and a take-profit | when only one level is reached | both reached in the same bar | finer data |
| Order attached to another's fill | when B or C puts it after the fill | otherwise | finer data |
| Order that comes inside a bar | from the next bar on, as any order the broker had by a bar's start | never: nothing of its own bar is used | |

### 13.8 Bars that cannot tell

A bar where more than one outcome fits (nothing, the stop-loss, the take-profit) cannot tell. A run needs one result, settled bar by bar with nothing from after the bar (D23, D131):
1. **The finer bars of its time**, where the run names them (`finer`, §13.9). The entry is found again among them, and each finer bar follows the same rules (§13.7). A finer bar that cannot tell either is settled by the rule below.
2. **The profile's rule** (`resolver`), where there are no finer bars or they never reach the entry. `cautious`, the default, takes the outcome worth less at the bar's last price, costs paid; `optimistic` takes the one worth more. Where the stop-loss is one of the outcomes it is always worth the least, since it lies below the last price and below the take-profit, and its costs only lower it further. A lot sold short is worth what buying it back costs, a sum below nought, by the same sum of units times price less the fee: 10 units bought back at a stop-loss of 104 are worth −1,040, at a take-profit of 98 −980, and still short at a last price of 100 −1,000. So its stop-loss, which lies above the last price and above the take-profit, is worth the least too, with no rule written for a short. A rule by probability ("the high probably came first when the first price was nearer to it"), calibrated on periods with finer data, is later work (E20).
3. **Skipping the trade is never the default:** skipped bars are the volatile ones, so skipping biases results toward calm markets.

**Every run counts and lists such bars** (`cases_that_cannot_be_told`: the moment, the security, the outcomes the bar allowed, the one taken, and how it was settled). The worst and best case of a whole run, found by runs that branch at each such bar, is later work (D76, §26.6).

**Cautions** for results with bars that cannot tell. The data cannot say what happened on these bars, so keep in mind, while building and while reading results:
- any single result for such a bar is a guess, the cautious and optimistic ones included;
- statistics over the possible paths (averages, spreads, sampled histories) assume odds for each order. Equal odds are wrong, because the real order depends on the bar's shape;
- such bars pile up on the most volatile days, so the doubt sits in crashes, where results matter most; finer bars, five-minute ones already, settle almost all of them;
- skipping these trades tilts results toward calm markets;
- walk-forward choosing inherits the guess: the cautious rule marks down settings that meet many such bars;
- a cutoff on their number is arbitrary: one in a crash can matter more than many in calm markets.

### 13.9 The bars orders fill on

**The broker reads only the data the run names for it** (D19): the bars it fills on (`filled_on`), whatever its strategy reads, taken as the dataset states them (D98). A daily highest or lowest price that no minute bar reaches, most likely a trade arranged away from the exchange, fills an order on the daily bars; a run that wants its orders tested only against the prices the minute bars show fills on the minute bars, and its strategy may still read the daily bars. Costco on 2025-03-31: a daily high of $995.00, from a trade off the exchange's book, and no session minute above $948.56; a take-profit at $960 fills on the daily bars and not on the minute bars. The refined set marks such days with a doubt (§23).

**Finer bars.** A run may also name finer bars (`finer`), such as the minute bars under daily ones. The strategy never sees them, and the broker settles on them a bar that cannot tell (§13.8); where they never reach that bar's entry, the profile's resolver settles it. The clock holds them with the bars the run fills on, and hands the broker those of a bar only once that bar is over (§14.1). Naming them costs a copy of each month they are read in, about 320 MB, so brackets over a year copy 3.8 GB at each run (§10): the run's choice.

**What a table must state to be filled on.** Its first price (`price_at_its_start`), its last (`price_at_its_end`) and a bar's end (the column `end`, or a `length` after its start, kept to the nanosecond); for limits and stops, its highest and lowest prices (§13.6); its slots, and by when each is known at the latest (§8.5). Finer bars state their first, highest, lowest and last prices and their length. The refined set's daily bars state their end as a column, its minute bars a length of one minute.

**Ticks, and prices compared.** A declaration states its tick sizes by band of price (`ticks`), which the penetration `ticks` counts: for the S&P 500 set a cent from a dollar up and a hundredth of a cent below, as the SEC's sub-penny rule (Rule 612) allows quotes. A limit is refused where the penetration counts ticks and the dataset states none. Prices and levels are compared allowing a billionth of the level, so a level worked out with a floating-point remainder still meets the price it stands for; no tick of any market is near so small. JPM on 2022-05-02: a buy limit at $118.96 with a cent's penetration waits for $118.95, worked out as 118.94999999999999; the minute of 17:56 UTC has a low of exactly $118.95, and the fill comes from that minute.

**Bad prices are the data's to handle**, not the broker's (§9, §23).

### 13.10 Costs

| Part | Applies to | Notes |
|---|---|---|
| Fees | every fill | a model of its own, as the trader is charged (D25); the first, `by_parts`, is a sum for each order, a sum for each unit and a percentage of the value traded, never less than a least fee. The least fee is what makes small accounts expensive |
| Half-spread | orders that trade at the market: market orders, stops once they fire | not limits, which risk not filling instead |
| Slippage | one percentage of the price for each kind of order; larger for stops | scaled with recent volatility, since spreads widen in stress, by a later model (E10) |
| Loan interest, borrow fees | borrowed cash, shorts | models of the account (§14.4); off by default, as borrowing and short selling are |
| Cash interest | cash | nothing, unless the run names a rate series; then at that rate, less what the profile's model keeps (§14.8) |

- **A market order and a stop trade at the price the bars show, moved against them** by half the spread and by the slippage of their kind; a limit pays neither.
- **The fee** is the fee for each order, plus the fee for each unit times the units, plus its percentage of the value traded, and never less than the least fee. Each part is nought unless the profile sets it. A fee is charged as an order fills, with each fill, and paid from the cash then; placing and cancelling cost nothing (D117). The fee model is asked at each fill and keeps nothing; a fee counted once for an order that fills in parts is another fee model, added when wanted.
- What a trade costs shows in the account's worth at once, since a holding is valued at the price the bars show, not the price paid (§14.6).
- **Gaps are handled by the fill rules, not by costs:** a stop at 95 filled at a first price of 80 is the fill rule at work.
- **Not modelled**, since they do not matter at retail size (D4, D26): slippage that grows with the order's size, market impact, volume limits, and a cap on an order's size as a percentage of the bar's volume (E18, for thin securities and very fine bars); the auctions' cut-off times; order-book and queue simulation (E19). A slippage that grows with the order's size is outside D25, which states retail scale: writing one changes D25 first.
- **Defaults** for each kind of security live in configs (D73).

**Every rate and cost is a percentage, and its name says so** (D118). A weight, the part of the account's worth wanted in a security (§12.4), and a probability stay between 0 and 1. The settings:

| Model | Setting | Written as |
|---|---|---|
| fees, `by_parts` | `percentage_of_value_traded` | 0.1 for a tenth of a percent |
| spread, `fixed` | `half_spread_percentage_of_price` | 0.01 for a hundredth of a percent of the price |
| slippage, `by_order_kind` | `market_percentage_of_price`, `stop_percentage_of_price` | 0.02 for two hundredths of a percent of the price |
| cash interest, `at_the_rate` | `kept_percentage_a_year` | what the broker keeps, a percentage a year |

A model answers in parts, its percentage divided by 100: a half spread of 0.01 is 0.0001 of the price.
- Why: the code already names units (`latency: {seconds: 1}`). The numbers arrive that way: a broker's fee page says 0.05%, and the interest rates in the data are percentages, 5.33 for 5.33%. And there are fewer zeros to miscount: 0.05 against 0.0005.
- What holds the risk of a slip: each percentage takes a range of 0 to 100, so a profile that states more is refused before the run. A part written where a percentage is meant, 0.0002 for 0.02%, is in that range and is not refused: a profile says its settings back in words, each number with its unit (`profile.in_words()`, §13.11), and there the slip shows, "slippage by_order_kind: 0.0002% of the price at the market". A percentage divided by 100 is not always the very number written as a part: 0.07 / 100 gives 0.0007000000000000001. The values the tests and the two pinned runs use (0.01, 0.02, 0.05, 0.1, 0.2 and 1) come out exact.

### 13.11 Models and profiles

**A question is one thing the broker asks; a model is one answer to it.** The engine asks the question and never knows which model answers (D110). The first model of each question is its default. A model's own memory, such as a count of day trades or the day a call was made, stays in the model.

| Question | What it asks | Models |
|---|---|---|
| `order_type` | when does an order trigger, and where and when does it fill in a bar? (§13.6) | `market`, `limit`, `stop`; chosen by each order, not by the profile |
| `latency` | when does the broker have the order? (D107) | `fixed`: one time, nought or more |
| `units` | what is the finest step an order may trade in? (D27, §13.4) | `whole`: a unit, so every purchase trades in whole units; `fractional`: a thousandth, for a purchase that trades in fractions |
| `fees` | what is a fill charged, and how many units does a sum buy once their fee is paid? (D25) | `by_parts`: a sum for each order, a sum for each unit and a percentage of the value traded, never less than the least fee; each nought unless set |
| `spread` | how much of the spread does an order at the market pay? (D25) | `fixed`: half the spread, a percentage of the price |
| `slippage` | what does the market cost beyond the spread? (D25) | `by_order_kind`: one percentage of the price for an order that takes the first price there is, one for an order that fires at a level and then trades at the market (a stop, a stop-loss) |
| `penetration` | how far must the price go through a limit for it to fill? (D74) | `ticks`: a number of the dataset's ticks, one by default, so a buy limit at $100 fills only where the price reaches $99.99; `distance`: a distance in price |
| `fill_probability` | does a limit that a bar reaches inside it fill there? (D74) | `always`: every limit reached fills, so fill probability is off |
| `resolver` | which outcome does a bar that cannot tell take, where no finer bars settle it? (D131) | `cautious`, `optimistic` |
| `data_delay` | how late does the strategy see each dataset's values? (D94) | `fixed`: one time for every dataset the strategy reads, nought by default |
| `settlement` | when can the cash of a sale buy? | `at_once`: at the sale's instant, so at one price sales fill before purchases (§8.8) |
| `not_enough_cash` | what does a purchase do that the account cannot carry in full: one the cash does not pay, or, where the broker lends, one its own money does not carry? (§13.4, §14.3) | `refused`: it buys nothing, and is refused whole; `trimmed`: it buys what the account can carry, and the rest is dropped |
| `orders_when_units_change` | what becomes of an order waiting as its security's units change: a split, a stock dividend, a unit given up? | `cancelled`, with the closing orders of a position held (§13.4) |
| `event_cash` | when does the cash an event pays reach the account: a dividend, an exit's cash, a spin-off paid in cash? | `on_the_pay_date`; `as_the_day_starts` (§14.7) |
| `fractions_after_events` | what becomes of a fraction of a unit that an event leaves in an account of whole units? | `kept` (§14.7) |
| `exits_with_no_payout` | what does a holding get when its security leaves the market and its dataset states no payout? | `stop_the_run`: the run stops, naming the security and the moment (§14.7) |
| `cash_interest` | what rate does the broker pay on cash, given the rate the run states in effect? | `at_the_rate`: the rate less what the broker keeps, nought by default; `nothing` (§14.8) |
| `margin` | how much of what the account holds must be its own money, as a purchase is made and while it is held? (§14.3) | `by_percentage`: a percentage for a purchase and one while held, each 100 unless set, so that nothing is lent; and the least own money to borrow, nought unless set |
| `loan_interest` | what rate does a loan cost, given the rate the run states in effect? | `at_the_rate`: the rate and what the broker adds, nought by default; `nothing` (§14.4) |

| `short_selling` | may this be sold short? | `never`, so that a sale that names no lot is refused as it is stated; `always` (§14.4) |
| `held_and_short_together` | may a lot sold short stand beside a lot held of the same security? | `never`; `always` (§14.3) |
| `borrow_fee` | what rate does what is sold short cost, by the day? | `nothing`; `fixed`: a percentage a year of its worth (§14.4) |

Falling short adds its questions: `falling_short` and `below_nought` (§14.4).

**A model is one Rust file** in its question's folder: a struct whose fields are its settings, its name, its settings with their defaults and what each takes, how it is built from their values, and its answer to the question. `broker/models/slippage/by_order_kind.rs`, for one, holds `market_percentage_of_price` and `stop_percentage_of_price`, each nought by default, is named `by_order_kind`, and answers `slippage` with the stop's percentage for an order that waited for a level and the market's for any other, as a part of the price. One struct for each model names and types its settings, keeps its state in its fields, holds a model it uses as a field, and lets the compiler check every model against its question. Rust has no inheritance, so a model made from another holds it and repeats its settings' declarations.

**A broker profile names a model for each question, with its settings' values** (a definition, §21). Its class is made from the core's list of models, so a new model needs no Python. A question left out takes its default model, and a setting left out its default. Order types are the exception: each order names its own (§13.6), and the profile states which types fill in each session type (§13.2). A profile is written in JSON or in Python:

```json
{"name": "example",
 "fills_in": {"regular": ["market", "limit", "stop"]},
 "fees": {"by_parts": {"per_order": 1.0}},
 "spread": {"fixed": {"half_spread_percentage_of_price": 0.01}},
 "slippage": {"by_order_kind": {"market_percentage_of_price": 0.02, "stop_percentage_of_price": 0.05}},
 "penetration": {"ticks": {"count": 1}},
 "resolver": "cautious"}
```

The spread and the slippages are D73's, the penetration D74's; D73 states no amount for the fee, so the dollar is the example's own. The first profile, `development/configs/brokers/regular_session.json`, names only the order types that fill in each session type (market, limit and stop in the regular session, nothing in the pre-market and after-hours sessions) and takes every default: no latency, whole units, no costs, a penetration of one tick and the cautious rule.

**A list in place of a model or a value gives one run for each combination:** `"slippage": {"by_order_kind": {"market_percentage_of_price": [0, 0.02, 0.05]}}` gives three runs. Every run records its profile in full, every model and every value, defaults included, and each value is a column of the runs table (§15). Models are environment settings: shown per setting, and never chosen by walk-forward (D54).

**Each setting declares what it takes** (D120):

| A setting takes | Example |
|---|---|
| a number, with its range and its unit | `per_order: 1.0`, nought or more, "for each order"; a percentage from 0 to 100, "% of the value traded" |
| a whole number | `count: 1` |
| a text | `input: trend` |
| one name among a few | `sold_first: largest` |
| another model | `of: {by_parts: {...}}` |
| a list of models | `of: [{...}, {...}]` |

Why: what is sold first when an account falls short is a word (§14.4); a fee capped at a most holds another fee model inside it; a part of a strategy names an input, or holds other parts (§12).

How it is held (`broker/models/registry.rs`):
- **What a profile states, and a model in full, are two things.** A profile states a model by its name, with the settings it gives it, each a number, a text, a model stated the same way, or a list of models; a text also names a model that is given no setting. Checked, it is a model in full: a value for each of its settings, in the order the model declares them, each as given or its default. A model is built only from one in full. A model held and left out is its question's default model at its defaults, and a list of models left out holds none.
- **What does not fit is refused in plain words, at any depth, before anything is built:** "charge by_value: per_order is -1, and must be a number of 0 or more", for a model held inside a model held inside another; "trigger threshold: side is beside, and must be above or below"; "fees by_parts: per_order takes a number, not the text one".
- **A list in a profile means "try each of these",** for a model as for a setting's value. A setting that takes a list of models says so, and its list is one value; each model in it may still name several values to try.
- **A profile is said back in words,** one line a question, each number with its unit: "fees by_parts: 0 for each order, 0.005 for each unit, 1 at the least, 0.1% of the value traded". A model held is said inside the one that holds it: "capped: of (by_value: 1 for each order, 0.1% of the value), 5 at the most".
- **Each value of a model in full has a name of its own,** for the column a run records it in (§15): `fees.of.per_order`, and `entry.of.0.input` for the first model of a list.
- **The contracts ask a model** at its examples, at each number's lowest and highest, and at each name among a few; a model held is asked at its default.
- **An order's type is built once for every order, and stayed as fast:** read from Python, checked and built, a limit at a price takes 0.45 millionths of a second and a market order 0.21, against 0.57 and 0.25 before settings took more than numbers.

No model of the broker takes a text, a name among a few, a model or a list of models yet: two questions made up in the tests hold them, a charge capped at a most and a trigger that fires while all of a list do (`tests/dokimos/broker/models/registry.rs`).

**The rules.**
1. **Adding a model is writing one file** in its question's folder: the build finds every file there and lists it under its name, so no list is kept by hand. Removing a model is deleting its file. A profile that names a model that does not exist, a setting it does not have, or a value outside its range is refused before the run, with the names it could have used. The questions are listed once, one line each, in `models/mod.rs`: from that list come the questions' modules, the questions a profile is checked against, the fields of the struct that holds the models chosen, and the asking of every model its contract. Adding a question is its folder, its question, its contract and that line; the engine then asks it through its field, `models.latency.received_at(...)`, and never names a model.
2. **A model sees only what is known when its answer counts** (D19, D117). Whatever sets a fill (whether it fills, its price, its spread, slippage and fee, its units) comes only from what the broker's data shows up to the moment the fill takes effect, and from earlier bars:
   - a fill at a bar's first price, of an order the broker had by the bar's start (at the market, or a limit or a stop the bar opens at or beyond), sees that first price and the bars before it, never that bar's highest, lowest or last price;
   - a fill at a level inside a bar (a limit, a stop or a closing order) takes effect when the bar's last price is known, and may use the whole bar, since all of it is known then (§13.6);
   - an order that comes inside a bar gets nothing of that bar, and whether an order fills at an official close is judged on that close alone;
   - a finer bar follows the same rules;
   - recent volatility, for slippage that grows in stress (D25), comes from bars that ended before the broker had the order.

   The engine builds each question with only this in it, so a model cannot read past it.
3. **A model's random numbers come from the run's seed** (§15) **and the order's id**, never from a seed of its own, so a run gives the same results on any thread and on every rerun (§21).
4. **Contract tests come from the list of models** (§17): the moment a model's file exists, a test asks it many made-up questions of its kind. Its answers must lie within their question's limits (a fee, a half spread or a slippage nought or more; units no more than wanted; a moment no earlier than the decision; for an order type, its level a price of nought or more, or none, and a purchase and a sale waiting on opposite sides), and give the same answer for the same question and seed; the accounting checks run with it. A model's own tests then hold only what that model does.
5. **A model can hold another model** as a setting that takes a model (above): a fee capped at a most holds the model whose fee it caps, and a profile names the held model and its values as it names any model.
6. **The core keeps no state a run changes:** a model's state lives in the run that built it, and what runs share, the data and the list of models, is only read (§21).
7. **A data delay shifts only what the strategy sees** (D94). Its Context reads each dataset as known up to the run's clock less that dataset's delay; its clock, its session type and its account stay, and the broker's own data is never delayed. The delay of each dataset is asked once, as the run starts. With 15 minutes, a decision at 10:00 on the minute bars sees prices up to 9:45, the bar of 9:44, known at 9:45, as its last, and its order still reaches the broker at 10:00 plus the latency, filling as it would with no delay. A data delay is the trader's feed, not part of any dataset.
8. **Where the engine cannot yet do what a model answers, the run stops and says so:** an order kept across a change of units, a fraction paid out, a security that left with no payout valued otherwise than by stopping, and the cash of a sale that settles later. Each such model brings its part of the engine with it (§26.6).

**What the core says of its models.** It lists every model with its settings, checks a profile in full, asks every model its question's contract, asks each dataset's data delay, lists the order types with their settings, and checks a type as an order names it, and says a profile in words (`_core.broker_models()`, `_core.models_in_full()`, `_core.contracts_of_the_models()`, `_core.data_delays_of()`, `_core.order_types()`, `_core.order_type_in_full()` and `_core.models_in_words()`). A setting is listed with what it takes: `{"takes": "a number", "default": 0.0, "lowest": 0.0, "highest": 100.0, "unit": "% of the value traded"}`, or a whole number, a text, `one of` a few names, `a model` or `a list of models` of a question.

### 13.12 The files

The broker's folder is organised by what each part is (D86): each question a folder, each model a file in it.

```text
development/dokimos/broker/
  models/
    mod.rs                the list of the questions, one line each, and the struct that holds the model chosen for each
    registry.rs           what every model shares: its name, its settings and their ranges, being built from a profile
    questions.rs          what each question is asked with, as the engine builds it (§13.11, rule 2)
    contracts.rs          each question's contract, asked of every model (§13.11, rule 4)
    order_type/        mod.rs (the question)  market.rs  limit.rs  stop.rs     chosen by each order
    latency/           mod.rs  fixed.rs
    units/             mod.rs  whole.rs  fractional.rs
    fees/              mod.rs  by_parts.rs
    spread/            mod.rs  fixed.rs
    slippage/          mod.rs  by_order_kind.rs
    penetration/       mod.rs  ticks.rs  distance.rs
    fill_probability/  mod.rs  always.rs
    resolver/          mod.rs  cautious.rs  optimistic.rs
    data_delay/        mod.rs  fixed.rs
    settlement/        mod.rs  at_once.rs
    not_enough_cash/   mod.rs  refused.rs  trimmed.rs
    orders_when_units_change/  mod.rs  cancelled.rs
    event_cash/        mod.rs  on_the_pay_date.rs  as_the_day_starts.rs
    fractions_after_events/    mod.rs  kept.rs
    exits_with_no_payout/      mod.rs  stop_the_run.rs
    cash_interest/     mod.rs  at_the_rate.rs  nothing.rs
    margin/            mod.rs  by_percentage.rs
    loan_interest/     mod.rs  at_the_rate.rs  nothing.rs
    short_selling/     mod.rs  never.rs  always.rs
    held_and_short_together/   mod.rs  never.rs  always.rs
    borrow_fee/        mod.rs  nothing.rs  fixed.rs
  orders.rs     costs, closing orders, what a bar can tell, settling a bar
  waiting_orders.rs   the broker's list of the orders still waiting, each leaving it as it ends
  fills.rs      the price an order gets at a bar; an order's size
  lots.rs       each lot: its id, its security, its units and its closing orders
  account.rs    the account: cash, lots and the prices its holdings are valued at; how many units a trade takes, what it costs or brings in, and whether its own money carries it
  thousandths.rs  units, counted in thousandths of a unit
  broker.rs     the broker: checks the waiting orders and the lots' closing orders against the prices it is handed
  account.py    the account as a strategy sees it, and the check that it balances (§14.10)
  profiles.py   a profile, read from its file and checked against the core's list of models
development/configs/brokers/regular_session.json   the first profile
archive/infrastructure/build.rs                    the build script that finds each question's models
```

The broker uses nothing of the engine's: what its questions need, such as an order's size, is the broker's own. What a fill or an order is, is its type's name, or `stop loss` or `take profit` for a closing order; no closed list of kinds is kept.

---

## 14. The engine and the account

The engine replays one account over a dataset's bars: its loop moves the run's clock, its broker fills orders (§13), and its account keeps the money and the units, with every corporate action and interest on its cash. It acts at each instant on what has become known by then, and on nothing else (§8). Like the information layer, it is built around any dataset; the refined S&P 500 set is its worked example.

### 14.1 The six parts

Each part holds one thing, and cannot do what is another's. Together they are the engine (D117). The six parts are written and run every run: the clock, `engine/clock.rs`; the waiting orders, `broker/waiting_orders.rs`; the price an order gets, `broker/fills.rs`, with closing orders bar by bar, `broker/orders.rs`; the account and its lots, `broker/account.rs` and `broker/lots.rs`; the broker, `broker/broker.rs`; and the loop, `engine/run.rs`.

| Part | What it holds | What it cannot do |
|---|---|---|
| the clock | the run's clock, and the bars of the tables the run fills on and values at, the closing auctions, and its finer bars, which no other part holds. It hands out each part of a bar, and each official close, only once it is known, in the order made, waiting on each slot's deadline and each close's, and so each place where a cancel or an expiry ends an order (§8.5) | be asked for a time: no request to it names one |
| the waiting orders | the broker's list, one for the run, in the order the orders were placed. It holds only the orders still waiting: an order leaves it as it ends, so a second ending finds nothing and is refused | know a price, or the clock |
| the price an order gets | the rule for one price of one bar (`broker/fills.rs`, §13.3) | hold anything |
| the account | cash and units, and the most a trade may take (§14.3) | |
| the broker | checks the waiting orders against the prices it is handed (§13.1) | ask for a price, or move the clock |
| the loop | the only caller of the one function that moves the clock. At each of the strategy's moments it asks for orders | |

At each instant the loop moves the clock forward, in the order of §8.8. The clock hands the broker the prices that became known then; the broker asks the price an order gets of its rule, and the account what a trade may take; the account takes the fills. At each of the strategy's moments the loop asks for orders, and each joins the waiting orders as it reaches the broker (§13.2). The run has one clock, which only the loop moves, and only forward (§8.3). The Context answers by the same clock (§10), and the strategy runner holds it (§12.2); the engine reads its bars through its clock, never through the Context.

**What the engine never does, anywhere:** hand a part a time to ask for data with; find a fill ahead, as an order is placed (§13.1); count a fill from its bar's start (§8.5); word a rule with the future in it, such as "an order that would have filled"; work anything known late back into what was done, or adjust a fill afterwards; size a weight (§14.2); hold a closing order as one more waiting order (§13.5); buy a part of a fraction, or need a smallest sum that can trade (§13.4).

**Who holds the run.** Whoever holds a run moves it forward to its strategy's next decision, and hands it what was decided: the strategy runner (§12.2), or a strategy that runs an engine of its own (§18). The engine then calls nothing, and nothing in the core calls back into Python; it costs the same as the core calling the strategy. Python holds a run of a dataset through `engine/run.py`; until the strategy runner is built (groundwork step 7), `decision/runner.py` holds it, and asks a strategy's function at each of its moments for its orders and the orders it cancels.

**The clock.** It holds the bars, so that no request for a price can name a time (§8.3). The run's clock is one for every security: at each instant the engine takes at once every security with a price that became known then (D46). It merges the next price from each security's bars as the run goes, in place of sorting every price before the run: that takes less than half the memory, and is the only way for a table that does not fit in memory. A run reads the bars from its first decision on, up to `until` where one is given, so a run of two days of minute bars copies one month (§10). The core reads the working copy's columns where they lie when a column comes in one piece; one that comes in several, one for each file, is copied into one.

**One list of waiting orders.** A list for each security saves no check, since every security has a price each minute, and invites losing the order in which the orders were placed. It is held by the orders' ids, so an order that ends is taken out without moving the others.

**One pass over them for each part of a bar.** Handed the prices of one instant, the broker goes through its list once. Each order finds its own security's price directly, and is asked once what that price brings it: a bar to count toward its expiry, or a price. The rounds of §8.8 go over the orders that found a price. Whether a bar gives an order a price rests on the order and the bar alone, never on the account, so the answer holds for every round of the instant. What ends at one instant ends price by price, in the order the prices are handed over, and at one price in the order the orders were placed.
- By hand, on the minute bars: 10 securities priced at one instant, about 300 orders waiting, about 1,100 lots, few of them with closing orders. Going through every order and every lot once for each security priced is about 20,600 looks at an order or a lot for one part of a bar. One pass is about 300.
- The session types an order's type fills in are worked out once, as the order reaches the broker; those of a lot's closing orders, with their levels, as the lot is taken. A bar's session type is found once for each bar, not once for each order.

**The lots are kept by security.** The lots are held by their ids. Of each security three things are kept as its lots change: its units, its lots, and its lots that have closing orders. The part that holds the lots keeps them, and no other part can change a lot, so they always say what the lots say. A price of a security then meets only that security's lots that have closing orders, and the units of a security are read, never summed over every lot.

### 14.2 What the engine is handed: orders

**A weight is no order** (D130). A weight is the part of the account's worth a strategy wants in one security (§12.4). The strategy's own part turns what it wants to hold into orders: a sum or a number of units, at the market or with a limit (§12.5, D28). The engine is handed orders and nothing else, and every run goes through the broker: there is no screening mode, no path that computes returns straight from weights. A faster way is later work, and must be shown to give the very same results (§26).

**A strategy is asked at each of its moments,** once at an instant, and none of them is moved to an instant the data has (§8.4).

**Orders decided beforehand** are the same loop: a strategy that, at each of its moments, hands over the orders decided for that moment. The engine's tests and benchmarks hand it orders so; a strategy is always asked at each of its moments. Weights decided beforehand are turned into orders at each moment by the policy the strategy names, as any weight is (§12.5).

**What a strategy may name.** The run states the securities a strategy may trade, and reads bars for them and for any security an event can hand to a holder of one of them. An order for another security is refused, naming the moment. A strategy that sends no order wants nothing. A strategy that fails stops the run with its own error.

**A forecast-only strategy** sends no orders: its predictions are scored against the outcomes, once known, under the same time rules (§16).

### 14.3 The account

**One balance sheet** (D122), the same whatever the broker:
- cash, in a stated currency, which may go below nought: that is a loan;
- units of each security, which may go below nought: that is a short;
- sums owed to the account, or by it, from dividends and other events.

Its worth is one sum: cash, plus what it holds at the prices its holdings are valued at (§14.6), plus what it is owed, less what it owes. Its own money, which the broker's test measures, is its cash and what it holds: a sum it is owed, such as a dividend declared and not yet paid, counts in its worth, and the broker lends nothing against it until it is paid. So with the whole of what is held required, the test is the cash itself. What it holds is its lots: the units of a security are the sum of its lots, counted in thousandths of a unit (§13.4), and nothing else keeps them.

**Its currency** (D121). Each security states its currency, taken from the source that states it (§23), and everything of a security is in that currency: its prices and its dividends. A run states the currency of its account, and the profile the currency of its fees. A security in another currency, or with none stated, is refused, naming it. A currency on each security, rather than one for the dataset or one beside every amount, lets one set hold two currencies and touches only the table of securities. Changing one currency into another is a model for later (§26.6).

**One test** (D122). Its own money is its cash, plus what it holds, less what it is short of. After a trade that opens a lot, a purchase or a short sale, its own money must be at least what is required: a part of what it then holds and a part of what it is then short of, which the broker's `margin` model states (§14.4). In the test the security traded is valued at the trade's own price, every other lot at the price it is valued at, and the trade's fee is paid from the account's own money in full. With "required" set to the whole of what is held, the default, and short selling off, the test gives exactly three limits: a purchase spends at most the cash; a sale sells at most what is held; no fill leaves the cash below nought. So an account that borrows nothing is the default settings, not a separate case.
- Both sides count at the parts for a lot that is opened, whichever side the trade opens. Under the US rules 10,000 of its own carries 20,000 in all, held and short together: with 10,000 sold short, 10,000 more may be bought, though its cash of 20,000 would pay twice that. Counting the other side at its lower part while held, an account that bought and sold short in turn would pass that limit.
- The cash a short sale brings in is no money of the account's own: sold short for 10,000 with 10,000, its cash is 20,000 and its own money still 10,000. So a purchase is tested by its own money wherever anything is sold short, and not by its cash.
- A purchase that closes a lot sold short is always made: it lowers what the account owes. What its cash does not pay of it is a loan, at any broker, so a run whose broker sells short names a rate as one whose broker lends does (§14.4).
- A lot sold short beside a lot held of the same security is refused unless the broker lets the two stand together (`held_and_short_together`, §14.4): "sell 10" with 10 held nearly always means the 10 held, and a short beside them would be charged on both sides. The order is listed as `refused: its security is held, and a sale of what is held names its lot`, or the same the other way round.
- The same test gives the right buying power: the account's own money over what is required, less what it holds, never the cash balance. With 25% required, an account with 1,000 of its own money that holds 3,000 may hold 4,000, so it may buy 1,000 more. Under the US rules, 10,000 may buy 20,000, or sell 200 units short at 100; an account under the least of 2,000 borrows nothing and sells nothing short.
- A purchase the cash pays is always carried. One it does not pay is carried where the part required of its price, and its fee, are no more than the account's own money that what it holds does not tie up. With 10,000 of cash, half required and a fee of 1 an order, 199 units at 100 are carried, on 9,951 of its own, and 200 are not, which need 10,001.
- A sale lowers what is required, so it is made whatever the account's state. Only one whose fee is more than it brings in is tested, and the rest of its fee may be a loan as far as the test holds after it (§13.4).
- Until falling short is built (slice 3.3), an account whose holdings fall is only kept from buying: nothing is sold for it, and its own money may go below what is required, and below nought.

**When it is tested while it holds** (not built yet: groundwork step 3, slice 3.3). Against every price a bar of the broker's data shows: its first price, its worst price and its last. For what is held the worst price is the bar's lowest; for a short, its highest. Nothing finer than the data in use is pretended. As every other check, it is made when those prices become known.
- Why not the last price alone: a broker watches all day. Tested at the close only, about half of the forced sales of a purchase made with borrowed money come sessions late, or never.
- With one holding, the bar's lowest price is exactly the account's worst moment. With several, their lowest prices come at different times of the day: all at once is too strict, the close too mild. Such a bar cannot tell. It is settled on finer bars where the run names them, and otherwise by the profile's rule, cautious or optimistic, and listed, as a stop-loss and a take-profit reached in one bar are (§13.8).

**One measure, used twice:** what can this account carry right now? The broker uses it to cut or refuse an order (§13.4). The strategy is shown its result before it decides (§14.5), and the part that turns weights into orders sizes its purchases by it (§12.5).

### 14.4 Borrowing, short selling and falling short

Whatever brokers do differently is a model, chosen in the profile like slippage, and each number in it is a setting (§13.11). The account's questions, and the models built first (`falling_short` and `below_nought` are not built yet: groundwork step 3, slice 3.3):

| Question | What it asks | Models | Their settings |
|---|---|---|---|
| `margin` | how much of its own money must the account have for what it holds and what it is short of? | `by_percentage` | `percentage_for_a_purchase`, `percentage_while_held`, `least_own_money_to_borrow`; `percentage_for_a_short_sale`, `percentage_while_short`, each 100 unless set and up to 1,000, and `least_own_money_to_sell_short` |
| `falling_short` | what happens when the account has less than required? | `sold_at_once`, `nothing` | what is sold first: `largest` or `in_proportion` |
| `loan_interest` | what does borrowed cash cost, counted by the day? | `at_the_rate`, `nothing` | `added_percentage_a_year`, the percentage a year added to the run's rate |
| `short_selling` | may this be sold short? | `never`, the default; `always` | none |
| `held_and_short_together` | may a lot sold short stand beside a lot held of the same security? | `never`, the default; `always` | none |
| `borrow_fee` | what does a short cost each day? | `nothing`, the default; `fixed` | `percentage_a_year`, of the worth of what is short |
| `below_nought` | what happens when the account's own money is gone after a gap? | `owed` | none |

- With the default settings the margin requires the whole of what is held and short selling is `never`, so nothing is borrowed or sold short, and every result stays what it is with the account's three limits (§14.3), to the last digit.
- **What a loan costs.** Cash below nought is charged as cash above nought is paid (§14.8): as each session's day starts, on the loan then, for the time since interest was last counted, over a year of 360 days, at the rate in effect and what the broker adds. It is listed in `interest_paid` as a sum below nought. 10,000 borrowed for 23 and a half hours at a rate of 5% with 1% added costs 10,000 × 0.06 × 23.5 / 8,640 = 1.63.
- **A run whose broker lends at the run's rate names a rate,** or is refused before anything is replayed: with none named a loan would cost nothing, unsaid. A run that wants loans at no cost says so, `loan_interest: nothing`.
- **What a short costs.** As each session's day starts, each security sold short is charged its borrow fee: a part a year of its worth at the price it is valued at then, for the time since the day before started, over a year of 360 days, listed in `borrow_fees_paid`. 100 units sold short, worth 10,000, at 3.6% a year cost 10,000 × 0.036 × 23.5 / 8,640 = 0.98 for 23 and a half hours. The cash a short sale brings in earns what cash earns (§14.8); a broker that pays less on it is a model for later.
- **The US rules** are one profile (`configs/brokers/us_rules.json`): 50% for a purchase and for a short sale (Regulation T), 25% while held, 30% while short and 2,000 dollars as the least to borrow and to sell short (FINRA Rule 4210), and it sells short. **Your broker** is another, not written yet: `borrow_fee: nothing`, and 2,000 as the least own money to sell short.
- Rules that changed on a date, and the other models of these questions, come later (§26.6).
- **A forced sale** fills as a stop does: at the price where the account falls short, or at the first price where the bar opens beyond it. It has no decision behind it, so the count of fills at a price already shown leaves it out (§14.10).
- **A short** is a lot like a purchase, with its closing orders on the other sides (§13.5).

### 14.5 What the strategy is shown of its account

At each of its moments the strategy is shown its account as it stands, with that instant's fills (§8.8), handed on by the Context (§10).

**One account for the run, read by the run's clock.** It holds no copy of anything. Asked for a value, it reads it from the run then, and nothing is made that is not asked for: a decision costs what it reads. A strategy's code runs only while the run stands still at its decision, so what it reads is the account at that decision. What was read is kept while the run stands still, so a value asked for twice is read once. The run counts each time it moves on or takes a decision, and the account compares that count at every read, so it never says what stood before, and nobody has to tell it to forget. What a strategy wants to remember from one decision to the next, it keeps itself (§12.2).
- Why not a copy made at each decision: every lot, every waiting order and every price were then written out for every decision, read or not. That was most of a run's time: 0.7 to 1.6 thousandths of a second a decision, against about 40 millionths for a whole decision now.

It says:
- its cash, and beside it what it is owed, known and not yet paid (`receivable`), which a weight counts in the worth it divides (§12.5);
- the units it holds of each security, and what each holding is worth: its units at the last official price known, or, before any is known, at the price of its last fill. Where neither is known yet, the holding is worth nothing to a decision, and is shown as empty. A price from before an event changed the number of units is divided by the units one unit has become since: the morning NVIDIA's ten shares for one take effect, the close of the day before values a tenth as much for each share;
- every fill so far, each shown once, from the moment its price is known, as a table (`context.portfolio.fills`);
- its lots, oldest first, each a record with its id, its security, its units, the step it trades in and what an event left over whole steps, so that a close states only units the lot trades in, and its closing orders, none where it has none (§13.5; `context.portfolio.lots`: `lot`, `security`, `units`, `step`, `over_whole_steps`, `stop_loss`, `take_profit`). The lots of one security are read on their own (`context.portfolio.lots_of(security)`), so that a part that closes from one security reads no other's;
- its own orders the broker still has, and those still on their way to it, each a record with its id and what it still has to trade (`context.portfolio.orders_waiting`: `order`, `decided_at`, in nanoseconds as every moment is, `security`, `kind`, `price`, `money`, `units`, `every_unit`, `lot`, `at_the_broker`);
- its units of a security below nought where it is short of it, and each lot sold short with its units below nought;
- what it carries (§14.3): what the broker requires of its own money for what it holds and what it is short of (`required`); the most a short sale may sell for (`room_to_sell_short`); what it has been charged for what it was short of (`shorts_have_cost`); the room left, which is the most a purchase may spend now, its fee aside, and is the cash where the broker lends nothing (`room`); what it has borrowed, its cash below nought (`borrowed`); and what its loans have cost in interest so far (`loans_have_cost`). With 10,000 at a broker that lends half of a purchase and requires a quarter of what is held, the room is 20,000. Once it holds 20,000 on a loan of 10,000, 5,000 is required and no room is left; as its holding rises to 22,000, 5,500 is required, and the room is 2,000.

### 14.6 Valuing

Holdings are valued at the official prices known at each instant (§8.8): at each official close, the price a dataset names as `price_at_its_end` in its table of the days (the run's `valued_on`), never at a minute's price. A holding is valued at the price the bars show, not the price paid, so what a trade costs shows in the account's worth at once. The account is valued from its first decision on.

As the run ends, the account is shown where it changed after it was last valued: one more row, at the moment of the last change, so that moment can have two rows. The units held are listed at each valuing for each security held then or at the valuing before, a holding sold off showing as nought; so at a moment with two rows, the last row of each security is the last valuing's, and a holding at one of the two is never taken for the other's.

### 14.7 Corporate actions as they reach the account

What an event does to the account is accounting, not information: it takes effect whether or not a strategy knew of it, and the cash it pays reaches the account only once the event is known.

- **An event counts as the day it takes effect starts** (§10): each unit held then becomes the units the event states, and is owed its cash. Units change as the day starts, whenever the event is known; no event of the refined set that changes units has a stored known time. A fill whose price becomes known at that same instant comes first (§8.8): where one day's hours end as the next day's begin, a share bought in the evening's last bar is held as the next day's split takes effect. An event on a day after the dataset's last session never counts, nor one after the run's end.
- **A dataset states what an event hands out**, in `holder_gets`, the declaration the total-return index reads too (§10.12): the units of something else, the price of one, the column that names it where it is a subject of the dataset (`other`), and whether the unit is given up. The refined set's spin-offs and exits state all four.
- **Units of a security of the dataset** that an event hands out join the account as the day it takes effect starts. IBM's holders hold a fifth of a Kyndryl share for each IBM share from 2021-11-04. Until a price of them is known, a decision counts them as worth nothing. The account's record values them at the price the dataset states: Millrose at 23.49 from 2025-01-21, before it first traded on 2025-02-07. No decision sees that record.
- **What is handed out that is no security of the dataset** is paid in cash at its stated price, once that price is known. Dell's holders are owed 0.440626 of a VMware share at 125.59 for each Dell share from 2021-11-02, and are paid as that day's hours end. Until then the account's record counts the sum owed; a decision's cash does not.
- **Something handed out with no price stated** is listed (`handed_out_with_no_price`) and pays nothing. In the refined set the only one is Walgreens' right of 2025-08-29.
- **An exit gives up the unit** (`unit_is_given_up`) for the cash and the units it states. Twitter's holders are paid 54.20 a share as 2022-10-28 starts. A security that left the market stays in no account. Where its dataset states no payout, the model `exits_with_no_payout` answers: the one built stops the run, naming the security and the moment; the others are for later (§26.6).
- **When the cash reaches the account is a model** (`event_cash`), never before the event is known. By default it is paid on the pay date its record states, as brokers pay it (`on_the_pay_date`), weeks after the ex-date as a rule. From the event's day the sum is owed: the account's worth counts it, and a decision sees it beside its cash, which cannot spend it until it is paid. Colgate's dividend with ex-date 2024-04-19, declared on 2024-03-14, is owed from its ex-date and paid on 2024-05-15; SPY's with ex-date 2021-03-19 is owed from that day and paid on 2021-04-30. `as_the_day_starts` pays as the event's day starts, once the event is known, as a total-return index counts it. An event whose record states no pay date is paid as its day starts, once known, and listed (`cash_paid_with_no_pay_date`). A dividend known only after its ex-date is owed from the ex-date and paid once it is known at the earliest, so that no strategy reads in its own cash what is not yet public; the refined set has none, so this is held on bars made in the tests.
- **A holding that is given what the account cannot take stops the run**, with the security and the moment: units or cash its dataset leaves empty. A security not held then is given nothing, and stops nothing.
- **A fraction of a unit** that an event leaves in an account of whole units is a model (`fractions_after_events`). The one built keeps it: 7 IBM shares give 1.4 Kyndryl shares from 2021-11-04. Paying it in cash, as brokers do, is for later (§26.6). Only a holding of whole units is asked: a holding that had a fraction before the event is one the broker trades in fractions, and keeps it, so an account holding 2.5 shares that is paid a dividend is not asked about the half. Units an event leaves are rounded down to a thousandth of a unit; less than a thousandth is lost at each event, and a lot left with nothing ends. A lot an event leaves with a part of its step trades from then in the finest step the broker allows, and so do units handed out in a fraction. 3 units bought in whole units become 4.5 at three for two: at a broker that trades fractions the lot trades in thousandths from then, and 1.5 of it can be sold; at one that trades whole units only, it trades in whole units with or without the half, so 0.5, 1.5 or all of it can be sold at any time, and 1.25 cannot. Such events are common: in the refined set 8 of the 53 splits leave a fraction (four of three for two, two reverse splits, two of SL Green's adjustments), and 28 of the 31 spin-offs hand out one.
- **Orders still waiting** as an event changes a security's units are §13.4's. An account short of a security gives what one that holds it is given: it pays the dividend, owes the units of a split, owes what a spin-off hands out, as a lot sold short of the other security, and pays what an exit pays.

### 14.8 Cash interest

**Idle cash earns nothing unless a run names a rate series** (D116). A rate is data with known times of its own, so a run that wants interest names the series and says how it is quoted (D113).
- A run states its cash rate as `cash_rate=CashRate(dataset, subject)`. Each period's latest value, a percentage a year, is in effect from the start of the period's day by the traded dataset's sessions, whenever it became known, since the cash rate is accounting, not information. A strategy that reads the series still sees it as known.
- A series that quotes a discount states the days of the bill it is quoted on: `CashRate(macro, "DTB3", discount_on_a_bill_of_days=91)`. A T-bill's rate is a discount taken off its face value, over a year of 360 days, and so less than what the bill earns: at 5.2%, a bill of 91 days costs 98.6856 and pays 100. The rate in effect is then the one that grows cash, paid each day, as the bill grows to its face value. A series that states a yield states no days.
- A rate series named for interest must state that it is a percentage, as the macro set does ("Percent"): a run reads the series' unit from the table the rate names (`CashRate`: `units_table`, `series`; `units_column`, `units`; `percentage_stated_as`, `Percent`) and is refused where it is another, "macro states GDP in Billions of Dollars".
- How much of the rate the broker pays is a model (`cash_interest`): `at_the_rate` pays the rate less what the broker keeps, `kept_percentage_a_year`, nought by default; `nothing` pays nothing.
- It is paid as each session's day starts, on the cash then, for the time since it was last paid, over a year of 360 days, as interest on dollars is counted, and listed in `interest_paid`. Before the first decision, and after the last session start before the last close, nothing is paid.
- What borrowed cash costs is `loan_interest` (§14.4).

### 14.9 What a run gives

A run is called with its dataset, what answers its questions (§14.2), its broker profile and its starting cash; the lengths of the bars it fills on (`filled_on`) and of the bars whose last price is the official one (`valued_on`); and, where wanted, finer bars to settle a bar that cannot tell (`finer`, §13.9), an end (`until`) and its cash rate (§14.8):

```python
replayed = account_replayed(dataset, decided, profile, 10_000, filled_on="1day", valued_on="1day", finer="1min")
```

The core is entered by name, with keyword arguments only. The bars and the official prices are each a mapping of named columns; each event and each order a mapping of named values, an order in the words of `Order` (§13.4); the profile's session table and models, and the dataset's tick sizes and sessions, come as the profile and the declaration state them. A piece left out is refused, named: `KeyError: 'end'`, while processing `bars`. The core hands back named tables, each a mapping of columns, saying in words what a fill or an order is and how a bar was settled.

| Table | One row for each | Its columns |
|---|---|---|
| `fills` | fill | `moment`, `security`, `units` (bought above nought, sold below), `price` (paid or received for a unit), `decided_at`, `received_at`, `kind` (the type's name, or `stop loss` or `take profit`), `fee`, `price_shown` (the bars' price, before half the spread and the slippage), `order` (its id), `in_its_bar` (where in its bar it came) |
| `at_each_close` | valuing (§14.6) | `moment`, `cash`, `worth` |
| `units_held` | security held at a valuing or at the one before | `moment`, `security`, `units` |
| `endings` | order, and lot's closing orders, as it ends (§13.4) | `order`, `security`, `decided_at`, `ending` (filled; refused: the cash does not pay for it; filled in part, the rest dropped; traded nothing; lapsed; cancelled; still waiting as the data ends; and the rest of §13.4 and §13.5), `traded` |
| `late` | part of a bar, or official close, made known after its deadline, as it is published (§8.5) | `moment`, `security`, `made_at`, `part` (first price; other prices; official close) |
| `cases_that_cannot_be_told` | bar that cannot tell (§13.8) | `moment`, `security`, `nothing`, `stop`, `target`, `taken`, `settled_by` |
| `handed_out_with_no_price` | thing handed out with no price stated (§14.7) | `moment`, `security` |
| `cash_paid_with_no_pay_date` | payment of an event's cash whose record states no pay date (§14.7) | `moment`, `security` |
| `changes_by_events` | change an event made to the account: units added or taken away, cash paid as it was paid | `moment`, `security`, `units`, `cash` |
| `interest_paid` | interest paid on cash, and interest charged on a loan, as a sum below nought (§14.8, §14.4) | `moment`, `cash` |
| `borrow_fees_paid` | what each security sold short was charged, a sum below nought (§14.4) | `moment`, `security`, `cash` |
| `time_rule_broken` | fill that breaks the time rule (§14.10) | `moment`, `security`, `order`, `why` |
| `account_does_not_balance` | valuing that does not balance (§14.10) | `moment`, `security`, `what`, `recorded`, `from_the_changes` |

**Every table a run gives comes in a stated order** (D117), so the same run gives the same rows in the same order: fills as they are made, and endings as they happen; valuings, late prices, what events change, interest, and each list of what a run found, by moment; the units held, by valuing and then by security in the run's order. The two benchmark replays pin the rows of four of them, in their order (§14.12). From these come a run's results: its equity curve and returns, positions, orders, fills and trades; a cost breakdown and exposures; the list of bars that cannot tell; the lineage log; diagnostics (§15, §16).

The engine's own files, beside the broker's (§13.12):

```text
development/dokimos/engine/
  clock.rs       the run's clock, which alone holds the bars the run fills on, its finer bars and the official prices it is valued at (§14.1)
  run.rs         the loop, the only part that moves the clock forward
  run.py         the run of a dataset that Python holds: what it hands the core, and the tables it gets back
  time_rule.rs   the time rule, checked on every fill apart from the code that finds fills (§14.10)
```

### 14.10 The checks every run makes

The checks inform and never stop a run: each finding is a row of a table the run gives, and on a sound engine each such table is empty (D3, §17).

- **Counts on every run**, which need no second run (D117): the account balances with the fills and events the run lists; nothing goes below what its account allows; every order ends once; no fill comes at a price its decision was shown, or that was known when its order reached the broker; no fill is written before its table says its price was known. A closing order counts as decided when its order was (§13.3), and a forced sale, which has no decision behind it, is left out of the count of fills at a price already shown (§14.4). (Not built yet: groundwork steps 0.1 and 3.)
- **The time rule, on every fill** (`engine/time_rule.rs`), apart from the code that finds fills. An order reaches the broker no sooner than it is decided; a closing order reaches it as its entry fills, and fills no sooner. Each fill's price is held too: a fill at a bar's first price is at that price, one at a level at a price its bar reached on the side its order waits on, one at the official close at that close. Each fill that breaks the rule is a row of `time_rule_broken`, with its order and why. The core also checks, on every fill, that no fill comes before the broker had its order. No fill is written before the moment its table states its price known. A fill at any price of a bar, its first, a level reached inside it or its last, needs an order the broker had by the bar's start; a fill at an official close, an order it had before that close was made. A closing order may fill later in the bar its lot was taken in, and at the official close its lot was bought at. A lot is taken as its trade is made, the bar's start for a first price and its end for any other, and that is when the broker has its closing orders: before the moment that trade's price is known.
- **The account, on every run** (`where_the_account_does_not_balance`, in `broker/account.py`), apart from the code that keeps the account. It rebuilds the cash at each valuing from the cash the run started with and every change it recorded: each fill's price and fee, each event's cash as it was paid, and the interest; and it rebuilds the units of each security from the fills and the events. Each valuing that differs by more than floating-point rounding can is a row of `account_does_not_balance`: each change can be off by a few parts in ten million billion of the largest sum in play, so the bound grows with the number of changes and that sum, never with a margin fixed in advance. Where a valuing shares its moment with other changes, the order of one instant tells them apart (§8.8): what comes before the valuing counts at it, and the last valuing, made as the run ends, counts everything of its moment. For it, the core records each change an event makes (`changes_by_events`), and says of each fill whether it came after the valuing of its instant, as a fill at a first price made at that very instant does: where in its bar a fill came (`in_its_bar`: `open`, `level`, `close` or `official close`) does not say it, since a first price known later than it was made is met before the valuing.

### 14.11 Nothing a run shows rests on what comes after it

Nothing a run shows, and no moment anything counts from, rests on what comes after it (D115). In the engine this is the principle of §8: it acts at each instant on what is known by then, waits for what is not, and works nothing out again (D117). The rules that hold it stand where they belong: when each price counts and what happens at one instant (§8); what the Context serves, and when (§10); when the broker checks, which price an order gets, cancels, lots and closing orders, and bars that cannot tell (§13); one clock for each run, the account and its events (§14).

It is held three ways. Each rule has a case worked out by hand and a test that fails on the code before the rule. Every part that must use nothing early is run on two worlds, two sets of data the same in everything known by a moment and different in what is not known by then, on which such a part does the same up to that moment (§17). And every run makes its counts (§14.10). A test that compares two histories alike in every bar that had started, known or not, cannot see a value used early inside such a bar, so two worlds take its place. Today's test of the rule, in `tests/dokimos/broker/test_account.py`, is of that kind: pairs of histories drawn by chance, each alike up to one of its decisions, every decision up to the parting shown the very same account, fills and orders.

Where the built engine does not hold the rule yet is §25's.

### 14.12 Tests, benchmarks and costs

The tests of the engine and the broker are in `development/tests/dokimos/broker/` and `engine/`, and call the core through one helper, `tests/dokimos/broker/replays.py`, which hands it each piece by name. They hold each rule of §13 and §14 to the last digit on bars made in the test, every row of the table of one bar (§13.7) under both rules among them; a run through the declaration of a hand-made dataset that is no market set; replays drawn by chance, each of which keeps the time rule, balances and holds no units or cash below nought; each model against its question's contract (§13.11); the time rule catching each way of breaking it; the clock handing out each part of a bar in the order of its slots and their deadlines (`engine/clock.rs`, in Rust); and the runs on the real set, each against plain Python reading the set's Parquet files, buy-and-hold SPY giving the total-return index (§10.12) on every day among them. The tests read one month of minute bars.

**The benchmarks.** Two replays on the real set are kept with the tests (`tests/dokimos/engine/test_benchmarks.py`): the daily replay, 131,500 brackets on 100 securities, every day of the set on the daily bars, and the minute replay, brackets on ten securities every half hour of May 2022 on the minute bars, each with orders at the market and at limits, with closing orders. Their results are pinned by fingerprint and their times printed (pytest `-s`), never failing a run on time; their times are measured against the performance budget (§21). A replay's fingerprint is a SHA-256 of its fills, its bars that could not tell, its account at each close and the ending of each of its orders, each written as CSV with its header. The pinned results are `fd0b3497182bb22b` for the daily replay and `62ae483520df96eb` for the minute replay; they move only if a result moves. On this PC, best of three, the daily replay takes 1.113 s and the minute replay 0.226 s. Times vary about 5% from run to run.

**What a run costs.** Five runs on the real set are timed on the product and on the product before groundwork step 0.1, one after the other (§25.6), in seconds, the best of three, on this PC:

| Run | The product before step 0.1 | The product |
|---|---|---|
| SPY held while its close is above its 200-day average, 1,316 decisions | 0.052 | 0.037 |
| SPY held while its last minute's close is above its 30-minute average, each minute of March 2021, 8,970 decisions | 0.247 | 0.144 |
| a thirtieth of the account in each of 30 securities, stated every fifth session, 264 decisions | 0.074 | 0.254 |
| the daily replay of the benchmarks | 1.142 | 1.080 |
| the minute replay of the benchmarks | 0.151 | 0.227 |

The third takes 3.4 times as long, and why is §26.10's: market orders for weights reads every lot of a security it closes from.

The runs below were measured on the engine before groundwork step 0.1, in thousandths of a second, on this PC, plugged in. They were not measured again on the engine on one clock, whose cost the five runs above hold:

| Run | Time |
|---|---|
| everything in SPY, 1,316 decisions made beforehand | 9.0; 9.4 with costs |
| the same, decided inside the run | 29 |
| the 200-day trend, reading 200 closes at each of its 1,316 decisions | 603 |
| the 609 securities held to the end | 656 |
| a limit a day through 2021 | 88 |
| the brackets of May 2022, on the daily bars; settled by the minutes; on the minute bars of a month already copied | 14; 14; 13 |
| one order on the minute bars of a month already copied | 4.5 |
| weights of a hundred stocks wanted every day of 2021 and 2022: 50,300 decisions, 49,785 fills | 170, or 0.17 s |

---

## 15. Backtests, sweeps and the backtest store

What a backtest holds, how a sweep declares many backtests at once, how DOKIMOS chooses settings from the past only, and where every run is kept. All of it is built in stage 5 (not built yet).

### 15.1 A backtest

**A backtest spec** holds everything needed to rerun the backtest and to compare it with any other, so that every backtest is self-contained and comparable (D36):
- the strategy, its version and the values of its settings, among them when its learner learns and over what window (§11);
- the data sources and datasets;
- the universe and the test period;
- capital, and the currency of the account (§14);
- the broker profile and every setting: costs, slippage, latency, penetration, fill probability, the rule for bars that cannot tell, whether fractions are traded (§13);
- when settings were chosen walk-forward: the rule, the training window and the re-choice frequency (§15.3);
- the seed;
- any AI outputs the run used, for exact replay (§18).

**A run** is a pure function of its spec, the data it reads and the code that runs it. Rerun on the same machine, with that data and that code unchanged, it gives identical results; across machines, results may differ in the last digits, which golden tests allow for (§17.6). Its id is the fingerprint of its spec, so runs can be cached and run in parallel. It records when it ran and the fingerprint of the rows of each file it read (§9.4); a run that read data changed after it ran is flagged. No code is recorded: results are compared, and a result made before the code changed stays as stored until its spec runs again (D119).

**A rerun overwrites the stored run** (D134), so the store keeps one record of each run, its latest. A restarted sweep skips the runs that same sweep already stored; a run of the same spec stored otherwise is run again, and overwrites it.

**The backtester** takes a set of specs or sweeps, runs each, computes the metrics, compares the results with each other and, optionally, with backtests already in the store, and saves everything (§6.1).

### 15.2 Sweeps

A sweep is a short declaration of ranges and combinations over any strategy parameter or environment setting, the test period and capital included (D37; §3 shows one). It expands into runs, shows its size and estimated compute before running, and lines the results up side by side. By default it reports the walk-forward result of choosing among its settings, beside the whole range (§15.3, §16).

**Settings of any kind.** A sweep varies a setting whatever it takes (§13.11): a number within its range and unit, a whole number, a text, one name among a few, a model of the broker, or a list of models. A list means "try each of these": one run for each value, and for each combination of values. A setting that takes a list of models says so in its declaration, so its list is read as one value.

**Search and selection.** A full grid is the default. Other search methods (random, Sobol, Bayesian, successive halving, evolutionary) are optional plugins. Selection rules (best, plateau centre, robust median, parameter ensemble) are plugins too; walk-forward choosing uses one of them (§15.3).

**The sweep format**, a definition file like any other (§21.7):

| Key | Holds |
|---|---|
| `sweep` | the sweep's name |
| `strategy` | the strategy |
| `vary` | settings with the values to try: the strategy's own, and environment settings such as slippage. DOKIMOS knows which are which |
| `ranges` | `declared`, to vary every other parameter over its declared range, or `defaults` |
| `fixed` | everything held constant: period, universe, capital, broker profile, the rule for bars that cannot tell |
| `choose` | how walk-forward choosing works: the rule, the training window and its minimum, how often to re-choose, down to every bar (defaults in §15.3); `none` draws only the range view |
| `search` | the search method (a full grid by default), budget, seed |
| `compare_with` | earlier backtests from the store to line up beside the results |

### 15.3 Walk-forward choosing

**Choosing is walk-forward by default** (D53). No result uses information from its own future:
- **in the data:** nothing is used before it was known. Ensured by the moment each value is known (§7), the time rule (§8), the Context, which hands out only what is known (§10), and the test on two worlds (§17.2);
- **in the system's choices:** whenever DOKIMOS chooses settings for you, it uses only the past. Ensured by walk-forward choosing.

**How it works.**
- Whenever DOKIMOS chooses for you (settings from a sweep, a variant), it chooses from the past only. A learner learns inside its own strategy, from rows known at its moment, so it too learns from the past only (§11).
- At each re-choice date, a declared rule picks using the training window before it, and the choice trades until the next re-choice date.
- The result is one real run in which the settings switch at each re-choice date, not a splice of separate runs, so a trade open at a switch is handled properly.
- A backtest whose settings are fixed in advance chooses nothing and needs no walk-forward.
- Environment settings are never chosen (§15.4).

**A sweep therefore reports:**
- the walk-forward result: what choosing by the rule would have earned on data it had not seen;
- the settings chosen over time;
- the range view: every setting declared before the sweep, over the whole period, showing how the range does as a whole and which settings do best overall and under which conditions (§16.2).

**The training window.** Until it is full, it grows from the start of the data (an expanding window), from the moment it holds a minimum; fewer than 6 months gives a ranking that is mostly noise. Once full, it rolls. So the walk-forward record starts after the minimum, not after a full window. The re-choice frequency can be anything down to every bar: yearly, monthly, weekly and daily are all ordinary values, and sweeping it shows whether choosing more often helps.

**The defaults**, a sensible start, always visible (D72):
- the training window: the previous 3 years, its length a setting (D132);
- its minimum: 6 months;
- re-chosen each January;
- the rule: plateau centre, the centre of the best-performing region.

The rule, the training window, its minimum and the re-choice frequency can be varied like any other setting. Every walk-forward result states the ones it used.

### 15.4 Environment settings

Environment settings are swept like strategy parameters: fees, spreads, slippage by order type, latency, penetration, fill probability, the rule for bars that cannot tell, data delays, capital, the test period. Results show as curves with break-even points ("the edge disappears above 13 bps of slippage"). They are shown per environment setting by default, as curves across settings and as range metrics within each setting; pooling across settings is available on request. Walk-forward never chooses an environment setting: your choices and the market's conditions are different questions (D54).

### 15.5 Periods

The test period is a spec field like any other: any period, any number of periods, any instruments or markets. Nothing is sealed: exploration comes first (D42). If you ever want a clean final test, two ways need no lock: keep a period aside by choice, as a strategy file's test period does (§11.5), or run the strategy on new data as it arrives (forward tracking, E1).

### 15.6 The backtest store

The backtest store keeps every run with its spec, results and metrics, and is queryable: all runs of a strategy, all runs sharing an environment, all runs of a sweep. Nothing is deleted, so the full record of what was tried is always there. Detailed logs are made again on demand by rerunning (§15.1).

**The analysis database** (D65). The store is a DuckDB file. DuckDB is a database engine that runs inside the program, with no server, and answers SQL, a standard language for asking questions of tables. Bulky parts sit in Parquet files beside it. It serves analysis and the GUI, never a strategy (§21.6).

| Table | Holds |
|---|---|
| definitions | every definition's fingerprint, kind and file |
| file identifiers | a copy of every dataset's `file_identifiers.parquet` (§9.4) |
| data read | one row per file a run read: the run, the dataset, the file and the fingerprint of its rows |
| sweeps | each sweep, its definition, when it ran |
| runs | one row per run: its id; links to its strategy, broker profile and the data it read; when it ran; its seed; every setting as a column |
| metrics | every metric of every run |
| equity curves, trades, recordings | per run, in Parquet files |

Finding the runs that read data changed since is one query: the fingerprints they read against the datasets' file identifiers today (§9.4).

**What each run keeps:**
- **always:** its settings, metrics, a daily equity curve and its trades;
- **on demand:** the full moment-by-moment recording (§16.6), made by rerunning that run with recording on.

A run reruns exactly while its data and the code are unchanged, so detail is one fast rerun away, and storage stays small even with millions of runs.

**Linking, grouping, pooling and merging are queries.** Every setting is a column and every run links to exactly what it used. So grouping by slippage, pooling across strategies, or comparing two sweeps is one query each. A filter in the GUI becomes a query.

**Where it lives.** The database and its Parquet files are in `archive/backtests/`, not in git (§22). They are outputs, rebuilt from definitions, data and code if ever needed.

---

## 16. Comparisons, metrics and the viewer

How backtests are compared, the numbers that describe them, and how results are shown: the viewer, the GUI it grows into, and the recording every run gives. Comparisons, metrics, regimes and the recording are built in stage 5, the GUI later (E15); none of it is built yet.

### 16.1 Comparisons

**Comparability** (D38). Two backtests are compared on whatever differs between their specs: if they differ only in slippage, the comparison is about slippage. The comparison lists every field that differs, and when several differ it says the comparison mixes their effects. Paired statistics, such as a difference in Sharpe ratio with its band, use the period the backtests share.

**Comparisons supported:**
- the same strategy in different environments: broker settings, capital, data, test period;
- variations of one strategy: parameter values, variants, execution policies (§12);
- different strategies in the same environment;
- any two backtests;
- aggregates of backtests that share an environment, for example the average over strategies in one scenario;
- sweeps.

### 16.2 Metrics

Range metrics, uncertainty bands, baselines and Monte Carlo are information, never a verdict: fair comparisons without gates (D1, D39).

**Range metrics**, across a sweep's settings within each environment setting: the median, the worst 10%, the percentage of the range beating the benchmark, and smoothness (how much results change between neighbouring values; sharp peaks are fragile). They summarise the range view (§15.3), which also shows which settings do best overall and under which conditions: by regime, by period and by environment setting. They compare across strategies like any other metric.

**Uncertainty bands** on every metric and every difference between backtests, from a stationary block bootstrap. For scale: with 20 years of daily data a Sharpe ratio is known to about ±0.2 (one standard error); two strategies whose returns correlate around 0.7 need Sharpe ratios roughly 0.35 apart before the data separates them; a strategy that trades a few times a year has per-trade statistics resting on a few dozen trades.

**Baselines**, shown beside every strategy:
- its benchmark;
- the benchmark scaled to the strategy's volatility (risk-matched);
- the naive version of the same idea: the simplest form of the mechanism, for example one moving-average crossover for a trend system, equal weights for an optimiser, a linear model for a neural network;
- cash.

**The metrics:**

| Group | Metrics |
|---|---|
| Return | total return, CAGR, annual and monthly returns, excess over cash, excess over the benchmark |
| Risk | volatility, downside deviation, maximum drawdown, drawdown duration, time under water, historical VaR and CVaR, skewness, kurtosis, worst day, month and year |
| Risk-adjusted | Sharpe, Sortino, Calmar, Omega, information ratio |
| Trades | count, hit rate, average win and loss, payoff ratio, profit factor, expectancy, holding-period distribution, maximum adverse and favourable excursion |
| Activity | exposure, gross and net leverage, turnover, cost drag, cost breakdown by part |
| Execution | fill rate of limit orders, slippage paid, the count of bars that could not tell (§13) |
| Against the benchmark | alpha, beta, correlation, up and down capture, tracking error |
| Between backtests | return correlation; differences with their bands |
| Investor experience | outcome by start date; rolling 1, 3 and 5-year returns; time to recover from the worst drawdown |
| Monte Carlo | distributions of CAGR, Sharpe, maximum drawdown and longest drawdown from a stationary bootstrap of daily P&L; fan charts |
| Forecasts | out-of-sample R², information coefficient and rank IC, hit rate of the sign, calibration (Mincer and Zarnowitz) |
| Ranges | the range metrics above |
| Factors (later: E12) | loadings and alpha against the Fama-French five factors plus momentum |

**Custom metrics** are registered once and computed for every backtest, old ones included, so metrics stay comparable across all strategies (D40): from stored results where they suffice, otherwise by rerunning from the spec. Statistical tests of any kind can be added the same way, as metrics.

### 16.3 Regimes

Labels drawn with hindsight slice results in reports and the viewer: bull and bear markets by the 20% rule, the benchmark above or below its 200-day average, volatility terciles, monetary policy, recessions, inflation above or below 3%, and named episodes (the dot-com bust, the 2008 crisis, the 2011 euro crisis, China and oil in 2015-16, late 2018, the 2020 crash, the 2022 stock and bond bear, and the recovery after each). Labels computed only from past data can also be strategy inputs, as features (§11): "only trade when SPY is above its 200-day average".

### 16.4 The viewer

The viewer reads the stores and presents results, comparisons, graphs and aggregates; it never writes (D41). You choose what to show alongside a backtest: other backtests, aggregates, baselines, regime slices. Sweeps show their walk-forward result and their whole range by default. The first working version produces summary cards and reports (§19); an interactive viewer follows as part of the GUI (§16.5). The recording it needs is designed now (§16.6); its technology is chosen when it is built.

### 16.5 The GUI

The GUI is built later (E15), over the analysis database (§15) and the recordings (§16.6). It would contain:
- a library of strategies, sweeps and datasets;
- a launcher, with forms built from the JSON Schemas (§21);
- a live monitor;
- a results explorer;
- a single-run deep dive;
- a replay screen.

Its technology is chosen when it is built. The options:
- a Python dashboard framework (Streamlit, Panel): quickest, least custom;
- a local web app with a TypeScript front end, running in your browser;
- the same web front end packaged as a Windows app with Tauri, whose Rust back end can call the core directly. This is the early lean;
- a native toolkit (Qt, or egui).

**The visuals.** Each shows something the reports (§19) do not, and beats the simpler chart that could replace it. Rank is its value across all screens, best first; an addition to a visual shares its rank. Within E15, visuals are built in rank order, each when a strategy needs it (§26), and any part that uses noise runs waits for E22. Each is a view, added like any other (§20). What they show is information, never a verdict (D1).

#### On every screen

- **Colour.** Amber for loss and cyan for gain, on near-black. One perceptually even colour map, such as `viridis` or `magma`, for scales that run one way.
- **Focus.** One lit element over faint context: everything stays dim except what is being asked about.
- **Crowds.** Crowded regions are drawn as colour and thin regions as single dots, so outliers stay visible at large run counts.
- **Environment.** Visuals of a range stay within one environment setting, with a switch between settings; pooling is on request (D54).
- **Regimes.** Named episodes (§16.3) sit as faint bands behind every time chart, so a drawdown reads against what the market was doing.
- **Trace stamp.** Every chart carries its run or sweep id, period, broker, rule, datasets read and what its numbers include, in small print, so it can be traced to its record.
- **Tiles.** A large number beside its tiny bootstrap distribution, with baselines as ticks and a one-line meaning below (§4: plain language out), so the number cannot be read apart from its uncertainty. A planned figure sits under a realised one where both exist, such as payoff 1:2.00 planned and 1:1.82 achieved (illustrative), which shows what execution costs a bracket.
- **Links.** Selecting part of a chart lists those settings in a table underneath, as one query (§15). A cell in a coverage timeline or stripes chart opens the layered trade chart for that period.
- **Switches.** Charts recolour by outcome, variant or regime, and redraw without costs.
- **Sums.** Every breakdown prints its sum beside it, so nothing goes missing unnoticed.

#### Library: strategies

The strategy ledger as a list on the left, the chosen strategy's detail on the right, headed by its annotated note (see Launcher). The idea map (see Results explorer) also draws the whole store here: "a map of how ideas behave" (§1), drawn literally.

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 15 | Strategy ledger | One row per strategy in a fixed layout: the idea in a few words; range median Sharpe and the percentage beating the risk-matched benchmark; a strip of regime episodes, coloured by return against the benchmark; a strip of the stress tests; a small stacked bar of cost drag by part; the noise percentile and effective bets; a mark for any failed check | The research success criterion (§2) on one page. Reading down a regime column shows which ideas fail together; reading across shows one idea's whole character | The metrics tables and the stress set. Every row uses the same period and environment, stated in the header. Regime cells a strategy never lived through stay blank. Every cell in a strip has one fixed meaning. Below about ten strategies, a plain table of numbers is enough |
| 15 | Base-rate row | Counts above the ledger: ideas tried, ideas beating the risk-matched benchmark out of sample, and ideas that still do at 10 bps of slippage, each beside the same count for the strategies' noise runs | Roughly how many would pass by chance | Noise runs. A description read afterwards, not a sieve: nothing is blocked (D1) |
| 15 | Yearly league table | Years across, strategies ranked within each year, one colour per strategy, with the benchmark and cash included | Whether any idea stays near the top, or leadership rotates | Yearly returns, from the stored equity curves |
| 16 | Assumption matrix | Strategies down, fixed stress tests across. Each cell is the change in Sharpe from the default; cells inside the uncertainty band are muted. For one strategy, the rows can be metrics instead | Which assumption each idea rests on, for every idea in one view (§2) | The stress set. One setting moves at a time, so it misses interactions; the realism waterfall shows the combined effect. For one strategy and one metric, a tornado chart is better |
| 25 | Research tree | Every strategy version as a node, linked by lineage (§12), with your notes as roots. Brightness shows one fixed range metric in one fixed environment; a lit path traces the line of descent to the chosen strategy | How a result was reached: how many attempts, which branches died, where the effort went. With no trial penalties (D1), this is how you see how hard you searched | Lineage links and metrics. Merges have several parents, so it is really a graph. Below a few dozen strategies, the store listing is enough |

#### Library: datasets

Each dataset's page also lists the runs that read data changed since, as one query (§15.6).

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 6 | Known-at map | One dataset on two time axes: when something happened (`end`) across, when it became known (`known_at`) up. A horizontal line at `now` splits what a strategy sees, below it, from what it cannot | The information model in one chart, and a check by eye of a new dataset's `known_at` rule. Height above the diagonal is the publication lag; vertical stacks are revisions (§7); a horizontal streak is a bulk release or a snapshot source's first collection; a band that changes height is a delay that changed. A dot below the diagonal is a leak | `end` and `known_at` on every record (§7), in hexagonal bins for large datasets. One field per chart, since a bar's open and close are known at different times. Predictions and scheduled events sit below the diagonal legitimately. When lags run from minutes to months, plot the lag itself on a log axis |
| 6 | Coverage timeline | One row per instrument or series, with a bar across the time its data exists, coloured by doubts (§7.3): month cells for 25-year histories, day cells for short intraday data | When a universe really starts, since a backtest from 2000 may hold few funds until later listings arrive, and where gaps and flags fall | The datasets. It backs the check before a run that the declared data exists (§17) |
| 6 | Vintage fan | One macro series with every vintage as a faint line, the first release in bold and the latest on top | How far history moved after the fact, and what a chart of today's figures hides | The all-revisions view (§7) |
| 7 | Knowability map | Stop distance across, target distance up. Each cell is the part of brackets the bars cannot settle, because both levels were reached in the same bar. One panel per instrument and resolution, such as daily and hourly | Which questions the data can answer, before any run: the boundary of the bars that cannot tell (§13). Comparing resolutions shows what finer data would buy (E9). On a bracket sweep's surface, it can hatch the cells that rest on the cautious rule | Bars only, with an entry tried at every bar. That is a stand-in: real entries often cluster after sharp moves, when bars are wider, so the true figure can be higher. A strategy's own entries give the exact figure after a run |
| 14 | Instrument map | The idea map's method on instruments: each a point placed by how its returns correlate with the others, linked to its nearest neighbours by a minimum spanning tree (Mantegna 1999) and coloured by asset class. A slider moves through the years | How many real bets a universe holds, as effective bets. Near-duplicate funds, and funds far from their label. Diversification failing, as clusters collapse together in a crash (the 2008 and 2022 contrast, §5). Candidates for pairs trading (§20) | Bars and the total-return index (§7). Use returns over the market, or everything sorts by beta; several years of data, since one year across 300 funds is mostly noise; weekly returns for funds holding foreign shares. Clusters computed from the past can later feed a grouping (§20), as a feature with its own known time; clustering over the whole history is look-ahead. Below about 30 instruments, a clustered correlation heatmap is the better view |

#### Library: parts

A vocabulary page lists every registered feature, trigger and event kind, grouped by family, each with a plain definition and its count. It is generated from the registry of parts, and each entry opens its concept card.

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 12 | Concept card | One short page per new feature, trigger or term: the definition in plain language; a real example on price, stepped bar by bar, with its parts labelled and the bar where it becomes known marked; the exact rule in one line for both directions, then the few lines of code; how often it occurs in the data; how many of your own hand-picked examples it finds, such as "12 of 12" | Whether Claude's version of a term matches yours, before any backtest rests on it. "Dropped hard" can be coded many ways, and a wrong definition passes every automatic check | The part's code and outputs, plus dates you supply, kept with the part as tests. Also show a random sample of what it finds, since finding your examples does not rule out false alarms. Its statistics describe the term, not an edge. A swing high sits at its peak but is confirmed bars later, so mark when a term is known, not only where it is drawn. Your answer comes in chat, since the viewer never writes; a card's status is a note, not a gate (D1) |
| 12 | Event profile | On the concept card: the average path after each occurrence, with its band, beside the same path from random dates | A standard event study: whether anything follows the event before a strategy, broker or cost enters | Features and outcomes around each event (`event_window`); no runs |
| 13 | Signal ladder | On the concept card, for continuous signals: signal deciles down, forward horizons such as 1, 5, 20 and 60 days across. Each cell is the mean forward return | Whether the signal really orders outcomes or is a tail effect, and which horizon it lives at, so which holding period fits and how fast it fades. An information coefficient (§16.2) gives one number per horizon and hides this | A feature and an outcome (§11); no broker and no runs. Overlapping horizons make samples dependent, so bands must allow for that. A dozen sector funds cannot fill ten deciles: use terciles, or rank each fund against its own history |

#### Launcher

The form is headed by the annotated note: your original note with each ambiguous phrase marked and tied to the parameter it became (§3). Beside the sweep's size and compute (§15) it shows the coverage timeline of the declared data and, for brackets, the knowability map.

#### Live monitor

A unit field: one cell per run, arranged by setting and coloured by its result, so the surface fills in as runs finish (§16.6). The fan can fill in the same way, one curve at a time. A status line gives runs done, time left and failures. It suits long intraday sweeps; daily sweeps may finish too fast to watch.

#### Results explorer

Opens on a sweep, or on any runs you choose, with the walk-forward result and the whole range by default (§16.4). Three tiles add what the card lacks: effective bets, from the correlation eigenvalues (`(Σλ)² / Σλ²`), such as "1,240 runs, about 14 independent bets"; the noise percentile, such as "beats 96% of noise runs"; and what choosing added, the walk-forward result minus the range's median over the same period (examples illustrative). A choice strip gives the settings chosen over time (§15) their plain form: one row per parameter, one column per re-choice year, coloured by the chosen value.

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 1 | Idea map | Every run or strategy as a point, placed by PCA or classical MDS on the correlations of daily returns over a shared period (§16.2), so nearby points are the same bet. Colour shows Sharpe; the benchmark, the risk-matched benchmark, cash and noise runs are fixed markers; callouts name what defines each island. The walk-forward path is a line through each year's chosen setting. A switch colours points by declared kind, such as trend or mean reversion | A tight cloud: the parameters barely change the bet. Separate islands: truly different bets. Distance from the benchmark: how much of the idea is just the market. A path that stays on one island changed parameter values, not the bet. A strategy on another kind's island is mislabelled, or more interesting than it sounds | Daily equity curves. Print the variance explained, since a 2D projection loses information. No UMAP or t-SNE, which can invent clusters and distort distances. Mark strategies that rarely trade, whose correlations rest on few days. A clustered correlation heatmap stays useful as a check, up to about 50 series |
| 2 | Noise and range fan | The walk-forward equity curve as one bright line over a faint density of other curves: the sweep's settings in one tone, noise runs in another. All start together at the start of the walk-forward record, on a log scale | Inside the noise fan, the result cannot be told from luck for that trading pattern. Leaving it shows when the edge appeared: one good year differs from a steady climb. It also shows where the chosen path sits in the range over time, and families of settings splitting apart after a crisis | Daily equity curves, drawn as a histogram per day for thousands of curves; a median with a 10 to 90% band is the fallback for noise runs. The top edge of the sweep's cloud is hindsight, so sitting below it is expected. The curves are heavily correlated, so the cloud's width is not a confidence interval. Noise runs test only against random signals with the same trading pattern. Monte Carlo fan charts (§16.2) answer a different question: how the strategy's own P&L might have varied |
| 3 | Pinned fan | Every setting's equity curve rebased to 1 at one re-choice date, on a log scale: the training window to the left, what followed to the right. Colour is rank in the training window; the chosen setting is the one bright line. A slider moves the pin through every re-choice date | Whether past winners kept winning. Colours stay in order on the right: rank persists, so choosing from the past can work. Colours mix at once: the training ranking meant nothing. The chosen line sinks into the pack: the choice was luck | Daily equity curves and the walk-forward dates (§15). Use returns over the benchmark, so a market move after the date does not lift everything together. The left side is ordered by construction, so all the information is on the right. Above a few hundred curves, draw a density with the chosen line on top. Keep it a description: rejecting settings on what happens after the pin stops that period being out of sample |
| 4 | Realism waterfall | Bars from the most flattering version of a result, adding realism a layer at a time, each step a real run: best setting in hindsight with no costs → fees → spread → slippage → limit-fill realism (penetration, fill probability) → the cautious rule for bars that cannot tell → walk-forward choosing, ending at the card's headline Sharpe. For revised data it starts one step earlier, from today's revised figures | Where the edge goes, and whether it dies from one assumption or many: "which depend on optimistic assumptions" (§1) in one picture. The last step is how much of the result was hindsight; the data step is the size of the look-ahead avoided | The realism ladder, all on the walk-forward period, so the last bar matches the card. Step sizes depend on the order, because effects interact: fix one order, print it, and use it everywhere. Show the band on each step |
| 5 | Period triangle | Start year across, end year up. Each cell is the annual return over the benchmark for that exact start and end. Every possible test period appears once | Whether a result depends on when you started: mostly one colour means it holds in most periods, and a patch sharing one start or end means one episode carries it. Rolling 1, 3 and 5-year returns are its diagonals | Daily equity curves. Mute cells under about three years, or inside their band. Cells overlap heavily, so a large patch is not many independent results |
| 8 | Parameter corner plot | A triangular grid of heatmaps, one per pair of a variant's numeric parameters, with a one-parameter curve on the diagonal. A crosshair sits on one setting and every heatmap cuts through that point; a switch shows each panel's median over the other parameters. Walk-forward choices are marks on each panel. Each curve on the diagonal marks the single best value, the plateau and its centre, and a date slider shows whether the plateau stays over the years or wanders; variants with no order, such as entry rules, are bars | Whether a plateau holds in every direction: a setting can look safe in two parameters and sit on a ridge in a third. Which parameters trade off (diagonal stripes) and which do nothing (flat panels). The region the plateau-centre rule picks (§15), past two parameters | The runs and metrics tables, one grouped query per panel (§15). One plot per variant, since parameters are conditional on it. Medians can hide a sharp ridge. Past about five parameters, keep the ones that explain the most. For two parameters, one heatmap is enough |
| 9 | Range curve | All of a sweep's settings sorted worst to best: percentile of settings across, the metric up. A band from resampling days jointly across settings (stationary block bootstrap), graded from strong at the core to faint at the edges. Noise runs form a second sorted curve; the benchmark is a horizontal line. One curve per slippage setting, or per strategy, compares whole ranges | Every range metric is a point on it: the median at 50, the worst 10% at 10, the percentage beating the benchmark where it crosses. Flat: the parameters hardly matter. A hockey stick: only a small tail does well. Above the noise curve everywhere: the whole range has an edge. Above it only at the top: the best settings look like the luckiest of many tries | Metrics per run; daily returns for the band, with about 200 resamples. Sorting flatters the right tail, because the top is picked from the same data it is judged on; the noise curve is the correction. The band belongs to the curve at each percentile, not to any single setting |
| 9 | What limits the range | One bar per plain criterion you set, showing the part of settings that fall short: too few trades, drawdown deeper than the benchmark's, negative after costs, losing out of sample | Whether a weak range has a sample problem, a risk problem or a cost problem | Metrics per run. Each criterion counts separately, so the bars do not add up. Nothing is dropped (D1) |
| 17 | Rank persistence grid | A 10×10 grid: rows are a setting's rank decile in the training window, columns its decile in the period that followed, pooled over all re-choice dates, with the average rank correlation beside it. A slope chart with one line per setting is the interactive form | Whether the past ranking of settings says anything about the future, which the walk-forward headline depends on. A bright diagonal: ranks persist. A flat grid: a chosen setting is about as good as a random one | Yearly returns per run. Settings are heavily correlated, so the real sample is far below the run count: use noise runs or a shuffle as the reference. Close ranks within one variant are mostly noise, so also check the ranking between variants |
| 20 | Comparison sheet | What `dokimos compare` answers, in three parts: every spec field that differs (§16.1); a forest plot, one row per metric, showing the difference and its band around a zero line; paired panels on shared scales for what cannot be overlaid, such as monthly heatmaps, parameter surfaces and drawdown distributions. Equity curves are overlaid. The evidence clock adds the running difference over time, with its band narrowing as data accumulates | What changed, and which differences are real: a band crossing zero is noise (§2). The clock shows when the data separated two backtests, whether that came from one period, and roughly how long a forward test (E1) would need | Metrics and paired bands. Paired statistics use the shared period, so state it. Rows have different units: show each difference in units of its own standard error, or give each row its own scale |
| 21 | Edge map | Win rate across, payoff ratio up, with a break-even curve (payoff = (1 − win rate) / win rate) and nested curves of equal expectancy. Each point is a setting or strategy, net of costs, sized by its trade count | Distance above the curve is the edge. A bracket sweep that only slides along the curves changed the trade's shape, not its edge. Noise runs should sit just under the curve, by the amount costs take. A high win rate below the curve stands out at once | Stored trades (§16.2). It suits strategies with distinct trades, not target-weight portfolios. Few trades make a point unreliable, so add bands |
| 23 | Sweep tree | An icicle chart of a sweep's settings: each level one decision, each leaf a group of runs. Width is how many runs sit under a branch; brightness is their median Sharpe. A lit path marks the settings walk-forward chose most often | Sweeps are trees, not grids: a variant's parameters exist only when that variant is chosen (§12). A bright limb is a plateau; one bright twig on a dim limb is a fragile peak; the level where brightness separates is the decision that matters. A shallow regression tree finds these groups, which gives the card's "Best overall" line (§3) a method | The runs and metrics tables (§15); `scikit-learn`. It describes the whole period with hindsight, so label it a description, not a choice. Regression trees shift with small changes in the data: limit them to 3 or 4 levels, with a minimum leaf size. For a few variants, a sorted table is clearer |
| 24 | Range ridgeline | One ridge per year or regime: the spread across settings of that period's return over the benchmark, split by colour per variant, with noise runs in grey | Which settings do best under which conditions (§16.2): whether the whole range worked in a period or only part of it. Two humps: the variants diverged. A ridge that shifts as a block: the market moved it, not the parameters | Yearly returns per run, one query over the stored equity curves. Use return, not yearly Sharpe, which is mostly noise over one year. Settings are heavily correlated, so ridge width is not statistical uncertainty. Below about 100 runs, draw dots instead of a density |
| 24 | Setting stripes | A heatmap with one row per setting, grouped by variant and sorted within it, and one column per year, coloured by return over the benchmark | Which setting did well when, which the ridgeline loses. A vertical band is a year every setting shared; a horizontal band is a setting that stays good; blocks are variants taking turns | As the ridgeline |

#### Single-run deep dive

Opens from any point or row that stands for one run. Picking a trade on the equity curve wires callouts to side panels: what the strategy knew, its orders, and why the fill happened. Under the curve sits a tick strip, one tick per trade with the bars that could not tell marked; with many instruments it becomes a holdings timeline, one row per instrument and one dash per holding period. A switch plots equity against trade count instead of date, which removes the long flat periods of strategies that rarely trade. How positions were closed is a table of count, mean and total P&L. Failed checks are listed with their reasons (§17).

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 10 | Payoff smile | A scatter of the strategy's monthly returns against the benchmark's, with a smooth curve through the points | Its shape against the market, which Sharpe hides. A smile: gains in big up and big down months, as trend following often shows. A frown: steady gains that turn into losses in crashes, as mean reversion and selling volatility often show. A straight line: mostly the market, whatever its slope | Monthly returns. The left edge rests on a few crash months, so label them as points, such as 2008-10 and 2020-03, and do not trust the fitted curve there |
| 11 | Layered trade chart | Price bars for one instrument and period, with switchable layers: signals, orders, fills, closing orders (a position's stop-loss and take-profit), the bars that could not tell, trades not taken, and news or macro releases at their `known_at`. Clicking any mark opens its record: the decision, its inputs with their `known_at`, the fill rule that applied, and the costs. Arrow keys step from trade to trade. Two layers only DOKIMOS can draw: ghost closing fills on a bar that could not tell, both branches side by side (§13), and ghost trades for setups not taken | Whether the strategy does what your note meant. The automatic checks catch look-ahead and accounting errors, but not a rule that runs correctly and means the wrong thing | Bars, stored trades and the recording. Ghost trades come from the condition-removal runs. Layers come from the registry of parts, so a new feature or event kind adds a layer with no chart code (§20). Draw raw prices, or fills will not line up with the bars (§7). Start decluttered: all layers at once are a mess |
| 11 | Trade chain lines | One plain line per trade: the conditions that fired in order, with their values, then the entry, the closing trade and the result, such as `2024-03-12 SPY long: rsi2 7.3 < 10 → fill 512.40 at open → close above sma5 → sold 518.10, +1.1%` (illustrative) | The inspector's text form: it diffs in git, reads in Obsidian, and Claude can read it directly | The lineage log of the run (§14.9) |
| 18 | Refusal book | One row per condition in the entry rule, such as the yield-curve filter inside `all_of` (§12): how many trades it refused, and what the refused trades earned minus what the kept trades earned, with its band around a zero line | Whether each filter earns its place. Refused trades do worse: it works. About the same: it only shrinks the sample. Better: it is throwing away the edge. Comparing Sharpe with and without a filter cannot say this, since a filter can change Sharpe just by holding less often | The condition-removal runs: the trades found only in that run are the ones refused. Removing a condition changes capital and later trades, so the two lists are not a clean subset. Conditions overlap, so the rows do not add up. Few refused trades mean wide bands |
| 19 | Filled versus missed | Two average price paths after a limit order is placed, with bands: orders that filled, and orders that did not | Whether limit orders fill the bad trades and miss the good ones (§13). If filled orders keep falling and missed ones bounce, "every touch fills" is flattering the strategy | Orders from the recording, paths from bars. On daily bars the touch and what followed fall in one bar, so the picture is coarse; finer data shows it far better (E9) |
| 22 | Knock-out curve | The result as the best trades or days are removed one by one: number removed across, total return or Sharpe up. The benchmark and noise runs get the same curve | Concentration: a strategy that falls below its benchmark after losing five trades rests on those five, however good its headline looks | Stored trades or daily returns. It is a stress, not a forecast, and every curve falls, so read it only against the reference curves |
| 26 | Knowability gap band | The worst-case and best-case equity curves with the area between them shaded, and a thin strip below showing the gap over time. Sampled histories draw about 50 runs of the `probability` rule (§13) as faint lines inside the band | When the bars that could not tell came. A gap that builds up in 2008 and 2020 means the result is least certain on the bars that matter most. With many such bars both extremes are unlikely, so the sampled lines show where results cluster | The runs that branch at each bar that cannot tell give both curves: later work (§26). An uncalibrated 50/50 rule is a placeholder until E20 |

#### Replay

The layered trade chart over an event scrubber: ticks for decisions, dots for fills, a playhead, and nothing drawn after the playhead, so the screen cannot show the future (§16.6). Slower information appears only once known (§8), and the known-at map's `now` line moves with the playhead. An indented trace shows why each fill happened.

#### With later items

Forward tracking (E1) adds daily study pages: one auto-written page per day with event counts and each decision's chain, listed by date. An AI overseer (E17) adds an overseer panel: a ticker of what the AI is doing, its spending against a budget, a morning digest of what came in, and a queue of items waiting for your answer, each with its evidence in one plain sentence.

#### Runs the visuals need

Most visuals read what every run already keeps (§15). These need runs of their own. They are ordinary runs in the store, started from the launcher or the command line; the viewer only reads them (§16.4). The same goes for a run's full recording, which a rerun makes on demand (§15).

| Runs | How many | What they are | For |
|---|---|---|---|
| Noise runs (E22) | a set per strategy or sweep | the strategy with its signals replaced by random ones that keep its trading pattern | every visual that draws them; the noise percentile; the base-rate row |
| Realism ladder | about 7 per strategy | one fixed order of environment settings | realism waterfall |
| Stress set | about a dozen per strategy | slippage +5 bps, a latency (its size is to be set, §13), penetration on, fill probability on, double fees, capital 5,000, a later start date, settings moved ±20%, a sibling instrument such as QQQ; defined once in a config, with the same sizes for every strategy | assumption matrix, strategy ledger |
| Condition removals | about 1 per entry condition | the strategy with that condition removed | refusal book, ghost trades |
| Sampled histories | about 50 per run shown | a rule by probability, once it is built (E20), over different seeds | knowability gap band |

Two visuals need a small addition to the strategy store: the annotated note needs the phrase each parameter came from, kept with its origin (§12), and the idea map's declared kind needs a kind on each strategy.

#### Not used

| Form | Why | Use instead |
|---|---|---|
| 3D rings, wireframes and morphing surfaces | they hide themselves, have no readable scale, and add nothing to seeing change across a setting | heatmaps with contour lines; small multiples or a slider across slippage or regime |
| Vector fields and polar plots | on a parameter grid a vector field is only the surface's gradient; polar plots fit only cyclical data, and angles compare badly | contour lines and the smoothness metric (§16.2); bars by month or weekday |
| Live-operations tiles, pipeline steppers, growth counters | they answer "what is running now", but runs finish in seconds and the question is what you learned | the live monitor's status line |
| Pass-or-fail funnels, single match scores, approve buttons | gates and verdicts, which D1 rules out; a match score hides which part differs; the viewer never writes | the base-rate row; the comparison sheet's forest plot |
| Ring gauges, verification cell grids | a lot of space for one number; a wall of passes hides the one failure | the number; a list of only what failed, with the reason (§17) |
| Rainbow colour bands | they invent steps the data does not have, and are hard on colour-blind readers | one perceptually even colour map |
| Decoration: starfields, spheres, animated hubs, mascots, agent offices, anatomical metaphors, unlabelled glyphs, radial layouts, organic curves, star maps with arbitrary positions | the shape encodes nothing | a plain table, list or map where distance means something |

### 16.6 The recording

The one part of the GUI built in the floor, because the core produces it: one stream of events for every run, in one format (D66).

The events:
- decisions that change something;
- orders, fills and cancellations;
- position and cash changes;
- corporate actions;
- bars that cannot tell;
- periodic equity.

The same stream feeds three things:
- **Live views:** events go to the screen while a run is going. For a sweep you watch progress and results filling in as runs finish; a single fast run is over in seconds.
- **Saved records:** the events are written to Parquet.
- **Replay:** you scrub through a finished run at your own pace. At any moment it shows exactly what the strategy could see, its signals, its decision, the orders, and why each fill happened. The moment each value became known lets this be made again exactly while the run's data and the code are unchanged.

---

## 17. Checks and self-tests

How DOKIMOS protects results from errors in its code and its data: the checks that run on their own, the test on two worlds, what holds written code to what it is handed, the self-tests that prove the platform, the checks against published results, and how each part of the code is tested.

### 17.1 The checks

The checks protect results from code and data errors. They run on their own and report what they find; they never restrict what you run: realism without gatekeeping (D3). A failed check is shown on the run with its reason, and you decide. A check sets no pass mark in advance. The tests of the code are another thing: they pass or fail, and every one passes at the end of each step of the build (§17.6).

| Check | What it does | Runs |
|---|---|---|
| The time rule | the rule of §8.6, counted on every fill: no fill at a price that was known when its order reached the broker, or that its decision was shown; no fill written before its table says its price was known (§14.10) | every run; never relaxed |
| The account | it balances with the fills and events the run lists; nothing goes below what it allows; value changes only through prices, income and costs; each order ends once (§14.10) | every run, and in cases drawn by chance |
| Two worlds | a part that must use nothing early gives the same values and decisions on two worlds up to the moment they part (§17.2) | when a part is registered or changed |
| Written code | it uses only what it is handed; each written part is reviewed for that before it is used (§17.3) | before a written part is used |
| The broker's models | each model is asked its question's contract (§13.11); each order type and profile is run against cases worked out by hand, every row of the table of bars that cannot tell included | when the broker changes |
| Bars that cannot tell | counted and listed (§13.8) | every run |
| The data | the checks of each build, which report and never stop it (§9.6) | each build |
| Before a strategy runs | the strategy runner's check of the whole file (§12); the generated tests of its new parts; a dry run on synthetic data (§9); the declared data exists over the requested periods (built when a strategy first needs it, §25) | before a strategy's first run, and after changes |
| Self-tests | the suite of §17.4, with the checks against published results (§17.5) | run by hand: a quick subset while writing code, all of it before a stage is called done |

### 17.2 Two worlds

Two worlds are two sets of data that are the same in everything known by a moment, and differ in what is not known by then. A part that uses nothing early gives the very same values and decisions on both, up to that moment. The source of synthetic data writes them (§9; not built yet: groundwork step 4); the second world's later data may also be removed, or shuffled.

- **What it is put to:** every part that must use nothing early: each feature builder, rule that decides, execution policy and learner, a strategy as a whole, walk-forward choosing (§15.3), and the engine.
- **How:** the moment the two worlds part is drawn many times, 20 by default, the start and the end of the data among them. A part that is costly to run is tested on a sample of subjects and dates. The test looks at the numbers a feature builder gives, and not only at what the strategy then answers.
- **What it needs:** nothing to compare with, no second engine and no reference. The part is set against itself.
- **What it sees:** a value used before it is known, and only that. An order filled at a price its decision was shown is not seen by it: that price was known, and the trade was only impossible. The count on every fill sees that one (§17.1).
- **Why two worlds,** and not two sets of data alike in every bar that had started: such a pair keeps whole every bar that had started, known or not, so it cannot see anything used early inside one.

### 17.3 What holds written code

A written part (a feature builder, a rule that decides, an execution policy: §12) is handed only the rows known at its moment, as copies, by the strategy runner; it never holds the Context, a file or the clock (§10.2). So a mistake cannot read the future, which is the common case. Two things are left that nothing in the product stops and the test on two worlds does not see:
- **code that opens a data file by itself:** Python lets any code open any file;
- **dates written in from memory:** they read no data at all, so no program can stop them. What holds them is in §18.

For the first (D125):
- **No check reads the code.** It would not be robust, and DOKIMOS keeps no static check of code (§21.8).
- **Written code uses only what it is handed:** it opens no file and reads no data by itself. This is an instruction to whoever writes it, a person or an AI (working rule 4, §19).
- **A review of every written part** before it is used, for that one thing.
- **A process of its own:** from stage 7, written code runs in a process that can open nothing.

### 17.4 Self-tests

Self-tests prove the platform itself. Each stage builds the self-tests of the parts it delivers, and stage 6 makes them one suite, run by hand (§25).

| Self-test | Pass |
|---|---|
| The oracle: a strategy that trades on the next day's return, holding the fund on each day its close rises, could it read that close | it is never handed the next day: the Context hands out only what is known (§10). A version hidden inside a feature builder gets nothing either, since a feature builder is handed only the rows known at its moment |
| Look-ahead planted in a feature builder or a learner: a negative shift; a centred window; a full-sample z-score and min-max scaling; weekly bars labelled at the start of the week; an outcome read before its horizon ended; a scaler fitted on the full sample inside a learner | each gets nothing from the future, since it is handed only the rows known at its moment; the test on two worlds finds its values the same |
| Look-ahead planted in the data: a price filter on back-adjusted prices; fundamentals dated at period end; restated values used as first reported; today's index members filled back into history; today's tickers and sectors applied to the past; Form 4 dated at the trade; congressional trades dated at the trade; news stamped before it arrived | each caught by a named check, such as the traps the declaration validator knows (§7.4) |
| Look-ahead planted in the engine: a close signal filled at the same close | caught by the time rule, counted on every fill (§17.1) |
| Drill-down: the same strategy filled on bars and on the synthetic trades beneath them | the same results wherever the bars can tell |
| Engine cross-check against an independent engine (later: E11) | agreement on the reference strategies |

### 17.5 Checks against published results

The strongest check of the whole chain is a strategy whose result someone else published, compared year by year. "Positive, and of the published size" is too loose to catch a fault. So each reference strategy whose result is published is checked against it year by year (§12.9). They come with stage 4 (not built yet).

- **A second source for every figure.** A published number is used only once a second source agrees: published numbers differ from one source to another. The figures of S&P's indices come from S&P's own pages; each needs a second source before it is used.
- **Weights set again every day,** where the published figure assumes money fully invested.
- **An index needs parts of its own:** third-Friday dates, the upkeep between two resets, a cash takeover put back into the other members.
- **A difference that is expected is said in advance,** such as an index that resets at the close it reads, where the account fills at the next price.

The list, with what each strategy proves and the years each can be checked against its published figure, is in §12.9; the refined set starts on 2021-01-04 (§23).

**Where the data is too short for a year, nothing is wrong with the program.** Two ways to still check that year:
- from the first reset the data can form (2021-03-19 for Equal Weight), compare with S&P's own daily level of the index, if its pages give it;
- for the rest, compare the program with a plain replay of the same rule that starts on the set's first day.

Each strategy's yearly results are set beside the published ones, with each difference explained or listed as open.

### 17.6 How each part is tested

Every part, the engine and every written part alike, is held by several kinds of test, since none sees everything:
- **A test for each new rule or fix,** which fails on the code before it.
- **A case worked out and reasoned by hand for each rule:** a small run whose result is written down, with why, before it is run. The engine is checked against such cases, each stating one rule.
- **Two worlds** for every part that must use nothing early (§17.2).
- **The counts on every run** (§17.1).
- **A reference worked out apart,** for the engine and for every written part: a plain loop, or a second engine; for a feature builder, a reference by hand or a plain loop. A feature builder can be wrong without using the future, and only a reference sees that. A reference can be wrong in the same way as what it checks: where the two differ, the prices are looked at to say which is right, and a count of differences decides nothing.
- **Deliberate breaks:** new code is broken on purpose, one break at a time, and a test must catch each. A break of the core counts only once the core file's time shows it was rebuilt (§21.9).
- **Cases drawn by chance** (property-based tests) for the account, the Context's reads (every kind of data, every way of reading it) and order handling; unit tests for every module; contract tests made from the list of parts and the list of the broker's models, so a part is tested the moment it is registered.
- **Golden tests** pin results to exact numbers on your machine, and elsewhere within a stated tolerance, since results may differ in the last digits across machines: the reference strategies' results, and the engine's two benchmark replays, each pinned by its fingerprint (§14.12). A pinned result moves only if a result moves, and any move is explained by the rule that made it.
- **A performance budget** on the reference runs, measured by benchmarks, which inform and never fail a run on its time (§21.10).

The tests are run by hand while code is written; nothing runs them on commit. Every test passes at the end of each step of the build.

**What each kind cannot see.** No kind of test sees everything, so each part gets its cases by hand, two worlds, the counts on every run, and a plain replay written apart:

| Kind of test | What it cannot see |
|---|---|
| the same as a plain replay written apart: of a strategy on the real set, of the clock over every minute | whatever the replay has wrong too, and what its strategy never does |
| cases worked out by hand, one for each rule | a rule nobody wrote a case for |
| counts on every run | a rule broken with the account still balancing |
| two worlds | anything but a value used before it is known |
| the same run, changed: every moment an hour on, the securities numbered anew, one more security nobody trades | anything but a dependence on numbering or on the hour |
| two sets of data alike in every bar that had started | a value used early inside a bar that had started |

---

## 18. Strategies that run and create strategies

The direction: strategies that use other strategies, to any depth; strategies that create, run and tweak new strategies during a run; and an AI overseeing a run, researching, developing and choosing which strategies to use. It is built later (E13, E17). These requirements shape the design now (D43):

1. **A strategy can hold other strategies.** It splits its capital among them as sub-accounts, by fixed weights or by a learner, which can learn the allocation from the strategy's own experience (§11); all their orders go through the one broker; it reads each one's results so far as information known at that time.
2. **Strategies can be created during a run**, from strategy files (§12). Each creation is recorded: what, when, and by whom.
3. **Research inside the run.** A strategy can play time forward by itself, with an engine of its own, on the rows it was handed: an inner backtest. Nothing is built for it, and the Context offers nothing for it (§10.1). Each run has a clock of its own, moved only by its own loop (§8.3), so an inner run cannot move the outer one's, and has only the rows the strategy was handed.
4. **One way in to data.** Written code, a strategy's or one an AI writes during a run, uses only the rows it is handed, and from stage 7 runs in a process of its own that can open nothing (§17.3).
5. **Replay versus rerun.** An AI can answer differently on different calls. All its outputs are recorded, so a backtest can be replayed exactly; a rerun with fresh calls is a new experiment.
6. **Cost.** An overseer acts on a coarser schedule than the strategies it manages, for example weekly.
7. **The AI's own knowledge.** An AI working on past periods knows how they turned out, up to its training cutoff. Nothing is hidden from it (no masked dates or names): that would be pointless (D44). It is a known limitation of such runs (§28.2). Dates it writes in from memory read no data at all, so no program can stop them. What holds them: the note is implemented literally (§19), each number records where it came from, and a strategy is also run on synthetic data and on days after the AI's knowledge ends.

---

## 19. Interface

How you and Claude work with DOKIMOS: in chat through Claude Code, on the command line, and through summary cards and reports. The skill and the command line are built in stage 7, the cards and reports in stage 5 (none of them yet).

### 19.1 Claude Code

`CLAUDE.md` at the project root holds the standing rules. A project skill, `/test-idea`, runs the loop from idea to strategy to runs (§3). There are no notebooks: a strategy is a file Claude writes and the command line runs (D68, §21).

**Claude's working rules**, copied into `CLAUDE.md`:
1. Implement the note literally. Turn every ambiguity into a parameter or variant with a default and a range; ask only when that is not possible. Store the note with the strategy.
2. Record where every parameter value came from.
3. Build from existing parts; add missing capabilities as plugins with their tests; never edit the core to make a strategy work.
4. Written code uses only what it is handed: it opens no file and reads no data by itself (§17.3).
5. Record every run in the backtest store.
6. Report results plainly, with the baselines, uncertainty bands and the counts of bars that cannot tell.

Rules 1 and 2 follow the way from a note to a strategy (§12.6).

### 19.2 The command line

Every command can answer in JSON (`--json`), so Claude reads results reliably (§21):

| Command | Does |
|---|---|
| `dokimos new "<idea>"` | creates a strategy from the idea, with its parameters exposed |
| `dokimos run <spec>` | runs one backtest |
| `dokimos sweep <file>` | runs a sweep, showing its size and compute first |
| `dokimos compare <runs...>` | compares backtests and lists what differs |
| `dokimos report <run or sweep>` | writes the report and summary card |
| `dokimos store ...` | lists and inspects strategies and backtests |
| `dokimos data ...` | ingest, check, edit, declare |
| `dokimos check [--quick]` | the self-tests |
| `dokimos schema` | writes the JSON Schemas of the definitions, for editors and Claude (§21) |

### 19.3 Summary cards and reports

**Summary cards** are plain text, written by one function for chat and for the top of each report (§3 shows one).

**Reports** are Markdown with PNG charts made by `matplotlib`, written into the strategy's folder, so they read in Obsidian and diff in git (D68). PNG because Obsidian shows images reliably, and its plugins for live charts are no longer maintained. A report contains:
- equity and drawdown against the baselines;
- the walk-forward record, with the settings chosen over time;
- Monte Carlo fan charts and drawdown distributions;
- rolling metrics and a monthly returns heatmap;
- regime slices and outcomes by start date;
- parameter surfaces and range metrics;
- environment curves with break-even points;
- the counts of bars that cannot tell;
- uncertainty bands;
- data limitations: doubts, parameter origins.

The GUI, built later, adds interactive views over the analysis database and the recordings (§16.5).

---

## 20. Extension points, and how anything fits

What you write to add something to DOKIMOS and what it then gets on its own, how very different ideas fit the one design, and what the build asks now so that what comes later fits too.

### 20.1 Extension points

| To add | You write | Gets automatically |
|---|---|---|
| a data source | a source adapter | schema validation, quality checks |
| a dataset, or a new kind of data | a declaration, plus a schema if the shape is new | access as known at each moment through the Context; checks against the domain's traps |
| a subject mapping | a states dataset | resolution as of the date |
| a feature | a feature builder: one file, with its settings (§11) | the test on two worlds (§17.2); use in any strategy's file |
| an outcome | nothing new: an outcome is a feature taken at a later moment (§11) | known only once that moment has passed; usable for learning |
| a learner: a model trained on data, an adaptive rule, an allocation | a learner, a part of its strategy (§11) | handed only the rows known at the moments it learns, from outcomes or from the strategy's own experience; the test on two worlds |
| a pretrained model | a feature builder that wraps it, with its training cutoff if known | the test on two worlds |
| a grouping (sector, market aggregate) | a feature builder or a states dataset | use in cross-sectional operators and filters |
| a buy or sell trigger, sizer, filter or overlay | a rule that decides: a part, one file (§12) | the test on two worlds and determinism tests; use in any strategy's file |
| an execution policy | a part, one file (§12) | use in any strategy's file; its settings sweepable or learnable |
| a strategy | a strategy file: settings in YAML or JSON, plus any new part it needs (§12) | the strategy runner's check of the whole file before it runs; runs and sweeps |
| a way of combining strategies | a combinator | as for strategies |
| a model of the broker: of latency, units, fees, spread, slippage, penetration, fill probability, the data delay or the account (§13.11) | one Rust file in its question's folder | found by its name; contract tests from the list of models, and the checks of the account; use in any profile, every setting sweepable |
| an order type or fill rule | a model of the question `order_type`, chosen by each order (§13) | contract tests and the checks of the account |
| a broker profile | a settings file: a model for each question, with its settings | use in any spec; every setting sweepable |
| a rule for bars that cannot tell | a model of the question `resolver` | use in any spec; reported like the built-in rules |
| a search method or selection rule | a class | use in any sweep |
| a metric or statistical test | a function of run results | a row in every report; computed for old backtests too |
| a regime definition | a labeller | a slice in reports and the viewer |
| a report section or view | a renderer | available in every report and the viewer |
| an asset class | instrument fields, a calendar, broker defaults | everything above |

The broker's models, its order types and its rules for bars that cannot tell are written in Rust, each a new file found by its name, never an edit to the core (§13). A strategy's side is written in Python: the feature builders, the rules that decide and the execution policies, with the combinators and the learners (§21.4). Each such part is one file, found and checked as the broker's models are (§12). Data sources, metrics, regimes and report sections are written in Python too. Plugins are discovered from the package, and later from separate plugin packages.

### 20.2 How anything fits

| Idea | Data | Strategy shape | Notes | Available from |
|---|---|---|---|---|
| Two-day RSI mean reversion on SPY | bars | composition | | first version |
| Sector momentum rotation | bars, sector groupings | composition, top-k | sector-based: sectors are data | first version |
| Trend with a yield-curve filter | bars, macro | composition with a data condition | | first version |
| Asset rotation on inflation surprises | macro with revisions, release events | event-driven | the all-revisions view gives the surprise | first version |
| Annual rebalancing across asset classes | bars | composition, yearly schedule | year-long: a minimal broker profile; few trades, wide bands | first version |
| Cross-asset machine-learning ranker | bars, macro | learner-driven | learns from the past only, at its own moments (§11) | first version |
| Pairs trading | bars | a new part for the pairs logic, multi-leg orders, short selling on | | first version |
| Turn-of-month effect | bars, calendar | composition, calendar trigger | | first version |
| Crash hedge | bars | composition, or a new part | judged on the metrics you choose, such as drawdown in stress periods | first version |
| Reinforcement-learning trader | bars, any features | a learner that is the policy, learning from the strategy's own fills; the engine is its environment | learns from the past only, at its own moments | first version; scaled in E7 |
| Bracket-order swing trading | bars, finer bars when available | composition with an execution policy that sets a stop-loss and a take-profit | bars that cannot tell counted and listed; drill-down with finer data | first version; finer data in E9 |
| Value and quality from balance sheets | facts as filed, bars | learner-driven or composition, cross-sectional | point-in-time universe | E2, E3 |
| Post-earnings drift | earnings events, facts | event-driven | | E2, E3 |
| Following insider buying | Form 4 events at filing time | event-driven | | E2, E4 |
| Following congressional trades | disclosure events at disclosure date | event-driven | sweep the data delay | E2, E4 |
| News attention and tone | documents, pretrained model, derived values | learner-driven, possibly intraday | the model's knowledge of history is a known limitation | E5 |
| A language model reading annual reports | documents, pretrained model | learner-driven | as above | E5 |
| Intraday opening-range breakout | minute bars | composition | filled on the minute bars | first version |
| Crypto funding-rate carry | crypto bars, funding events | composition | calendar open around the clock | E8 |
| Portfolio of strategies | strategy results | meta, sub-accounts | | E13 |
| An AI overseer creating and choosing strategies | anything | meta, strategies created during the run | §18 | E17 |

What does not fit yet: ideas that depend on queue position in the order book, such as market making, latency arbitrage and other high-frequency strategies. They need tick and order-book data and a queue model, possible as models of the broker (E19) but not planned.

### 20.3 Room left for later

| Future need | What it asks of the build now |
|---|---|
| Any kind of data | the one information model; six storage shapes; declarations; one Context over all of them |
| Delayed, irregular and revised information | `known_at` on every record; append-only revisions; the two views |
| Many asset classes | instruments carrying asset class, currency, calendar, multiplier and tick size; broker defaults per asset class |
| Markets with rules of their own: a share sold only from the session after its purchase (China A), daily price limits, board lots, taxes on one side or on both | a model of the broker for each (§13), and models that read dated values through the information layer, such as a tax rate or a board lot as of the day: Hong Kong's stamp duty went from 0.13% to 0.1% of each side on 2023-11-17 (its Inland Revenue Department), China A's from 0.1% to 0.05% of the sale on 2023-08-28 (its Ministry of Finance) (E27) |
| Any bar interval, and markets open around the clock | the interval design (§8); per-venue calendars; a clock of timestamps rather than trading days |
| A broker on finer data than the strategy | the broker filling on bars of its own (§13); the drill-down path; the strategy blind to the broker's data |
| Text and language models | the documents kind; pretrained models as features |
| Short selling, borrowing and financing | one balance sheet whose cash and units may go below nought; margin, loan interest, short selling, borrow fees and falling short as models of the broker; off by default (§14) |
| Learners, and learning again | a learner that learns when its strategy file's part says so, from rows known then, and forecasts at every decision; the engine runs none (§11) |
| Forward tracking, and brokers later | strategies that do not know whether they are in a backtest; data and execution as interfaces |
| Strategies holding and creating strategies | sub-accounts; intents that combine on the holding strategy's side before they become orders (§12), and the orders of all of them through one broker; a strategy that runs an engine of its own on the rows it was handed; creations and AI outputs recorded (§18) |
| Scale: thousands of instruments, intraday history, large sweeps | pure runs; one copy of each dataset; one working copy for a sweep, from which each run loads its declared rows once (§10) |
| Volume limits, market impact, the order book | models of the broker (§13); the size cap as a broker setting, off |
| Investors in other currencies | a currency on every security, and on each account, which refuses a security in another (§14); changing one currency into another, a model of the broker for later (§26) |

---

## 21. Technology

The stack DOKIMOS runs on, and why: what runs in Rust and what in Python, where each kind of thing is kept, the tools and their pinned versions, the speed the stack must reach, and its risks.

### 21.1 What decides the stack

One stack serves the whole design, and is chosen for the whole of it: a tool that looks best for one part can fit the whole badly. It is weighed on how well the parts fit together, how easy they are for you and for the AI agents that write strategies and specs, speed, and how things are kept for the short and the long term. What decides it:

- **Intraday data from the start.** Bars of a minute or less hold about 390 times the data points of daily bars, for each instrument and day. So the build goes straight to the real system, with its speed-critical core in Rust.
- **The size of a run** (estimates). A daily run is small: 25 years of 300 ETFs decided weekly is about 13,000 moments, 1,300 decisions and 100 MB in memory, a few hundred MB on disk. An intraday run is not: 10 years of one-minute bars on 50 instruments, decided every minute, is about 2,000,000 moments, 1,000,000 decisions and 2.5 GB in memory, and 300 ETFs over 15 years take 5 to 10 GB on disk.
- **Speed.** An engine in Python, interpreted, flexible and slow in tight loops, takes under 1 s for the daily run, several minutes for the intraday run and most of a day for 1,000 intraday runs on 8 cores. In Rust, compiled to machine code before it runs: a fraction of a second, seconds, and well under an hour. So the engine and the broker are compiled.
- **Memory.** Runs side by side that each loaded their own copy of the data would need 8 × 2.5 GB, more than a 16 GB PC has. So data is shared, not copied: threads inside one program share one copy, and processes can share one memory-mapped working copy (O27).
- **Windows,** on an AMD (x64) PC (§21.9).
- **Foundations first.** What we know we will need is built right the first time, not reworked later. Features still wait until a strategy needs them (§26).
- **Care goes where a change is expensive.** Very high: how data is stored and how a change to it is found, since downloaded data and every backtest record point at it; and the language and design of the engine and the broker, on which every strategy, test and result depends. High: how strategies are written, which every strategy uses; and how a backtest is identified and recorded, since old records must stay readable and comparable. Medium: how the parts plug together. Low: the GUI, report styling, the command line and statistics libraries, which sit at the edges and can be swapped one at a time.

### 21.2 Options considered

| Option | What it is | Verdict | Main reason |
|---|---|---|---|
| Python only, compiled pieces later | everything in Python; slow parts rewritten later | rejected | with intraday data early, the engine and the broker would be rewritten within months |
| **Python on a Rust core** | the parts that loop millions of times in Rust; everything else in Python | **chosen** (§21.3) | intraday speed and shared data from the first version; Python's ecosystem for the rest |
| Python with Numba | loops compiled from a restricted subset of Python | rejected | an engine full of order types and plug-in parts fits Numba badly, and it is hard to debug |
| An existing engine: NautilusTrader, LEAN, `vectorbt` or `backtesting.py` | DOKIMOS on top of an engine that exists | rejected (D45) | the information layer, the rules for bars that cannot tell and the run records must live inside the loop; engines disagree on high-turnover strategies, and undocumented defects have been reported across open-source engines (Yin and others 2026). NautilusTrader, with a Rust core and a Python interface, takes market data only; its bar fills assume an order inside the bar, and its orders see the bar's own close, against the rules of §13; its interface is still changing. `vectorbt` serves later as a cross-check (§26) |
| A C# core with Python | Microsoft's compiled language, as in LEAN | rejected | a clumsier link to Python; two runtimes instead of one program |
| A time-series database at the centre | kdb+, QuestDB or ClickHouse holding the data | rejected | a server to run; overkill at minute-bar scale |
| One compiled language for everything | Rust only, or Julia | rejected | statistics and machine learning are far weaker outside Python |

### 21.3 Python on a Rust core

**Rust** is a compiled language known for speed and for rejecting many mistakes before a program runs (D58).

**What goes where** (D59). Rust for what runs millions of times and whose meaning is settled. Python for what talks to the outside world, uses Python's ecosystem, or changes often, and so for everything you or Claude touch day to day. A run is millions of small steps, each needing the one before (check the orders, fill, update the account, read the Context), so it cannot be handed to a vectorised library; compiled code does such work tens of times faster than Python's interpreter.

| In Rust: the core | In Python |
|---|---|
| the engine: the clock and the loop (§14) | downloading and cleaning data: the data pipeline (§9) |
| the broker: orders, fills, bars that cannot tell, costs, and its models, one Rust file each (§13) | a strategy's side: the strategy runner, the feature builders, the rules that decide and the execution policies (§21.4; stage 4) |
| the account (§14) | learners: training and predicting (§11; stage 4) |
| the point-in-time index behind the Context (§10) | metrics, statistics, reports (§16; stage 5) |
| many runs at once, sharing one copy of the data: as threads in the core, unless stage 5 measures processes faster (O27) | the command line (§19; stage 7), later the GUI (§26) |
| the recording of each run (§16; stage 5) | |

**How the two halves talk.**
- PyO3 lets Python call Rust as if it were Python; maturin builds the two into one package (§22).
- The core is built from `archive/infrastructure/`, with `VIRTUAL_ENV` set to `.venv`, by `.venv/Scripts/maturin.exe develop --release`. A build after a change to the package's own Rust takes seconds; a first build, with the Arrow libraries, about two minutes. It puts the compiled core, `_core.cp314-win_amd64.pyd`, in `development/dokimos/`, git-ignored, and installs the package as a link to `development/`, which is then on the path of every Python of `.venv`: the pipeline too can be imported from any folder.
- Data passes as Apache Arrow tables, a standard in-memory layout that both sides read without copying.
- The strategy runner holds the run and moves it forward to each decision, so nothing in the core calls back into Python (§14.1).
- In short: Python prepares and decides, Rust simulates, Python analyses.

**Many runs at once** (stage 5).
- Runs go in parallel sharing one copy of the data, for speed and memory, especially on Windows (D67): as threads in the core by default.
- A strategy's side is Python, and the standard Python runs one thread of Python at a time, so the Python of runs side by side takes turns. Processes, each with its own strategy runner, can share the sweep's memory-mapped working copy instead (§10.6). Which is faster is open (O27).
- Each run's random numbers come from the sweep's seed and the run's id, so they do not depend on which thread ran it.
- The core keeps no global state that a run changes. Everything a run changes (its account, its orders, the state of its models and its random numbers) lives in the run; what runs share, the data and the list of the broker's models, is only read.
- A strategy keeps what it must remember in its own memory, one for each run, handed back to it each time it is asked (§12); never in a written part or its module, which a sweep shares across runs.

**How the core is checked:** against references worked out apart. The point-in-time index returns the very same rows and values as a plain as-of query in Polars on the set's Parquet files (§10.14). The engine and the broker are checked against a plain loop or a second engine, against cases worked out by hand, and through the reference strategies (§17.5, §17.6). The account balancing is not enough: an engine fault can keep it, since idle cash is consistent cash.

### 21.4 Where a strategy's side runs

**In Python: the strategy runner, the feature builders, the learners, the rules that decide and the execution policies. In Rust: the engine, the broker, the account and the point-in-time index (D129).** This is the rule of §21.3: a strategy's side changes with every strategy, and the parts Rust would take from it, deciding and turning decisions into orders, cost almost nothing.

**Where a run's time goes.** Measured on five strategies run on the product (by the day, by the minute, across the members, one that learns, and one that runs backtests of its own), each giving the very same results whether it was asked in Python at each moment or its answers were handed to the core beforehand:
- Deciding, and turning a decision into orders, each take under 1% of a run: written in Rust they would save almost nothing. The engine in Rust takes a small part of a run.
- Reading rows is the largest part where each read searches the files again. Loaded once and cut at each moment (§10.3), the rows cost little.
- Features cost what they are written to cost: the same three returns took four times as long with a Polars filter for each security as from one table of all of them.
- The product's Python around the strategy builds nothing for a decision that does not ask: the account is read from the run only when it is asked for (§14.5). What it still makes at each moment is the Context, which groundwork step 5 rebuilds.
- Crossing from the core into Python and back costs about 4 µs a decision: converting the data, taking Python's lock and the library's checks of its input. It stays while features are Python, whichever language the rules are in.
- One measure since goes the other way for turning a decision into orders. With the engine on one clock a weight is turned into orders by a part in Python (§12.5), and in the run of a thirtieth of the account in each of 30 securities that part is more than half of the run (§14.12): it reads every lot of each security it closes from (§26.10).

**What follows.**
- **A new part needs no build.** A strategy is a file of settings, played by the strategy runner (§12); the parts it names are Python files, so a new part is a new file and nothing is rebuilt. A new model of the broker or a new order type is a Rust file (§13.11), and means a quick rebuild of the core, from seconds to about a minute.
- **Learners are Python,** because their libraries (`scikit-learn`, later LightGBM and PyTorch) exist only there. Learning is the strategy's own, and the engine runs none (§11.5).
- **A faster way** than asking the strategy at each moment, such as features built ahead or answers batched across runs, is later work (§26): taken up when a measure asks for it, and shown to give the very same results.

### 21.5 Names in the code

A name says what the thing is or gives, with no article in front: `Order`, `Bar`, `fill_in_bar`, `REFINED_SET` (D112).
- A name means one thing, and says its unit where it has one: `latency: {seconds: 1}`; a rate or a cost is a percentage, and its name says so (D118, §13).
- Two things that would take one name are told apart by what differs, never by an article: `bar_number` is the place of a bar among its security's bars and `bar` the bar itself; `OrderDetails` is what the broker's models are told of an order, `HeldOrder` the engine's own record of one.
- A name is as long as it must be to say what the thing is, and no longer.
- An article inside a name that reads as a phrase stays: `CaseThatCannotBeTold`, `least_percentage_of_the_volume_in_the_closing_minute`.
- The rule holds for every name: types, functions, variables, constants, the keys of a declaration, the columns of a table and the codes a set stores.

### 21.6 What DOKIMOS keeps, and where

DOKIMOS keeps four kinds of thing, with different needs:

| Kind | Examples | How many | What they need | Where they live |
|---|---|---|---|---|
| Definitions | strategies, sweeps, broker profiles, dataset declarations | hundreds | checked before use; a history of changes; readable; comparable setting by setting | YAML or JSON files in git, checked by classes (§21.7) |
| Data | bars, macro series, later fundamentals and news | gigabytes | one copy, each file fingerprinted; fast reading of long periods | Parquet files (§9) |
| Records | each run's settings, metrics, trades, equity curve and recording | thousands to millions | linking, grouping, pooling, merging; fast enough for visuals | the analysis database, with bulky parts in Parquet (§15) |
| Views | summary cards, reports, later the GUI | | always current | computed from records; reports are saved snapshots (§16) |

**Strategies do not run SQL.** A strategy's rows come only from the Context (§10), and a question across many subjects, such as a rank among the members, is a feature: a feature builder computes it at each moment from the rows known then (§11). The analysis database serves analysis and the GUI. One way to read data keeps the core simple and fast.

### 21.7 Definitions

Definitions are files of settings, checked by classes and read strictly (D64): readable, comparable and checked, with no silent conversions.

**Classes are the backbone** (not built yet: built when a strategy first needs them, §25). Every kind of definition is a class that says what a valid one contains: every field, its type, its allowed values and its default.
- They are `pydantic` classes; `pydantic` is a Python library that checks data against such definitions.
- Each class is exported as a JSON Schema, a standard machine-readable description of a valid file.

That one description serves:
- Python, to check a file before anything runs;
- your editor and Claude, to autocomplete and catch mistakes while writing;
- later, the GUI, to build its forms.

**Definitions are YAML or JSON files in git.** Both are plain-text formats for structured settings that people and programs can read (examples in §3 and §12). JSON is a subset of YAML 1.2, so one reader reads both.
- **History:** git records every change.
- **Writing:** Claude writes them reliably.
- **Reading:** you can read them.
- **Comparison:** being data, not code, two definitions can be compared setting by setting, which is how backtests are compared (§16).
- **Logic:** logic that no part expresses is written as a new part, a Python file, and the strategy's file names it (§12).
- **Index:** the analysis database keeps an index of every definition with its fingerprint (a short code identifying its exact content), so queries and the GUI can see them. The files remain the source.

**A strict YAML reader** (not built yet: built when a strategy first needs it, §25). Python's usual YAML reader follows old rules that silently convert some words and numbers. DOKIMOS's reader, with PyYAML inside it, applies YAML 1.2's rules, in which only `true` and `false` are booleans, and refuses a setting written twice.

| Written | The usual reader gives |
|---|---|
| `on: friday_close` | the key becomes `True` |
| `decide_at: 15:45` | the number 945 |
| `universe: [SPY, ON, NO]` | `[SPY, True, False]` |
| the same setting written twice | the first silently dropped |

### 21.8 The rest of the stack

Cheap to change later; chosen sensibly now. The code uses only what §21.11 pins; each other library here is pinned when code first uses it.

| Need | Choice | In plain words |
|---|---|---|
| Python version | 3.14 | supported by every library in the stack; 3.15, out since 9 October 2026, is too new for some (`arch` has no build for it yet); 3.13 gets security fixes only |
| Installing Python and libraries | Python 3.14 from python.org; one virtual environment for the whole project, `archive/infrastructure/.venv`; `pip install -r archive/infrastructure/requirements.txt` (D60) | `archive/infrastructure/.venv` is a private folder holding this project's libraries, so nothing clashes with the rest of your PC; no other environment is used anywhere in the project. `requirements.txt` lists every library with its exact version and is committed with the code |
| Building the Rust core | PyO3 and maturin; Microsoft's C++ build tools on Windows | a one-time install of several gigabytes |
| Tables in Python | Polars; pandas only where a library requires it | Polars has no hidden index that can line up rows by the wrong date. Polars 2 does not keep row order through joins, so DOKIMOS sorts explicitly before anything depends on order |
| Shared memory format | Apache Arrow | tables pass between Python and Rust, and to Polars and DuckDB, without copying |
| Analysis database | DuckDB | records and the GUI's queries; never used inside strategies (§21.6) |
| Time | integer nanoseconds in UTC; `zoneinfo` with `tzdata` | Windows has no time-zone database of its own |
| Market calendars | `exchange_calendars`, read by the pipeline only; each market set states its sessions as a table, and the package reads that table (D109) | sessions, holidays, early closes |
| Downloads | `httpx` | |
| Statistics and learning | `scipy`, `arch` (bootstrap), `scikit-learn`; LightGBM, PyTorch and `optuna` when a strategy needs them | |
| Charts and report text | `matplotlib` (PNG); Markdown from Jinja2 templates | |
| Command line | `typer`; every command can answer in JSON (`--json`) | so Claude reads results reliably |
| Claude's interface | `CLAUDE.md`, kept short; the skill `/test-idea` and the command line (stage 7) | an MCP server later, if needed (§26) |
| Tests | `pytest` and `hypothesis` in Python; `cargo test` in Rust | `hypothesis` generates thousands of random cases |
| AI calls inside runs (later work) | the Anthropic Python SDK, through a recorder | every response stored, so replays are exact (§18) |
| Written code (stage 7) | a process of its own, which can open nothing; a container where available | §17.3 |
| Not used | linters, type checkers and any check that reads code (D57); Numba; database servers; notebooks | look-ahead is caught by the information layer, the time rule and the tests on two worlds (§17); Rust covers the hot loops, and there is no server to run (D71); a strategy is a file Claude writes and the command line runs, and work by hand is a plain Python file (D68) |

### 21.9 Windows

DOKIMOS runs on Windows (D69):
- natively, not inside WSL (Windows' built-in Linux), so that it and your Obsidian vault read the same files directly;
- in one project folder on your PC: a git repository, not hosted online, with data, records and `archive/infrastructure/.venv` in folders git ignores;
- on an AMD (x64) PC, which every library in the stack supports.

Its only setup steps are those of §21.8: Microsoft's C++ build tools for Rust, `tzdata`, and the rule that names files as Windows allows (§9). Windows locks the compiled core while a program has it loaded, so the core is never rebuilt while tests run.

### 21.10 Performance budget

What the stack must reach, in numbers, since speed is a requirement only if it is measured (D70).
- **Measured** by benchmarks on this PC, plugged in: on battery in Windows' Silent mode the same work takes about half as long again. A change to the core is measured against the core before it, the two run in turn. The benchmarks are kept with the tests and inform: none fails a run on its time (§14.12). The reference runs get theirs when a strategy first needs them (§25), measured against this budget from then on.
- **No machine is assumed.** The budgets were set for 8 cores and 16 GB of memory; the Context adapts to the machine it runs on, measured or given (D104).

| Case | Budget |
|---|---|
| Daily reference run: 25 years, 300 ETFs, weekly decisions, one core | under 0.5 s |
| Intraday reference run: 10 years of one-minute bars, 50 instruments, a decision every minute, one core | under 20 s |
| A 1,000-run intraday sweep | under 1 hour |
| One Context read | microseconds |
| Loading 25 years of daily bars for 300 ETFs, and 10 ALFRED series with every revision | under 1 s |

A run's time goes where §21.4 measures it: into reading rows, into features as they are written and into the product's Python around the strategy, not into deciding. Reaching the intraday budgets with a strategy's side in Python rests on the rows loaded once (§10.3) and on the account read only when it is asked for (§14.5).

### 21.11 Versions

`archive/infrastructure/requirements.txt`, `Cargo.toml` with `Cargo.lock`, `rust-toolchain.toml` and `pyproject.toml` pin the exact versions of what the code uses; a library is pinned when code first uses it. `requirements.txt` pins 18 packages: the four the code imports (`polars`, `pyarrow`, `exchange_calendars`, `pytest`), the 13 they require on this PC, and `maturin`, which builds the package. `archive/infrastructure/.venv` holds these, `pip` and the package itself, which the build installs (§22). Upgrades are made on purpose, one at a time, and the tests, the pinned results among them (§14), show any result that moves.

| What | Version | Where it is pinned, and why it is there |
|---|---|---|
| Python | 3.14.2 | `archive/infrastructure/.venv`, from python.org; the package asks for 3.14 or later (`pyproject.toml`) |
| Rust | 1.99.1, edition 2024 | `rust-toolchain.toml`; the edition in `Cargo.toml` |
| PyO3 | 0.30.1 | `Cargo.toml` |
| `arrow`, `pyo3-arrow`, `memmap2` (Rust) | 60.2.0, 0.21.0, 0.9.12 | `Cargo.toml`: the core reads the working copy with them (§10); `arrow` with its `ipc` feature alone |
| maturin | 1.15.0 | `requirements.txt`, and `pyproject.toml` as the build's backend |
| Polars | 2.1.0 | `requirements.txt`, with `polars-runtime-32` 2.1.0, which it requires |
| `pyarrow` | 26.0.1 | `requirements.txt` |
| `exchange_calendars` | 4.13.2 | `requirements.txt`; it requires `numpy` 2.5.4, pandas 3.1.0, `pyluach` 2.3.0, `korean_lunar_calendar` 0.4.0, `toolz` 1.2.0 and `tzdata` 2025.3, and pandas requires `python-dateutil` 4.0.0 |
| `pytest` | 9.2.0 | `requirements.txt`; it requires `colorama` 0.4.6, `iniconfig` 2.3.1, `packaging` 26.3, `pluggy` 1.7.0 and `Pygments` 2.21.0 |

Chosen, and pinned when code first uses them: DuckDB, `pydantic`, PyYAML (inside the strict reader), `scipy`, `arch`, `scikit-learn`, `matplotlib`, Jinja2, `typer`, `httpx`, `hypothesis`.

### 21.12 Risks, and when to revisit

| Risk | Sign | Response |
|---|---|---|
| Polars 2 or DuckDB 2 change behaviour (both had major releases in October 2026) | an upgrade moves a result the tests pin | upgrades on purpose and alone; explicit sorting (§21.8) |
| The analysis database is damaged | DuckDB cannot open it | rebuilt by rerunning from definitions, data and code; bulky parts are plain Parquet |
| A single-maintainer dependency stops | no releases for a year | each sits behind a DOKIMOS interface: YAML reading, calendars, the command line |

---

## 22. Package layout

Where everything lives: the project's folders, the product in `development/` with each of its parts, and the rule by which the parts depend on each other. The tree is where each part goes once it exists; a part not built yet names the stage or the groundwork step that builds it.

### 22.1 The tree

```text
dokimos/                                  project root and git repository: one folder on your PC
  CLAUDE.md                               the standing rules; the plan itself is archive/PLAN.md, and no other file holds a part of it
  .claude/skills/test-idea/SKILL.md       the idea-to-strategy-to-runs loop (stage 7)
  strategy/  research/  archive/  development/
  research/strategies/S-0004-spy-mean-reversion/
    note.md  spec.yaml (its strategy file)  parts/ (any new part it introduced, until settled)  reports/
  research/sweeps/                        sweep definitions
  research/experiments/                   the experiments behind parts decided and not yet built: each folder is deleted when its part is built, and its cases become tests of the product
  archive/infrastructure/                 setup, not the product
    requirements.txt                      every library with its exact version
    .venv/                                git-ignored: the one Python environment for the whole project, installed with pip
    .env                                  git-ignored: API keys, read by every script that needs one
    .env.example                          the key names only, no values
    pyproject.toml  Cargo.toml  Cargo.lock  the build: maturin, run here, builds development/dokimos/, its Python and its Rust, into .venv
    build.rs                              finds the broker's models, one file each, so that nothing lists them by hand
    rust-toolchain.toml                   the pinned Rust version
    target/                               git-ignored: Rust's build output
  archive/docs/dokimos_explained.md       what DOKIMOS is and how and why it works, for readers outside the project
  archive/data/                           git-ignored: the raw downloads (raw/, with the files made by hand), the sets (the refined S&P 500 set in refined/sp500/, the macro set in refined/macro/, the gold set later in gold/), the working copies of the runs under way (working_copy/, §10)
  archive/backtests/                      git-ignored: the analysis database and bulky run results (stage 5)
  development/                            the product only
    pipeline/        the data pipeline: raw downloads into the refined sets (§9, §23, §24)
      shared/        used by every step:  table.py (what a table description is), file_tables.py (the tables of a set's own files: their identifiers, the raw files read, the legend), market/ with bar_tables.py, corporate_action_tables.py, security_tables.py, membership_tables.py and session_tables.py (the tables, their columns, what makes a row wrong and which doubts a row can carry) and left_out_tables.py (the rows each step leaves out, with their reasons), macro/ with observation_tables.py (a series and its releases)
      collect/       extract (later); its market/ folder exists, empty
      standardise/   transform:           raw_dataset.py (the base class every raw dataset declares itself on), market/ with one file per source and exchange_calendar.py (the sessions), macro/ with alfred.py (every release of every series ALFRED's files hold)
      identify/      transform:           market/ with securities.py (who the securities are and which ticker each had when, §23.7), ticker_lookups.py (the security put on every row) and ticker_details.py (what Massive's ticker lists state)
      reconcile/     transform:           choice_among_sources.py (the one rule of choice), market/ with bars_1min.py, bars_1day.py, corporate_actions.py and membership.py
      validate/      transform:           problems.py (counting problems in any table), market/ (the checks of the finished set, one file per kind of question, §23)
      load/          load:                table_files.py (writing the files), build_record.py (fingerprints, the raw files read), legend.py (the legend), written_set.py (what every set shares: it is written whole, with its legend and the record of its build) (§23); its market/ folder exists, empty
      datasets/      the recipes:         market_set.py (MarketSet, the common recipe of a market set), sp500.py (SP500: its window, sources, trust orders and margins), sp500_known_cases.py, macro.py (MacroSet: the macro series, §24)

    configs/         datasets/ (each dataset's declaration, §10), universes/ (§10), brokers/ (the broker profiles, §13), regimes/ (stage 5)
    schemas/         JSON Schemas generated from the definition classes (built when a strategy first needs them, §25)
    dokimos/         the package, Python and Rust together: each part's Rust sits beside its Python in the part's own folder (§22.2); lib.rs is the Rust part's root file; the compiled Rust, _core*.pyd, is put here by the build and git-ignored
      core/          time (moments.py) and the sessions a dataset states (sessions.py); later subjects, hashing, config, the registry of parts, errors
      data/          declarations, universes; the description of what a strategy reads (groundwork step 5); the source of synthetic data, synthetic.py, which moves into sources/ once a second source joins it (groundwork step 4); later kinds/, quality checks, symbology
      information/   the Context and the working copy; in Rust, the point-in-time index and the files of the copy, opened memory-mapped
      computation/   the feature builders, one file each, the total-return index, the alignment operators and the pretrained models among them (§11); learners/ (stage 4)
      decision/      a strategy's side, all in Python: what holds a run and asks the strategy at each of its moments (runner.py, until the strategy runner replaces it), and execution/, the execution policies a strategy names, one file each, market orders for weights the first (market_orders_for_weights.py); later the reader of strategy files, the strategy runner, the rules that decide and the combinators (stage 4)
      broker/        profiles, and the account as a strategy is shown it, with the check that it balances; in Rust, the broker itself: orders, fills, the account, and models/, a folder for each question with a file for each model (§13)
      engine/        backtest specs, and what hands a run to the core; in Rust, the engine itself: the run's clock, which alone holds the bars (`clock.rs`), the loop, the check of the time rule, and the recording (stage 5). Where each Rust part sits is settled when its first file is written
      evaluation/    metrics/, baselines/, comparisons, ranges, bands, montecarlo/, regimes/ (stage 5)
      stores/        strategy store, analysis database (stage 5)
      backtester/    sweeps, walk-forward choosing; many runs at once, as threads in the core or as processes (O27) (stage 5)
      checks/        two worlds, selftests/ (stages 4 and 6)
      reporting/     summary card, reports, charts, viewer/ (stage 5)
      cli.py         the command line (stage 7)
    tests/           laid out as the product: pipeline/, and dokimos/ with a folder for each part of the package, as core/, data/, information/, broker/ and engine/; in each, test_<module>.py for pytest, <module>.rs for cargo test; conftest.py
```

### 22.2 What each folder holds

`research/` holds what is still being researched: parts whose design is not decided or not settled, such as strategies and sweeps. `development/` holds what is decided and only has to be implemented, and it is implemented there, and nowhere else first. A part moves from `research/` to `development/` once its design is settled.

**Only the product goes in `development/`, and only when it is needed** (D86). Its folders are organised by what each part is: each folder is one part that means something, nested as the parts are, and no folder only wraps another. They are organised by concept, not as flat as possible, so that the product stays in order as it grows. The package is directly in `development/dokimos/`, and the tests are in `development/tests/`, laid out as the product, apart from the product's code. The Python code never imports them. A Rust test file is compiled with the file it tests, which names it: `broker/models/fees/by_parts.rs` names `tests/dokimos/broker/models/fees/by_parts.rs`. Setup that is not the product (the build files, the Rust version pin) lives in `archive/infrastructure/`, and the build from there into `development/` works.

**Nothing is created before it holds real code:** no placeholder functions, no empty folders, no library installed before code uses it. A file is created only when it is written, one at a time. One exception: the folders of `development/pipeline/` exist before their files, as the empty `market/` folders of `collect/` and `load/` do.

**The package's Rust sits beside its Python** (D105): the engine's in `engine/`, the broker's in `broker/`, the point-in-time index in `information/`. It is one Rust library, its root file `development/dokimos/lib.rs`, its build files in `archive/infrastructure/`: it is all DOKIMOS, and being written in Rust is no reason to sit apart. Run from `archive/infrastructure/`, maturin compiles the library, puts the compiled core in `development/dokimos/` and installs the package into `.venv`, so `import dokimos` works from any folder.

### 22.3 Each part uses only the parts beneath it

`core` is at the bottom, then `data`, then `information`. The broker sits on these, and the engine on the broker. The strategy runner holds a run of the engine and the Context: it moves the run forward to each decision and hands it the orders decided, so the engine calls nothing above it (§12.2, §14.1). The parts a strategy names, the feature builders of `computation` and the rules and execution policies of `decision`, use only what they are handed. Backtests, evaluation, stores and reports sit on top; the backtester calls the metrics and the stores, so it sits above them (§6.1).

A part never imports a part that uses it, so each can be read, tested and replaced on its own: the information layer knows nothing of the broker, the broker nothing of the engine, and the engine nothing of the strategies. The package holds no global state that a run changes (§21.3). No test enforces the order: that would be a static check of the code (§21.8).

---

# Part III. The datasets

## 23. The refined S&P 500 set

The refined S&P 500 set and the data pipeline that builds it: what the set holds, the rules it is built by, its sources and their order of trust, its settings, and the cases of the data each rule exists for. What holds for any dataset is §9; how the Context serves the set is §10.

- What is decided and not built yet says so. What is still open is named where it arises and stated in §27.2; what is left for the gold set and later is §26.1.
- Numbers are measured on the raw files over the window, unless a line names another source.
- A row is **marked** when its `doubts` column names a doubt. There is no other column for marks.

### 23.1 What it is

| | |
|---|---|
| What | S&P 500 members and SPY: one-minute bars, daily bars, corporate actions, index membership, and which ticker meant which security |
| Which securities | every security that was a member on any day of the window, kept for its whole life of exchange trading in the window, before it joined and after it left. With SPY, 609 securities |
| Window | 2021-01-04 to 2026-03-31: 1,316 market days, 10 of them half days |
| Hours | minute bars from 04:00 New York time to four hours after the session's close on market days: 20:00, and 17:00 on a half day; a bar that starts at that end is outside. The set's `sessions` table states both ends for each day (D109, §9.5). Daily bars describe the regular session |
| Tier | refined: checked as far as the downloads allow (D80, §9.2). A cleaner gold set, made with more data, comes later (E25, §26) |
| Folder | `archive/data/refined/sp500/` |
| Built by | the data pipeline in `development/pipeline/` (§23.6) |

- **Why this window.** It is the years for which the set can be built from two full minute sources, while still leaving enough data to test on.
- **Why it comes first.** Everything else in DOKIMOS is judged on this data, so it is built by code that stays, reviewed step by step, with every mark it carries explained. For now it is a set that is complete and known to work; more history and more sources come later, with stricter checks.
- **Whole life means exchange trading.** Trading off the exchanges (OTC) after a member leaves is outside the set for now (§26); the exit row says what the holder kept (§23.10). Reason: before 2024-11 those days are held, under the ticker of the day, only by the second minute source; they would need links entered by hand (FRC to FRCB, SIVB to SIVBQ), and they add noise to identify.
- **The set is chosen with hindsight.** It holds every security that was a member at any time in the window, removed members included, so it has no bias towards survivors; 6.9% of its security-days fall before a security joined and 6.0% after it left. A strategy that wants the members of each day reads them from the set's membership (§10). One that looks beyond the members of the day finds only securities that were members at some time in the window; a wider set, such as the gold set, holds the others.
- **Only membership is about the index.** `sp500_membership` is the one table specific to the S&P 500. The others are ordinary US market data that for now hold only members and SPY.

**What the set holds** (one build of the whole window with the checks on takes about 23 minutes):

| Table | Rows |
|---|---|
| `securities` | 609 |
| `ticker_history` | 637 |
| `ticker_details` | 621 |
| `sp500_membership` | 609 stays of 608 securities; 662,676 member days |
| `bars_1min` | 292,356,282, in 63 monthly files (3.8 GB) |
| `bars_1day` | 761,744, in 6 yearly files (14 MB) |
| `splits` | 53 |
| `spin_offs` | 31 |
| `cash_dividends` | 9,289 |
| `stock_dividends` | 0 |
| `exits` | 37 |
| `sessions` | 1,316 |

88 files: the tables' 79 (293,131,228 rows), the seven tables of the rows left out (106,364 rows, §23.13), the record of the raw files read and the legend; beside them `file_identifiers.parquet`.

### 23.2 The rules it is built and checked by

**Rules for the data.** The set follows what §9 asks of every set: no fixed belief about single cases (D88); sources weighed by a stated trust; nothing dropped, filled or fixed without a record; a correction is a hand-entered row with its evidence, never a line of code; data folders hold data only; raw files and hand-entered records change only at your word, and the build replaces its own set (D103). For this set besides:
1. **The truth is what a trader on the day could see and do.** Where the data shows it, it is kept as it was, even if it looks odd. Two exceptions: trades the exchanges later cancelled are not in the bars, though they were on the public feed (D133, §23.8), and the backing test of second-source minutes may look ahead (§23.8).
2. **The largest error counts more than the average.** Sources are judged against each other and against values found online, for every ticker and all the time. A source whose faults are rare but large and fill whole series comes after one whose faults are more frequent but small (§23.3).
3. **The rows a step leaves out are written beside the set,** each with its reason, whatever the checks' switch says (§23.13).
4. **Checks inform; they never stop the build** (§9.6). No pass or fail limits are fixed in advance; checks are added one at a time, and only those needed. What stops a build is a fault of the recipe or of the input's form, never of the data: a recipe that leaves a choice unstated, names a source that cannot work where it is named, holds a known case that names what its table lacks, or has a table that cannot say what it holds for the legend; and a read that cannot be sure what a value means (§23.6).
5. **The build should not limit what can be done later.** Only the sets in use are coded, this one and the macro set (§24), in a pipeline that can grow to other kinds of data (§9.2).

**Rules for how the work is done,** besides those of every step (§25.2):
1. **One source at a time,** naming only the datasets in play: their number and their quirks are overwhelming otherwise. Claude explains what a file does and why, writes that one file, and waits for your review.
2. **Show real data.** "What does it look like" means real columns and real rows. A structure is explained before it is made.
3. **A part is written when its caller can be named**: a line the real build runs, or a decision of yours. What two parts share is lifted out on the day the second is written, from the two of them.
4. **Proof by rebuilding.** When shared code changes, the whole window is built again from raw and compared with the build before, row by row and value by value, to show that nothing moved.
5. **Every assumption and reasoning is kept.** Four things hold against the code, checked by audits each checked by a second: steps never import each other; no source's name appears in any logic; raw files are opened only in standardise; no check stops the build.

### 23.3 The raw sources

All raw data is in `archive/data/raw/` (§9.3). Each source is taken one at a time when building.

| Source and folder | What it gives | Its part in the set | What to watch for |
|---|---|---|---|
| Alpaca minute bars `alpaca/bars_1min` | `t, o, h, l, c, v, n` (trades), `vw`, `symbol`; every member from 2016-01, 04:00 to 20:00; the public feed of all US exchanges (SIP), the fullest, with trade counts | the main minute source; its minute bars also give the days each ticker traded | tickers as traded that day; rows unsorted; one folder per month, split at midnight UTC; five broken dates; no bar after 18:00 on most Fridays until 2023-05-26; each auction's shares counted twice in 2021 and 2022, and on some days every trade twice; trades reported at old prices outside the session; a third of closes finer than a cent; a bar is made only from trades that count for a price |
| Hugging Face minute bars `finnhub_hf/bars_1min` (the set `mito0o852/OHLCV-1m`, Finnhub's bars) | `timestamp, open, high, low, close, volume, ticker`; every member from 1992; no trade counts | the second minute source: fills a minute Alpaca lacks where the other datasets back it; prices what trades only off the exchanges before 2024-11 | thinner than Alpaca: rounds to the cent and leaves trades out; keeps trades the exchanges cancelled; makes bars of late reports at the day's closing price; holds some minutes in parts; absurd values (a high of 199,999.99); eleven dates with holes; files by New York month |
| IBKR minute bars `ibkr/bars_1min_rth`, `ibkr/spot_bars.parquet` | SPY from 2023-05 and sampled stock-days, session only: 752 security-days in the window | the witness of check 14 | prices restated for later splits; lower volume |
| Alpaca daily bars `alpaca/bars_1day` | as traded, unadjusted; all but three member tickers; its open and close are the auctions' prices | a daily source: third for prices, last for volume | zero-volume placeholder rows; fragments on its lost dates; single wrong highs and lows; volume counts each auction twice in 2021 and 2022; on some days its close is the last regular trade, not the auction's (§23.4) |
| Massive daily bars `massive/bars_1day` | unadjusted, four decimals (six for some highs and lows from 2024-11), from 2024-11-05 only | first for prices and volume | volumes with parts of a share from 2026-02-23; column types change from file to file. A source of its own, not Alpaca's feed again: the two share a mistake on 2 days only |
| Tiingo daily bars `tiingo/bars_1day` | unadjusted and adjusted, with `divCash` and `splitFactor`; 335 tickers | second for prices and volume, first for dividends, a source of splits; its adjusted series is the witness of total return | today's tickers for a whole history; dates written as midnight UTC; its PARA is another security from 2022-02-18 to 2025-08-06; rounds split factors and some dividends to three decimals; states a spin-off as a factor, as cash, as both or as neither; lacks some variable dividends |
| TradingView daily bars `tradingview/bars_1day`, `bars_1day_fix` | unadjusted; 562 member tickers still listed in March 2026; the full volume of the day | fourth for prices, third for volume. Kept because it is the only second unadjusted daily source on a third of stock-days | today's tickers. Some tickers resolve to another instrument (`IG:DOW` is the Dow Jones index, `XETR:DTE` Deutsche Telekom) or to a broker's own quote (AVB, HOLX, PSKY): only the feeds `Cboe One` and `OTC` are kept, a rule in its declaration (§23.6), looked at again if TradingView is downloaded again. Its two folders are read as one dataset, so a ticker-day both hold with different values counts as not held. It restates its past prices at some spin-offs; float noise (33.70000045); its PSKY series is partly another instrument |
| IBKR daily bars `ibkr/bars_1day` | one series adjusted for splits and spin-offs, one adjusted for dividends too; 550 tickers | last for prices, not given for volume; its two series are the witness of each dividend | a strong witness of the close and of prices in ordinary trading, and none of the official high, low or volume: by its own documentation its history leaves out trades away from the market's prices (block trades, trades priced by a formula), so its volume is about half; its open is the first trade; its adjustment is undone in reconcile, with the set's chosen splits (§23.9); the ticker is read from the folder name (SPY's two files have no `symbol` column); a company's whole history under today's ticker; renamed and delisted names missing |
| Alpaca corporate actions `alpaca/corporate_actions` | ten files: cash dividends, splits, spin-offs, mergers, name changes, stock dividends, unit splits | first for splits, spin-offs, stock dividends and exits, last for dividends; its name changes link tickers | some foreign companies' dividends after tax from 2023; records filed twice; a name change dated the day Alpaca processed it; when-issued lines among the name changes; a right's code filed as a buyer |
| Massive reference `massive/reference` | all dividends with declaration dates; all splits; lists of listed and delisted tickers with name, exchange, kind, CIK, FIGI and currency (`usd` for every ticker) | second for dividends and splits; the only source of declaration dates, exchanges, kinds and currencies | a renamed company's dividends under its later ticker; some of its "splits" are spin-off factors (§23.10); one list row per ticker, about its last holder |
| Hand-entered records `raw/manual/` | spin-offs, security links, cash dividends, stock dividends, splits and exits, each row with its evidence | records no download holds, and corrections where a company's own document shows the sources wrong (§23.10) | typed by hand: a slip is corrected in the file, never trimmed by code |
| Index membership `raw/sp500_membership.csv` | ticker as traded, first day, first day out, source; 1,278 rows | the one membership source (§23.11) | no announcement dates; 160 first days of 1996-01-02 are the start of the history it came from, not joining days |
| Yahoo `raw/yahoo/bars_1day.csv` | daily bars for 67 stock-days, kept as Yahoo gave them, with the day fetched and the address used | the second opinion on the 72 lone highs and lows (§23.9), kept as evidence; not read by the build, and whether to declare it is open (§27.2) | adjusts for later splits (TSLA by 3, NFLX by 10); 5 disputed days have no data there |
| FINRA `raw/finra/regsho_daily` | each ticker's daily volume traded away from the exchanges | meant as a witness for check 1 that a ticker traded on a day, not of its volume; not read by the build, and whether to declare it is open (§27.2) | sees the session only: no row on a day with trades only outside it (SVB 2023-03-10: 11.0 million shares before the open) |
| The `exchange_calendars` library | sessions and half days of an exchange (code `XNYS`) | the set's sessions (§9.5) | its sessions in the window are exactly the days SPY traded. It knows about twenty years back and one year ahead; the sessions read stops beyond that, and for an exchange that pauses at midday (Tokyo, Hong Kong), which the `sessions` table cannot state |

**Kept, but not used for this set:** the OTC folders (`massive/otc_bars_1min` and `ibkr/otc`, from November 2024) and Massive's list of OTC tickers, FINRA's short volume, the ALFRED macro series (the macro set's source, §24), and Tiingo's ETF folder. Massive's files cannot be fetched again on the free plan, so those held are kept.

**Trust, table by table.** Each table has its own order of trust, stated in the recipe with its reason. Trust decides only between equals (§23.6). A witness can back a value but is never taken as the value itself (§23.6); a judge, or the witness of a check, only informs. With the checks on, every build prints, for each source, how often it stands apart from what two other vendors agree on; where fewer than three vendors give a value (the minute bars, the spin-offs) nothing is printed. The order is yours to decide.

| Table | Sources by trust | Witnesses | Why this order |
|---|---|---|---|
| Minute bars | Alpaca, Hugging Face | none; IBKR's minutes, the daily sources and Yahoo's hours judge only | every judge sides with Alpaca's bars. Hugging Face's are thinner and add reports at the closing price |
| Daily open, high, low, close | Massive, Tiingo, Alpaca, TradingView, IBKR | the session's minute bars, for the high and the low | by how seldom each stands apart. TradingView comes after Alpaca though it stands apart less often: its faults are large and fill whole series (Paramount), and the largest error counts more than the average |
| Daily volume | Massive, Tiingo, TradingView, Alpaca | none | Alpaca comes last: it counts each auction twice in 2021 and 2022. IBKR's volume is another quantity, about half the others', and is not given |
| Splits | Alpaca, Massive, Tiingo; hand-entered corrections | none | Alpaca's records are all at Massive with the same ratio; Tiingo holds fewer and rounds to three decimals |
| Spin-offs | Alpaca, then hand-entered records | none | hand-entered records come last: they are for what the downloads lack |
| Cash dividends | Tiingo, Massive, Alpaca; hand-entered corrections | IBKR's two daily series | where the order decides and a company's own document says who is right, Tiingo has been right every time; it gives all the cash of a day as paid. Alpaca comes last: it gives some foreign companies' dividends after tax |
| Stock dividends | Alpaca; hand-entered corrections | none | the only vendor that files them |
| Exits | Alpaca's merger and unit-split files, then the hand-entered share-class conversions and exits | none | hand-entered records come last |
| The price of what was received | Massive's and Alpaca's daily bars, then Hugging Face's minute bars | none | a source named here must file a security under the ticker traded that day and keep prices as traded; the build stops if one does not. Hugging Face alone holds what traded only off the exchanges before 2024-11 |
| Index membership | the hand-kept file | none | one source |

### 23.4 Time: when a thing happened and when it was known

This is the centre of the dataset. The record, its known time and the time rule are §7 and §8; here is how the set states them.

- **A known time is never made up** (D96). Where no source gives one it stays empty. A guess such as "close plus ten minutes" is never stored as if it were a time.
- **A record with an empty known time is usable from the day it takes effect, never before** (§10). By that day it has happened and is public, so nothing is guessed. Uber joined the S&P 500 on 2023-12-18; it was announced on 2023-12-01, a date no file has. A strategy may count Uber as a member from 2023-12-18, but cannot react between the two dates. The pipeline itself uses the membership list, whatever its known times, to choose which securities go into the set.
- **A date without a clock time counts as known at the end of that date** in the market's own time zone, here New York, so it is never early.
- **Wherever happened and known can differ, the known time is stored.** Keeping the close's known time apart from the time it happened closes the worst leak in this data (below).

**The fields of a bar.** The open and the close are events: each has a time and a known time. The high, the low and the volume describe a range: a start, an end and a known time. The high, low and volume of a daily bar borrow the close's known time: they are final only once the last price is in, and the day's volume includes the closing auction. Minute bars have one time and one rule; daily bars carry the two known times as columns. Both minute sources give a bar one time, so a known time for each price of a minute bar would only copy it; a difference exists only between the day's official open and close and the minute each shows up in.

**Each table's declaration of times.** Each table's description in `shared/` states, for every value, whether it is a moment or a range, where its time comes from, and where its known time comes from; the set's legend writes them out (§23.13). The set's declaration for the Context states the same times, and a test holds the two together (§10). They are:

| Table | Value | Moment or range | Its time | Its known time |
|---|---|---|---|---|
| `bars_1min` | open, high, low, close, volume, trades | range: the minute from `start` | `start` to `start` plus a minute | the minute's end, by rule (no column) |
| `bars_1day` | open | moment | `start`, the session's open | `open_known_at` |
| `bars_1day` | close | moment | `end`, the session's close (13:00 on a half day) | `close_known_at` |
| `bars_1day` | high, low, volume | range | `start` to `end` | `close_known_at` |
| `splits`, `spin_offs`, `cash_dividends`, `stock_dividends` | the event | moment | `ex_date` | `known_at`: the end of the declaration date in New York where a source gives one (Massive does for dividends, and so does the hand-entered dividend file); else empty |
| `exits` | the event | moment | `effective_date` | `known_at`: empty, no source gives one |
| `spin_offs`, `exits` | the price of what was received (`received_price`) | moment | a spin-off's: the open of `received_price_day`; an exit's: the close of `received_price_day`, or the open of the first day after it that what was received traded (§23.10) | not stored: no earlier than that open or close. The Context serves it from the end of that day's hours (§10) |
| `ticker_history` | a ticker held | range | `first_day` to `last_day` | `first_day_known_at`, `last_day_known_at`: empty, no source dates a change of ticker in advance |
| `sp500_membership` | a stay in the index | range | `first_day` to `last_day` | `first_day_known_at`, `last_day_known_at`: empty, no source has announcement dates |
| `ticker_details` | a statement about a ticker | moment | `day`, the day it is stated for | `known_at`: when Massive last updated the row |
| `sessions` | the four moments of a market day | moment | each is the moment itself | not stored: the calendar gives no day on which a day's hours were announced |

**Minute bars: known at the minute's end** (D90, D117, §8.5). Everything in a minute bar happens inside the minute from `start` and is known at the minute's end: one rule for the table, no column. "Known at the start" would be early in a quiet minute, where the first trade can come 40 seconds in. Waiting for the minute's end is never early; its cost is that the open is seen up to a minute later, which matters only to a strategy that acts inside a minute on that minute's own open.

**Daily bars: the two known times** (D91, D96). They are worked out from the finished minute bars and stored, so the work is done once and can be checked.
- **The close** is known at the end of the busiest minute, in the 30 minutes from the session's close, whose low-to-high range holds the official close. The search covers 30 minutes because a close can show up many minutes late (Southwest, 2025-03-07: at 16:23, with 49% of the day's volume).
- **A doubtful pick**, found but not the busiest minute of all after the close, or holding under 1% of the day's volume, gets `close_minute_uncertain`. SPY carries it often, since it trades heavily after 16:00, and so do days with a large block traded after hours.
- **The open** is known at the end of the first session minute whose range holds the official open.
- **Which minute bars are read:** Alpaca's bar where Alpaca holds the minute, else the second source's backed bar, so on Alpaca's lost dates mostly the second source's. The second source's bar of a minute Alpaca holds is never read. The two sources come from the same public feed, so they are one witness of the minute.
- **No exact minute: the nearest thing first.** For the close: the latest minute, from the session's open to the end of the 30 minutes, whose prices come within the margin (0.1%) of the official close, never before the session's close, with `close_minute_approximate` (Incyte, 2021-09-21: a halt, last trade at 15:06, nothing until 17:25; the close counts as known at 16:00). For the open: the first session minute within the margin, with `open_minute_approximate`. Where no minute comes near, the known time stays empty, with `close_minute_not_found` or `open_minute_not_found`. The Context serves such an open or close only from the end of that day's hours, as the `sessions` table states them, and the read lists each value it served so (§10).
- **An exact match always comes before a near one.** Alpaca's wrong close can lie within a cent of the auction's minute; a margin applied first would keep the wrong close.
- **Alpaca's close that is not the auction's.** On some days Alpaca's daily close repeats the last regular trade (35 stocks on 2022-02-24; JNJ: Alpaca 158.24, the auction 158.14 in the 16:02 minute). The choice among sources takes the other sources' close (§23.9), and its minute is then found.
- **2022-02-24.** Alpaca's minute bars lack that day's closing auction, so some closes count as known later than they were (JNJ at 16:03, while Hugging Face holds the auction at 16:00): later, never earlier.
- **In the set,** 761,739 of the 761,744 daily bars state when their close became known: none before the session's end, one as it ends (Incyte), 84.6% a minute after it, 14.6% two to five minutes after, 0.7% six to thirty minutes after. The 5 that state none are days with no closing auction (§23.14). The open is known a minute after the session starts on 98.36% of days.

**What is stored.** Every known time is stored on a whole minute: the start of the minute after the one in which the price shows up. Disney's close of 2021-03-10 shows up in the 16:04 minute and is stored as known at 16:05:00; a known time not on a whole minute counts as a problem. A bar holds the trades from its start up to, not including, its end (D95, §8.5), so an order the broker has at 16:05:00 came before every trade of the 16:05 bar. Not the minute's last instant: 16:04:59.999999999 is exact as a whole number, but becomes 16:05:00 as a decimal number (JSON, JavaScript, a spreadsheet), and Python's own datetime drops its last 999 nanoseconds; a whole minute stays exact everywhere. The same reading holds for a dividend's known time, stored as midnight at the end of its declaration date.

**Late official prices are real.** The late closes are taken as they show: on those days there is usually no 16:00 bar, the late minute carries nearly all the closing volume, and the official close lies inside it. It is the NYSE (check 5): in 2022 PG's close showed up late on almost every day, XOM's on every day, AAPL's and MSFT's never. On a day with a late open the security has no regular minute bar before it.

| Year | Close shows up after the session's closing minute | Open shows up after 09:30 |
|---|---|---|
| 2021 | 29.3% | 1.3% |
| 2022 | 31.0% | 1.8% |
| 2023 | 23.6% | 3.0% |
| 2024 | 2.2% | 1.7% |
| 2025 | 1.5% | 0.8% |
| 2026, to March | 3.4% | 0.8% |

**Sessions are not told by the clock alone.** The minute that holds a late closing auction is after hours by the clock but holds the regular session's close; the same care applies to the opening auction, pre-market and half days. The minute bar is left as the source gives it, the auction mixed with a few after-hours trades; the daily row's `close_known_at` says which minute holds the close. The session is not stored: it is worked out from the time and the calendar when the data is read (D97, §8.2). Which single trade was reported late needs single trades (§26).

**The day's open and close are auctions,** each on the security's own exchange. An order for the closing auction must be in before its cut-off (NYSE by 15:50, Nasdaq by 15:55 for an order at any price), without knowing the price it will get; the exchange publishes the price, on the NYSE sometimes minutes later. A trader could neither know the close before it was published nor get it once the session had ended. A run does not simulate the cut-offs (§8.6).

**Why daily bars at all.** A strategy that trades during the session needs only the minute bars. One that trades in an auction also needs the auction's exact price: that trade sits inside one minute bar, mixed with others, and only the daily bar states it alone. Valuing positions from minute bars, off the official close, is a fault.

**The leak these times close.** Suppose a late close is given the time it was published as its own time, and `close_known_at` is set equal to it. Then every daily row has its close known when it happened, an order decided at 16:05 fills at that close, and positions are valued at stale prices. A backtest that treats the close as known at 16:01, trades towards it and leaves at 16:10 wins almost every trade (94% in March 2021). This must not be possible. The rules for the code:
1. never write a rule or code that sets a known time equal to the time a thing happened where the sources could show a difference;
2. never store a guess as a time;
3. find the minute from the bars, never from a time a file already carries;
4. a check on the finished set repeats the test and must find no way to read a close early (check 7, §23.12).

How a run uses these times, and which price an order gets from a minute bar or a daily one, is §8 and §13.

**Learners and the two times.** A learner reads normal bars for now; the times stay in the dataset, and the shape a learner reads is built by the strategy's feature builders (§11). A form that shows a learner which time belongs to which value is later work (E24, §26). It has three shapes, all built from the bar rows without loss: bars; one row per decision moment with each value's age; one list of single values sorted by known time, each with its own known time written out, a borrowed one included. Small tests on 20 securities in March 2021, with imposed delays, found that on single values the happened time carried the gain and the known time added nothing as an input, and that a month of bars goes to single values and back unchanged in a few seconds. Other fields (hospital records, feature stores, economic releases, radar) store two times and apply the known time as a filter; no paper was found showing that the second time helps a learner as an input. Rules read bars. Not tested: the published learners for lists of single values (they need PyTorch, which is added only when you agree), whether real lateness helps any strategy, and more than one month and 20 securities.

### 23.5 The files and their columns

| File | One row is | Columns | Key |
|---|---|---|---|
| `securities` | one security, for good | `security` (its name, §23.7), `security_kind`, `currency` (§23.7), `doubts`. Only what never changes: the ticker and day first seen are inside the name. The kind is the one Massive's ticker lists state (`CS` for a common stock, `ETF` for a fund), empty where no list row is the security's own | `security` |
| `ticker_history` | "security X was known as ticker Y from day A to day B" | `security, ticker, first_day, last_day, first_day_known_at, last_day_known_at, doubts`. An empty first day: it had the ticker before the traded days read begin, with no long silence to mark a start; an empty last day: it still traded after the window's last day (a last day after 2026-03-31 is left empty). A filled day is always a real traded day. The two known times stay though no source fills them: they are real, useful information | `security, first_day` |
| `ticker_details` | what a source states about one ticker of a security, for one day | `security, ticker, day, name, exchange, company_number, share_class_figi, known_at, doubts`. `day` is the list's own date for a ticker listed today, else the ticker's last traded day. `company_number` is SEC's CIK; `share_class_figi` a permanent identifier of one share class; either can be empty | `security, ticker, day` |
| `sp500_membership` | one stay of a security in the index: the market days in a row it was a member, whatever its ticker | `security, first_day, last_day, first_day_known_at, last_day_known_at, source, doubts`. First and last days are market days; an empty one means the stay began before the set or goes on after it | `security, first_day` |
| `bars_1min/month=YYYY-MM.parquet` | one minute in which the security traded | `security, start, open, high, low, close, volume, trades, source, doubts`. No average price and no session mark (D90, D97). Only `trades` may be empty | `security, start` |
| `bars_1day/year=YYYY.parquet` | one regular session of one security | `security, day, start, end, open, high, low, close, volume, open_known_at, close_known_at, open_source, high_source, low_source, close_source, volume_source, doubts`. `start` and `end` are the session's open and close | `security, day` |
| `splits` | one split of a security | `security, ex_date, new_shares_per_old_share, known_at, source, doubts` | `security, ex_date` |
| `spin_offs` | one security handed out to the holders of another | `security, ex_date, received_ticker, received_security, received_shares_per_share_held, received_price, received_price_day, received_price_source, pay_date, known_at, source, doubts` | `security, ex_date, received_ticker` |
| `cash_dividends` | all the cash a security paid on one ex-date | `security, ex_date, cash_per_share, currency, pay_date, known_at, source, doubts` | `security, ex_date` |
| `stock_dividends` | shares of the security itself paid to its holders on one ex-date | `security, ex_date, shares_paid_per_share_held, known_at, source, doubts` | `security, ex_date` |
| `exits` | one security given up, with one thing its holder received for it: cash, shares of another security, or both | `security, effective_date, cash_per_share, received_ticker, received_security, received_shares_per_share_held, received_price, received_price_day, received_price_source, pay_date, buyer_ticker, buyer_security, known_at, source, doubts` | `security, received_ticker` |
| `sessions` | one market day of the exchange | `day, pre_market_start, session_start, session_end, after_hours_end`: four moments in UTC, the end of each span not included | `day` |
| `rows_without_a_security` | one ticker of one raw dataset whose rows found no security, so did not enter the set | `dataset, ticker_column, ticker, rows, first_day, last_day` | `dataset, ticker_column, ticker` |
| `bars_1min_left_out` | one minute bar a source holds and the set leaves out | `security, start, open, high, low, close, volume, trades, source, reason` | every column |
| `bars_1day_left_out` | a source's daily volume, or a whole chosen daily bar, that the set leaves out | `security, day, open, high, low, close, volume`, the source of each of the five, `reason`. Where only a volume is left out, only it and its source are filled | `security, day, volume_source, reason` |
| `splits_left_out` | one split record, or one chosen split, left out | `security, ex_date, new_shares_per_old_share, source, reason` | every column |
| `cash_dividends_left_out` | one cash dividend record, or one day's dividend, left out | `security, ex_date, cash_per_share, source, reason` | every column |
| `stock_dividends_left_out` | one chosen stock dividend left out | `security, ex_date, shares_paid_per_share_held, source, reason` | every column |
| `exits_left_out` | one record of a security given up that the set leaves out, or merges with another record of the same exit | `security, effective_date, cash_per_share, received_ticker, received_shares_per_share_held, pay_date, buyer_ticker, source, reason` | every column |
| `legend` | one table, column, doubt, reason or statement of times (§23.4) | `table, kind, name, meaning`: the kind is table, column, doubt, reason or times; the meaning a sentence (§23.13) | `table, kind, name` |
| `raw_files_read` | one raw file the build opened | `file` (its path inside `raw/`), `size`, `sha256`: the fingerprint of its bytes (D119) | `file` |
| `file_identifiers.parquet` | one file of the set | its dataset, table, file, rows and size, `fingerprint_of_rows` (§9.4), and when the build ended (D84, §23.13) | `file` |

**What every table follows.**
- **The security's name, never a bare ticker.** Every table carries the security's name (§23.7); two securities used META in the window.
- **No row for no trade.** A minute with no trade has no row, and nothing is filled. The data cannot tell "no trade" from "missing": thin, expensive names (MTD, AZO, NVR, BKNG, TPL) leave many regular minutes without a bar, so a gap counts as no trade (D87).
- **Prices as traded.** Nothing is adjusted for a later split or dividend. Adjusted prices and the total return are built from the rows a strategy is handed, by feature builders (§11); today the Context works out the total-return index when read (§10). The total return is not a stored file; it is computed as a check (check 13).
- **One currency for each security** (D121): a security's prices and dividends are in the currency `securities` states for it (§23.7). The dividends' own `currency` column stays, and is checked against the security's.
- **Sources and doubts as plain readable columns** (D97, §7.3): `source`, or in the daily bars one for each value. Agreement shows only through the doubts `one_source`, `sources_differ` and `sources_split`; which other sources agreed, and their values, are not stored (open: §27.2).
- **Doubts.** Every uncertain row says so in `doubts`, a list of short readable names, empty when there is nothing to say. Each table's description lists the doubts its rows can carry, each with its sentence for the legend; a doubt outside that list is counted as a problem. The build counts each doubt per table and year: the rows whose doubts are not empty show what the gold set must improve.
- **"Still running" is an empty end**, never the year 2100 or a largest number: a check can miss an open end stored as a largest number.
- **One time format**: whole nanoseconds in UTC, never two units in one set.
- **Sorted by each table's key**, the security first (then the time in the bars); minute bars one file per month, daily bars one per year, every other table one file.
- **No clock time in a name**: never one like `D:ABMD@1992-08-31 00:00:00`.

**The doubts each table can carry.** The three doubts of the choice among sources have one meaning in every table that uses them (§23.6): `one_source` (only one source gives the value, or only sources of one vendor), `sources_differ` (two or more vendors give it and no two agree within the margin; it is the most trusted source's), `sources_split` (two or more vendors agree on the value taken and two or more others on another; what more vendors agree on is taken). The daily bars name them after the value (`close_one_source`, `high_sources_split` ...); the price of what was received after it (`received_price_one_source` ...).

| Table | Doubts and their meaning |
|---|---|
| `securities` | `security_kinds_differ`: its tickers are listed with different kinds, so no kind is stated. Where its list rows state different currencies, a doubt says so too (§23.7) |
| `ticker_details` | none: the column is there, and every row's list is empty |
| `ticker_history` | `first_day_rests_on_silence`, `last_day_rests_on_silence`: no rename record marks the day, only a long silence of the ticker; `rename_day_differs_from_record`: the record is dated on another day, and the day here is the one the bars show |
| `sp500_membership` | the three choice doubts, about whether the security was in the index on one or more days of the stay |
| `bars_1min` | `sources_differ`, `sources_split`; `from_a_less_trusted_source`: the most trusted source holds no bar for the minute and no other vendor confirms the one taken, which is in the set only because its prices lie within what the other datasets show that day, the day before and the day after. A bar only Alpaca holds carries no doubt (§23.8) |
| `bars_1day` | the three choice doubts for each of the five values; `open_minute_approximate`, `open_minute_not_found`, `close_minute_uncertain`, `close_minute_approximate`, `close_minute_not_found` (§23.4); `high_not_reached_in_minute_bars`, `low_not_reached_in_minute_bars`: the official value lies beyond every session minute, the open and the close, by more than the margin; `minute_bars_beyond_high`, `minute_bars_beyond_low`: a session minute goes beyond the official value by more than the margin; `volume_below_the_minute_bars_left_out`: a source's volume for the day was under a tenth of the session's minute volume and was left out (§23.9) |
| `splits`, `stock_dividends` | the three choice doubts; `not_seen_in_the_price`: from the last close before the ex-date to the open of the ex-date the price moved less like the event than like none; `no_price_to_set_it_against`: no daily bar on the ex-date or before it |
| `spin_offs` | the three choice doubts; the received price's three; `not_seen_in_the_price`; `no_price_to_set_it_against` (also where what was received has no price of the ex-date) |
| `cash_dividends` | the three choice doubts |
| `exits` | the three choice doubts; the received price's three; `far_from_the_last_price`: at the last close the price was nearer double or half of what the record says the holder received than to it, so the record may count something twice or state the shares for another number held; `no_price_to_set_it_against` |

A record with no announcement date gets no doubt for it: an empty known time says so alone, in every table.

**What makes a row wrong.** A rule about one row says only what cannot happen in a real market, not what the files happen to hold. Among them:
- bars: a high below the low; an open or close outside the low to the high; a price not above zero; a volume or trade count below zero; a minute bar's start not on a whole minute; a session that does not end after it starts; the open known at or before the session's start, the close known before its end, a known time not on a whole minute;
- corporate actions: new, received or paid shares per share not above zero; a split of exactly one share for one; a cash dividend not above zero; an exit's cash or shares below zero, a received ticker with no shares, a security given up on two days; a received price not above zero, or without its day and source, or of a day before a spin-off's ex-date, or where only cash was received;
- names and stays: a name not in the form `COUNTRY:TICKER@YYYY-MM-DD`; a last day before the first; a member day neither in nor out of the index; a stay that begins before the one before it ends.

The hand-entered tables accept zero (no cash, no shares, no new shares: nothing happened) and count only a value below zero. No rule is set on a dividend's dates: a payment before the ex-date and a declaration after it both happen in real markets. Zero volume and zero trades are valid values: a bar with no trade is legitimate, and what it means (a halt, or a placeholder of a ticker that belonged to no listed security) is for identify and reconcile. The volume and its source in a daily bar may be empty only with `volume_below_the_minute_bars_left_out`.

### 23.6 The pipeline

**What it solves.** The raw data is about 25 datasets from 9 sources, stored in five ways: by month, by day, by ticker, in arbitrary pieces, as one file. Adding a raw dataset must take a few lines, not a program.

**The steps** (D99). Transform's jobs are a menu (§9.2): a series with one source skips reconcile, a series not about a security skips identify.

| Step | Takes | Gives | Its rule |
|---|---|---|---|
| collect (extract) | the vendors | raw files as received | written when a strategy needs data the raw folder does not hold (§26); until then raw is taken as downloaded |
| standardise | raw files | tables in our form, by ticker, one source alone | the only step that reads raw; it changes no value |
| identify | tables by ticker | the same tables with the security beside the ticker, and `securities`, `ticker_history`, `ticker_details` | it uses each source's ticker habit (§23.7) |
| reconcile | one kind of table from several sources | one finished table with its sources and doubts | the only step that decides a value |
| validate | any table | counts and lists of problems | it never changes or stops anything |
| load | the finished tables and the rows left out | the files, the rows left out, the legend, the file identifiers and the record of the raw files read | the only step that writes (§23.13) |

**Tables are described once,** in `shared/`, in two forms. The source form is a table as one source gives it straight after standardise: by ticker, with only what a source can state (`SOURCE_MINUTE_BARS`, `SOURCE_DAILY_BARS` and the others). The finished form is the table of §23.5: by security, with what the later steps add. A description states the columns and their types, the key, which columns are worked out from others, which may be empty, what makes a row wrong, which doubts its rows can carry, and the sentences of the legend (§23.13). Besides these there are hand-entered forms with their own row rules (no cash or no shares is no problem there) and the member days of an index. The sessions have both forms, though they are about no security: the day with its open and close as the exchange's calendar gives it (`SOURCE_SESSIONS`), and the `sessions` table, which adds the two moments the set states (`SESSIONS`). Every step speaks these tables. The rules about one row live in the description and validate only counts: a separate list of rules could be used on the wrong table, and reconcile can read the rules without importing validate.

**A raw dataset is a declaration.** One small class per raw dataset states its table, folder and file pattern, which of its columns becomes which of ours, its vendor, what its ticker means (§23.7), and whether it restates its past prices at splits, so no recipe has to say so again. One base class, `RawDataset`, does the rest: it finds the files a period needs, reads only the named columns, renames them and brings the rows into the table's form (types stated, missing columns left empty, exact copies dropped, rows sorted). A dataset adds a method only for an oddity, such as Alpaca's time stored as text.
- It reads Parquet and CSV files, the reader chosen by the file's ending; a CSV file's columns are read as text and turned into the stated type.
- A row with no date is kept and counted. Reason: a filter by window drops such rows without a trace.
- Volume is a decimal in every source, since parts of a share trade now (Massive reports them from 2026-02-23); only the trade count is whole. A trade count stored as a decimal is rounded to a whole number.
- A read stops where it cannot be sure what a value means: a date or time text not in its one stated form (Alpaca's time, Tiingo's date, any `YYYY-MM-DD` date), a CSV value that is not a number, a file ending other than `.parquet` or `.csv`, a needed column missing. A missing column and an unknown file ending are named with their file; a bad date or number by its column and value. These guard the form of the input; they judge no value.
- **Standardise repairs only form**: empty text made an empty value, exact copies dropped, a row with no date kept and counted. Everything that needs the prices or another source is left as given for identify and reconcile: a record filed twice, a late or wrong date, a merger among the unit splits, two records that are a choice. Reason: a record filed twice cannot be told from two real events inside one source (Ford's two dividends of 0.15 on 2025-02-18).
- **Three rules of standardise change what comes through**, each told by the source's own fields and written in its declaration, not in the recipe: TradingView's rows on a feed other than `Cboe One` or `OTC` are left out (another instrument, or a broker's quote); Alpaca's merger readers take no buyer, nor its CUSIP, from a symbol that holds a digit (a right's code); Alpaca's name changes from a when-issued symbol get their own kind (§23.7).

**Surviving changes in raw.** Every read names its columns and its period, and files are found by pattern, never by a count or a fixed list (§9.2). A new column changes nothing; a needed column that is missing stops the step, naming the file and the column. Column types are stated, not guessed; rows are sorted explicitly before order matters. A day is put together from wherever its rows sit (the evening hour in the next month's folder). A dataset may grow with no change in the code: the choice takes any number of sources and names none, and nothing about what a source covers (dates, tickers, hours) is written in reconcile; a new dataset needs only its declaration in standardise and its place in the order of trust. Standardise notices a month with no file; a report of a missing day file or a shorter file, with what is then missing in the result, is not built yet.

**Reads go past the window on purpose:** the days each ticker traded (Alpaca's minute bars, 2020-09-01 to 2026-07-31); every daily source over those same days, and a source that restates its prices to the end of its files (IBKR's reach 2026-10-30, after splits that must be undone); split, spin-off and exit records to the end of their files. The daily sources' days outside the window feed the backing test's day before and after and the five-day reads of a shift at a spin-off, so prices after 2026-03-31 decide which second-source bars of 2026-03-31 are kept. The code says why for most of these reads, but not for the daily sources'.

**The recipe: `MarketSet` and `SP500`.** The recipe holds every choice and the order of the steps. `datasets/market_set.py` holds `MarketSet`, the common recipe of a market set: the tables it is made of, every step as a method, and their order. `datasets/sp500.py` holds `SP500`, a class that adopts `MarketSet` and states this set's choices, each with where its value comes from. A set that differs states a table, a step or the order of its own; a set that leaves a choice unstated stops when it is made. `SP500(raw)` is the set on one raw folder. `MarketSet` adopts `WrittenSet`, what every set shares (§9.2).
- Reason: every market recipe adopts a common shape, the tables of `shared/`, and may add to or adapt it; standardise is the same for all and hands on every cleaned column. Classes make a second or a differing set cheap (a differing set is a short subclass); nothing is built for other kinds of data before one arrives, and a new kind is then one class in one file.
- Where the form is weak: `market_set.py` is dense, one class, and a step reaches any of the set's choices through `self`, so its first line does not say which it uses. Identify fills its three tables in the common form, so a set that changes one states its own identify step; a set can state a whole step again and nothing finer; `market_set.py` prints its counts in the middle of three steps; the tests' small sets adopt `SP500`.
- For the day news comes: the shared choice compares numbers and news is text; `TICKER`, `SECURITY` and the ticker lookup sit under `market` folders; nothing says how a market set hands its lookup to a news set; a story about no known security is only counted in a printed line.

| `SP500` states | Value | Where it comes from |
|---|---|---|
| window | 2021-01-04 to 2026-03-31 | the years two full minute sources cover, with enough left to test on |
| also wanted | SPY | it trades every market day, and identify needs one ticker that does, to count market days (the silences and the 2 days of fix 1) from the traded days |
| country, exchange | US, `XNYS` | the sessions come from the exchange's calendar |
| index membership | `sp500_membership` from the hand-kept file | one file, made by hand from two histories and checked against S&P's own documents |
| security links, ticker lists | Alpaca's name changes and the hand-entered links; Massive's listed and delisted tickers | §23.7 |
| the days each ticker traded | Alpaca's minute bars, 2020-09-01 to 2026-07-31 | they hold every day each ticker traded, whatever company used it; a first or last day near the window's edge is known only with a long silence beyond it |
| long silence, and the reach of a received price | 63 sessions (D133) | the exchanges' own waiting time before a ticker goes to another company (§23.7, §23.10) |
| days a record may follow a last trade | 2 market days | in the files a merger, or a record on a rename day, comes at most 2 market days after the security's last trade |
| hours | from 04:00 New York time to four hours after the session's close | the exchange's own hours (§9.5) |
| orders of trust and witnesses | per table and per daily value; whether the minute bars witness the daily high and low | §23.3 |
| margins | prices 0.1%, volumes 1%, ratios 0.1%, dividends 1% | below |
| a shift at a spin-off is read from | 5 days on each side | one bad price of a source then neither makes a shift nor hides one (§23.9) |
| the closing minute is looked for | 30 minutes from the session's close | the close can show up many minutes after it (§23.4) |
| least percentage of the day's volume in the closing minute | 1% | under it a minute is hardly the closing auction, and is doubted |
| least percentage of the session's minute volume in a daily volume | 10% | §23.9 |
| least percentage of the day's securities that trade in the opening minute, and of those in the minute after | 80% and 50% | check 19 (§23.12). Each lies between what the data shows: at the open at least 89% trade, and at least 69% as many in the minute after; before the open no minute that trading follows holds over 71%, and after a basket reported late a tenth as many trade |
| hand-entered corrections | splits, cash dividends, stock dividends | only for a day where a company's own document shows the sources wrong (§23.10) |
| known cases | 45 | §23.12 |
| witnesses of the checks | Tiingo's adjusted series (total return); IBKR's minute bars | §23.12 |

**The order of a build** (`pieces_in_order`). A piece is one table whole, or one month of minute bars or of daily bars; each piece is handed to load as it comes.
1. Identify: the securities, the ticker history and the ticker details. With the checks on, the guard of records placed after a last trade runs right after it. Then each index's membership, and the sessions.
2. The spin-offs chosen, then the splits chosen, with the hand-entered corrections.
3. Each daily source read once, from 2020-09-01 to 2026-07-31 (a restating one to the end of its files), put back on the traded scale with the chosen splits, its shifts at spin-offs undone.
4. The ranges that back a second-source bar: the daily sources that keep prices as traded, and a pass over Alpaca's minute bars, month by month. With the checks on, IBKR's minute bars, the witness of check 14, are read here too.
5. Month by month: the month's minute bars, then its daily bars, then the month's checks. Only one month of minute bars is held at a time: a join over the whole set runs out of memory.
6. The exits chosen; the price of what was received, for the spin-offs and the exits at once.
7. The spin-offs and splits set against the price; the cash dividends, stock dividends and exits; each handed out. The dividends come after the daily bars, because their witness needs the set's closes.
8. With the checks on, the checks of the whole set (§23.12).

Alpaca's minute bars are read three times: for the traded days (by ticker and day only), for the ranges, and for each month's choice.

Each step can be run alone and run again, in no fixed order of reruns. Every choice of reconcile is visible in one place, the recipe; the three rules of standardise above sit in the sources' declarations. Steps never import each other; they import only `shared/`. Inside a step its files may share modules of that step (for example `standardise/raw_dataset.py`, `reconcile/choice_among_sources.py`, and `reconcile/market/bars_1day.py`, which the corporate actions use). The recipe passes the tables from one step to the next.

**How a value is chosen between sources** (D98). One rule, in `reconcile/choice_among_sources.py`, names no table and serves every table: the minute bars (the four prices compared together, the volume and trade count coming with the bar taken), each daily value, splits, spin-offs, cash and stock dividends, exits, member days and received prices.
- **The vote.** Each value is the number the most vendors agree on. Between numbers equally agreed on, the one more vendors give as the very same number; between those, the more trusted source's. So trust decides only between equals, and when no two sources agree. Reason: a rule of "the most trusted source's among those another source agrees with" lets two trusted sources that share a mistake win against three others (Verizon's low of 2026-01-08: 10.60 at Massive and Alpaca, 40.06 at TradingView, IBKR and in the minute bars). Its weak side, three poor sources sharing a fault outvoting two good ones, is answered by a doubt: `sources_split` marks a value taken while two or more other sources agree on another (Meta's high of 2025-12-12, §23.9).
- **The very same numbers first.** JNJ, 2022-02-24: Alpaca 158.235, TradingView and IBKR 158.14, all within the margin; 158.14 is taken. No rounded number is taken where two sources give the very same other one.
- **Sources of one vendor count as one.** They do not back each other. Each declaration states its vendor, and which sources share one is worked out from them. Alpaca's daily bars and the minute bars are of one vendor: the minute bars as a witness take the vendor of the most trusted minute source. Reason: Alpaca's daily and minute bars are not the same numbers, but they share their vendor's faults: counted as two, Alpaca's bar would win highs such as Mastercard's 423.99 on 2023-01-24, a price of that morning's exchange fault, against 390.00.
- **A witness backs a number and is never taken.** A day only a witness holds does not become a row. A witness is a role of its own, so "never taken" holds by construction.
- **A source that holds one key twice, with different values, says two things at once**: it counts as not holding that key, and the other sources decide.
- **Every case the vote does not settle carries a doubt**: `one_source`, `sources_differ` or `sources_split` (§23.5). The one exception is in the minute bars: a bar only the most trusted source holds carries none (§23.8).
- **An empty value in a key matches an empty value** when the sources' rows are set side by side, so that a cash exit two sources hold is one row.
- **Two numbers agree** when they lie within the margin of each other, measured as a percentage of the smaller of the two.

| Values | Margin | Why |
|---|---|---|
| prices: bars, received prices | 0.1% | a cent is nothing for a share at 1,000; the two minute sources need it, since the second rounds to the cent and leaves trades out: within 0.1% they agree on nearly every shared minute, and never differ by over 1% |
| volumes | 1% | sources that count a day's trades a little differently still agree within it |
| ratios: splits, spin-offs, the cash and shares of an exit | 0.1% | a source can round a ratio to three decimals; no two sources of exits exist to measure another margin on |
| dividends | 1% | cash worked out from a witness's prices still agrees within it, where at 0.1% the witness would often stand apart |

The margin changes no stored value: it decides only whether a value counts as confirmed or gets a doubt. An exact match is always tried first. Every margin is a percentage of the price and never an amount; never one cent, a half cent or 0.01% of the price. Some tests use no margin: whether a bar after the close only repeats a day's close (§23.8); the price tests of splits, spin-offs and stock dividends, which ask whether the price moved nearer the record than no move (§23.10); the witness test of lone dividends, which asks whether the witness shows cash nearer to none; and the exit test, which uses double or half.

Each reconcile piece takes the table it fills: the table says its key and its columns, the reconcile piece names the values compared, and the other columns come along from the source taken. A set that wants a split's CUSIP adds the column to its own description of `splits`. With no source of a kind, the table comes out empty with its columns.

**Checks and the switch** (D99). Each step checks its own result as it runs, and reports. One switch, `MarketSet.checks`, on by default, turns them off; the rows left out are written beside the set whatever the switch says (§23.13). Every source's rows are counted against their own table where they are read (`rows_of_a_dataset`): a key held twice, an empty value where one must be filled, each problem the table names. Rows read twice are counted once, with one exception: IBKR's split-adjusted series is counted as a daily source and again as the dividends' witness. On the real files the counts show two known problems: Hugging Face's minutes held in parts, and Xerox's spin-off filed twice by Alpaca. The checks of the whole set are §23.12. Tests of the code itself sit apart in `development/tests/` (D86) and are run by hand.

**The layout.** A file is created when it is written; there are no empty files. The folders were laid out before their files (§22). File names say what a file holds; no file is called `general.py`.

```text
development/pipeline/
  shared/       table.py  file_tables.py
                market/  bar_tables.py  corporate_action_tables.py  security_tables.py  membership_tables.py  session_tables.py  left_out_tables.py
                macro/   observation_tables.py (the macro set, §24)
  collect/      the collectors (later work, §26); its market/ folder exists, empty
  standardise/  raw_dataset.py
                market/  alpaca.py  hugging_face.py  massive.py  tiingo.py  tradingview.py  ibkr.py  manual.py  exchange_calendar.py
                macro/   alfred.py (the macro set, §24)
  identify/     market/  securities.py  ticker_lookups.py  ticker_details.py
  reconcile/    choice_among_sources.py
                market/  bars_1min.py  bars_1day.py  corporate_actions.py  membership.py
  validate/     problems.py
                market/  membership_checks.py  bar_checks.py  source_checks.py  corporate_action_checks.py
                         daily_bars_against_the_minute_bars.py  known_cases.py  total_return_checks.py  minute_bar_checks.py  session_checks.py
  load/         table_files.py  build_record.py  legend.py  written_set.py; its market/ folder exists, empty
  datasets/     market_set.py (MarketSet)  sp500.py (SP500)  sp500_known_cases.py  macro.py (MacroSet, §24)
development/tests/pipeline/   test_standardise.py  test_identify.py  test_reconcile.py  test_validate.py  test_load.py  test_sp500.py  test_macro.py
```

**One number through it.** Apple's close for one day: collect downloads it from Alpaca and Tiingo; standardise gives both the same column name; identify works out which security "AAPL" meant that day; reconcile compares the two and notes that they agree; validate checks that it lies between the day's low and high; load writes it.

### 23.7 Identify: which security a ticker meant

Identify has two jobs (D100): to work out who the securities are (`securities`, `ticker_history`, `ticker_details`), and to put the security on every row of every source table, beside its ticker. The ticker stays.

**It works only on what the recipe asks for.** The recipe hands identify the tickers and periods it wants: the membership's stays, and SPY. Identify never learns what the S&P 500 is. It works in two passes. First, from the wanted tickers it follows the rename links both ways until no ticker is added (AAXN and GAP come from the links alone). Second, it divides and joins those tickers only, keeps the securities a wanted stay falls in, and names those. Another company under a needed ticker (LandBridge under LB from 2024-06-28) is told apart and gets no name and no row. Reason: the rename records reach no further than the wanted tickers, so a name for another company would rest on nothing. Every later read asks only for the kept securities' tickers: filtering where data is read, as early as possible, with no step of its own. A read by ticker and period would save too little to be worth a second kind of read.

**Records say who; the bars say when.** A ticker's traded days are divided into stretches where a rename record says the ticker changed hands, and where the ticker is silent for a long time. A rename can bring another security into a ticker (ACE into CB, 2016; PEAK into DOC, 2024) or take its security away while the ticker trades on for another (the old IAC, to MTCH, 2020-07-01). Rename links join stretches into securities.
- The day of each division is read from the bars, since a record's date can be wrong: Alpaca dates IIVI to COHR 40 days late. Such a row gets `rename_day_differs_from_record`. A rename whose new ticker never trades keeps an empty day, so that it can be counted.
- A merger record divides nothing by itself; the silence that follows it does. So a record the bars contradict cannot split a security (HES's merger record of 2024-09-30; HES traded until 2025-07-18).
- Two renames that claim one stretch are both refused, each with a notice: a true tie is lost each time, the price of not guessing.
- A stretch is one row of a small table (ticker, first day, last day). No bar file is split; a bar finds its security later, through the lookup.

**A long silence separates; a short gap never does** (D133). The length is a setting of the recipe, counted in sessions: 63 sessions, about 90 calendar days, the exchanges' presumed waiting time before a symbol goes to a new security (their shared symbol plan, amended 2016; the releasing exchange can waive it). On today's files any value from 6 sessions up to 658 gives the same stretches: the longest gap inside one security is 5 sessions (IIVIP), and the shortest silence that alone separates is INFO's 658. A ticker that passes to another company within 63 sessions with no record is joined to it, and only the silence doubts on its days say so (AI, which passed to an unrelated company in 31 sessions in 2020, comes out right only with that link entered by hand).

**Silence is a sign, not a proof.** No length is safe in general. A company can stop with no record (ABMD, KLG, ZIMV, the three failed banks) and its ticker later go to another company with no record either; a company can be silent for a month and stay one company (LK, 2020); a ticker can pass to another with no pause at all (CB 2016, IAC and MTCH 2020). So every first or last day that rests on silence alone keeps a doubt (`first_day_rests_on_silence`, `last_day_rests_on_silence`), until a source states who held a ticker on a given day (E26, §26). Each change of CUSIP inside a stretch was traced to the same company with a new number; a stretch with no CUSIP statement cannot be checked so.

**Rules across rows**, which hold on the real files: no ticker means two securities on one day; no security has two tickers on one day; a blank first day is always a security's first row, and a blank last day its last. The build does not count them: the ticker history counts only a last day before its first. Every part sorts for itself (the tests hand over days newest first).

**A when-issued line is not part of a security.** The when-issued lines among Alpaca's name changes (`OGN.WI`, `BBWI.WI`, `WBDWV` and the others) get their own kind, told by the symbol (`.WI` at the end, or five letters ending in V), and identify joins only renames. Reason: BBWI.WI and LB traded on the same days at different prices (64.00 and 79.92 on 2021-08-02), and one security cannot have two tickers on one day.

**Names** (D83, D100, §7.2). `US:FB@2021-01-04` reads "the US security that traded as FB on that day".
- The day is the later of the first traded day of the security's first stretch and the window's first day, with the ticker it had then. A security that traded before the window is named for 2021-01-04 even if it did not trade that day. DoorDash, first traded on 2020-12-09, is `US:DASH@2021-01-04`; its rows still show the real first day.
- One security is named by the set before the day in its name: Millrose, handed to Lennar's holders and an index member from 2025-01-21, is `US:MRP@2025-02-07`. Nothing is given away by it: Lennar announced on 2025-01-10 that Millrose would first trade on 2025-02-07, so the day in the name was public before the set first names the security.
- The names are provisional until the registry of permanent names reads and keeps them (§7.2). Until then each build makes the names afresh from the window's first day: a name holds only while that day does, and a rebuild with an earlier first day would rename every security.
- A name given twice would show a fault in the data or the code. Identify reports each name given to more than one security, before the names are made unique (`names_given_to_more_than_one_security`); such securities would still share one row of `securities`. None in the window.
- Companies get no names of their own yet (D83): SEC's CIK and the share-class FIGI are columns of `ticker_details`, carried as a second witness of the ticker history and not yet judged with.

**What a ticker means in each source.** Sources use tickers in three ways; each declaration states one, and from it identify makes one small lookup per source: "from this day to that day, this ticker points to this security" (`security, ticker, from_day, to_day`). On 2021-03-10, COR closes at 111.83 at Tiingo, IBKR and TradingView, which is Cencora (then traded as ABC), and at 114.08 at Alpaca (CoreSite).

| Meaning | Sources | Lookup |
|---|---|---|
| the ticker of the day | Alpaca's minute and daily bars, Hugging Face's minute bars, Massive's daily bars | the ticker history itself |
| the ticker of the day, for records | Alpaca's records, Massive's dividends and splits, the hand-entered files | the same, with two fixes |
| the last ticker | Tiingo, IBKR, TradingView | each security under its last ticker for its whole life; a ticker that is the last of two securities goes to the later holder |

- **Fix 1.** For 2 market days after a security's last trade under a ticker, the ticker still points to it, unless anyone trades under it. Reason: a merger is dated after the last trade, and a record on a rename day is filed under the old ticker; such records come 1 market day after, or 2 (CTLT, ANSS, WBA, JNPR's second). A guard lists every record the fix placed with no name change or exit of that ticker in those days; with the checks on it runs right after identify, and on the real files lists none.
- **Fix 2.** On the quiet days before a security starts trading under a ticker, after the 2 days of the company before, the ticker points to it, but only if the security had another ticker before. Reason: some dividends are filed under a ticker the company took later (Anthem's of 2021 under ELV).
- **No case-by-case rule** (renamed, bought or failed, each read its own way). Built from our own companies' events, such a rule puts records on the wrong company (Frank's International's reverse split under FI goes onto Fiserv). Who traded a ticker is known for every company; what happened to a company is known only for ours.
- **Massive's dividend list is read like every other record**, by the ticker of the day for records. No rule about a later ticker reads it right: its COR holds Cencora's dividends from 2021, its DOC Physicians Realty's.

**Putting the security on the rows.** One lookup works for every source and every ticker column, from the row's ticker and day; the build adds `security`, `received_security` and `buyer_security`. The security links are used by ticker inside identify and get no security column. A row that fits no lookup row, or two, keeps an empty security; no row is doubled or lost. A row with no day finds no security. Zero-volume placeholders of tickers that belonged to no listed security find none. The rows left without a security are written beside the set on each build, in `rows_without_a_security` (§23.13).

**Records under a ticker that meant no security on their day.** Mergers dated the day after the last trade, records filed under the old ticker on a rename day (the LB spin-off, the FI split), and dividends filed under a company's later ticker: a plain lookup loses them, and the two fixes place them. Twelve records of our companies keep no security and are listed in `rows_without_a_security`: six that Massive filed under a ticker another company traded that day (Cencora's under COR, Cabot's under CTRA, NortonLifeLock's under GEN), which Alpaca holds under the ticker of the day, so nothing is lost; and six dated outside the fixes (the IIVI to COHR rename, dated 40 days late; dividends of WWE, FLIR, DFS and KSU dated 3 to 12 market days after the last trade). Better data, or a hand-entered record, would place them.

**Spellings.** Our spelling is Alpaca's and the membership file's: a share class follows a dot (`BF.B`). A source that spells otherwise states its rule, and the reader brings the tickers asked for back to our spelling (Massive's dividend list writes `BFB`). If a source's spelling could mean two of the tickers asked for, its rows are left as written, with a notice. There is no name list of test symbols: only the tickers asked for are read (name patterns also catch two real securities, IBO and TEST).

**The days each ticker traded** come from Alpaca's minute bars, from 2020-09-01 to 2026-07-31 (the set names the datasets, `traded_days_datasets`). Identify decides no value, so it uses one dataset of one source and leaves comparing sources to reconcile. Minute bars cover the set's hours; daily bars miss the days with trades only outside the session (SIVB 2023-03-10, FRC 2023-05-01, HES 2025-07-18).

**The ticker details.** Massive's lists hold one row per ticker, about its holder when they were downloaded, or its last one. They give a name, an exchange, a kind and a currency for a ticker's latest stretch, not a history.
- Each row is looked up on the ticker's last traded day; a ticker listed today finds a security only if it still traded on the last day of the data. The assumption, stated in the code: the traded days end three months before the lists were made, so a ticker that changed hands in between is read as its old holder's.
- They are a table of their own, not spread over `ticker_history`: names and exchanges change while a ticker stays, and spread over its rows they would say NYSE for Coherent's 2022, when it was on Nasdaq. `known_at` is when Massive last updated the row, which keeps a 2026 statement out of an earlier decision.
- Massive's own delisting day is read into the source table, not stored: it is often empty, and two weeks late for SVB and Signature Bank.
- A security's kind is the one kind its tickers are listed with; where they state several there is none, with `security_kinds_differ`. IHS Markit (INFO, now a fund) and EchoStar (SATS, now a preferred share) have no row of their own in today's lists, since another company has taken their ticker, so they have no kind and no details.
- **A security's currency** (D121) is taken the same way, from the list rows that are its own. Massive's lists state one for every ticker (`usd` for all), and no other source states a currency for a security. Where the rows disagree the column stays empty and the row says so in its doubts. IHS Markit and EchoStar get theirs by hand, one row each with its evidence, in `raw/manual/currencies.csv`: their annual reports list them on the New York Stock Exchange and on Nasdaq, and state their worth in dollars. A row entered by hand counts as one more row of the security's own, so with a list row that states another currency none is stated, with `currencies_differ`.

**Hand-entered links.** Four are kept: LB to BBWI, DISCA to WBD and PARA to PSKY as renames, DISCK to WBD as a share-class conversion (one class turned into another, at a ratio). Three others need no hand-entered row, because Alpaca's name changes hold them exactly, same day and same security number: COG to CTRA, CDAY to DAY, VIAC to PARA. PARA to PSKY stays: Alpaca files it as a merger into a new security number, with two records for one day (one PSKY share per PARA share, or 15.00 in cash for holders who chose cash), and the hand-kept row is what says the security goes on. A link's kind outside the file's two words is counted as a problem, since a hand-entered file can hold a slip; a rename's ratio is left empty, not filled in as 1. The hand-entered links carry no mark of their source, so a row joined only by one of them does not say so. Detecting renames and spin-offs by rule is too complex: the hand-entered records stay.

**Renames with another event on the same day.** Five: WRK to SW with 5.00 in cash; PARA to PSKY or 15.00; FI to XPRO with a 1-for-6 reverse split; LB to BBWI with the Victoria's Secret spin-off; FBHS to FBIN with the MasterBrand spin-off. The link is right, but the day's return comes out right only if those records sit on the renamed security (§23.10).

### 23.8 Minute bars

One bar per security and minute, with its `source` and its `doubts` (D90; its time in §23.4).

**Which bar is taken.** The shared choice (§23.6) compares the four prices of the bar together; the volume and the trade count come with the bar taken. With Alpaca first, the bar is Alpaca's wherever Alpaca holds one. Where both sources hold the minute and differ beyond 0.1%, the bar carries `sources_differ`: that says the two disagree, not that Alpaca is wrong; which gap is far enough to matter is open (§27.2). A bar only Alpaca holds carries no doubt: Hugging Face lacks minutes on every day, so many minutes rest on Alpaca alone. The backing test below is to be run on Alpaca's own bars too, in the minutes only Alpaca holds, and brought with numbers (not built yet).

**A minute only the second source holds** is taken where the other datasets back its prices, and marked `from_a_less_trusted_source`. This applies minute by minute, in every hour from 04:00 to 20:00, with no judgement by day and no cut at a percentage of the day's minutes. Reason: a fixed number of minutes cannot tell a broken day from a whole one (thin securities hold few bars on ordinary days: TPL 38, ERIE 71, MTD 80; a half day holds about 210 minutes), and a cut such as 10% of a day's minutes has no reason behind it.
- **The backing test.** A bar is backed when its low and high lie within what the other datasets show for that security on that day, the day before and the day after: the official lows and highs of the daily sources that keep prices as traded, and Alpaca's own minute bars. It may lie beyond them by no more than 0.1%. Reason: a dataset that disagrees that much with the official value (CDW, below) is not used without a second opinion from other datasets.
- **What the test cannot see.** Except on IBKR's sampled security-days, no dataset holds the same minute, so the test judges the level of the price over three days, not the minute itself. Outside the session no dataset holds a range for those hours; there the backing rests on the neighbouring sessions and on Alpaca's own bars.
- **The test may look ahead.** It knows the rest of the bar's day and the day after. With the past only, it would lose many real bars: the afternoons of the days Alpaca lost, Friday evenings, evening moves on news. So the knowledge stays, with no doubt of its own. It decides whether a bar is trusted, never its prices. The cost: a reader at 18:10 on a Friday sees a second-source bar only if Monday's prices later agreed; the set is cleaner than what could be known then.
- **A bar that is not backed is left out**, and listed (§23.13). No size, such as a line at 1%, decides what is in the set. Some left out are real: Tesla's evening of 2022-07-08 and Estée Lauder's of 2021-04-30, confirmed by the press; others were cancelled trades (CDW 2023-05-18). No hand-kept list lets verified bars in, since verifying such bars by hand is not sustainable; a better dataset backs them through the same code (§26).
- **A bar that only repeats the day's close makes no bar.** It is left out when it is one price, equal to the close a daily source gives that day (any of those that keep prices as traded, so also Alpaca's last-trade close), after the close, in a minute Alpaca lacks, and that close has already appeared in an earlier bar after the session's close. These are trades agreed at the close and reported later (at 16:10, 18:30, 19:00), not trading at that minute. The last condition keeps the closing auction itself where only the second source holds it. The test asks for the very same number, with no margin: with one, real trading near the close would be taken for a report. Some bars left out may be real trades at exactly the close; no price is lost, only their shares.
- **Bars from the second source have no trade count**: `trades` is empty there, and `source` says where the bar is from.

**A minute held in parts counts as not held** by that source in the minute choice; no row of it is taken as the bar (open: §27.2). Hugging Face holds such minutes on the last session of some months. They are parts of one minute's trading, not versions of its bar: no two rows are alike, their volumes add up to Alpaca's, and nothing says which part came first, so the minute's open and close cannot be told. Where Alpaca holds the minute the bar is Alpaca's; three minutes held only by Hugging Face get no bar (Dollar Tree 2022-11-30 16:06, KKR 2022-11-30 16:07, Amazon 2023-04-28 18:02). Where a day is made from minutes, for the price of what was received, the parts are put together instead (§23.10).

**Trades the exchanges cancelled are not in the bars** (D133): the set is the record after the cancellations. Their prices were on the public feed at the time, but nobody kept a trade at those prices, so a backtest that fills there shows a gain or a loss that never existed; and Alpaca's bars leave cancelled trades out everywhere, so keeping them only in the minutes Alpaca lacks would mix two records. What was seen at the time, each cancellation a record of its own (§7), needs single trades and is left for the gold set (§26).

**Late reports in bursts are kept as they are.** On 2021-03-04 (18:20 to 18:32) and 2021-03-01 (19:02, 19:03) the exchange MEMX reported its trades to the public tape hours late (its Systems Alerts 21-08 and 21-07). Hugging Face made bars of those late reports; Alpaca rightly holds none. They are in the set, each marked `from_a_less_trusted_source`: real trades of the day reported late, with no hand-entered record and no change in the code. Rules from the raw bars either miss most of them or leave out thousands of real bars, since the first minutes of a real gap look alike; the tape as the judge needs a download (§26).

**Alpaca's late reports outside the session are kept.** Alpaca's bars hold trades reported late at old prices outside the session (AMD 2025-10-06 08:07: its bar ends at 165.30 between bars at 211.76 and 213.60). Hugging Face's bar is not taken in their place: the only evidence for it would be the next minute of the same two sources, and Yahoo's hours show those prices too, so they are reported trades, not Alpaca's errors.

**The judges.** IBKR's minute bars (session only), the official daily values of the five daily sources, and Yahoo's hourly bars, fetched for this check (2024-11-19 to 2026-03-31) and not kept. They inform; they choose nothing. Outside the session Yahoo's bar is a wider thing than both minute sources, so it can only say whether a disputed price was reported. No third source has checked the hours outside the session before 2024-11-19, the Friday evenings of 2021 to 2023 among them.

**A minute with no bar: no trade, or missing data.** Both happen, and the other securities of the same minute tell them apart. Believing Alpaca's silence wherever Alpaca works would remove real trading, while the daily sources confirm the holes every time they can judge. So a minute Alpaca lacks may be missing data, filled from the second source when backed; a minute with no bar in the finished set counts as no trade (D87).

**Alpaca's broken dates and Friday evenings.** On 2021-04-19, 2021-10-25 and 2022-03-08 Alpaca holds little more than the session's first minute for most securities, on 2022-01-24 about the first 75 minutes, and on 2022-01-26 it lacks the hour from 15:00 for SCHW to ZTS in the alphabet, likely a download cut short, which a count of bars hardly shows. On the first four its daily bar is built from the same fragment. On every full Friday from 2021-01-08 to 2023-05-26 but four (2021-05-21, 2021-05-28, 2021-06-04, 2021-06-11) it holds no bar after 18:00 for any security (the cause is not known), and the same for tickers E to J on the evening of 2021-03-04, and from 19:09 on 2024-04-12. Hugging Face holds the rest of these days, and the daily bars back it.

**2023-01-24.** The NYSE ran no opening auction for most of its securities; it later cancelled some trades and marked others so that they no longer count in the day's high and low. Alpaca's minute bars and IBKR agree with each other on the disputed highs and lows, so they carry the record after the cancellations. Hugging Face still holds cancelled prices; Alpaca's daily bar holds a few; TradingView shows only its own exchanges' trades. Wild prices that were not cancelled stay: they were real trades (AT&T's low, 20.7% under the previous close).

**How much of the day's volume the minute bars hold.** Alpaca makes a bar only from trades that count for a price (its documentation): a minute of only odd lots, trades smaller than a board lot, or of reports at an earlier price, has no bar. From July 2023 the minute bars hold a median 97.8% of the day's volume, but much less for thin, expensive securities (Texas Pacific Land 68%, AutoZone 74%). From 2025-11-03 the US board lot (its "round lot") is 40 shares above 250 dollars and 10 above 1,000 (a US rule), and the minute bars of securities above 1,000 dollars hold much more of the day. The day's volume itself is in the daily bar; its split by minute needs single trades (§26).

**No coverage table.** No table of each source's bars and missing minutes by security and day is kept: no step calls for one, no check asks for it, and the finished bars' `source` column names the broken security-days itself. Minutes every source lacks are check 9's to find.

**The doubled auction minute stays** (open: §27.2). Alpaca counts each auction's shares twice in 2021 and 2022, in its daily bar and in the minute bar that holds the auction. The daily bars take another source's volume (§23.9), but the minute bar keeps Alpaca's doubled number. It cannot be undone from Alpaca's own numbers: on some days Alpaca counted every trade twice (May and June 2021).

**Prices finer than a cent are real**: about a third of Alpaca's minute closes, more outside regular hours.

### 23.9 Daily bars

The official open, high, low, close and volume come from the daily sources, compared with each other; `open_known_at` and `close_known_at` come from the finished minute bars (D91, §23.4); the rows mark where sources differ.

**Daily bars cannot be rebuilt from minute bars.** A minute bar mixes the auction's trade with other trades and keeps four prices. Measured on the window:

| Value of the day | Rebuilt exactly from minute bars |
|---|---|
| Close, from the last regular minute | 24.8% |
| Open, from the first regular minute | 89.0% (NYSE 97.9%, Nasdaq 69.2%) |
| Volume | under 0.2%; short by over 10% on 8.9% of stock-days |

**Each kind of bar checks the other; neither is taken as true alone** (D88). Where Alpaca's daily bar and its minute bars differ by more than 1%, the cause has been one of these:
- Alpaca's lost dates: its daily bar is built from the same fragment; the second minute source has the whole day.
- The official open is not the first trade: the daily sources give the auction's price, the minute bars and IBKR the first trade. Both are right; they are two things, each kept in its own table (Apple 2021-03-10: 121.69 in the daily bar, 121.54 in the first minute).
- A daily high or low no minute bar reaches: below.
- 2023-01-24: the exchange's cancellations (§23.8).
- Real auction moves: the close is far from the last regular minute and every daily source agrees (AMTM 2024-09-30).
- TradingView's close is nonsense for a few tickers (CTRA 1,055.00; DOW 46,315.80): it resolved them to something else.

**A daily row on a day with no session** (the market's closure of 2025-01-09) is left out when the chosen values are joined to the exchange's sessions, and counted.

**Five sources, put on one scale first.** All five daily sources are given: Massive, Tiingo, Alpaca, TradingView and IBKR.
- **IBKR is put back on the traded scale**: its bars are multiplied by the new shares per old share of every split of the set after their day, up to the last day any IBKR bar reaches (one day for every security, not each security's own last day); it is read to the end of its files, put back, then cut to the window. This is done in reconcile, not standardise, because it needs the chosen splits. A day a source holds twice would have its splits undone twice, so each day is counted once. No adjusted copy is stored.
- **A source's shift at a spin-off is read from its prices and undone.** IBKR lowers every earlier price at some spin-offs, and TradingView at one, each by its own number, and no record says so (L Brands: TradingView's series before the August 2021 spin-off is scaled, 53.86 against 66.64 on 2021-04-19). The source's close is set against a more trusted source's: the other's close over this one's, the median of five days before the ex-date over the median of five days from it; a step within 0.1% is no shift. It is read only against more trusted sources (the most trusted that holds days on both sides), the other as traded, and the most trusted source of a security is never changed. Only prices are put back; the volume stays. Reason: one day can mislead (GE's shift of 2024-04-02 reads 1.61 from one day, 1.25 from five, which its other days show), and two sources that lower alike show no step against each other (IBKR against TradingView at L Brands).

**The choice.** Each of the five values is chosen by the shared rule (§23.6), with its own order of trust (§23.3), its own witnesses and its margin; one call chooses all five, and each value keeps its `_source`.
- **The minute bars witness the high and the low**: the session's highest and lowest minute back a daily source's number and are never taken themselves; a day only they hold does not become a daily bar. They carry Alpaca's vendor, so they never back Alpaca's own daily bar: a day Alpaca lost is lost in both. Nothing witnesses an open; what could witness the auction's open is open (§27.2).
- **A put-back price may be a day's value.** IBKR's worked-out price is taken when it agrees with more sources (Exelon's open of 2022-01-14, 56.470065; AT&T's of 2021-01-06, 29.430002): it lies between the others, within the margin. It is left as it is.
- **A source that saw only part of the day**, for prices: Alpaca's daily bar built from one minute is taken where no better source holds the security, with its doubt (ONEOK 2022-03-08, 66.74 for all four prices, where the minute bars and TradingView reach 69.90). Where the filled minute bars go beyond such a fragment bar, the day carries `minute_bars_beyond_high` and `high_one_source` (First Republic 2022-03-08). For the volume such a source is not heard (below).

**Lone highs and lows.** Measured against Alpaca's daily bar, 72 stock-days had a daily high or low more than 1% from anything in the minute bars. On most of them both minute sources and IBKR agree with each other, while Tiingo, TradingView and Massive carry Alpaca's daily value, so the daily sources are one witness there, not four. Most likely such a value is a real, reported trade away from the market's prices, such as a block trade, which IBKR leaves out by its own rule: the daily sources give the official record, the minute bars and IBKR ordinary trading. They are two ways of building a bar, not one right and one wrong (Costco 2025-03-31: a high of 995.00 at four sources, 948.56 at IBKR and in the minute bars; Gilead 2025-04-25: a low of 93.37 against 101.02).
- So the official value is kept, marked `high_not_reached_in_minute_bars` or `low_not_reached_in_minute_bars`, and the set is taken as it stands (D98): a run that fills on the daily bars fills on that value; one that fills on the minute bars tests each order against the prices they show, and its strategy may still read the daily bars (§13).
- The gap runs both ways: a minute bar can hold a price outside the official day's range (Jacobs 2021-08-03: 135.95 in both minute sources and at IBKR, against an official high of 133.19), marked `minute_bars_beyond_high` or `minute_bars_beyond_low`. A day with no session minute is not checked.
- **A second opinion from outside the downloads.** All 72 were looked up at Yahoo, and its values are kept as they came in `raw/yahoo/bars_1day.csv`. Yahoo sides with the minute bars on a few, where Alpaca's daily value is wrong (TSLA 2021-03-01 and 2021-03-04, CMI 2021-06-01, MRK 2021-06-11, NVDA 2024-06-10, VZ 2026-01-08), and with the daily value on most (COST 2025-03-31, GILD 2025-04-25, META 2025-12-12 among them). The set's values are worked out from the five sources on every build, by the vote, not from Yahoo's file or a hand-kept file, and they can differ from the look-up: for Meta's high of 2025-12-12 the set holds 652.01 (TradingView, IBKR and the minute bars), with `high_sources_split`, while Massive, Alpaca and Yahoo give 711.00. That case is still split (open: §27.2).
- **Single trades are not downloaded**: it would take long and is not needed yet. They would settle what the lone highs and lows are, and are left for the gold set (§26).
- **The earnings days among the 72** (NFLX 2024-01-23 and 2025-01-21, QCOM 2024-11-06) are to be looked at again: the minute figure behind them took in the ten minutes after the close, where the price had already jumped.

**The volume.** The daily bar carries Massive's, Tiingo's or TradingView's volume; Alpaca's only where it is the one source, in 2021 and 2022 about 12% high (Discovery, First Republic, INFO, EchoStar, ZimVie).
- Alpaca counts each auction's shares twice in 2021 and 2022: its daily volume is a median 12% above Tiingo's until 2022-11-04, equal from 2022-11-07 for most securities, for about 3 in 10 doubled until mid 2023, and never from 2024. Tiingo, TradingView and Yahoo agree to the share (Wells Fargo 2021-02-08).
- So a figure measured on Alpaca's volumes in those years is measured on doubled numbers, such as the closing minute's part of the day's volume.

**A daily volume far below the minute bars is not heard.** Before the choice, a source's daily volume under a tenth of what the set's minute bars hold in the session is left out: only the volume, only for the sources of the volume, only on a day with session minutes. The chosen day gets `volume_below_the_minute_bars_left_out`; where no volume is left, the volume and its source are empty, which the table allows only with that doubt. Each build prints the volumes left out, by source and security. It answers "did the source see the whole day?" for the volume.
- The case it answers: TradingView files a company's whole history under today's ticker, and its PSKY series ("Cboe One:SKYD" in `bars_1day_fix`) reads as Paramount's whole life. From 2022-08-05 to 2025-08-06 that series is partly another instrument's (volumes of 1, 3, 40 shares). From 2022-08-05 to 2024-11-04 only Alpaca and TradingView give Paramount's volume, they differ, and TradingView comes before Alpaca, so the choice alone would take the other instrument's volume. With two vendors, a counting difference and another instrument both look like `sources_differ`, and the order decides; only the set's own minute bars show what traded.
- The percentage, 10: the minute bars miss trades and can count each one twice, so a right day holds at least about half their session volume (the lowest right one, 54%, on the days Alpaca counted every trade twice); the other instrument's rows held under 1%. A tenth is far from both ends. The cut lies between two measured groups, so it rests on this data; no rule here can avoid that.
- Why only the volume: leaving out the whole row, or the whole series, would lose what is right in it: the good days of TradingView's series, and right prices on Alpaca's lost dates. And the minute volume cannot vote: since the minute bars miss odd lots, a daily volume rarely equals the day's minutes.
- Result: Paramount's volumes from 2022-08-05 to 2024-11-04 are Alpaca's, with `volume_one_source`; INFO's of 2021-04-19, which only Alpaca gave (6,686 shares against 1.6 million in the session's minutes), is empty.

**What is left, each with its doubt.**
- Highs and lows several daily sources share that the minute bars never show (Costco, Gilead), and prices of the 2023-01-24 exchange fault that stay in the minute bars (Mastercard 423.99; Western Union 11.41, against a daily low of 13.79).
- Paramount's prices keep `close_sources_differ` where no two vendors agree; Alpaca comes before TradingView for prices, so the order of trust, not the vote, keeps the other instrument's prices out.
- Four volumes only Alpaca gives on its lost dates stay short (First Republic on three days, INFO on 2021-10-25), with `volume_one_source`.
- Two values differ from the public record by 2 cents, both on a day Alpaca lost, within the margin (Kimco's high of 2021-04-19; AT&T's open of 2021-10-25).
- A vendor's number is kept as given: TradingView's float noise on the parts of its series it restates (Tesla's high of 2021-03-01, 718.99999896 for 719.00, which does not reach a limit of 719.00), Massive's six-decimal highs and lows from November 2024 and its volumes with fractions from 2026-02-23.
- Gaps under 1% between daily and minute values are not examined one by one, and a shift on a day that is no spin-off's ex-date is not looked for.

### 23.10 Corporate actions

Without them prices lie: without its spin-off IBM shows a false one-day loss of 4.9%, L Brands one of 17%; before NVIDIA's split Alpaca says 1208.88 and IBKR 120.888.

**What every corporate-action table follows.**
- **One finished table for each kind** (§23.5, §9.3), as there is one source table for each kind.
- **Every table is chosen by the shared rule** (§23.6): a split's ratio or a dividend's amount that several sources give is the same question as a day's high.
- **A record the price does not confirm only gets a doubt**, in every table; nothing is changed or left out by a price test. A record that a company's own document shows to be false is taken out by a hand-entered record (below). A doubt's name means one thing in every table.
- **Known times.** A dividend is known at the end of its declaration date in New York, where Massive or the hand-entered file gives one, stored as midnight at that date's end (§23.4). No source says when a split, spin-off, stock dividend or exit was announced, so their `known_at` is empty and each is usable from its ex-date or effective date on (D96). This rule for every corporate action awaits your confirmation (open: §27.2).
- **The name "ex-date" stays.** It is the markets' own name: the exchanges, the SEC and every source use it. Each table says what it means: the first day a buyer of shares no longer gets the dividend, or the shares handed out.
- **Records are compared per security, not per ticker**, so the comparison runs after identify: by ticker, one dividend under an old and a new ticker would look as if one source alone gave it (PKI at Alpaca and RVTY at Massive).
- **A record on a spin-off's ex-date is no split or dividend.** A source's split record, and a cash dividend record (the hand-entered ones too), on the ex-date of a spin-off of the same security is left out; stock dividends and hand-entered splits are not filtered so. Reason: Massive and Tiingo state a spin-off as a factor among their splits (DELL 2021-11-02, at Alpaca too), and it is no split, since the holder's number of shares does not change; Tiingo's cash rows on such days (L Brands 2021-08-03: 15.33) are what the received shares were worth, and Alpaca and Massive hold no dividend on such a day.

**Splits.**
- A source table holds the two numbers a source states (10 and 1 for a 10-for-1; 1 and 8 for GE's 1-for-8) and works out the ratio itself, so the names on our side are the same in every source; a source that states one factor gives it as new shares for one old share. The source's record id is part of a source table's key, because two real splits can share a ticker and an ex-date (Ashford, AINC, on 2024-07-29: 1-for-10,000, then 10,000-for-1). The finished key is the security and the ex-date, so a source that held two splits of one security on one day would count as holding neither, and both would be lost; no security of the set has that today.
- The ratio is chosen among Alpaca, Massive and Tiingo, within 0.1%.
- **Set against the price**: the move from the last close before the ex-date to the open of the ex-date. The split is seen when that move is nearer the split's ratio than no move at all, measured as ratios, so that 4-for-1 and 1-for-4 are judged alike; no size is set. Otherwise `not_seen_in_the_price`, or `no_price_to_set_it_against` where there is no bar. Kept in the code as assumptions: a record with the wrong meaning passes if the price moved by it; an ordinary night moves the price as much as a small record; the test cannot tell a wrong number of shares from a wrong day. A ratio near 1 is no larger than an ordinary night's move (SL Green's reverse split of 2022-01-24, 0.970309, is not seen in the price and is right).
- **The chosen splits put the restating sources back on the traded scale** (§23.9), not the raw split records, which hold spin-off factors: one design reads splits once.
- **IBKR's restated series checks the splits and spin-off values**, the hand-entered ones included: a wrong split shows as a price off by 2 or 10 times.
- **SL Green, 2021-12-14.** SL Green declared on 2021-12-02 an ordinary and a special dividend, 2.75 in all, payable in cash or in shares at each holder's choice; the 2.75 is a cash dividend on 2021-12-14. Massive alone also gives a split of 1.03060254 that day: its factor for the shares paid, not a split. Such a record passes the price test, since the price fell by about the dividend, and would give a false total return that day. A hand-entered split of no new shares takes it out, with SL Green's press release and 8-K of 2021-12-02 as its evidence.

**Spin-offs.** 27 from Alpaca and 4 entered by hand (Merck to Organon 2021-06-03 at 0.1; L Brands to Victoria's Secret 2021-08-03 at 0.333333; IBM to Kyndryl 2021-11-04 at 0.2; Dell to VMware 2021-11-02 at 0.440626).
- One row is a security, an ex-date and a received ticker: one company can spin off two on one day (United Technologies, 2020-04-03: Carrier and Otis). Two spellings or two dates give two spin-offs. `received_security` is empty where the received security is not a security of the set; the pay date is kept, because it can lie well after the ex-date.
- The shares received for one share held are chosen; the received security and the pay date come with the record taken. Records of one source that differ only in the pay date are one record, with the latest pay date; filed with two numbers of shares or two received securities, the spin-off counts as not held by that source (Alpaca files Xerox's warrants of 2026-02-09 twice).
- **Set against the price**: (the security's open plus the worth of what was received) over the security's open, the worth being the shares received times the received price of the ex-date; the test runs only where that price is of the row's own day. The two opens need not be at the same moment.
- **No witness.** Other sources' factors among their splits are not used to back the shares received: a factor states worth, not shares, so it confirms only the day and the rough size, which the price already does. Vendors' adjusted series value a spin-off before the ex-date, so those days never match.
- **Their dates** are confirmed by the new security's first trading day, which is the ex-date for most of Alpaca's records; the ratios of the hand-entered ones only roughly by the price.
- **Millrose: known later than it happened.** Alpaca gives 2025-01-21 as Lennar's ex-date for Millrose, and it is right (Lennar's filing: shares traded without the right from the record date). Millrose first traded on 2025-02-07, thirteen sessions later. So the value that left Lennar on 2025-01-21 could only be known on 2025-02-07 (half a Millrose share, at that day's open of 23.49, the price the set holds).
- The received ticker is read on the later of the ex-date and the pay date, since by then the holder has the shares: read on the ex-date, MRP finds no security, because Millrose's security starts on 2025-02-07.

**Cash dividends.**
- One row holds all the cash of a security's ex-date, as paid, not changed for later splits. A company can pay a regular and a special dividend on one day, and Tiingo gives one total per day (Ford's 0.15 and 0.15 of 2025-02-18 against 0.30). The day's cash is the sum of its parts, with the latest pay date and the currency where the parts state one and the same; the sum is rounded to ten decimals, only to remove binary addition's residue.
- **The currency** of each dividend is checked against the security's own (§23.7).
- **The known time** is the end of the declaration date in New York; a day's total is known when its last part is declared; where a part states no declaration date, `known_at` is empty. Massive's declaration dates are the announcement day, or a day later, never earlier; most announcements come after the 16:00 close, so "known that day at the close" would be too early.
- **Before the choice.** Records with no security are counted and left out; records on a spin-off's ex-date are left out (above); records of one day that differ only in the CUSIP, the ticker and the record id are one record: Alpaca files one dividend under two CUSIPs at a company that reorganised (Seagate 2021-05-11 comes out 0.67, not 1.34). Two equal records under one CUSIP stay two, and the other sources decide: Ford's two are real, while TransDigm's of 2025-09-02 and Xcel's of 2024-06-14 at Alpaca and TE Connectivity's of 2024-11-22 at Massive are one filed twice, and nothing in a record tells them apart. The source's record id is part of a source table's key for this reason.
- **The order of trust**: Tiingo, Massive, Alpaca (§23.3). Alpaca gives some foreign companies' dividends after tax from 2023, not consistently; the source that is consistent is taken. Alpaca's `foreign` and `special` marks are left out of the table (the raw files keep them): `foreign` does not tell which amounts are after tax, and no source can always tell a special dividend from a regular one.
- **The witness.** A vendor's daily series lowered for dividends, over its plain series, falls on each ex-date by the dividend's part of the price; that part times the set's own last close before the day is the cash the vendor counted. For this set the witness is IBKR's two series, within 1%. Prices alone cannot confirm a single dividend: a typical dividend is about the size of a typical overnight move. Very small dividends lie below what the ratio can show (MGM's 0.0025), and some tickers are not at IBKR; those lean on the total-return check, or stay marked.
- **Three extensions of the shared rule, each used only where a table asks for it**: the choice takes witnesses; a witness within the margin counts as giving the very same number; a value the source taken does not give comes from the most trusted source that agrees (Tiingo states no pay date, currency or declaration date, and Massive agrees and states all three). "Trust decides a tie" is not the rule: with Tiingo first it would take Tiingo's rounded amounts (Chesapeake 0.344 for 0.34375).
- **A dividend one source alone gives is left out, and listed, when a witness holds its day and shows nothing**: every witness holding the day shows cash nearer to none than to the dividend. The web found none of those real (another company's, a preferred share's, a wrong or withdrawn date, never paid). These are the one kind of dividend that is left out. The lone dividends a witness shows, or whose day no witness holds, stay, with `one_source`: in the set they are all dividends of spun-off companies, members for a few days, that only Massive covers (DTM, ONL, EMBC, SLVM, PHIN, KLG, MRP, RAL), each checked right. There is no such rule for stock dividends: it would fit one record, not the kind, and throw out Jacobs' real second Amentum handout; for cash the rule holds because the witness shows each dividend to within 1%.
- **Dividends after an exit** are placed nowhere (DFS 2025-05-23, FLIR 2021-05-20, KSU 2021-12-30): they fall beyond fix 1's 2 market days after the last trade, so they find no security. This follows from the lookup, not from a rule about exits: a dividend dated within 2 market days after a last trade would be placed. An ex-date after the exit pays no holder who gave the security up.
- SL Green's 2.75 of 2021-12-14 is held as cash though it was payable in cash or stock.

**Stock dividends.** Their own table, since older and OTC data will hold more of them; chosen by the shared rule and set against the price exactly as a split is, the holder's shares after over before being the ratio. Alpaca, the only vendor that files them, has one in the window, and it is false: Raymond James, 2023-04-13, 1.3 shares for each held; the price did not move, Massive has no split, and the company's own split history ends in 2021. A hand-entered record that says nothing was paid takes it out, so the table has no rows. A stock dividend is not undone in a source that restates at splits (none needed today).

**Exits.** An exit is the day a security stops trading on its exchange, and what its holder got for it: cash, shares of another company, both, or a share that from then on trades only off the exchanges. Every security that stops trading in the window has an exit: 30 from Alpaca's records, 7 from the hand-kept files.
- One row is one security given up with one thing received for it; a holder paid with two other securities gets two rows, and no security of the set has that today. The key is the security and the received ticker: a security is given up once, so the day is not in the key, and two sources that date an exit a day apart give one exit. Cash and shares are 0 where none; the received ticker is empty where only cash was paid. The day is `effective_date`, the source files' own name (an ex-date is for a payment to a security that goes on). `pay_date`, for a security that leaves its exchange, is the first day it can be traded again. The buyer stays in the table: a strategy about buyers reads it. Alpaca names the buyer in few cash mergers, so an empty buyer does not mean an unlisted one. Alpaca always states the shares held as 1, so the files cannot show whether its cash is per share or per that number of shares; it is read as per share. A column stays where the design or the future asks for it, whatever the files hold today.
- **The rules:**
  1. *The bars say when.* A record is an exit only when its security does not trade after the record's day; a record of a security that trades on is handed back and listed. An exit's last day is the last day of the security's last ticker. A merger record is not always an exit: reorganisations of one share for one, HES's record of 2024-09-30 (the day the FTC cleared the deal; it closed on 2025-07-18), and PARA's 15.00 are of securities that go on trading.
  2. *Filed twice counts once.* Records of one source that give the same cash and the same shares of the same ticker are one exit, with the earliest day and the latest pay date (JNPR filed on 2025-07-02 and 2025-07-03; DAY twice on 2026-02-04).
  3. *The shared choice*, on the cash and the shares together; Alpaca's records before the hand-entered ones. Every exit carries `one_source`: one vendor files each, and the hand-kept files are a source of their own. That is what the records are, not a fault.
  4. *Against the price.* What the holder received at the close of the security's last day (the cash, plus the shares times the received security's close that day) is set against that close. The doubt `far_from_the_last_price` is given only for a fault of counting: when the last close is nearer double or half of what the record says than to it (a record counted twice, a choice counted as a sum, shares stated for another number held). A tighter test would doubt true exits, whose last close can lie well away from the worth. It does not see a worth wrong by less than a counting fault (HES's record of 2024-09-30, PARA's 15.00, WRK's record read as an exit); rule 1 leaves those out before. Every row of a security gets the worth of all its rows, and a part with no price leaves the whole worth empty. It has its own name because `not_seen_in_the_price` asks whether an event happened, which the bars already answer for an exit.
- **A price the market made is kept.** A last close far from the worth stays as it is, with no doubt, as every real auction price does: Comerica and ANSYS closed their last day in an auction at the day's low. HES's last session was 2025-07-17, closing at 148.97; before the open of 2025-07-18 it traded up to 160.31 and never opened again, the deal closing that morning. The set's daily bar of 2025-07-18, from Alpaca alone with no session minute, repeats 148.97 as its close, and that is the last close the exit is set against.
- **Unit splits are exits**: a unit given up for its parts has the shape of an exit, so Alpaca's unit-split file, read by two declarations (its `new` and `alternate` places), is a source of exits (CyberArk's merger of 2026-02-11 sits in it). Discovery's class K into Warner Bros. Discovery, a hand-kept conversion, is an exit record too.
- **The buyer is kept as the source names it, with one repair**: no buyer is taken from a symbol that holds a digit, since Alpaca's field holds a right's code (`931CVR013`) for WBA and HOLX and no ticker of a share holds a digit; the received ticker keeps such a code, the only name the right has.
- **Six exits no file records are entered by hand**, each checked against the company's or the exchange's own documents: Abiomed (2022-12-22, 380.00 in cash), WK Kellogg (2025-09-26, 23.00), ZimVie (2025-10-20, 19.00), and the three failed banks, whose shares went on off the exchanges: SVB (trading stopped for good on 2023-03-10; one share under SIVBQ, from 2023-03-28), Signature Bank (2023-03-13; one share under SBNY, from 2023-03-28) and First Republic (2023-05-01; one share under FRCB, from 2023-05-03). Until OTC trading is added, each security that goes on off the exchanges gets an exit row saying so, under which ticker and from which day.
- **Cash from a merger of a security that goes on** is entered by hand as a cash dividend of the continuing security: WestRock's 5.00 under SW on 2024-07-08 (both companies' reports). Its merger record is no exit and no dividend source holds the cash. A rule that moves such cash by itself waits for a second case. Paramount's 15.00 went only to holders who chose cash, so the set keeps the security and leaves that record out, listed.
- **The exit records are read past the window**: a security that last trades inside the window can be given up after it (Comerica: last trade 2026-01-30, merger 2026-02-01).
- **A date no document states is never made up**: WestRock's 5.00 carries no pay date.
- **Not met today, and not handled**: two records of one exit that are a choice between two payments would come out as two rows (Paramount's is left out because its security goes on); a source's stray first bar days before a security really trades would be taken as its price; and a received thing that first trades after the window gets no price.
- **Not verified outside the files**: GEN to GENN off the exchanges; ZimVie's two closes of 2023; CyberArk's code `M26CNT069`; the delisting-form dates of SBNY and FRC; the day WestRock's 5.00 reached holders; JNPR's second record of 2025-07-03.

**The price of what was received.** Every spin-off and exit row says what one unit of what was received was worth on the day the holder first had it, so every row says what the holder got in money. Without it the set could not say what Dell's holders received on 2021-11-02, when Dell's price halves and the row says only "0.440626 of a VMware share": some received securities are not securities of the set (VMware, Technip Energies, Grail, Xerox's warrants), some exits received something the set has no price for (AstraZeneca, Canadian Pacific and Gildan shares, Walgreens' right), and the banks' shares went on off the exchanges.
- **One step for both tables.** A security of the set is priced from the set's own bars, and the price's source and choice doubts come with it. Anything else is priced by its ticker from the sources the set names that file a security under the ticker traded that day and keep prices as traded (Massive's and Alpaca's daily bars, then Hugging Face's minute bars), read for those tickers alone and chosen by the shared rule among the sources that hold the earliest day. The step names no ticker and no source. A spin-off's price is the received security's open on the ex-date; an exit's is its close on the security's last traded day.
- **The reach.** Where the received thing did not trade on the row's own day, the price is the open of its first traded day after, within 63 sessions, since beyond that a ticker may be another company's (Millrose 13 sessions later, the banks 12); the reach stops at the window's last session. Where no source tells the price of the first day the security trades within reach, the row gets no price, no day and no source, and is listed: a later day's open is of another moment.
- **A bar with no trade, or with an empty volume, is no price**, in a source and in the set's own bars: Alpaca holds a bar of 70.00 with no volume for Signature Bank on its first day off the exchanges, and Tiffany's last bar in the set (2021-01-07, at Tiingo) has no volume, so its last close is that of 2021-01-06.
- **A day from minute bars** is the first open and the last close of the session's traded minutes; the last minute need not be the closing auction (Canadian Pacific 2021-12-13: 70.61 against an official close of 70.76). A minute held in parts is put together first: volumes summed, an open or close kept only where every part gives the same, else empty, so that a day whose first or last minute is such a minute has no open, or no close, from that source. Reason: for a bar "not held" is right, but leaving a part out of a day would lose its volume and could put another minute's price in place of the day's open or close, a wrong price that looks right.
- **Traps:** a received ticker can be the very ticker of a security of the set on other days (Signature Bank's stock went on as SBNY); a vendor on another scale, or under today's ticker, gives another price (TradingView's AstraZeneca), so the build stops if a source named here restates or files under another ticker; what trades only off the exchanges before 2024-11 is only in Hugging Face's minute bars, and those tickers (Technip Energies; SVB as SIVBQ; First Republic as FRCB) are in no daily file under the ticker of the day; a right that cannot be traded has no price anywhere.
- **Result:** every received thing has a price but Walgreens' right, which trades nowhere, so that exit has no worth and no price test; Abiomed's holders also got a right to up to 35.00 with no code, which no row can name.

**Hand-entered records.** They are of two kinds, each one row with its evidence in `raw/manual/` (§9.2):
- **Records no download holds**: a spin-off missing from every vendor, an exit no file records, a security link. They are one more source, last in trust: Alpaca's records come first.
- **Corrections**, where a company's own document shows what the sources give to be wrong: they take the place of what was chosen for that day, with no doubt, in the splits, cash dividends and stock dividends. The cash dividend file also holds one record no download holds as a dividend: WestRock's 5.00 to a security that goes on, which Alpaca files as a merger. A correction can say that nothing happened (no cash, no shares, no new shares), which takes the chosen record out. A correction is entered only where the company's own document makes it sure: a dividend every source gives wrong (Freeport-McMoRan) shows only against that document, and where no source can tell, more sources do not help (Yahoo repeats CRH's 1.006 too).
- How they are checked. Records no download holds go through the choice like any source, and are set against the price as the downloaded ones are. A correction takes the chosen value's place, with no doubt. A hand-entered split with a ratio is set against the price after it is applied. A hand-entered stock dividend is applied before the price test, as a split is, so one with shares is set against the price. A hand-entered cash dividend gets no witness doubt; check 12 lists it only if the witness shows nothing on its day. A record that says nothing happened is not set against the price. The evidence sentences stay in the raw file; no later step calculates with them. No code trims hand-entered text: a slip is corrected in the file. A correction of the same shape would serve another table when one needs it; none is built before that.

| File | Row | Evidence |
|---|---|---|
| `spin_offs.csv` | Merck to Organon 2021-06-03 (0.1); L Brands to Victoria's Secret 2021-08-03 (0.333333); IBM to Kyndryl 2021-11-04 (0.2) | the evidence in each row; dates confirmed by the new security's first trading day, ratios roughly by the price |
| `spin_offs.csv` | Dell to VMware 2021-11-02 (0.440626 of a VMware class A share) | Dell's 8-K for 2021-10-29 and its release of 2021-11-01; the ex-date from the three sources and the price, which no document states |
| `security_links.csv` | LB to BBWI, DISCA to WBD, PARA to PSKY (renames); DISCK to WBD (a share-class conversion) | §23.7 |
| `splits.csv` | SL Green 2021-12-14: no split | its press release and 8-K of 2021-12-02 |
| `cash_dividends.csv` | Freeport-McMoRan, ex-date 2022-01-13: 0.15 (all sources and IBKR give 0.075) | its release of 2021-12-22 (0.075 base and 0.075 variable) and its 10-K for 2021 |
| `cash_dividends.csv` | TE Connectivity, ex-date 2024-11-22: 0.65 (Massive files it twice, Alpaca after tax) | its release of 2024-09-30 and its 10-Q |
| `cash_dividends.csv` | CRH, 2022-03-10: no cash (Tiingo's 1.006) | CRH's 6-K of 2022-03-03, its half-year results and its dividends page: one dividend, 98.0 cents; 2022-03-10 is the ex-date in Dublin and London |
| `cash_dividends.csv` | WestRock, 2024-07-08: 5.00 under SW | both companies' reports |
| `cash_dividends.csv` | Colgate-Palmolive, ex-date 2024-04-19: declared 2024-03-14, paid 2024-05-15 (Massive gives the next dividend's dates: declared 2024-06-13, paid 2024-08-15) | its release of 2024-03-14 and its 10-Q for the quarter to 2024-06-30 |
| `cash_dividends.csv` | Gap, ex-date 2021-04-06: declared 2021-03-02 (Massive gives 2020-03-02) | its release of 2021-03-02, which set the dates of a dividend declared on 2020-03-04 and deferred, and its 10-Q for the quarter to 2021-05-01 |
| `cash_dividends.csv` | SPY, the 20 dividends from 2021-03-19 to 2026-03-20 but that of 2021-09-17: each declared the evening before its ex-date (Massive dates each amount to January) | State Street's Distribution Rate Announcement on the ASX for each, with its time; its distribution schedules, which give no amount |
| `stock_dividends.csv` | Raymond James 2023-04-13: no shares | its split history, its 0.42 cash dividend of April 2023, its 10-Qs |
| `exits.csv` | Abiomed, WK Kellogg, ZimVie, SVB, Signature Bank, First Republic | the companies' reports to the SEC; Nasdaq's and the NYSE's records; the FDIC's releases; FINRA's daily list |

### 23.11 Membership

**One file.** `raw/sp500_membership.csv` is the one membership history. It is made from two histories; where they differ, S&P's own announcements settle it. Only the window is reconciled.

**S&P's habit with spin-offs.** S&P adds the new company on its first trading day and removes the displaced member a day later (OGN, GPS, VNO, DXC, VFC, XRAY); it held MasterBrand and Fortrea for two sessions. Since 2015-10-01 a company spun off from an index member is added to the parent's index before its first trading day and removed after that day if it does not qualify. Wikipedia's list and the lists made from S&P's release tables miss such stays, which is why both histories lacked them.
- **Twelve stays of spun-off companies are entered by hand**, each with S&P's release and the rule as evidence: eleven of one day, DTM 2021-07-01, VSCO 2021-08-03, SLVM 2021-10-01, KD 2021-11-04, ONL 2021-11-15, ZIMV 2022-03-01, EMBC 2022-04-01, KLG 2023-10-02, SNDK 2025-02-24, RAL 2025-06-30, VSNT 2026-01-05; and Millrose's, from 2025-01-21 to 2025-02-07 (below). Ten are confirmed case by case by S&P's own data (S&P Capital IQ items and S&P's index notices); DT Midstream fits the rule with nothing against it, but is not confirmed for the S&P 500 itself. PHINIA's stay of 2023-07-05, in neither history, is in the file too. The parents of THNPF, GRAL and XRXDW had left the index before their spin-offs, and AMTM was already in the file from its first day.
- **They carry no doubt of their own and no `basis` column**: a basis column would be a label typed by hand into one file that no downloaded source would carry.
- **Millrose's first day is 2025-01-21**, Lennar's ex-date, not its first trading day (2025-02-07): Lennar's ex-date was set by the NYSE, S&P's rule adds a spun-off company after the close before the ex-date, and Solactive, another index provider, added it on 2025-01-21. S&P's own notice could not be read (its site refuses this computer). The file states the day so, with the evidence in its source text. The stay runs 14 market days, 13 of them before Millrose first traded: a backtest on the members of those 13 days holds a security with no price yet.

**The table.**
- A set states each index's table and its sources of stays by trust (`index_membership`); this set names `sp500_membership` from the hand-kept file. A set with no index states none and has no membership table. Further sources (a second history, S&P's notices, a fund's daily holdings) are each one declaration and one line.
- Sources are compared by the member day (a security, a day, in the index or not), since sources state periods differently (a last day on a Sunday, or the Friday before; single days) and day by day they say the same. A source speaks of the market days from the first day it states to the last; on those days a security it states nothing for is out. Each member day is chosen by the shared rule with no margin; a day a source gives as in and the choice leaves out is listed.
- Stays are rebuilt from the chosen days: a security's market days in a row in the index make one stay, so renamed rows join by themselves (FB until 2022-06-08 and META from 2022-06-09 are one stay; FBHS to FBIN and PARA to PSKY join). First and last days are market days (Fortune Brands ends on 2022-12-16, not the file's 2022-12-18). The member days reach one market day beyond each end of the window; a stay that holds one began before the set or goes on after it, and that end is left empty.
- A stay finds its security as a whole, not day by day, because it can run past the days its ticker traded: S&P kept some securities in the index for a few days after a merger or a failure (Twitter last traded on 2022-10-27 and left the index on 2022-10-31; Juniper stayed 4 market days, the most).
- Two known times per stay, one for each end, since an addition and a deletion are announced apart. Both are empty, and no doubt repeats it.
- `source` names the set's source; the evidence stays in the raw file. A stay whose days come from several sources names each, in the order of its days. The membership file's own `source` column holds the name of the history a row came from, or the reason and link for a row added or corrected by hand. Every stay carries `one_source`: the set has one membership source, and a second takes the doubt off the days it confirms, with no change in the code.

**No announcement dates.** Every stay is known only by the day it took effect, so a strategy may use each stay from its first day. S&P's own announcements are dated, so the real dates can be collected for the gold set; its site refuses this computer, and the funds offer no holdings for past days.

**On the real files.** 630 stays touch the window, on 628 tickers; each finds exactly one security. They make 609 stays of 608 securities: 505 with an empty first day, 503 with an empty last day, 425 members for the whole window. One security has two stays: Sandisk, one day on 2025-02-24 (spun off from Western Digital), then from 2025-11-28. 662,676 member days; 53 have no daily bar, each with its reason (check 1).

### 23.12 Checks on the finished set

They report counts and lists, the largest first; none stops the build, and none has a pass mark fixed in advance (§23.2). They run when the set's checks are on and print, as the steps' own counts do; the data folders get nothing. The rules about one row are counted on every piece by the tables' own descriptions; the checks that need several tables are in `validate/market/`, one file for each kind of question, and import only `shared/`. The recipe hands them the finished tables, and the sources the set does not keep (IBKR's two daily series, Tiingo's adjusted series, IBKR's minute bars), read through standardise. A month's checks run right after that month's minute and daily bars, the whole set's checks after the last piece. What each finds on the set is what a rebuild is compared with.

| # | Check | How it is met | What it finds on the set |
|---|---|---|---|
| 1 | Every member security and day present, or its absence explained | every member day has a daily bar, or the reason it has none is named | 53 member days with no daily bar: 40 after the security's last bar, each with an exit; 13 before Millrose's first bar. None between two of a security's bars |
| 2 | In every bar the low is at or below the open and close, and they are at or below the high; no zero or negative price | the tables' descriptions, on every piece | no problem |
| 3 | No duplicate rows; every file sorted; a jump with no corporate action, and a value repeated unchanged for long, listed | the descriptions (duplicates), each piece's order, the moves (as logarithms) and runs of the close | every piece in the order of its key. The largest moves on days of no corporate action are real events (First Republic 2023-03-13, SVB 2023-03-09, ZimVie 2025-07-21, Kyndryl 2026-02-09, Globe Life 2024-04-11, Lumen 2024-08-06). The longest run of an unchanged close is 3 days: no placeholder price |
| 4 | Every known time at or after the time the thing happened | the descriptions (a daily open known at or before the session's start, or a close known before its end, is a problem) | no problem. A known time later than the event is allowed (Millrose, §23.10) |
| 5 | `close_known_at` by year and exchange gives the table of §23.4 again | the part of days whose open or close shows up late, by year and exchange; the exchange is the one the ticker details state last | closes late at the NYSE on 30% to 40% of days in 2021 to 2023 and at most 3% from 2024, at Nasdaq on at most 3.4%; opens late on 1.1% to 4.1% at the NYSE, under 0.6% at Nasdaq; SPY's close late on 6% to 24% of days |
| 6 | The official close lies inside the minute where it shows up | each month, against its minute bars | every close and open but the marked ones: 5 closes and 16 opens with no known time; 3 closes and 15 opens known by their nearest minute (the furthest 0.098% away, FICO's open of 2026-01-05) |
| 7 | The leak test of §23.4: no close can be used before it was published | a trade toward the close decided when the close is known, against the same trade decided at the end of the minute that starts at the session's close, on the days the close shows up late. Each trade is valued from the last price seen at the decision: filled at the next minute's open, the test could show no leak at all, since the minute that holds the closing auction opens at the close | decided at the end of the closing minute, it won about three in four trades in 2021 to 2023: the leak. Decided when the close is known it won 3% to 12% and lost 1% to 6%, the rest no trade, since the last price seen is the close itself |
| 8 | Each daily high and low reached by a minute bar, or marked | the doubts of the daily bars | §23.9 |
| 9 | Minute volume against daily volume | each month | the minute bars hold a median 108% of the daily volume in 2021 and 2022 (Alpaca's doubled auctions), 98% in 2023 and 96% to 97% from 2024. A daily volume taken from another instrument shows here (Paramount's, which the rule of §23.9 leaves out). The least are the 4 days with a daily bar and no session minute (SVB 2023-03-10, Signature 2023-03-13, Biogen 2023-06-09, Hess 2025-07-18), then PPL on 2025-08-11 (9%, not looked into) and Texas Pacific Land (12%) |
| 10 | Agreement between sources, per value and year, as a table | each daily value by year and source (the doubts are check 18's) | how many rows of each value the choice took from each source, by year |
| 11 | Every value marked with how far sources back it; the count with one source only | the choice doubts: one source, sources that differ, groups that split | in every table but the minute bars, where a bar only the most trusted source holds carries no doubt (§23.8) |
| 12 | Every corporate action explains the price change on its day; every dividend has a step in the witness's series, and every step a dividend | the price tests' doubts; the dividends against each witness | IBKR's series shows a step on 11 days with no dividend in the set, all in its OKE series, another company until 2023; it shows nothing for 3 dividends of the set, each a fault of IBKR's that the web settled (Capital One 2021-08-06, Ford 2025-02-18, Freeport-McMoRan 2022-01-13) |
| 13 | Total return, built forward from the set (the close, the cash, splits, stock dividends, spin-offs at their price), against Tiingo's adjusted series | one share held at the close before is worth, at the day's close, the shares a split or stock dividend makes of it, the cash, and what a spin-off hands out; compared only on days both hold after the same day before | within a hundredth of a percent of Tiingo's on 99.988% of 401,359 days; every split day within 0.1%; no spin-off day, since each vendor values a spin-off its own way. The days apart by more are explained: dividends only Tiingo gives, which the set left out but Tiingo's adjusted series still counts; days where Tiingo's cash is not the day's; SL Green's 2021-12-14; and CRH's 2022-03-10, where Tiingo still counts the 1.006 a hand-entered record took out. CRH's own ex-date of 2022-03-16 is open (§27.2) |
| 14 | The minute bars against IBKR's on sampled days | IBKR's two minute files, put back on the traded scale with the set's splits | on 752 security-days, no price beyond 0.1%, the largest gap 0.096% (American Airlines' low of 2026-03-31); the minutes not exactly the same mostly hold a price of Alpaca's finer than a cent |
| 16 | The known cases, which must come out right | 45 cases, stated by the set as data | 44 as stated, 1 within the margin: Tesla's high of 2021-03-01, 718.99999896 against 719.00, a value of TradingView's own file |
| 17 | Every doubt used in the files has a line in the legend | a doubt outside a table's list is counted as a problem; the legend is made from the same lists (§23.13) | all 41 doubt names used have their line |
| 18 | A count of each doubt per table and year: the list of what the gold set has to improve | each doubt of each table by year | in the minute bars, `sources_differ` grows from 1.18 million bars in 2021 to 2.19 million in 2025; `from_a_less_trusted_source` falls from 325,433 in 2021 to 74 in 2025 |
| 19 | The sessions the set states are the ones the trading shows (D109) | each day's stated close against the minute that holds the most shares of the day; its stated open against the first minute in which most of the day's securities trade, a minute alone not counted: over four in five must trade in it, and at least half as many in the minute after (the set's two percentages, §23.6). A minute alone is not counted because a basket at the closes of the day before, reported late and kept as such trades are (§23.8), fills one minute with as many securities as the open has (2021-06-02 at 09:23, 2021-06-15 at 09:19, 2022-02-02 at 08:17 and 08:24) | the close on all 1,316 days, at 13:00 on the ten half days; the open on all 1,316 |
| 20 | Every dividend is in its security's currency (D121) | each dividend's `currency` against the one `securities` states | none in another: 9,199 in USD, and 90 that state none |

**The known cases.** A known case is a table, the columns and values that find its row, a column, the value the sources or a document give, and why. Each value is read from the raw files or a document, never from the set itself. Each case comes out as stated, within the margin its column has in the set, differs, finds no row, or finds several; the cases not as stated are listed first; a set whose case names a table or a column it lacks stops when it is made; no case stops a build. The set's 45 cases are in `datasets/sp500_known_cases.py`: Disney's day of 2021-03-10 and its 15:59 minute; SPY on 2021-01-04; NVIDIA 2024-06-10; Merck 2021-06-11; the four days Alpaca lost (CenterPoint twice, TransDigm, Aon); 2023-01-24 (Mastercard, Lumen); Amentum 2024-09-30; Facebook and META in 2021; the four hand-entered spin-offs; a half day (Schwab); and the cases the steps brought up: Johnson & Johnson's close, Costco, Jacobs, Southwest, Texas Pacific Land, Verizon, Tesla, Cummins, L Brands, Paramount, IHS Markit, Millrose. JNJ's known time of 2022-02-24 is not a case, since it is later than it was (§23.4).

**Disney, 2021-03-10, as a known case** (New York time). The minute from 15:59: open 195.24, high 195.27, low 194.99, close 195.05, volume 74,225, known as a whole at 16:00. The day: start 09:30, end 16:00, open 197.31, high 198.80, low 194.68, close 195.06, volume 13,662,052 (Tiingo's and TradingView's; Alpaca's 14,079,418 counts the auctions twice), `open_known_at` 09:31, `close_known_at` 16:05 (stored as 16:05:00, §23.4). The close of 195.06 belongs to the 16:00 auction and shows up in the 16:04 minute (1,931,072 shares, 80 trades).

### 23.13 Load

Load is the only step that writes. It takes the pieces `pieces_in_order` hands out and writes them to `archive/data/refined/sp500/`, each file swapped in whole as §9.2 states, so that a write that stops halfway leaves the old file whole; a file in the folder that the build did not write is removed, and a folder left empty goes too.
- **Every build rebuilds the whole set** (D102), also one that finds nothing changed. Reason: the parts depend on each other (one changed minute file can move a security's first day, and with it every table), and tracking which pieces to rebuild would be hard to write and could leave a stale piece, for a build that runs seldom.
- **The build command**, in the project: from `development/`, `python -m pipeline.datasets.sp500` builds the set from `archive/data/raw/` into `archive/data/refined/sp500/`.

**The build's record.** `load/build_record.py` writes it, with the tables of `shared/file_tables.py`.
- **`raw_files_read.parquet`** in the set's folder: each raw file the build opened, by its path inside `raw/`, with its size and the SHA-256 of its bytes. Every read goes through `RawDataset.read`, which adds the files it opens to the recipe's record. A build reads 12,720 raw files, 76 GB (Alpaca's minute bars 51 GB, Hugging Face's 23 GB); fingerprinting them takes about 3 minutes of the build.
- **`file_identifiers.parquet`** in the set's folder (D84): one row per file of the set, with its dataset (`refined/sp500`), table, rows, size, the fingerprint of its rows (`fingerprint_of_rows`, §9.4), and when the build ended. The analysis database keeps a copy (§15). Each file is read back once written, and fingerprinted by the rows it holds: 41 seconds of the build.
- A build of the same data with the same code writes every file byte for byte the same.
- Reading the names back is not load's: it is the registry of permanent names' (§23.7).

**The files.** `load/table_files.py`:
- one file per table; the minute bars one a month (`bars_1min/month=YYYY-MM.parquet`), written as soon as the month's piece comes, so only one month is ever held; the daily bars one a year (`bars_1day/year=YYYY.parquet`), its twelve monthly pieces sorted together and written once the next year's first piece comes or the pieces end;
- a file refuses rows that are not its table's (a column missing, or of another type); each is sorted by its table's key;
- each date and time column is stored as its step from the row above (Parquet's delta encoding); text gets a dictionary (a list of doubts only when named by its values' path, `doubts.list.element`); compression is zstd at Polars' own level; rows are cut into groups of 131,072, so that a reader of a few securities skips the rest;
- each file is written as `<file>.being_written` and takes the old file's place in one step (`os.replace`).
- **Why pyarrow writes the files.** Polars' own writer cannot store a time as its step from the row above, and a minute bar's `start` takes several times the room without it. A year of daily bars comes out a few percent larger than Polars' would; one rule serves every table.
- **On the real files:** each month's file holds the rows its month's count printed, sorted by security and time; each year's file holds its year only; `stock_dividends` is a file of no rows.

**The legend.**
- **Where the sentences live.** Each table's description in `shared/` holds a sentence for what one row is (`meaning`), one for every column (`column_meanings`) and its declaration of times (`times`: for a group of values, `TimesOfValues` says whether they happen at a moment or over a range, when, and where their known time comes from, a column or a rule), beside the sentences of its doubts. One description, so the legend cannot drift from the tables the pieces are checked against.
- **A set that cannot say its tables stops when it is made**, not after a build: `MarketSet.__init__` names each table that lacks what one row is, a column's meaning, a doubt's meaning, or that gives a meaning or a time to something that is no column (§23.2).
- **`load/legend.py`** writes `legend.parquet` beside the set's files: one row for each table, column, doubt, reason and statement of times (`table`, `kind`, `name`, `meaning`), for the set's twelve tables, the seven tables of rows left out and the three written beside them (`raw_files_read`, `file_identifiers`, `legend`). A times row reads, for instance: `bars_1day`, `open`: "A moment: start, the session's open. Known: open_known_at."
- **Check 17** holds by construction: the legend is made from the same doubts every piece is counted against.
- **On the real files:** the legend has 288 rows, for 22 tables, 172 columns, 64 doubts, 15 reasons and 15 statements of times.

**The rows left out.**
- **Seven tables beside the set** (`shared/market/left_out_tables.py`, §23.5). `rows_without_a_security`: one ticker of one raw dataset whose rows found no security, with their number and their first and last day. Six tables of rows left out, one for each finished table that leaves rows out: `bars_1min_left_out`, `bars_1day_left_out`, `splits_left_out`, `cash_dividends_left_out`, `stock_dividends_left_out`, `exits_left_out`. Each holds its finished table's columns as the row gave them, the source and a reason.
- **A reason is a short name, with its sentence in the legend** under the kind `reason`. A row whose reason its table does not explain is counted as a problem, like a doubt with no meaning.
- **Each step records what it leaves out where it leaves it out** (`MarketSet.leave_out`):
  - minute bars: a report at the closing price; a bar backed by no other dataset; each part of a minute held in parts; a bar on a day with no session;
  - daily bars: a source's volume below the minute bars (only the volume and its source); a chosen bar on a day with no session;
  - splits and cash dividends: a record on a spin-off's ex-date; a value a hand-entered record overrules; for cash dividends also a record filed again under another CUSIP, and a lone dividend no witness shows;
  - stock dividends: a value a hand-entered record overrules;
  - exits: a record of a security that trades on; the records merged into one exit, each of them, beside the one exit the set keeps.
- **Rows without a security are counted where a dataset's rows get their securities:** every dataset read for the set's tables, the ticker lists one by one, and the index's stays. A dataset read month by month is counted once over all its reads. Not counted: a witness's rows, which never enter the set; rows read a second time; and the reads for received prices, whose tickers are no security of the set by design.
- **Written whatever the checks' switch says** (§23.2). A minute outside the set's hours (§23.1) is outside the set by definition, not a row left out. These tables state no times (§23.4): nothing reads them as information; they are the record of what was left out.
- **On the real files**, each count agreeing with the build's own prints:
  - `rows_without_a_security`: 145 tickers, 1,326,953 rows, nearly all minute bars of tickers that meant no security of the set (Alpaca's 696,290, Hugging Face's 615,591), the rest daily bars, records and ticker-list rows.
  - `bars_1min_left_out`: 105,017, all Hugging Face's: 102,544 reports at the closing price, 1,872 parts of a minute held in parts, 601 bars backed by nothing (on 199 security-days), none on a day with no session.
  - `bars_1day_left_out`: 1,079 volumes below the minute bars (TradingView 560, all Paramount's; Alpaca 519, on its four lost dates); no whole bar on a day with no session.
  - `cash_dividends_left_out`: 75. 23 filed again under another CUSIP (Alpaca), 22 lone (Tiingo 16, Alpaca 6), 5 on a spin-off's ex-date (Tiingo), 25 overruled by a hand-entered record (CL, CRH and FCX at Tiingo; Gap, TEL and SPY's 20 at Massive).
  - `splits_left_out`: 26. 25 on a spin-off's ex-date (Tiingo 14, Massive 10, Alpaca 1); 1 overruled (SL Green, 2021-12-14, Massive).
  - `exits_left_out`: 21. 17 records of a security that trades on; 4 records merged into the two exits of CDAY and JNPR.
  - `stock_dividends_left_out`: 1, RJF's of 2023-04-13 (Alpaca), overruled.
- **An exit after the window.** Three of the exit records of a security that trades on fall after the window: HOLX's of 2026-04-07 and SEE's two of 2026-04-09. Both securities trade after the window's last day, so their last day is empty, and the rule counts an empty last day as trading on. The reason's sentence names both cases.

### 23.14 Cases to look out for

Real cases the pipeline must get right, one line each, beside those the sections above name. Most are in the known cases or the tests.

**Time and sessions**
- 16:00 in New York is 20:00 or 21:00 UTC, by the clock change.
- Ten half days close at 13:00: 2021-11-26, 2022-11-25, 2023-07-03, 2023-11-24, 2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24; Alpaca thins after 13:00 on them.
- The market closure of 2025-01-09 (the calendar library knows it).
- Bars that start at 20:00, in both minute sources, are outside the set's hours.
- Closes known late: Texas Pacific Land 2025-09-05 at 16:01; Schwab on the half day 2021-11-26 at 13:01.
- Opens known late on days with holes in the minute bars (2021-04-19, 2021-10-25, 2022-03-08, 2023-06-05) and on first trading days (Coinbase 2021-04-14, Kenvue, AppLovin, Robinhood).
- Closes with no session minute, so no closing auction: SVB 2023-03-10, Signature Bank 2023-03-13, Tiffany 2021-01-07, Biogen 2023-06-09, Hess 2025-07-18.
- About 120 to 150 NYSE names showed their close at 16:03 every day until 2023-09-20, at 16:01 to 16:02 from 2023-09-21, and on time from 2023-10-05 to 2023-10-10; the cause is not confirmed.

**Files and their forms**
- Alpaca's month folders split at midnight UTC: the last evening hour of a month's last session sits in the next month's folder, and the 00:00 UTC bar of a month's first day sits in both, with identical values.
- Hugging Face's files are split by New York month; Alpaca's rows are unsorted and its time is text in one exact form.
- Tiingo's date is a calendar date written as midnight UTC: moved to New York time it would fall on the evening before.
- Massive writes a day as midnight New York on some rows and midnight UTC on others; its column types change from file to file; its trade count is a decimal in nearly every file.
- IBKR's SPY files have no `symbol` column; `symbol=SATS` holds only the dividend-adjusted file; its files reach 2026-10-30.

**Tickers and securities**
- One ticker, two companies: META was a fund in 2021 while Facebook traded as FB, and FB is a fund from 2025-06-26; LB is LandBridge from 2024-06-28; CTRA was Contura, then Coterra; PARA is another company after 2025-08; FI was Frank's International, then Fiserv from 2023-06-07 to 2025-11-10; COR was CoreSite, then Cencora from 2023-08-30; INFO from 2024-10-10, COHR from 2022-09-08, DOC from 2024-03-04; RAL was another member's ticker until 2001; IIVI is also a preferred share.
- Renames: LB to BBWI, COG to CTRA, VIAC to PARA to PSKY, DISCA to WBD, CDAY to DAY, FBHS to FBIN, GPS to GAP, ABC to COR, FB to META, ANTM to ELV, FLT to CPAY, RE to EG, PKI to RVTY and more. Fiserv traded as FISV, then FI, then FISV again: one security. DISCK to WBD is a conversion of one share class into another, not a rename.
- Tickers taken over with no silent session: ACE into CB (2016-01-15), JCI (2016-09-06), IAC and MTCH (2020-07-01), FOXA and FOX (2019-03-19), GOOG 2014, NWSA 2013, AA 2016, Z 2015, UA 2016, IR 2020, CZR 2020, SIRI 2024; PEAK into DOC with one session between (2024-02-29, 2024-03-04).
- Silences inside one security: IIVIP (gaps up to 5 sessions), the fund INFO (4), the IIVI preferred (2), BIIB (2), BBWI.WI (1); unrelated companies following each other on a ticker: AI (31 sessions, 2020), C (Chrysler to Citigroup, 14 sessions, 1998).
- When-issued lines filed as name changes: OGN.WI, BBWI.WI, CEGVV, WBDWV, GEHCV, VLTO.WI, SOLV.WI, GEV.WI, AMTM.WI, SNDKV, SOLSV, Q.WI; twelve spin-offs first traded under when-issued tickers Alpaca's name changes lack (DTM WI, VSCO WI, EMBCV, FTREV, VSNTV and others).
- New CUSIPs under one ticker filed as name changes (BG, LH, TEL, APTV, DOC), or with no record at all (APA 2021-03-01, BLK 2024-10-01, STX 2021-05-19, TPL 2021-01-11, LUMN 2021-01-22, HFC 2022-03-14 with DINO from the next day; LRCX with its split).
- The price moves on these rename days: LB to BBWI (-17.4%), FI to XPRO (3.15 to 20.83), WRK to SW (-10.3%), AMTM.WI to AMTM (+25.6%).
- Spellings: `BRK.B` and `BRK/B`; warrants `X.W` and `XW`; Massive's `BFB`; two different securities can share a spelling.
- Vendor series that are another security for a span of days: PARA at Tiingo and IBKR from 2022-02-18 to 2025-08-06; IBKR's OKE (another company until 2023) and APO (an adjustment or another security, not confirmed); TradingView's member tickers on another feed (`TSX:BK`, `NSE:HAL`, `SET:EA` besides those of §23.3; SBNY on `OTC` is the right security); TradingView's `NASDAQ` and `CBOE` feeds are indices (`NASDAQ:INDS`, `CBOE:CMBO`).
- Whole histories under today's ticker: IBKR's MRSH holds MMC's years, its TKO WWE's, its COHR IIVI's; Tiingo holds Fiserv's under both FI and FISV; TradingView, Tiingo and IBKR file DOC, COHR, COR, META, GEN and INFO so.
- Massive's ticker lists: one row per ticker, about its last holder (FB a fund; SATS another company's preferred share from June 2026); old names missing (AAXN, ANTM, BLL, COG, FBHS, NLOK, PKI, VIAC, WLTW); FIGIs differ across a rename where a security became a new company's (WWE and TKO, DISCA and WBD, HFC and DINO); one CIK covers two share classes (GOOG and GOOGL).
- COHR moved from Nasdaq to the NYSE on 2023-02-23 under the same ticker.
- Single prints outside the session on a security's last day: COR, SBNY, TIF, BIIB, IIVIP.
- The thin funds FB and INFO have daily-bar days the minute bars lack.
- Off the exchanges after leaving: SIVB as SIVBQ from 2023-03-28 (first trade 4.50; last regular close 106.04), SBNY under the same ticker from 2023-03-28, FRC as FRCB from about 2023-05-03; GEN (Genesis Healthcare) as GENN; the IIVI preferred converted on 2023-07-03.
- Alpaca's zero-volume placeholders repeat the last price of a ticker with no listed security (SNDK before 2025-02-21; LB from 2021-08-03 to 2024-06-27; SBNY after 2023-03-13); IBKR has zero-volume days too (PARA, FB, INFO, SBNY, BIIB).
- Missing coverage: 65 member tickers have no TradingView rows (56 never downloaded; 9 held only as another instrument or a broker's quote: AVB, HOLX, CTRA, EA, KVUE, LEG, QRVO, SEE, WBD); 80 have no IBKR rows.

**Minute bars**
- Hugging Face's reports at the day's closing price after the close (at 16:10, 16:15, 18:30, 19:00, and 13:10 on half days), mostly NYSE securities and in some periods only (January to May 2021 and 2022, April 2025, August 2025 to February 2026): Molina 2025-10-22 18:30, 2026-02-05 19:00.
- Hugging Face leaves trades out: its day high reaches the official one on two days of three; there is no one-minute shift between the two sources.
- Hugging Face keeps cancelled trades: CDW 2023-05-18 from 04:00 to 04:15, 13 bars from 6.48 to 95.00 against a previous close of 173.25.
- Hugging Face holds a minute more than once in many months (most on 2026-03-31; SBNY on 2024-05-31, after it left the set); a minute held in parts: Grail 2024-06-28 15:42.
- Hugging Face's eleven dates with holes: 2022-08-24, 2022-09-09, 2022-09-28, 2022-09-30, 2023-03-10, 2023-03-13, 2023-03-14, 2023-03-28, 2024-11-13, 2024-11-15, 2024-12-05.
- Hugging Face bars beyond every other dataset, left out as unbacked: Deckers 2022-05-27, Centene 2022-01-26, O'Reilly 2021-04-15, First Solar 2023-05-12, Freeport 2022-10-21, Devon 2022-05-06; First Republic 2023-04-28 (119 bars at 1.79 to 2.38) is backed by Alpaca's own bars, and the press gives 2.21 after hours.
- Alpaca's reports at old prices outside the session besides AMD's: Eli Lilly 2025-04-17, PayPal 2026-02-03.
- MEMX's late reports: Tyler Technologies' bar of 2021-03-04 18:26 at 383.36 to 375.86, while the market stood at 408 to 410.
- Healthpeak 2023-03-10 19:53: a lone bar at 23.00, 7% above the close of 21.42, looks like a stray print and passes the backing test.
- Halliburton 2022-11-02 before the open: a block of 1.8 million shares reported late at the prior close.
- NVR 2021-04-22 trades in odd lots: the largest unbacked session gap, 0.50%.
- IHS Markit 2021-10-25: no daily source but Alpaca's own broken bar; its session bars from the second source are left out as unbacked.
- Alpaca's prices finer than a cent against IBKR's to the cent: only 72% to 80% of minutes exactly equal.
- Yahoo serves no hourly bar older than about 730 days and no minute bar for the window; some tickers are not served; outside the session its bar is wider; days before a later split are on another scale; 3M 2025-10-21 06:35 lies 2.1% outside its hour; FMC 2025-10-29 18:30 is a report at 29.04 in an hour of 21.12 to 22.69.

**Daily bars and volume**
- Alpaca's lost dates: its daily and minute bars lack the same part of the day (TransDigm 2021-10-25: a high of 645.38 in both, 649.68 elsewhere).
- Alpaca's last-trade closes: AAPL 2022-02-24, 162.51 against the auction's 162.74; CBOE's closes in early 2021 are half-cent last trades (92.795).
- Single wrong values: NVDA 2024-06-10 high 195.95 (true 123.10); MRK 2021-06-11 low 15.32 (75.60); TSLA 2021-03-01 and 2021-03-04; CMI 2021-06-01; Lumen 2023-01-24 high 6.19 (5.88).
- Amentum 2024-09-30: an official high of 32.25 the minute bars never reach (29.56 in both minute sources).
- Labcorp 2021-04-19: the high flips between Alpaca's 261.25 and TradingView's 263.619 (the minute bars 262.51).
- L Brands' August 2021 spin-off is in TradingView's and IBKR's past prices (1.2373): two wrong sources agreeing, with opens up to 24% off.
- IBKR restates for later splits and for spin-offs no split record gives (AT&T, Exelon, Danaher, Western Digital and about twenty more); splits after the window must be undone too (Monster, KLA, DuPont's 1-for-3 of 2026-06-24); Netflix's split of 2025 puts its earlier days on another scale at IBKR, so the sampled day of 2023-09-05 is compared only once that split is undone.
- TradingView's Paramount series ("Cboe One:SKYD") is a patchwork of another instrument (22.86 against 18.91 on 2023-05-04).
- TradingView's float noise (Fortune Brands 2021-01-04 volume 980,256.65589661) and volumes that are not whole; Massive's six-decimal highs and lows (ADM 53.762194 on 2024-11-18).
- SPY's close of 2021-01-04 is 368.79 (TradingView, IBKR, a price history), not Alpaca's 368.97; its last regular minute closes at 368.85.
- Fortune Brands 2022-12-15: Fortune Brands and MasterBrand open 4.3% below the prior close; their real first trades come at 09:37 and 09:38.
- PPL 2025-08-11 and Texas Pacific Land hold a small part of the day in their minutes.

**Splits and spin-offs**
- Spin-off factors filed as splits: Dell 2021-11-02 at all three sources (1.973); Massive's IBM 2021-11-04 (1.046), GE 2023-01-04 and 2024-04-02, Honeywell (1.061), MMM, LH, LEN, FTV, DD; 14 at Tiingo.
- Tiingo states a spin-off as cash only (DHR 2023-10-02, DD 2025-11-03, CMCSA 2026-01-05), as both (K 2023-10-02: 3.67 in cash and a factor of 1.065, the same thing since 59.51 / (59.51 - 3.67) = 1.066), or as neither (XRX 2026-02-09).
- SL Green: Tiingo rounds its factors to 0.971 and 0.97; a split of 2021-01-21 (0.9716, a reverse split with a special dividend) is not confirmed by the price.
- Massive's FI split of 2021-10-04 (1-for-6) is Frank's International, while Tiingo's FI that day is Fiserv; it finds no security.
- Booking's 25-for-1 falls after the window (2026-04-06).
- Tiingo's PARA holds another security (factors of 0.02 on 2024-09-19 and 0.1 on 2025-07-08; closes of 0.07).
- Xerox's warrants of 2026-02-09 filed twice (one row with a pay date of 2026-02-12, one without; two ids).
- Jacobs handed out Amentum shares twice (2024-09-30 at 1; 2025-05-16 at 0.060835, worth 1.0% of the price and not seen in it).
- Spin-offs of shares of an existing company: AT&T to WBD 2022-04-11, BDX to Waters 2026-02-10.
- THNPF has no bars; TradingView's AstraZeneca is on another scale.

**Dividends**
- DVN 2024-03-14 and FCX 2022-04-13: Massive splits one dividend into two parts; for FCX the sources disagree (0.15; 0.075 + 0.075; 0.075; IBKR 0.15).
- Alpaca repeats a dividend under two CUSIPs on 23 days (SL Green 11, Federal Realty 4, APA 2, Bunge 2, GE, L Brands, Linde, Seagate).
- Alpaca's payable date is 1 to 5 days after the real one on many dividends Massive also holds, its process date right (all 16 paid on 2024-05-15 show 2024-05-20); the set takes Massive's.
- Alpaca's after-tax amounts for 15 companies from 2023, with gaps (ACN 2023-04-12: 0.84 against 1.12; MDT 11 of 21, TEL only from 2025); its `foreign` and `special` marks are unreliable (ACN 2023-10-11; WRB 2024-06-24; PCAR's year-end specials unmarked).
- Payment dates weeks before the ex-date (NWL 2021-06-30, ALL 2023-03-30); lone records the web found not real: Lockheed's 5.00 of 2021-03-09, Mid-America's 1.0625 (a preferred share's), Allstate's and Newell's 0.08, Equifax's 0.025, WWE's 0.12 (declared, never paid), CoreSite's under COR, Enerflex's under EFX, Ralliant's under FTV, an Ares preferred share's, Camden's.
- Massive dates Colgate's dividend of 2024-04-19, Gap's of 2021-04-06 and SPY's wrongly, in a way no rule finds (a record date far from its ex-date shows only Colgate's): each is corrected by a hand-entered record (§23.10). Its file holds 33 currencies other than the dollar, and dividends under a company's other name (BF.B, ABC and COR, PKI, RE and EG; ViacomCBS's under PARA from 2021-03-12).
- IBKR's dividend steps are too large before a later split (Nvidia 4 times, CSX 3, Paccar and Raymond James 1.5); its OKE and DOC hold another company's dividends; it is wrong on Ford 2025-02-18, Devon 2021-12-09 and Capital One 2021-08-06 (0.60 for 1.20).
- Freeport-McMoRan: Alpaca and Massive give only the base dividend (0.075 for 0.15).
- CRH declares in euros, and Alpaca and Tiingo convert at different rates (0.950015 and 0.98 on 2022-03-16).
- Qualcomm 2021-03-03: Alpaca and IBKR 0.65 against Massive's 0.68.
- Tiingo lacks variable or special parts (Coterra 2022-03-04, Devon 2023, Ford 2023-02-10), counts too much (ConocoPhillips 2024-05-10) or a pre-split amount (Amphenol 2021-03-22), repeats real dividends on extra dates (BG 2021-10-15; APH, AOS, MKTX, CARR), and still counts the lone dividends in its adjusted series.
- Tiingo and Massive both lack ABC's dividends of 2021: two silent sources do not prove a dividend wrong.
- ADR amounts are net of withholding; five spin-offs are filed as cash dividends.

**Exits**
- A merger's effective date is the first day the security no longer trades; the last traded day is the session before, or two before (CTLT, ANSS, WBA, HES); CXO and NLSN have a last bar on the effective date itself.
- Merger records of another company under our tickers: COR 2021-12-28, COHR 2022-07-01, IIVI 2023-07-03, DOC 2024-03-01.
- Reorganisations of one share for one that are no exit: APO, FRT, J, LIN with no received ticker (empty text: APO and FRT 2022-01-01, J 2022-08-29, LIN 2023-03-01); WELL, KKR, KIM, PEAK, PSA and CRH into the same ticker.
- HES: a second merger record on 2025-07-21, after its last trade before the open of 2025-07-18.
- Effective dates on a weekend: APO, FRT, KIM (1 January), CMA 2026-02-01.
- Alpaca names no buyer for ATVI (Microsoft), CERN (Oracle), COR (American Tower), nor for unlisted buyers (K, TWTR, CTXS, NLSN, CTLT, DAY).
- CyberArk 2026-02-11: a merger filed among the unit splits (2.2005 PANW shares and a placeholder code, `M26CNT069`).

**Membership**
- FB and META: a rename inside one stay; the fund that traded as META in 2021 is in no ticker history.
- Fortrea's stay is two market days (2023-07-03 a half day, 2023-07-04 a holiday).
- Last days on a Sunday, or the Friday before, in the file's terms (Fortune Brands 2022-12-18, Dayforce 2026-02-08).

**Polars' query engine and the files** (here the engine is Polars', not DOKIMOS's backtest engine)
- The engine hands rows to a group in no fixed order: sort before taking a first price (an unordered first minute was right by chance about one time in four).
- `unique()` keeps the order of first appearance on this engine without promising it: keep `maintain_order=True`.
- Summing parts of a share in another order changes a volume in its last digits (6 × 10^-16 of it).
- The engine once warned that it reached its limit of 512 threads while reading the dividends' witness; every result was the same.

---

## 24. The macro set

The second set built, beside the refined S&P 500 set: the US macro series with every release of each, in `archive/data/refined/macro/`. It has no bars, no sessions and no securities, and is the worked example of values that are revised and of a table that states no time, which shows the information layer is not built around prices. How the Context reads it is §10.13. Timings are measured on this PC, plugged in.

### 24.1 What it is

- **Built by the pipeline** (§9.2): from `development/`, `python -m pipeline.datasets.macro` writes the set, with its legend and the record of its build, as a market set is written. Its recipe is `MacroSet`.
- **From ALFRED's files alone** (`raw/alfred/`): the eleven series the raw folder holds, each whole with all its releases. The newest fetch is read alone, since it holds every release. Nine are the starter series (D75): consumer prices and core consumer prices, payrolls, the unemployment rate, GDP, industrial production, the fed funds rate, and the 10-year and 2-year Treasury yields, a starting set to be extended at any time. The other two are the three-month Treasury bill rate (`DTB3`), which a run can name as its rate for cash (§14), and the 10-year yield less the 2-year (`T10Y2Y`).
- **`observations`:** one value of a series for one period, as one release stated it, in the columns `series, period, known_at, released_on, value`. A later row of the same series and period is its revision. A release that repeats the value before it is left out: it is no revision. A value withdrawn with nothing put in its place gets a row with no value, from the day after it was last shown, since nothing else would say so. `known_at` is the end of the release day in New York: ALFRED states the day and no clock time, and a day with no clock time counts as known at its end (D96). So what was known before ALFRED's own records begin is not in the set: a series' early values count as known only from its first recorded release, consumer prices from 1972 and the yields from 2005.
- **`series`,** 11 rows: each series as its source describes it: title, frequency, units, seasonal adjustment. It states no time: nothing says since when a title, a unit or an adjustment has held. A rate's units state it is a percentage ("Percent"), which a run that names a rate series for interest on cash relies on (§14).
- **On the real files.** ALFRED's files show 222,818 values, 7,784 of them with none. 95,448 repeat the value before them and are left out; one row is added for a value withdrawn (the two-year yield of 2021-06-03, shown for one day as 0.16, and then no more). `observations` holds 127,371 rows for 68,517 periods. Industrial production is the most revised: all but one of its periods, one of them released 44 times.
- **One real figure.** Consumer prices for December 2020 were released on 2021-01-13 as 261.775, and revised on 2021-02-08 to 261.560, then in February of 2022, 2023, 2024 and 2025, to 262.045.

### 24.2 On the set

- **Every read is the one a plain Polars query on the Parquet file gives:** both views whole (127,371 rows and 68,517), and reads at moments drawn by chance, many of them a nanosecond before a release becomes known.
- **December 2020's consumer prices:** not there a nanosecond before the 13th of January 2021 ends in New York; 261.775 from then; 261.56 from the end of the 8th of February; 262.045 after its last revision. Read with every revision at a clock in March 2022: three rows.
- **The yield withdrawn:** 0.16 on 2021-06-05, empty from the next midnight.
- **What a read costs,** in thousandths of a second: one series' last 12 periods 1.4; one series whole, 957 periods, 1.0; all eleven whole, 68,494 periods, 9.5; every revision of all eleven, 127,346 rows, 4.0.

### 24.3 How it is checked

`development/tests/pipeline/test_macro.py` holds each rule of §24.1 on raw files written in the test, and on the real files the counts of §24.1. The reads' tests (§10.14) hold the figures of §24.2.

---

# Part IV. Building it

## 25. Build plan

How DOKIMOS is built: its stages and the rules every step of them follows, what is built today, where the built product does not yet hold the design, the groundwork that comes before stage 4, and stages 4 to 7. This chapter is the one place that says what is built.

### 25.1 The stages

DOKIMOS is built in stages 0 to 7. Foundations come first, and each stage closes with tests that pass or fail. The stages build the real system directly, with the speed-critical core in Rust, checked against references worked out apart (§21).

Stages 0 to 7 are the **floor**: the smallest complete system, general in its interfaces and minimal in what it implements, that takes an idea in chat to runs and comparisons. Nothing outside the floor is built until the floor works end to end (§26).

| Stage | What it delivers | Size (weekends) | Where it stands |
|---|---|---|---|
| 0 Setup | the repository; Python 3.14 and the project's one environment, `archive/infrastructure/.venv`, with `archive/infrastructure/requirements.txt`; the Rust toolchain; `CLAUDE.md`; the handling of secrets | — | built |
| 1 The refined dataset | S&P 500 members and SPY, one-minute and daily bars, 2021-01-04 to 2026-03-31, built from the raw downloads by the data pipeline (§23) | — | built |
| 2 Information layer | the information model; a dataset's declaration; the kinds its first two sets hold (bars, stays, events, values that are revised, tables that state no time); the point-in-time index in Rust and the Context; universes; raw prices with corporate actions; the total-return index | — | the part the engine reads is built; the other parts come with the stage that first needs each |
| 3 Engine and broker | the clock, the loop and the time rule; order types and the price each gets; bars that cannot tell, settled and listed; drill-down to finer bars; costs, profiles and the broker's models; the account, with cash interest; the checks of every run | — | built, but for the parts a later stage needs; the groundwork puts its base right (§25.5, §25.6) |
| The groundwork | steps 0 to 5: the engine on one clock, and the names; a set known by its rows; settings of any kind; the account's currency, borrowing and short selling; synthetic data; the Context as the gate | — | under way: step 0.1, its first six parts, the clock, the waiting orders, the price an order gets, closing orders bar by bar, the lots and the broker, written (§25.6) |
| 4 Features, learners and strategies | steps 6 to 9: feature builders; the strategy file, its runner and its first parts; learning; checks against published results | 3–4 | not built |
| 5 Backtests, sweeps and comparisons | specs and run ids; the strategy store and the analysis database; sweeps, with many runs at once; the recording; walk-forward choosing; comparability and aggregates; metrics, range metrics, bands, baselines, Monte Carlo, regimes; reports and summary cards | 3–4 | not built |
| 6 Self-tests | the full self-test suite, quick and full, run by hand; synthetic single trades beneath the minute bars | 1–2 | not built |
| 7 The Claude loop | the command line, the skill, the first strategies; a process of its own for written code | 1–2 | not built |

The order is 0, 1, 2, 3, the groundwork, then 4, 5, 6 and 7. Steps 0 to 5 change what is built; steps 6 to 9 are stage 4 itself. Sizes assume Claude writes most of the code and the owner reviews it; they are provisional.

### 25.2 How each step and stage is built

- **At the owner's word, one at a time.** A step or a stage is built only at the owner's word, in `development/`: built, tested and reported, and the next one waits. `research/` is for trying what is not yet settled; what is settled is written in the product, and nowhere else first. Each part is shown to the owner as it is built: its code, what it does, its tests.
- **Its lessons first.** Before a stage, or a step of it, is built, the lessons of that stage are read (§28.4). The build rules of §28.3 hold throughout.
- **How it is checked:** by each kind of test of §17.6, since none sees everything: a test for each new rule or fix that fails on the code before it, a case worked out by hand for each rule, two worlds, the counts on every run, a reference worked out apart, and deliberate breaks.
- **How it closes.** All tests pass. The two pinned results (§14.12) do not move unless the step says so, and why. A change to the core is timed against the core before it, the two run in turn, plugged in (§21.10).
- **In the code:** no nested functions, lambdas or closures; names say what a thing is (D112); whenever possible no comment; a comment only where it is needed or of real benefit, to state an assumption a reader could not see or to explain what would confuse from the code alone, as short as it can be, and never pointing to the plan, a decision or a conversation; Polars; a library is added only when code uses it, pinned at its exact version.
- **Never:** a commit or a push; a change to a raw file, or a download, without the owner's word (D103); a read of the keys file.
- **The plan follows the work.** When a step is built, the plan stops calling that part not built, and `CLAUDE.md` says where the work stands.

### 25.3 Which stage builds what

A part of the design that nothing needs yet is built by the stage that first needs it. The design leaves room for it from the start, so adding it changes no design. So stages 2 and 3 are built in part:
- margin, borrowing and short selling are built in the groundwork (step 3, D122), and so is synthetic data, bars for now (step 4, D123);
- what stages 5 to 7 build of stages 2 and 3 is listed with each (§25.8 to §25.10); what waits for a strategy that needs it is listed with stage 4 (§25.7);
- the registry of permanent security names (D83) is built before a rebuild whose window starts on another day: it reads the refined set's provisional names and keeps them.

What lies beyond the decided design is later work (§26).

### 25.4 What is built

Stages 0 and 1 are built, and of stages 2 and 3 the parts needed first. Of the groundwork, steps 0.1, 0.2, 1 and 2 are built, and of step 3 the slices 3.0 and 3.1; slice 3.2 is under way (§25.6).

**Stage 0: Setup.**
- A git repository at the project root. `archive/infrastructure/.venv` is the one environment for the whole project, with Python 3.14 and the libraries of `archive/infrastructure/requirements.txt`, at exact versions (§21.11). The Rust toolchain, with Microsoft's C++ build tools.
- Secrets: keys live in a git-ignored `archive/infrastructure/.env`, and `archive/infrastructure/.env.example` lists their names only.
- `.gitignore`: `.env`, the `.venv/` folder, Rust's `target/` build folder, the compiled core in `development/dokimos/` (`*.pyd`, `*.pdb`), `archive/data/`, `archive/backtests/`, caches, `.idea`. The strategy store, sweep definitions and reports are committed.
- `CLAUDE.md`: where things live, the coding conventions, Claude's working rules (§19), kept short.

**Stage 1: The refined dataset** (D87). S&P 500 members and SPY, one-minute and daily bars, 2021-01-04 to 2026-03-31, built from `archive/data/raw/` into `archive/data/refined/sp500/` by the data pipeline in `development/pipeline/` (§9, §23). One command, `pipeline/datasets/sp500.py`, builds the set from the raw downloads, with its checks, its legend, the rows it leaves out and the record of the build. Every step of the pipeline is written and run but the extract step, whose collectors are later work (§26). Not built yet: standardise's report of a missing or shorter raw file (§23.6).

**Stage 2: Information layer, the part the engine reads** (§10).
- The package, `development/dokimos/`, its Python and its Rust together (D105), built by maturin from `archive/infrastructure/` into `.venv`; its tests in `development/tests/`, laid out as the product (§22).
- `core`: time (`moments.py`) and the sessions a dataset states (`sessions.py`).
- `data`: a dataset's declaration, one file for each dataset in `development/configs/datasets/`, with the kinds its first two sets hold: bars, stays, events, values that are revised, and tables that state no time; and universes, declared in `development/configs/universes/`.
- `information`: the point-in-time index in Rust, the working copy, and the Context over them, which serves any dataset that states its own declaration, as it was known at each moment: the one-minute and daily bars; universes, as static lists and as the refined set's members of each day, a security eligible only after its listing plus a warm-up; raw prices, with corporate actions as events; the forward total-return index; values that are revised, with their two views; and tables that state no time.
- Its worked examples: the refined set, and the macro set (§24), ALFRED's series built into a set of their own by the same pipeline (`pipeline/datasets/macro.py`): a set of another kind, which shows the layer is not built around prices.
- Held by the tests of §10.14.

**Stage 3: Engine and broker** (§13, §14). One account replayed over a dataset's bars, by the engine as it stands before step 0.1 (§25.5):
- the loop; market, limit and stop orders, with their expiry and their closing orders; what a bar can tell (§13.7), a bar that cannot tell settled by finer bars and then by the profile's cautious or optimistic rule, and listed; costs by part, and profiles;
- the broker's models (D110, D111): each variable part of the broker a question, each model of it one Rust file, chosen and swept by the profile, the order types chosen by each order;
- the account, with every split, dividend, spin-off and exit, and interest on its cash at the rate the run states; decisions made beforehand or inside the run, with the account in their Context;
- the time rule checked on every fill, and the account on every run; the oracle as a self-test (§17.4); the two benchmark replays, kept with the tests, which give the pinned results (§14.12).

Orders fill on the bars the run names, as the set states them, a daily high or low no minute reaches included (D98). Held by the tests of §14.12.

The explanation document, `archive/docs/dokimos_explained.md`, has a chapter for each layer built: the data, the information layer, and the broker and the engine.

### 25.5 Where the built product does not yet hold the design

The engine reads the whole history before a run starts, and works out where an order fills as the order is placed, from bars to come. And it tells time in two ways: what a strategy reads counts from the moment each value is known, while what happens to its account counts from the bars' own start and end. So five things a run shows rest on what comes after them, against the rule that a run acts on what is known and on nothing else (D117):
1. A fill counts from the moment its bar starts or ends, before its dataset says its price is known. A decision in between is shown a price that is not known yet: a day's first price is never known as its bar starts.
2. A cancel that arrives in a slot with no bar acts at once, so the order vanishing tells the strategy that no trade will come in that slot.
3. A weight stated again is sized from where its earlier order will fill, which is a bar to come.
4. An order that bought or sold can be listed among the orders that traded nothing.
5. Two of the tables a run gives are written in no stated order.

The product's tests do not see them: they compare two histories alike in every bar that had started, known or not. Step 0.1 closes all five, and puts two worlds in place of that test (§17.2). What else each step of the groundwork changes in the product is stated with the step.

### 25.6 The groundwork before stage 4

Six steps put the base right before stage 4 is built on it.

| Step | What it does | Can a pinned result move |
|---|---|---|
| 0.1 | The engine on one clock: it acts at each instant on what is known by then, gives an order the first price made after it, and counts a fill from the moment its price is known | yes, both: for the moment written on fills and valuings, and for the price of an order that comes inside a bar |
| 0.2 | The names: weight, model, closing orders, and a percentage for each rate and cost | no |
| 1 | A set is known by the fingerprint of its rows | no |
| 2 | Settings of any kind: a setting of a model can be a text, a name among a few, another model or a list of models | no |
| 3 | The account: each security's currency; borrowing, short selling and falling short as models of the broker, held by one test | no, with the default settings |
| 4 | A source of synthetic data, bars for now | no |
| 5 | The Context as the gate: a strategy declares what it reads, and the declared rows are loaded once and served by the run's clock | no |

Step 0 is two parts, both built: the engine, then the names.

#### Step 0.1 The engine on one clock

**What it builds.** The engine of §14.1 on one clock (D117), in six parts, each holding one thing: the clock, which alone holds the bars; the waiting orders; the price an order gets; the account; the broker; and the loop. The rules it follows are §8, §13 and §14; what the engine never does, anywhere, is §14.1's.

**What it changes in the product.**

| The product now | It becomes |
|---|---|
| the whole history is read before a run, and an order's fill is found as the order is placed, from bars to come | the clock hands out each price as it becomes known, and a fill is found then |
| a fill counts from its bar's start or end | from the moment its price is known |
| an order that comes inside a bar gets that bar's last price | the first price made after it |
| a purchase short of cash spends what there is, and the rest is dropped, as it first meets its price | it is refused whole, once nothing more trades at its price; spending what there is stays a model (`trimmed`), settled at that same moment |
| units are numbers of no fixed precision, an account keeps them apart from any lot, whole units are rounded down as they are, and a run is in whole units or in fractions throughout | units are counted in thousandths of a unit, held only in lots, each lot in the step of the order that opened it, whole or in fractions as that order says, and rounded down to their step after a billionth is added; a lot an event leaves with a fraction trades in the finest step the broker allows, and where that is a whole unit, in whole units with or without the fraction (§13.4, §13.5, §14.7) |
| a weight is sized by the engine | by the strategy's own part; the engine is handed orders only |
| the core calls the strategy's Python at each of its moments | whoever holds the run asks it for its next question and hands it the answer; nothing in the core calls back into Python |
| a position's closing orders are found ahead, for all bars to come | settled bar by bar, by the same rule |
| one holding for each security | lots, each with its own closing orders, which a later decision can state again by the lot's id; closing orders stated for some of a lot's units split those off as a lot of their own |
| a strategy names its orders, and an order with no name cannot be cancelled | the engine gives every order an id, one more than the last, and the strategy refers to orders and lots by id alone (D135) |
| a sale that names no lot sells from the security's one holding | an order that names no lot opens one (a sale, refused until step 3); a close names its lot and a number of units, and the engine never picks a lot |
| a cancel that comes too late cancels the closing orders of the purchase; a cancel can stop an order still waiting for its first price; a cancel that arrives in a slot with no bar acts at once | the late cancel is void; no cancel acts before the first price of an order that came while its market was open; a cancel acts once every price made before it is known or past its deadline |
| an order lapses at the moment its expiry states, even where that moment lies past the data | once every price made before that moment is known or past its deadline; where it lies past the data, the order still waits as the data ends |
| an order that traded can be listed as having traded nothing; two tables in no stated order | one outcome for each order; every table in a stated order |
| the time rule is checked against the moments a bar starts and ends | against the moment each price is known, with the other counts on every run (§14.10) |
| a dataset that states no sessions has no session type, and every order type fills in each of its bars | no order fills on it: a market states its sessions, and one that never closes states them as always open, a session type the profile names like any other (D106) |

**How it is built.** Where a part could be built in more than one way, the way taken is stated with the part: who holds the run, how the next price is found and how the orders are kept (§14.1); how whole units are rounded (§13.4). The cost of a run is held to that of the product before this step, the five runs of §14.12 measured on both: how the broker goes through its waiting orders and how the lots are kept (§14.1), and how the account is read (§14.5). What still costs time is the checking itself, and reading a security's lots; saving them waits until a measure asks for it (§26.10).

**How it is checked.** Each part gets its cases worked out by hand, two worlds (made by hand in the tests until step 4's source writes them), the counts on every run, and three runs on the real set against the product as it is: SPY above its 200-day average (56 fills), SPY above its 30-minute average (850 fills), and equal parts of 30 securities (7,151 fills). The product as it is before this step is kept, unchanged, in `research/experiments/the_product_before_step_0_1/`, with how to run a test against it.

Three safeguards are held as well. No input trips them, so their tests pass on the product as it is now:
- the run's own check that no fill comes before the broker had its order: by a deliberate break of the part that finds the price an order gets, which the check must catch;
- the stop-loss's fee and slippage when a bar cannot tell: by the worth each outcome is given, since the stop-loss is always the outcome worth least and its costs never change the rule's pick;
- a penetration asked about a bar's first price: by a model made for the test that reads the bar it is handed, and must find that price alone.

**Slices.** The engine is written in the product, in `development/dokimos/`, part by part, each shown to the owner as it is built.
- **Slice 1:** the engine on one clock, with each table stated as the product takes it now (a first price known as its bar starts, the others as it ends), what cannot be paid dropped, and an order that comes inside a bar given that bar's last price. Every run gives the orders, units, prices and fees it gives now, or the difference is traced to one rule of this step and listed.
- **Slice 2:** each table with the moments its dataset states, the first price made after the order, the rule on a cancel, and the settings of this step. Both pinned results are pinned again, after each difference in their orders, units, prices and fees is traced to a rule of this step.

**Where it stands.** The clock is written, `engine/clock.rs`, with its tests in `tests/dokimos/engine/clock.rs`. It hands out each part of a bar, and each official price, as it takes effect, in order by its table's slots and their deadlines; it hands out a bar whose first price misses its deadline by its last price alone; and it hands out each official close a closing auction made as one more price in its security's line, in the order made, the bars after it waiting for it until its deadline at the latest. It lists every price published after its deadline as late, as it is published. In the same line it hands out each place where a cancel or an expiry ends an order, once its moment has come and every price before it is known or past its deadline, and never one past the end of the data; a test drawn by chance holds it to a plain walk over every minute, on 2,000 worlds. The waiting orders are written, `broker/waiting_orders.rs`, with their tests in `tests/dokimos/broker/waiting_orders.rs`: one list for the run, in the order of the orders' ids, which is the order they were placed, whatever order they reach the broker in. An order leaves the list as it ends, so the list holds only what still waits, and a second ending finds nothing and is refused; it is held by the ids, so an ending moves no other order. The price an order gets is written, in `broker/fills.rs`, with its tests in `tests/dokimos/broker/fills.rs`: one rule for a price made alone, a bar's first price or an official close, and one for a bar's other prices, each handed the bar as far as it is known, and none asked about a bar its order came inside of. Closing orders meet a price made alone by the rule any order meets it by, and a bar's other prices from where in the bar the lot was taken, in `broker/orders.rs`, with their tests in `tests/dokimos/broker/orders.rs`. The lots are written, `broker/lots.rs`, with their tests in `tests/dokimos/broker/lots.rs`: each lot known by the id of the order that opened it, held in the order of the ids; a close of a number of its units, all or some, refused beyond what it holds; its closing orders stated again, or for some of its units split off as a lot of their own under a new id; a split that changes the units of every lot of its security and keeps their ids; and the lots of a security that leaves, ended with it. Nothing in it can pick a lot: every change names one. Of each security it keeps its units, its lots and its lots with closing orders as its lots change, held by a test drawn by chance to what going through every lot finds. The broker is written, `broker/broker.rs`, with its tests in `tests/dokimos/broker/broker.rs`: handed the prices of one instant that were made at one moment and are alike, each the same part of a bar or each an official close, it goes through its waiting orders once, each finding its own security's price, ends what has waited its number of bars, meets the closing orders of the lots of those securities that have any, then fills sales before the purchases the cash pays in full, in the order they were placed, and again until a round trades nothing, and only then settles, one at a time, each purchase the cash does not pay, refused whole by default; a purchase opens its lot and meets its closing orders at that same price, a close sells from its own lot alone, and one whose lot is opened at that price waits for it; a cancel ends its order where the run tells it to, but an order that came while its market was open for it and has met no price yet meets its first price before it ends, and one whose cancel has not ended it as the data ends is listed as cancelled; a change of a security's units cancels its orders and its lots' closing orders and keeps the lots' ids; every order, and every lot's closing orders, end once. The account it fills into is written, `broker/account.rs`: cash and lots, with the units of a security the sum of its lots, counted in thousandths of a unit (`broker/thousandths.rs`); a purchase buys what it asks for in its order's step, whole or in fractions as the order says, where the cash pays all of it, and otherwise does nothing, or what the profile's model lets it buy where it is settled; a close sells from its own lot, in that lot's whole steps, with or without what an event left over them. The loop is written, `engine/run.rs`, with its tests in `tests/dokimos/engine/run.rs`. Whoever holds a run moves it forward to its strategy's next decision, is shown the account as it stands then, and hands it what was decided. At each instant it moves the clock; hands the broker each part of a bar, and each official close, as it becomes known, and ends an order where its cancel or its expiry is reached among them; lets the orders, the cancels and the closing orders stated again that reach the broker now join it, each order told then the first bar and the first official close made after it, and each cancel, each expiry at a moment and each statement of closing orders put in its security's line; values the account at each official price that becomes known, from the first decision on; pays interest as each day the data still reaches starts; does what each event of the instant gives, and pays what is owed then; stops for the strategy's decision where the instant is one of its moments; and checks, last, the first prices made at that very instant. Each order gets the next id as it is decided, and so does each lot an event hands out; a decision with an order the broker does not take is refused whole, and its ids are not used. The clock holds the run's finer bars too, and hands the broker those of a bar only once that bar is over. The core hands the loop to Python as `Run` (`lib.rs`), with its tests in `tests/dokimos/engine/test_run.py`. It is built from the tables the clock holds, each with the moment each part of it is known, the slots and their deadline, the events, the strategy's moments and the profile. Moved forward to each decision, it says the account as it stands, each value on its own and only when asked: its cash, what it is owed, the price of each security, the securities held, its lots, or those of one security, with the step each trades in and what an event left over whole steps, its fills and its orders; it counts each time it moves on or takes a decision; it takes the orders, the cancels and the closing orders decided, and gives back the ids of the orders and of the statements; and at the end it gives its tables. `engine/run.py` holds a run of a dataset: it hands the core the dataset's tables, each part with the moment slice 1 states it known, with the events, the sessions and the profile, and names what the core gives back. It holds the run's one account, `Portfolio` in `broker/account.py`, which reads each value from the run when it is asked for, keeps it while the run stands still, and hands lots and waiting orders as records (§14.5), with its tests in `tests/dokimos/broker/test_account.py`. Until the strategy runner is built, `decision/runner.py` holds that run: at each moment it asks a strategy's function, and hands the run the orders it answers and the orders it cancels. A strategy that thinks in weights turns them into orders itself, with the policy it names: market orders for weights, `decision/execution/market_orders_for_weights.py`, is the one built, with its tests in `tests/dokimos/decision/execution/`. The tests of the broker and the engine hand the core orders. The three runs of the real set and the two pinned runs are set against the product before this step, in `research/experiments/engine_on_one_clock/the_runs_against_the_product_before.md`. The pinned runs give the very same fills. The three runs state weights and name market orders for weights, so they differ from their first purchase: a weight is now the units closest to it at the price shown, where it was a sum spent at the price filled. Each difference is traced to one rule of this step: that sizing, units in thousandths, a close in units at the price shown, a fill for each lot closed, every order's ending listed, units handed out rounded down to a thousandth, and a valuing written as its price becomes known. The two pinned results are pinned again. Of slice 2, the first part is built: each table with the moments its dataset states. A table states by when its bars are known at the latest (`known_by`, §10.5), and one that states none cannot be filled on; `engine/run.py` hands the core, with each bar, the moment its first price and the moment its other prices are known, as the table's known times state them; the time rule is checked against those moments (`engine/time_rule.rs`); a lot is taken as its trade is made; and the core says of each fill whether it came after the valuing of its instant (§14.10). Set against the runs before it: the trades of both pinned runs and of the two runs on SPY are the very same, each fill at a first price written a minute later, as that price is known. The daily replay's fills at a day's other prices are written as that day's close is known, 16:01 to 16:30, so a day's earlier valuings no longer hold them and its last does, but on the two days the set states no moment for a price (CBOE on 2023-06-05, Biogen on 2023-06-09), which count from the end of the day's hours. The run of a thirtieth of the account in each of 30 securities gives 9,856 fills against 9,862: on 2021-02-10 Abbott's first price is known at 9:33 and the others' at 9:31, so its sale no longer pays for a purchase made at 9:31, of which one unit was dropped. The second part is built: the first price made after the order (§13.3). An order meets only the bars that start as it reaches the broker or after, and every official close made after then where it takes part in the closing auction: an order at the market and a limit do, a stop does not, and of a lot's closing orders the take-profit does and the stop-loss does not. The core is handed the closing auctions apart from the prices the account is valued at: the closes whose moment the table of the days states. The clock puts each in its security's line of prices, and the bars after the session wait for it (§8.5). The time rule, with the run's own stop, holds every fill at a bar's price to an order the broker had by that bar's start, and every fill at an official close to one it had before that close was made. Set against the runs before it, four of the five give the very same fills, valuings and endings, since none of their orders comes inside a bar. The minute replay's orders reach the broker one second into a minute, and each of its differences is one of four. Its 2,520 purchases at the market: 2,514 move from the last price of the minute they came in to the first price of the next minute that has a bar, and 6 came in a minute with no bar and fill as before. Five of those purchases, and the closing orders of those five, are for another number of whole units, at the other price. 131 limits that had filled at the last price of the minute they came in now fill later, 10 at their own price and 121 at the first price of a minute that opens beyond it. And one such limit, Alphabet's of 2022-05-03 at 12:30, is never reached again that day and lapses, so the replay gives 10,796 fills for 10,797. Its other 8,140 fills are the very same. That every waiting order in the book takes part in the closing auction, and that the bars after the session wait for it, changes no fill or valuing of the five runs: on the real minute bars a limit that a close goes through is reached by an earlier minute, and none of the minute replay's 384 day limits that lapse has a close through its level. Ten of those lapses come later, after the closing auction of a security whose close is published three to fourteen minutes after the session, and so later among the endings. The pinned results are `fd0b3497182bb22b`, as before, and `62ae483520df96eb`. The third part is built: the rule on a cancel, and the lapse of an order at its expiry (§13.4). A cancel, and an expiry at a moment, take their place in their security's line of prices, and end the order once every price made before them is known or past its deadline (§8.5); and the prices known at an instant are checked before what reaches the broker then. Set against the runs before it, the five give the very same fills, valuings and endings: none sends a cancel, and the minute replay's day limits, which now lapse once every price of their session is known, its closing auction included, end in the same order as before. The fourth part is built: a purchase the cash does not pay is refused whole, once nothing more trades at its price (§13.4). Set against the runs before it, the two pinned runs give the very same tables, since their accounts are never short of cash, and their pinned results stand. The three runs state weights through market orders for weights, which sizes each purchase to the cash at the price shown; where its price comes higher, the purchase is now refused whole, where it was trimmed by a unit or a thousandth. SPY above its 200-day average has 28 purchases refused, and ends at 14,966.49 for 15,268.33. SPY above its 30-minute average has 2,675 refused, 828 fills for 1,270, and ends at 9,961.75 for 10,111.84: asked each minute, it orders again each minute, and gets in only once a minute opens no higher than the price it was shown. Equal parts of 30 securities has 65 refused for 11 the cash paid none of, 9,777 fills for 9,856, and ends at 1,727,644.11 for 1,727,432.48. Under the model that trims, the two runs on SPY give the very same fills and valuings as before, and the third the same first 3,957 fills, then others: on 2023-05-24 a purchase of Align the cash did not pay was trimmed to one unit before a purchase of Allstate was looked at, and now Allstate's, which the cash pays in full, is bought first. How a strategy sizes a weight so that its purchase is not refused is its own part, and the owner's to decide (§26.10). The fifth part is built: a market states its sessions, the table of its days or always open, and a run on a dataset that states none is refused, where every order type had filled in each of its bars. Always open is a session type the profile names in `fills_in` like the others; one table of days serves the clock and the broker, where each kept its own. The S&P 500 set states its table of days; the macro set, which is no market, states none. Set against the runs before it, the five give the very same tables. Slice 2 is built. No second engine is kept beside the product as a reference: the product is held by its cases by hand, its two worlds, the counts on every run, the clock's walk over every minute, and plain replays on the real set (§17). The step's last part is built: a decision states a lot's closing orders again, for all its units or for some of them, which are split off as a lot of their own (§13.5). The statement takes its place in its security's line of prices, as a cancel does, and from there the lot has the closing orders stated. Set against the runs before it, the five give the very same tables: none states closing orders again. On the real set, the stop-loss and the take-profit that NVIDIA's ten for one of 2024-06-10 cancels are stated again that morning at a tenth of their prices, 100 and 130, and the take-profit sells the 100 shares at 130 on 2024-06-14, the first day that goes that high. Step 0.1 is built. The cost of a run is measured against the product before, on the five runs of §14.12, each giving the very same tables as before the cost was looked at: four take 0.6 to 1.5 times as long, and the run of a thirtieth of the account in each of 30 securities 3.4 times, since market orders for weights reads every lot of a security it closes from (§26.10). Of the safeguards, the penetration asked about a bar's first price is held by `tests/dokimos/broker/models/penetration/mod.rs`; the worth of each outcome of a bar that cannot tell, the stop-loss's costs included, by `tests/dokimos/broker/orders.rs`; and a break of the price rule that gives an order coming inside a bar any price of that bar stops every run it touches, "filled before the broker had it".

**What it touches:** `engine/run.rs`, written afresh; the loops over bars to come in `broker/fills.rs` and `broker/orders.rs`; the clock, `engine/clock.rs`; `engine/time_rule.rs`; `broker/account.rs`, and `broker/account.py` for the lots and ids a strategy is shown; `lib.rs` and what `engine/run.py` hands the core; `decision/runner.py`, and the policy of market orders for weights, `decision/execution/market_orders_for_weights.py`; the tests of the broker, the engine and the policy.

**Done when** each slice passes its checks, each new test fails on the product as it is now, and the cost of a run is measured against the core before.

#### Step 0.2 The names

Each name of the code says the one thing it means (D118):

| Name | It means |
|---|---|
| **weight** | the part of the account's worth wanted in a security: `{"SPY": 0.6}` |
| **model**, in `broker/models/` | one of the interchangeable answers to a question about a broker |
| **question** | one thing the broker asks, such as what a fill is charged |
| **setting** | one value a model takes, such as a fee's percentage |
| **a percentage, named so** | a rate or a cost: `percentage_of_value_traded: 0.1` for a tenth of a percent |
| **closing orders** | a position's stop-loss and take-profit; an exit is only a security that ends, as in `exits_with_no_payout` |

"Share" means only a unit of stock (`cash_per_share`), and "model" only a broker's model in the code; the part of a strategy that learns is a `learner`. A number from 0 to 1 that is neither a weight nor a probability is named a part: `part_of_the_daily_volume`, a column of a check of the pipeline.

The percentages are the settings of four models (§13.10) and the pipeline's four least percentages, 1, 10, 80 and 50 (§23.6). Each is divided by 100 where it is used, and the values in use give the very parts the code held before, so no result moves.

**Where it stands.** Built. Nothing changed but names and the unit these settings are written in: all tests pass, the two pinned results have not moved, and the five runs of step 0.1 give the very same fills, valuings and endings, row for row. The set was built again for the two descriptions of its legend that said "share" for a part: of its 89 files, 87 came out byte for byte the same, the legend changed in those two lines alone, and the record of the files in the legend's fingerprint and the time of the build.

#### Step 1 A set is known by its rows

A file of a set is fingerprinted by its rows, in place of the SHA-256 of its bytes; the raw files keep the fingerprint of theirs (§9.4). It is `fingerprint_of_rows` in `pipeline/load/build_record.py`, and the column `fingerprint_of_rows` of each set's `file_identifiers`.

**Where it stands.** Built. Both sets were built again with it, and carry fingerprints of their rows. Taken before the build and read from each set's record after it, the fingerprint of rows is the same for every file but the legend: 87 of the 88 files of the S&P 500 set, 3 of the 4 of the macro set, each of them byte for byte the same too. Each legend differs in one line, the meaning of the record's own column. All tests pass, and the five runs of step 0.1 give the very same tables.

#### Step 2 Settings of any kind

Each setting of a model declares what it takes: a number with its range and its unit, a whole number, a text, one name among a few, another model, or a list of models (§13.11, D120). So "what is sold first" in step 3 can be a word, a fee capped at a most can hold another fee model, and a part of a strategy can name an input or hold other parts (step 7). From the units, a profile says its settings back in words (§13.10).

**Where it stands.** Built, in `broker/models/registry.rs`, `mod.rs` and `contracts.rs`, `lib.rs` for what crosses from Python and back, and `broker/profiles.py`, the reader. The six cases of `research/experiments/registry_of_parts/` are tests of the product, on two questions made up in the tests: a model of numbers alone, as before; a model that holds a model, and so on down; a list of models with texts and names among a few; a model of one question holding a model of another; what does not fit refused at any depth; and each value under a name of its own. All tests pass, the two pinned results have not moved, and the five runs of step 0.1 give the very same tables. Building an order's type got no slower: 0.45 millionths of a second for a limit at a price, against 0.57 on the core before, and the two benchmark runs, timed in turn on either core, take the same.

#### Step 3 The account: its currency, borrowing, short selling

**What it builds.** The account of §14.3 and §14.4: one balance sheet, the same whatever the broker, held by one test (D122); borrowing, short selling and falling short as models of the broker, chosen in the profile; and two profiles, the US rules and the owner's broker. With the default settings the one test gives exactly the three limits of an account that borrows nothing, so every result stays as it is (§14.3).

**Four slices,** each built and checked by itself:
- **3.0 Money has a currency** (D121). The pipeline writes a `currency` column in `securities`, from the rows of Massive's ticker lists that are the security's own (§23.7). The two securities with no such row, IHS Markit (`INFO`) and EchoStar (`SATS`), get one by hand: two rows, each with its evidence, in a new file of `raw/manual/`, shown to the owner with their evidence before they are written. A run states the currency of its account, and the profile the currency of its fees; a security in another currency, or with none stated, is refused, naming it. A rate series named for interest must state that it is a percentage (§14.8); today the engine takes it for one unasked.
- **3.1 Borrowing:** `margin`; `loan_interest`; an order the account cannot carry, which is the question `not_enough_cash` asks, with "cannot carry" measured by the one test in place of the cash: `refused`, its default, refuses it whole, and `trimmed` takes what the account can carry; what the strategy is shown: what is required, the room left, what it has borrowed, and what its loans have cost so far; and weights sized by that room, so that a weight above one borrows (§12.5).
- **3.2 Short selling:** `short_selling`; a lot sold short, opened by a sale that names no lot and closed by a purchase that names it; the one test on both sides; `held_and_short_together`; `borrow_fee`; events while short; a weight below nought; and closing orders for a short.
- **3.3 Falling short:** `falling_short`, `below_nought`, forced sales, and the bar that cannot tell.

**Where slice 3.0 stands.** Built. Every security of the S&P 500 set states its currency: 607 from Massive's ticker lists, IHS Markit and EchoStar from `raw/manual/currencies.csv`, all 609 in USD. A run states the currency of its account and the profile that of its fees (`regular_session.json`: USD), and a run is refused where the two differ, where the dataset states no currency, or where a security it may come to hold is in another or states none, each named. A rate named for interest is refused unless its dataset states it as a percentage. Check 20 finds no dividend in another currency than its security's. The rebuild changed only `securities`, the legend (the column and its doubt), and the record of the build, which names one more raw file read; every other file is byte for byte the same. All tests pass, the two pinned results have not moved, and the five runs of step 0.1 give the very same tables.

**Where slice 3.1 stands.** Built.
- **The account is held by one test** (§14.3). A purchase the cash pays goes through as it did, and nothing more is asked; one it does not pay asks the broker's `margin` model what part of the account's holdings must be its own money. With the default settings that part is the whole, and every result is the same to the last digit: all tests pass, the two pinned results have not moved, and the five runs of step 0.1 give the very same 15 tables. They take the same time, but for the run that states a weight each minute, which takes 3 to 6% longer: each of its decisions now reads the room.
- **The prices a holding is valued at are the account's,** not the run's, since the test needs them at every purchase.
- **What the account is owed is no part of what the broker tests** (§14.3): counted in, a broker that lends nothing would lend against a dividend not yet paid.
- **A run whose broker lends at the run's rate must name a rate** (§14.4), and a loan costs it as each day starts.
- **A weight may be above one** (§12.5): market orders for weights sizes its purchases by the room, which is the cash where the broker lends nothing.
- **The US rules** are a profile, `configs/brokers/us_rules.json`, with their borrowing part.
- **Checked by hand, to the cent:** 10,000 at a broker that lends half buys 200 units at 100 and not 201; with a fee of 1 an order, 199 and not 200; 1,000 of its own that holds 3,000 at a quarter required buys 1,000 more, and 100 more once its holding is worth 2,700; under the least of 2,000, nothing is lent; a loan of 10,000 at 5% and 1% added costs 1.63 for 23 and a half hours.
- **Drawn by chance:** 300 accounts of 60 changes each, where every purchase is made when and only when the account's own money carries it: 2,697 purchases on a loan, 4,798 refused, 1,111 trimmed, 46 closes not made. And 300 replays at a broker that lends: all keep the time rule and balance; 83 borrow, and 17 are charged interest.
- **A plain loop written apart, on the real set:** SPY kept at once and at twice the account's worth, stated again a minute after each of the 1,316 sessions opens, filled at that day's close, with no interest. The product gives the loop's very fills: 33 at once its worth, where 10,000 becomes 18,818.14, and 1,378 at twice, where it becomes 30,688.25 on a loan that reaches 35,007.59. The first purchase is worked out by hand: at the close of 371.33 on 2021-01-05, 10,000 pays 26.930 units, and carries 53.860 units at a broker that lends half.
- **A plain count of interest, on the real sets:** 150 Amazon shares bought with 10,000 on 2023-01-03 leave a loan of 2,873.00, which grows by the T-bill rate of each day and 1.5% a year, charged 249 times in 2023.
- **Two worlds:** 100 pairs of histories that part at a moment, each replayed at a broker that lends nothing and at one that lends. Every decision up to the parting is shown the very same, what is required, the room and what its loans have cost among it.
- **Broken on purpose:** 45 breaks of the new code, each alone. 41 were caught as the tests stood. Four were not, and each showed a case no test held: a sale's fee owed against what is still held after it; an account with exactly the least own money; what cash earns kept out of what loans have cost; and a room that would be shown below nought. Each got a case worked out by hand, and is caught.
- All 138 Rust tests and 389 Python tests pass.

**Where slice 3.2 stands.** Under way. All 145 Rust tests and 393 Python tests pass, and with the default settings the five runs of step 0.1 give the very same 15 tables, in the same time.
- **Built:** a lot sold short, with units below nought, opened, closed in part or whole, split off and changed by an event as a lot held is; the one test on both sides (§14.3); `short_selling`, `held_and_short_together` and `borrow_fee` with their models; the margin model's three settings for a short; closes before the orders that open a lot at one price; an account short of a security pays its dividend and owes the units of its split; the strategy is shown units below nought, what is required for them, the room to sell short and what its shorts have cost; and a weight below nought sells short, once every lot held is closed whole (§12.5). The US rules profile has its part for a short.
- **Checked:** by hand, 10,000 sells short 200 units at 100 under the US rules and not 201, 199 with a fee of 1 an order, and none with less than 2,000 of its own; what it is short of ties up its own money for a purchase; a short is bought back in part and whole, and at a loss the cash does not pay it leaves a loan; a borrow fee of 0.979167; a dividend and a split while short; the strategy's view; weights below nought. Drawn by chance, 400 accounts of 60 changes each: 1,456 short sales, 989 shorts bought back, 9,313 orders refused, 1,492 of them for the other side, each as the test says.
- **Not built yet:** closing orders for a short, which the core refuses, a stop-loss above the sale's price and a take-profit below; the owner's broker as a profile.
- **Not checked yet:** replays drawn by chance with short sales, for the time rule, the balance and the two worlds; the plain loop on the real set with SPY at minus one times the account's worth; the breaks of the new code, each alone.

**What it touches:** for slice 3.0, `pipeline/shared/market/security_tables.py`, `standardise/market/massive.py`, `identify/market/ticker_details.py`, the hand-entered file and its reader, the set's description (`configs/datasets/sp500.json`) and `data/declarations.py`, which name the column, `engine/run.py` and `broker/profiles.py`, and their tests, with one rebuild of the S&P 500 set, at the owner's word, after step 1; for slice 3.1, `broker/account.rs`, the folders `margin/` and `loan_interest/` under `broker/models/`, `engine/run.rs`, `broker/broker.rs`, `broker/account.py` (what the strategy is shown), `decision/execution/market_orders_for_weights.py`, `configs/brokers/us_rules.json`, and the tests of the broker, the execution and the engine; for slices 3.2 and 3.3, those and `broker/fills.rs` and `orders.rs` for the sides.

**How it is checked:** cases worked out by hand, to the cent; cases drawn by chance, with loans and shorts, in which the account balances and is never beyond what its model lets it carry; two worlds; a plain loop written apart, which holds SPY at one and two times the account's worth, stated again each session, with no interest or forced sale: 33 and 1,378 fills, and 10,000 becomes 18,818.14 and 30,688.25; the same at minus one times, with short selling; and S&P's published 2x Leverage Daily and Inverse Daily indices (§12.9).

**Done when**, slice by slice, those checks pass, and with the default settings every result stays the same to the last digit: all tests, and the two pinned results. Slice 3.0 is done when every security of the set states a currency, a run in another currency is refused by a test, the rebuild changes only the `securities` file, the legend and the record of the build, and all tests pass. A rebuild takes about 23 minutes.

#### Step 4 A source of synthetic data, bars for now

**What it builds.** The source of synthetic data of §9.1 (D123): a part of the product that writes a whole dataset from a short description and a seed, as the pipeline writes one, so the Context serves it like any other. Every later step tests its parts on the two worlds it makes. Bars only for now; single trades come beneath the minutes in stage 6, and its other kinds (documents, planted effects, retractions) with the stage that first needs each.

**What it touches:** it creates `development/dokimos/data/synthetic.py` and `development/tests/dokimos/data/test_synthetic.py` (§22.1). It leaves alone the small datasets the present tests write by hand: they hold cases worked out by hand.

**Done when** the checks of §9.1 pass (the first, the same fingerprint of rows for the same seed, needs step 1), and the tests of step 0.1 are written on its worlds.

#### Step 5 The Context as the gate

**What it builds.** The Context of §10 as the gate, responsible for one thing: what may be known, by whom, at a moment (D124). A strategy declares what it reads, the declared rows are loaded once and cut at each moment by the run's clock, and the Context computes nothing (§10.1 to §10.3). The strategy runner holds it, and a written part is handed rows (§12.2).

**What it changes in the Context.**

| Now | It becomes |
|---|---|
| It is closed in time and open in everything else: anything in a dataset can be read | A strategy declares what it reads. Any other read is refused, naming what was declared |
| It is made for a moment the asker names | It reads the run's clock |
| It searches the files again at every moment | It loads what the strategy declared once, and at each moment cuts out what is known |
| It cannot say when a value became known, but for values that are revised | A read can ask for that moment, as a column |
| It computes one thing itself: the total-return index | The index becomes the first feature builder of step 6, with its tests |

**What it touches:** `information/context.py` and `working_copy.py`; a description of what a strategy reads, in `data/`; `engine/run.py`; their tests.

**How it is checked:** as §10.14 states for the gate.

**Done when** those checks pass, all tests pass, and the two pinned results have not moved.

### 25.7 Stage 4: Features, learners and strategies

Steps 6 to 9 build it, in that order. Steps 6 and 7 build first only what step 9's strategies need. The registry of parts, in `core` (§22), by which a strategy's file finds each part it names and checks its settings, is built with the first parts.

#### Step 6 Feature builders

**What it builds.** The first feature builders of §11.3 (D126), in `development/dokimos/computation/`, one file each, with their tests. The total-return index moves out of `information/context.py`, with its tests, and is the first. Written in research so far, in `research/experiments/stages_3_and_4_several_ways/strategy/calculations/`: the last value, an average, a return over n rows, the swing, and one number over another.

**How it is checked:** each feature builder on two worlds, with the moment they part drawn many times, and against a reference worked out apart (§11.3, §17.6).

**Done when** each first feature builder passes its test on two worlds and its reference.

#### Step 7 The strategy file, its runner, the first parts

**What it builds.** The strategy file, the strategy runner and the first parts of §12, all in Python (D129): only those step 9's strategies need, beside the policy of market orders for weights that step 0.1 builds. With them a strategy answers the engine with orders, closes units of a lot by its id, and states again the closing orders a split cancelled (§12.5, §13.5).

**Done when** the three runs of step 0.1 give, through the strategy runner, the fills they give on the product as step 0.1 ends (§25.6), and all tests pass.

#### Step 8 Learning

**What it builds.** Learning as §11.5 states it (D127, D136, D137): the learner's two jobs, learn and forecast; the part that says when it learns, with its first files: never, once, and every n decisions; how it learns, again or by updating, as the learner's setting; the strategy's own record, handed to a learner that learns from it; the test period; and the runner's refusal of a learner that keeps something in itself, or changes what it learned while forecasting. With it, the first strategy that learns (§11.7), on the setup of Krauss, Do and Huck (2017). Its forest needs one library, added with its exact version when this step is built; its short side needs step 3.

**Done when** that strategy runs through the strategy runner, gives the very same trades as a plain Python replay with the same library and the same seed, and passes its test on two worlds.

#### Step 9 Checks against published results

**What it builds.** The checks of the reference strategies against their published results, year by year (D128): §12.9 lists the strategies, with what each proves and the years each can be checked, and §17.5 says how each is checked. Of the first five, holding SPY needs step 7; S&P 500 Equal Weight and Low Volatility, steps 6 and 7; S&P 500 2x Leverage Daily and Inverse Daily, step 3; the strategy that learns, step 8, and step 3 for its short side.

**Done when** each strategy's yearly results are set beside the published ones, with each difference explained or listed as open.

#### Built when a strategy first needs each

Beyond steps 6 to 9, these parts are built one by one, each when a strategy first needs it, for example with the first strategies of stage 7:

- **From stages 2 and 3:** the order types stop-limit and trailing stops, orders attached to a fill beyond the two closing orders, and multi-leg orders, each a model of `order_type` with its case worked out by hand, stop-limit and trailing stops once a type can keep something from one bar to the next (§13.6); decisions at events (§12.7); back-adjusted prices, for a strategy that asks for them (D16); the benchmarks of the reference runs, measured against the performance budget from then on (§21.10); of the information layer, what the feature builders and the reference strategies read: ETF bars, declared as any dataset is, with the lists of funds and their listing dates; the other kinds of data (facts, documents, derived values), each when a dataset first holds it; the declaration validator and its traps (§7.4); synthetic data of the kinds they need, documents among them; universe filters on liquidity, price or any feature, which need feature builders.
- **Feature builders of the first library**, beyond those step 9 needs: n-day returns; simple and exponential moving averages and their ratios; momentum (12-1 and n-day); RSI; z-score and Bollinger position; realised volatility; ATR; n-day highs and lows; drawdown from peak; volume z-score; cross-sectional rank and z-score; the alignment operators of §11.1, `asof`, `window` and `group` first; macro levels, changes and the surprise against the previous release.
- **Outcomes**, each a feature taken at a later moment, with no code of its own (§11.4).
- **Learners** (§11.5): one linear learner and one of trees; learning from the strategy's own experience, exercised by a simple adaptive rule; the interface for pretrained models, exercised by a stub on synthetic documents.
- **The first library of a strategy's parts** (§12.8), execution policies, templates and combinators among them, overlay and ensemble included; the schedules by which a strategy decides; defaults, ranges, variants, conditional parameters and constraints (§12.6); and the definition classes for every definition, with their JSON Schemas and the strict YAML reader (§21.7).
- **Generated tests:** two worlds for every feature builder, part and strategy; tests of determinism; the check that the declared data exists over the requested periods; and the review of every written part before it is used (§17.3).
- **Self-tests** of features and learners (§17.4).

**Stage 4 is done when** steps 6 to 9 are done, as each states.

### 25.8 Stage 5: Backtests, sweeps and comparisons

- **From stages 2 and 3:** many runs at once, sharing one working copy of the data, as threads or as processes, whichever measures faster (O27); the recording (§16.6); hashing and configuration, in `core`; the Context's statement before a run of what the machine can and cannot do (§10.6).
- Backtest specs and run ids; the strategy store; the analysis database, with its tables and Parquet files (§15.6); in every record, the datasets the run read, with the fingerprints of their rows, and when it ran; recorded AI outputs.
- Sweeps: their definitions, their expansion, their size and compute shown in advance, runs in parallel; environment settings shown per setting, with break-even points (§15.2, §15.4).
- Walk-forward choosing, the default, with its defaults (§15.3): the out-of-sample run, with settings switching at each re-choice date; the settings chosen over time; the range view.
- Comparability, comparisons and aggregates; range metrics within each environment setting; uncertainty bands; baselines; the metrics registry, with recomputation for old backtests; Monte Carlo; regimes; the summary card and reports (§16, §19.3).

**Done when:**
- a changed file of a set flags exactly the stored runs that read it, by the fingerprints of rows they recorded (§9.4);
- any stored run, rerun on the data it read with the code unchanged, gives identical results;
- a sweep over strategy and environment settings gives aligned results, and correct range metrics within each environment setting;
- walk-forward choices pass their test on two worlds: no choice changes when the data after its date is removed or changed;
- the report of every run states how many of its bars could not tell, and lists them (D131);
- a sample of metrics matches an independent implementation (for example `quantstats` or `empyrical`) to rounding;
- bootstrap bands cover the true value at their nominal rate on synthetic data;
- reports and summary cards are written for every reference strategy.

### 25.9 Stage 6: Self-tests

The full suite of §17 becomes a permanent regression suite, run by hand: a quick subset while code is written, all of it before a stage is called done.
- **From stages 2 and 3:** synthetic single trades beneath the minute bars (D123), with the self-test that reads them: the same strategy with the broker on bars and on the trades beneath them, identical wherever the bars can tell; and the self-tests of look-ahead planted in the data (§17.4), each on data of its kind, real or synthetic.

**Done when** every self-test passes. If a planted look-ahead bug still passes after one structural fix, the build rule of §28.3 applies.

### 25.10 Stage 7: The Claude loop

- The command line (§19.2); the skill, `.claude/skills/test-idea/`; `CLAUDE.md` completed.
- Written code runs in a process of its own, which can open nothing (D125, §18).
- First strategies: industry momentum on sector ETFs; a 200-day trend filter on SPY; a macro-release idea using ALFRED revisions; an intraday strategy on the one-minute bars, for example an opening-range breakout on SPY; and one idea of the owner's, stated cold.

**Done when** an idea stated in chat becomes a strategy with its parameters exposed, a walk-forward sweep and a comparison, with no manual coding. **This is the floor.**

---

## 26. Later work

What is left beyond the decided design, by area, and when each part is taken up. What the design has decided and not built yet is not here: its chapter states it, and §25 says which stage builds it.

Use, don't extend: a feature is built when a strategy needs it. The one exception is data that can only be collected as it happens, because its history cannot be bought back later (E0). A numbered item is pulled in when its condition holds. Sizes: S about a weekend, M two to three weekends, L four or more.

### 26.1 Data

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E0 | Snapshot archiver: a small daily job that stores sources showing only current values, raw and append-only | as soon as the owner names such a source (O11) | S |
| E2 | Individual US stocks beyond the S&P 500: security master, delistings with delisting returns, point-in-time membership | the first strategy on stocks beyond the S&P 500 | L |
| E3 | Fundamentals as filed: SEC EDGAR XBRL facts with acceptance times, restatements as revisions | the first fundamentals strategy | L |
| E4 | Insider and congressional trades: Form 4 at filing time; House and Senate disclosures at disclosure date | the first such strategy | M |
| E5 | News and text: a news source; documents at scale; subjects resolved as of publication; text features; language models | the first text strategy | L |
| E6 | More macro and release calendars: more ALFRED series, release-time events, other countries' official sources | the first macro strategy beyond the starter set | M |
| E8 | Crypto: a calendar open around the clock, exchange data, funding rates | the first crypto strategy | M |
| E9 | Data finer than one minute: bars under one minute or individual trades, for the broker's drill-down. IBKR keeps bars under 30 seconds for six months only | the first strategy whose bars that cannot tell need data finer than one minute | M |
| E14 | Futures (continuous contracts and rolls), FX, options | the first such strategy | L each |
| E25 | The gold dataset: the refined set made cleaner with more data, written to `archive/data/gold/` (D80). What it needs is in the list of the refined set below | a result depends on a value the refined set could only mark | L |
| E26 | A source that states who held a ticker on a given day, in place of reading it from silence in the bars (D133). Massive's ticker list can be asked by date, and would also give IHS Markit's and EchoStar's name, exchange and kind (offered on every plan, the free plan not confirmed); the SEC's Form 25 dates every removal of a security from an exchange, and its form 8-K12B every new issuer that takes over a listing; both need a collector. No free source lists every US symbol change, listing and delisting in one place: Nasdaq's daily list costs 3,500 dollars a month and covers Nasdaq only. Until then every first or last day that rests on the bars alone carries a doubt. Alpaca's CUSIPs could replace the two lookup fixes for Alpaca's records | the collectors are written, or the set grows to smaller, thinly traded companies, where a long silence is common | M |

**The collectors and the downloads.** The pipeline's extract step, a collector for each source (§9.1), is written when a strategy needs data the raw folder does not hold. ALFRED returns at most 2,000 vintages a request, and Tiingo has an hourly limit; the collectors handle both. With them come the sources outside the US (IBKR, through the owner's logged-in TWS in read-only mode, with no key, for daily and one-minute bars), and the downloads of complete, cross-checked US market data are finished: Alpaca one-minute bars for every listed ticker-month back to 2016; Massive's OTC minutes, which its free plan no longer serves (raw keeps those held, from November 2024); daily bars and corporate actions from every free source (Alpaca, Massive, Tiingo, IBKR), so every daily value and every corporate action has at least two sources. Today stock dividends and exits have one vendor each (§23).

**The refined set** (§23). What more data, or more work, would settle or add:
- **What the gold set needs** (E25): single trades or the exchanges' auction records, which would show what the lone highs and lows are, the exact second of each auction, which trades were reported late, and the minute split of the day's volume for thinly traded, expensive securities; a second unadjusted daily source for every ticker (Tiingo stops at 335); announcement dates for index changes and corporate actions.
- **What was seen at the time,** cancelled trades included: single trades with their cancellations, each cancellation a record of its own with its own known time (§7). The minute bars are the record after the exchanges' cancellations (D133).
- **Trading off the exchanges after a member leaves its exchange.** Each security's life would run on through its OTC trading: identify reads those days too, FRC to FRCB and SIVB to SIVBQ become links, and reconcile compares the sources that hold them (Hugging Face; TradingView, IBKR, Tiingo and Massive for daily bars). The banks' received tickers then become securities of the set, priced from its own bars with no change in the code. Until then each such security has an exit row saying it went on off the exchanges, under which ticker and from which day.
- **The tape as a judge.** For a minute only the second source holds, ask the first source's tape: a trade that sets a price keeps the bar, only late or odd-lot prints mean no bar, and no tape leaves the bar with its doubt. It uses no future knowledge, and needs a download of about 18,000 minutes. Where Alpaca's bars have a gap its tape is gone too, so there Hugging Face stays the only record.
- **A witness outside the session.** IBKR serves minute bars outside the session for past dates, and raw holds its sampled days back to 2016. A small download for the security-evenings no dataset backs, and for a sample of ordinary Friday evenings, would give those hours the second opinion they lack. Asking Alpaca again about its Friday evenings is unlikely to help.
- **Bars no dataset could back** (601 on 199 security-days, left out). Verifying them by hand is not sustainable. A third minute source would confirm a bar by agreeing with it, and any dataset's daily ranges can be given to the test. No third source could be had: Alpha Vantage's open key was refused, and a free key gives 25 requests a day.
- **IBKR's minute bars as a third minute source.** Raw holds 752 security-days of them, session only. Their declarations exist (check 14 reads them and puts them back on the traded scale); as a source they need only a place in the minute bars' order of trust: a bar Alpaca and IBKR agree on would then carry no doubt though Hugging Face differs.
- **More sources of index membership,** each one declaration and one line: S&P's own notices, which carry the announcement dates the two known times need (no source of the set gives the announcement of an index change); an index fund's daily holdings; a second history.
- **Exits in a wider set.** Massive's list of delisted tickers states a delisting day for 36 of the set's 37 securities that stop trading; in a wider set it could give every security that ends an exit row. A merger's cash for a security that goes on gets a rule once a second case appears. A currency for merger cash, and a merger that pays with two other securities, are added when a source or a strategy asks; trading between a merger's announcement and its completion needs a dataset of announcements.
- **A refined dataset for each kind of data:** dividends, splits and bars of every security, each curated from every source, from which a set such as the S&P 500 one is made instead of from raw. It would have to be done in every stage to be consistent. The bars are the exception in kind: they are what the set itself makes, and the other refined datasets clean them; some cleaning of bars could come before, without the others, but it would be limited. Until then a set reads the raw sources itself, and a hand-entered record corrects what no source gets right.
- **More history.** Raw holds minute bars back to 1992 (Hugging Face) and 2016 (Alpaca). Alpaca's and Massive's dividend files were downloaded for the window only, and the calendar library knows about twenty years back, so a longer set needs both again.
- **Other kinds of data,** news first.
- **The declaration written into the set.** The pipeline could write each dataset's declaration into the set, so that a set carries what it states of itself. The pipeline's descriptions in `shared/` state when each value is known as sentences for the legend; they could be stated as rules a program reads, written into the set, with the legend's sentence written from them. The forms needed are those the declarations already use (a column, a column plus a step, the later of two columns, one column for each end), so other datasets stay as easy to add. It means changing `TimesOfValues`, those statements, the legend's writer and their tests, and a rebuild.
- **A known time for what a spin-off or an exit handed out.** The price of what was handed out is served today by a rule, from the end of the hours of the day the price is of (§10). In a later rebuild each can get a stored known time of its own: a price from the set's own daily bar copies that bar's known time; one from a source's minute bars takes the minute's end; one from a source's daily bar stays empty.

**The macro set** (§24):
- **The clock time of a release.** ALFRED states days. A strategy that trades the minute a figure comes out needs a calendar of release times (E6).
- **Several fetches read together.** The newest holds every release.

### 26.2 The Context

- A look-back counted in sessions.
- A look-back as a length of time on values that are revised, which are read by a number of periods.
- A table that states no time and states the moment it counts from, in place of being served at every moment.
- A table of events cut into several files. It is refused, since the newest file by day is not the newest by when its events became known.
- An event about several subjects (§7). Each row of the refined set is about one security, and names any other as a value.

### 26.3 Features and learning

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E7 | Machine learning at scale: Bayesian and successive-halving search, more kinds of learner, schedules for learning again | the first learner beyond a linear one and trees | L |
| E24 | A form of the data that shows a learner which time belongs to which value: every value with its own "happened" and "known" time, as a stream of single values, or as one row per decision moment with each value's age. Bars convert to a stream and back without loss. First tests and what is known: §23.4 | the first strategy that should learn from when things became known; rated valuable | M |

**Faster ways for features and learners,** each taken up when a measure asks for it, and only where it is shown to give the very same results as the plain way (D85, D126). Every strategy is asked at each of its moments, and its feature builders compute then, from the rows known then (§11.2); the faster ways are:
- features built ahead for the whole history, under a guard as strict as the Context's that shows the very same values. Building ahead does not give them by itself: a running average carried over the whole history changes its last digits when older rows are removed, in 163,644 of 727,738 values. The total-return index, kept between reads, would be one of them;
- features shared between the runs of a sweep, each computed once, where the runs declare the very same one. A value is then known by its feature builder, its settings and the data it read: keyed without the settings, every setting of a sweep would use the default feature;
- a learner's forecasts worked out ahead, where nothing it reads comes from the run, kept as a dataset that states when each was worked out and read through the Context. DOKIMOS stamps each with the moment of the rows it was worked out from, never by hand: stamped with the wrong moments, forecasts of a fit made on the future leak again, and nothing can tell;
- what a learner learned in one run, stamped by DOKIMOS with the moment it learned it, and handed to many runs that start from that moment and never learn. A run that starts before the stamp refuses it;
- a fitted learner exported in the ONNX format, which most of the libraries write (scikit-learn, LightGBM, XGBoost, PyTorch), and run inside the core, while it still learns in Python;
- calls into Python batched where the results cannot differ, across runs that reach the same moment.

### 26.4 Strategies

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E13 | Strategies holding strategies: sub-accounts, capital split, combined orders | the first strategy built from others | M |
| E17 | Strategies created during a run; an AI overseer (§18) | after E13 | L |

**AI calls inside runs,** through a recorder that stores every response, so that a run replays exactly (§18, §21).

### 26.5 The broker

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E10 | Cost calibration: spreads from quotes or estimated from daily prices (Corwin and Schultz; Abdi and Ranaldo), volatility-scaled slippage, borrow availability | the first high-turnover or short-selling strategy | M |
| E18 | Size cap and volume limits: a cap on orders relative to traded volume | the first thin instrument, or very fine bars | S |
| E19 | Order-book and queue modelling; tick-level execution: what market making, latency arbitrage and other high-frequency ideas need | the first strategy that depends on queue position | L |
| E20 | A calibrated probability rule for bars that cannot tell, from periods with finer data | the gap between worst and best case matters, and finer data is scarce | S |
| E21 | Extended-hours trading, whose place is in the design from the start (D106); trading halts from finer data | the first strategy trading outside regular hours | S |
| E27 | The rules of the first markets outside the US, as models of the broker (§20): China A sells a share from the session after its purchase, within daily limits of 10% (20% on ChiNext and the STAR Market), and buys in board lots of 100 shares; Hong Kong trades in board lots set for each security and charges stamp duty on both sides; the rules of India, Australia, Singapore, the UK and the Netherlands, each checked against its exchange when its data is built. With them come models that read dated values, such as a tax rate or a board lot as of the day | the first dataset of those markets | M |

- **Market impact, and slippage that grows with an order's size** (§13.10). **Auction cut-off times** (D26).
- **The study's other models,** each one file in its question's folder, written when a strategy or the owner needs it: slippage that grows with the units or with the bar's range, stepped, random, and by side; fees flat, capped at a most (a most fee, as a percentage of the trade), as a percent, tiered by the month, maker and taker, a rebate; a resolver that takes the nearer level first; a fixed fill probability (fill probability is off by default, D74).
- **A fee counted once for an order that fills in parts:** another fee model (§13.10).
- **A model backed by a learner,** such as a fill probability learned in Python: its predictions would reach the broker as data, or as an exported learner run inside the core (§11, D85).
- **A latency measured or estimated by the system:** a model of `latency`, once what it is made of is decided (§27).
- **A strategy's thinking time, measured apart,** where that can be done without slowing a backtest: timed on a sample of its decisions, each computed alone as it would be live, once for each version of the strategy. It is no part of a run and slows none. A run does not time itself, since its timing changes with the machine and its load.
- **The retail profile of D73,** once its fee is stated: D73 states a fee with a minimum and no amount.
- **Orders that compete for cash in one bar,** settled as a bar that cannot tell (§13.8). Today they take the cash in the order they fill.
- **Closing orders only on a whole lot,** a model of the broker that refuses closing orders stated for some of a lot's units (§13.5), written when a broker that needs it is modelled.
- **A stop set off by the closing auction's price,** filling at the next price made after it, a model of the broker for one that sends a stop on that price (§13.3).

### 26.6 The engine and the account

The account's other models, each one file in its question's folder when a strategy or the owner needs it. Each brings its part of the engine with it.

| Question | Another model |
|---|---|
| `settlement` | the cash of a sale buys only once the sale has settled: one business day later in the US since 2024-05-28 |
| `not_enough_cash`, a purchase the cash does not pay in full | the rest stays with the broker and is bought as the cash allows, which needs a lot that takes its order's units in several fills, and a rule for what still waits once that lot is closed; an order checked as it is placed, against the last price known and the cash other waiting orders have claimed, as a broker's buying-power check does |
| `orders_when_units_change` | the order is adjusted, across a split and across a cash dividend: a buy limit for 10 NVIDIA shares at $1,100 becomes one for 100 at $110 on 2024-06-10. Other brokers restate a waiting purchase and a waiting stop to sell in the new shares (FINRA Rule 5330; Schwab, Fidelity); the model is added when a profile of such a broker is wanted |
| `fractions_after_events` | the fraction of a unit that an event leaves in an account of whole units is paid in cash, as brokers pay it |
| `exits_with_no_payout` | the holding is worth its last price, or a cautious delisting return (Shumway 1997) |
| `margin` | a test by scenarios; settings for single securities; a stricter test once a day |
| `falling_short` | a call with days of grace; a band of tolerance |
| `loan_interest` | tiers by the size of the loan; posting once a month |
| `short_selling` | a list; from data; shares called back |
| `borrow_fee` | a rate for each security; from data |
| `below_nought` | reset to nought |

- **Rules that changed on a date,** as a model whose settings carry dates: the US day-trading rule until 2026-06-03, and settlement in two days until 2024-05-28.
- **Changing one currency into another,** a model of its own (D121).
- **One round of checks at a price,** in place of checking again until a round trades nothing: a setting added when wanted (§8.8).

### 26.7 Backtests and sweeps

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E1 | Forward tracking: run strategies on new data as it arrives and log their decisions; no broker | a test is wanted on data that did not exist when a strategy was built | M |
| E22 | Noise runs: the strategy rerun with its signals replaced by random ones that keep its trading pattern (instruments, schedule, number of trades, holding lengths, costs). At default settings they are a baseline; across a sweep, a reference for the range view. One generator per strategy shape: random entries for rule sets, shuffled scores for rankings, shifted events for event strategies | the first strategy the owner wants checked against noise; rated high priority | S |

**The worst and best case of a whole run** (D76): its lowest and highest final equity over every combination of outcomes its bars that cannot tell allow. A run settles each such bar by the profile's rule (§13.8), and a rule settled bar by bar cannot give these limits, since a branch with the lower result at one close, such as still holding against having sold, can end higher.
- Companion runs would find them by branching at each bar that cannot tell, and merging branches that reach the same positions, open orders and strategy memory, keeping the lowest and highest equity of each. With fixed sizes on one security few branches stay alive at once, so this is cheap and exact: about one run. Branches may not merge, for example where sizing depends on the account's worth, or across many securities; then the cost doubles with every such bar, so above a set number of live branches only the lowest and highest of each set of positions are kept, and the result is marked approximate.
- Each limit is replayed as an ordinary run, so it has full results; its other metrics, such as the Sharpe ratio, are that run's, not that metric's own extremes.
- The limits use later prices to pick each outcome, so they are measurements and never inputs: the run itself, walk-forward choosing and the tests on two worlds use the bar-by-bar rule.
- They are true limits, but say nothing about how likely either is.
- Every backtest would then report its worst and best case beside its count of such bars: a small gap means the result is meaningful at this resolution, a large one that the strategy needs finer data. With them come the view of the gap between the two (§16), and a self-test of knowability bounds: on synthetic single trades gathered into bars, the true final equity of every run lies between its worst and best case, and equals both where every bar could tell.

### 26.8 Comparisons and the viewer

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E12 | Factor attribution (Fama-French five factors plus momentum, free data) | the owner wants it | S |
| E15 | The GUI: a library, a launcher, a live monitor, a results explorer, a single-run deep dive and replay, with their visuals, over the analysis database and the recordings (§16) | reports are no longer enough | L |

### 26.9 Checks

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E11 | Engine cross-check against `vectorbt` on the reference strategies | before relying on a result for a real decision | S |

**The total-return index of the minute bars, held against a plain query at many moments.** It is read, since the refined set names their close for the broker, and is held on one night only: SPY's dividend of 2021-03-19 is put back in at the first pre-market bar of that day, as plain arithmetic on the Parquet file gives.

### 26.10 Speed and technology

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E16 | Distributed compute | sweeps no longer finish overnight | M |

- **A faster way than going through the broker** (D130), only if sweeps miss the budget (§21.10) without it, and only once shown to give the very same results as the broker on every reference strategy, a split included. One such way computes returns directly from a strategy's weights, for strategies that state weights and hold no closing orders, since closing orders depend on the path of prices; it covers cash accounts only. Many runs of the full engine at once may meet the budget without one: 1,000 runs in about 45 minutes, by extrapolation.
- **A security's lots read a few at a time.** Market orders for weights reads every lot of a security it closes from, though it closes from the oldest one or two, or the newest. In the run of a thirtieth of the account in each of 30 securities that is 31 lots a security on average, 123,101 lot records over the run, which so takes 3.4 times as long as on the product before groundwork step 0.1 (§14.12). Reading them a few at a time would cut it. It waits on how a weight is sized, in units at the price shown or as a sum of money, since that sets how many lots there are, and on a measure that asks for it. Sized in units at the price shown, a purchase for all the cash is refused whole whenever its price comes higher (§13.4, §25.6); a sum of money buys the most units it pays at the fill's own price.
- **The waiting orders kept in the order of their levels.** What costs the engine time is the checking itself: each waiting order is checked at each price of its security, once for each part of a bar (§14.1). Keeping the orders that wait for a level in the order of their levels would save most of it. On the minute replay of the benchmarks the product takes 1.5 times as long as the product before groundwork step 0.1 (§14.12). It is done once a measure asks for it.
- **The working copy's files read in pieces,** in place of a column that comes in several pieces, one for each file, being copied into one: a replay of five years of minute bars for one security copies its columns into one piece. And orders handed to the core as columns, in place of lists.
- **The members of a universe worked out once and remembered for a day,** in place of filtering the stays anew at each call.
- **Models from separate plugin packages** (§20): the build finds the models of the package only.

### 26.11 The Claude loop

| # | Item | Pulled in when | Size |
|---|---|---|---|
| E23 | An MCP server (a standard way to give Claude structured tools) over the same functions as the command line | the command line becomes awkward for Claude | S |

---

## 27. Decisions open

What is not yet decided. Each has a recommended default so work can proceed; it is changed before the stage or the step it blocks.

### 27.1 The open decisions

| # | Decision | Recommended default | Blocks |
|---|---|---|---|
| O2 | Data for individual stocks (delisted names, historical index membership, fundamentals with filing dates; all paid) | check whether the owner's university gives WRDS access (CRSP and Compustat); otherwise Norgate Data (Windows; includes delisted securities and historical constituents); alternatives Sharadar, EODHD | E2 |
| O6 | The rule by probability for bars that cannot tell, and its calibration | the cautious rule until a rule is calibrated on finer data (E20) | E20 |
| O7 | Regime catalogue | the labels in §16.3: the 20% bear rule, the 200-day trend, realised-volatility terciles, the 3% inflation line, the named episodes | Stage 5 |
| O8 | Base currency, taxes, access | research in USD, the currency each run states for its account (D121), before tax. In the EU, and to a varying degree the UK, retail investors usually cannot buy US-domiciled ETFs (KID requirements), so implementation may mean UCITS equivalents with different costs | E1 |
| O9 | Forward tracking mechanics | an end-of-day job after the close, logging decisions | E1 |
| O10 | First news source | Alpaca news (Benzinga, from 2015) if the owner has an Alpaca account; GDELT as a free alternative | E5 |
| O11 | Start archiving sources that only show current values | yes, as soon as the owner has one in mind (for example finviz or tradingeconomics): their history cannot be bought back later | E0 |
| O22 | What is still open in the refined set's design | the points of §27.2; the rest is decided (D90 to D107, D133) | the step that needs each |
| O27 | How many runs at once share the work: as threads in the core (D67), or as processes, each with its own strategy runner, sharing the sweep's memory-mapped working copy (D104). A strategy's side is Python (D129), and the standard Python runs one thread of Python at a time | threads, as D67 states; stage 5 measures both, free-threaded Python among the ways tried, and takes the faster | Stage 5 |

### 27.2 The points still open in the refined set

Each waits for the owner's word. Until then the set is built as the second column says (§23).

| # | Point | What is built | What is open |
|---|---|---|---|
| 1 | A minute the second source holds in parts | in the minute choice it counts as not held, so three minutes of the set have no bar; in the received prices its parts are put together | the minute choice's rule |
| 2 | Which other sources agreed | the set stores the source taken, and the doubts `one_source`, `sources_differ` and `sources_split` (D98); it does not keep the other sources' names or values | keep which other sources agree beside each value, or accept what is stored |
| 3 | Which gap between the two minute sources is far enough to matter | 0.1% of the smaller price: 8,237,097 bars (2.8% of the set) carry `sources_differ` | the size. At other sizes, about: 1,054,552 bars at 0.25%, 199,668 at 0.5%, 44,417 at 1%, 2,385 at 5% |
| 4 | Alpaca's doubled auction volume in 2021 and 2022 | the daily bars carry another source's volume | the minute bar holding an auction keeps Alpaca's doubled number, which cannot be undone from Alpaca's own numbers. Fixing it would change few values, would clear most doubts (of the 141,405 `volume_sources_differ` of 2021 and 2022, 138,713 have one other vendor, and the doubt there is the doubling), and would give the minute bars of those years the right volume. Hugging Face's volume in the auction minute is not doubled (about half Alpaca's in those years, equal from 2024), so it could stand in for Alpaca's there: the owner's word |
| 5 | Nothing witnesses a daily open | the high and the low have the minute bars as witness; L Brands' five wrong opens are put right by undoing the sources' shifts at its spin-off | what could witness the auction's open |
| 6 | Meta's high of 2025-12-12, and the second opinion | the vote takes 652.01 (TradingView, IBKR, the minute bars), with `high_sources_split`; Massive, Alpaca and Yahoo give 711.00 | the case is still split. A trade record of that day would settle it: a block at 711.00 would make it the official record. How many of the other 59 cases where Yahoo gave the daily value the vote changed is not counted; counting the 72 against the set and Yahoo's file would show it |
| 7 | What a measured or estimated latency is made of | latency is a setting in time, nought or more; a run records whether it was set or measured (§13.2) | to be decided; the design keeps its place |
| 8 | CRH's dividend of 2022-03-16 | Tiingo's 1.006 of 2022-03-10 is taken out by a hand-entered record (CRH's documents: one dividend, 98.0 cents) | the New York listing's own ex-date rests on Tiingo's 0.98 and Alpaca's 0.950015, both on 2022-03-16; no document states it |
| 9 | A corporate action's known time | the end of its declaration date where a source gives one, else empty; written for the dividends | the owner's confirmation |
| 10 | FINRA's and Yahoo's files | both kept in raw and used in analyses; neither is read by the build | whether to declare them, FINRA as a witness of check 1 and Yahoo as a witness of the 72 lone highs and lows, or keep them as evidence only |

---

## 28. Risks, limitations and lessons

What could stop the work or mislead its results, what DOKIMOS accepts it cannot do, the rules that keep the build in hand, and the lessons each stage is held against.

### 28.1 Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| The build never reaches the floor: breadth before depth | high | high | the floor (stages 0 to 7) with tests that pass or fail; use, don't extend; later work pulled in only by strategies (§26) |
| Over-generalising: a framework for everything that finishes nothing | medium | high | generality only in interfaces and schemas; every abstraction exercised by a real or made-up case in the floor |
| A look-ahead bug passes the checks | medium | high | structural defences: the Context as the gate, one clock for each run, the time rule checked on every fill, and written parts handed only rows (§8, §10, §14); two worlds; planted bugs as permanent self-tests (§17) |
| Engine or broker bugs | medium | high | accounting invariants and the other counts on every run; cases worked out by hand; a reference worked out apart; checks against published results; the `vectorbt` cross-check (E11) |
| Errors in free data | medium | medium | ingest checks; a second source; doubts in the data and in reports |
| Claude drifts from its working rules across sessions | medium | medium | `CLAUDE.md` and the skill; the rules that matter enforced in code |
| Large sweeps are slow | medium | medium | parallel runs sharing one working copy; the declared rows loaded once (§10); size and compute shown before running; a faster way, shown to give the very same results, if a measure asks for it (§26) |
| Time competes with other commitments | high | medium | stages sized and each useful on its own; the floor can pause between stages without decay |

### 28.2 Known limitations, accepted

- **AI knowledge of history.** Claude writing strategies, pretrained models used as features, and a future AI overseer all know how history went up to their training cutoffs. Nothing is hidden from them (D44), and results on periods they know carry that knowledge. What holds it is §18.
- **What bars hide:** the order of events inside a bar, trading halts, and queue position. A bar that cannot tell is settled by the profile's rule, cautious by default, and every run counts and lists such bars (D131); the worst and best case of a whole run is later work (§26). Queue position needs order-book data.
- **Statistical precision.** Twenty years of daily data pins a Sharpe ratio only to about ±0.2 (§16.2). The refined S&P 500 set spans 5.2 years, which gives about ±0.44.
- **Retail scale.** No market impact or volume limits, so results do not hold for large capital (§13.10).
- **Learned execution** exploits any optimism in the broker's models (§12.5).
- **Data loading.** Timestamp conventions, time zones and session definitions are set for each source when it is added; a mistake there propagates.
- **Index membership dates.** The free histories give the day a change took effect, not the day it was announced. Membership is therefore known from its effective day, and the gap between announcement and effect cannot be studied.

### 28.3 Build rules

- **Look-ahead:** if a planted look-ahead bug still passes after one structural fix, feature work stops and the failing foundation is redesigned.
- **Scope:** feature work past the floor that no strategy asked for is stopped on sight.
- **Abstraction:** any interface that no case in the floor uses is removed before stage 7 ends.

### 28.4 Lessons each stage is held against

Read before a stage is built (§25.2). Each is a fault that is easy to make and hard to see, and that no rule of its chapter already guards against.

**Stage 2, the information layer.**
- The declaration validator must understand a negation: "no announcement date" is not a safe known time.

**Stage 3, the engine and the broker.**
- A trailing stop has two traps: its sign, and a low already touched at the open, which must not be visited again.
- A schedule at a fixed clock time (`at: "15:55"`) needs a test of its own.
- Recording must be cheap: buffers copied at every decision made 320 runs take 150 seconds in place of 3.9.

**Stage 4, features, learners and strategies.**
- A single series beside prices, such as a T-bill rate, aligns by time; moving averages must survive its holidays and its revisions.
- The test on two worlds must tell revisions apart: joined on subject and start alone, it compares the wrong records.
- A planted full-sample-scaler fault must not be undone by the learner's own scaler: a self-test can pass for the wrong reason.
- A check inside the strategy's own process cannot stop written code from reading a data file: Polars opens its files where Python does not see them. Review holds it (§17.3).
- Updating trees or a network with the newest day is not learning them again: it gives another model, to be tried as a variant, not taken as a shortcut.
- Parameters are put in before a strategy's file is checked (`every: $rebalance`).
- A time stop must count its sessions exactly.
- Back-adjusted prices (D16) are needed where an index is rebuilt on split-adjusted price returns.

**Stage 5, backtests, sweeps and comparisons.**
- A regime built from past data is labelled by the previous close. Labelled by its own close, the day SPY falls through its 200-day average counts as "below" with the fall included, which shows as a drawdown of 80% that is not real.
- A bootstrap band is the estimate plus or minus z times its standard error. Percentile bands on path measures such as drawdown can leave the estimate outside the band.
- On a re-choice date a new choice trades only from the moment it is made, never before.
- Cards and reports: no blank fields, no invisible titles, no crowded axes, no unlabelled points, no "−0%".

**Stage 7, the Claude loop.**
- The Windows console writes piped output in cp1252 and breaks "·" and "±"; the command line writes UTF-8.

---

## 29. Reading list

The works the design rests on, read as needed.

- Ledoit and Wolf (2008), a robust test of Sharpe-ratio differences; Politis and Romano (1994), the stationary bootstrap; Politis and White (2004), choosing the block length.
- Grinold (1989), *The Fundamental Law of Active Management*.
- Pardo (2008), *The Evaluation and Optimization of Trading Strategies*: walk-forward analysis.
- Mincer and Zarnowitz (1969), forecast calibration; Clark and West (2007), comparing nested forecasts.
- Corwin and Schultz (2012); Abdi and Ranaldo (2017): estimating spreads from daily prices.
- Moskowitz, Ooi and Pedersen (2012), *Time Series Momentum*: a published result a reference strategy is checked against (D128).
- Krauss, Do and Huck (2017): the setup of the first strategy that learns (§11.7).
- Shumway (1997), delisting bias.
- Glasserman and Lin (2023): look-ahead bias in language-model return predictions (the known limitation of §28.2).

Not yet verified; check before relying on them:
- Gençay (2026), arXiv 2608.27734: a leaky oracle that passed the statistics, which is why look-ahead must be caught by structure.
- Zhang, Li, Peng and Chen (2026), arXiv 2605.23959: decision-time leakage.
- Yin, Miki, Lesnichenko and Gural (2026), arXiv 2603.20319: implementation risk across backtesting engines.

---

## 30. Glossary

The words of this plan, each with the one thing it means, in alphabetical order.

| Term | Meaning |
|---|---|
| Analysis database | the DuckDB file that holds the records of runs, with bulky parts in Parquet (§15.6) |
| Arrow | a standard in-memory layout for tables, shared without copying between Python and Rust |
| Back-adjusted prices | past prices rewritten for later splits and dividends, never stored, built by a feature builder when a strategy asks for them (§10.12) |
| Backtester | the part that runs many backtests: sweeps and walk-forward choosing (§15) |
| Bar | the first, highest, lowest and last price of one security's trades in one slot; a slot with no trade has no bar (§8) |
| Bar that cannot tell | a bar on which the price paths that fit it give different results, settled by finer bars or by the profile's rule, and listed (§13.8) |
| Basis point | one hundredth of a percent |
| Board lot | the fixed number of shares some markets trade in, as Hong Kong sets for each security |
| Borrow fee | what a broker charges, as each day starts, for the units an account is short of: a percentage a year of their worth (§14.4) |
| Bracket | a stop and a target where filling one cancels the other: a position's closing orders (§13.5) |
| Broker profile | a small settings file that names, for one broker, a model and its settings for each question, such as its fees and its slippage (§13.11) |
| CAGR | compound annual growth rate |
| Cautious rule | settling each bar that cannot tell by the outcome worth less at the bar's close; the default (§13.8) |
| Closing orders | a lot's stop-loss and take-profit, together: they sell a lot held and buy back a lot sold short, and once one of the two is reached, both are over (§13.5) |
| Comparability | backtests compare on whatever differs between their specs (§16.1) |
| Context | the part that hands out data as it was known by the run's clock: the gate every read of a strategy goes through (§10) |
| Correction | a fix to a value that was never real, which replaces the value in the dataset (§7, §9.4) |
| Decision grid | the moments at which a strategy can decide, on a schedule it declares (§8.4) |
| Doubt | a short readable name in a row's `doubts` column saying what is uncertain about the row, explained in the set's legend (§23) |
| Engine | the part that runs one backtest: its loop moves the run's clock, its broker fills orders, its account keeps the money and the units (§14) |
| Ex-date | the first day a buyer of a share no longer gets a dividend or a spin-off |
| Execution grid | for each security, the first and the last price of each bar of the broker's data: the only prices at which the broker checks waiting orders (§8.4, §13.1) |
| Execution policy | the part of a strategy that turns what it wants to hold into orders (§12.5) |
| Exit | a security that ends, bought out or turned into another, and what its holder got for it, in the set's `exits` table; never a stop-loss or a take-profit (§23) |
| Feature | a number a rule or a learner reads, such as the price over its 200-day average (§11.1) |
| Feature builder | code that turns the rows it is handed into a feature at a moment, keeping nothing between two moments (§11.3) |
| Fill | one trade of an order: units, a price, and the moment its price is known, from which the account has them (§13) |
| Fill probability | the chance a reached limit order fills; a question of the broker, off by default, so that every limit reached fills (§13.11) |
| Fingerprint | a short code identifying exact content: a file of a set by its rows, a raw file by its bytes, a spec or a definition by its content (§9.4) |
| First price, last price | the prices of the first and the last trade made inside a bar, which is stamped with its start, not with its first trade (§8) |
| Floor | the smallest complete system: build stages 0 to 7 (§25) |
| Information | anything DOKIMOS studies: a record with value, reliability, subject, start, end and `known_at` (§7) |
| Instant | a moment at which something can change in a run; the run's clock jumps from one instant to the next (§8.8) |
| JSON Schema | a standard machine-readable description of what a valid settings file contains |
| Knowable | a result that every price path fitting the bar would give (§13.7) |
| Known at, `known_at` | the moment from which a value may be used, stated by its dataset for each value, as a column or by its table's rule (§7, §8) |
| Latency | the time from a decision to the moment the broker has the order: a setting in time, nought or more (§13.2) |
| Learner | the part of a strategy that learns from the past: it learns when its strategy file says, and forecasts at every decision (§11.5) |
| Lineage | the links from a strategy to the strategies it came from (§12.10) |
| Look-ahead | using information before its `known_at` |
| Lot | the units one order traded and their closing orders, known by that order's id, traded in that order's step (§13.5) |
| Margin | the part of what an account holds, and of what it is short of, that must be its own money: 50% for a purchase and for a short sale under the US rules (§14.4) |
| Maximum drawdown | the largest fall from a peak to a later trough |
| Model | one of the interchangeable answers to one question about the broker, one Rust file each, in `broker/models/` (§13.11) |
| Naive version | the simplest form of the same idea, shown beside the strategy (§16.2) |
| Official close | the price of the day's closing auction, which a dataset's table of the days states with when it became known (§8); orders at the market and limits take part in it, stops do not (§13.3) |
| Outcome | what a learner is taught to forecast: a feature taken at a later moment, known only then (§11.4) |
| Own money | an account's cash and what it holds, less what it is short of, at the prices its lots are valued at: what the broker's test measures (§14.3) |
| Parquet | the standard compressed file format for large tables |
| Part | one piece of a strategy, one file with its settings: a feature builder, a rule that decides, an execution policy, a learner (§12.2) |
| Penetration | how far the price must go through a limit for the limit order to fill; one tick by default (§13.11) |
| Percentage | how every rate and cost setting is written and named: `percentage_of_value_traded: 0.1` for a tenth of a percent (§13.10) |
| Performance budget | the speeds the stack must reach, measured by benchmarks (§21.10) |
| Pinned results | the fingerprints of the two benchmark replays on the real set, which move only if a result moves (§14.12) |
| Point-in-time | as it was known at that moment |
| PyO3, maturin | the tools that let Python call Rust and build the two together |
| Question | one thing the broker asks, such as what a fill is charged, which one model of the profile answers (§13.11) |
| Range metrics | statistics across a sweep: the median, the worst 10%, the part of the range that beats the benchmark, smoothness (§16.2) |
| Range view | every setting declared before a sweep, run over the whole period: how the range does, and which settings do best under which conditions (§15.3) |
| Recording | the stream of events a run produces, for live views, saved records and replay (§16.6) |
| Refined dataset | a set built from raw by the data pipeline and checked as far as the downloads allow (§9.2, §23) |
| Regime | a market condition used to slice results (§16.3) |
| Reliability | how far a value can be trusted: the source of each value and its doubts, in readable columns (§7.3) |
| Retraction | a new record marking a fact withdrawn (§7) |
| Revision | a new record for the same fact with a later `known_at`, the old record kept (§7) |
| Risk-matched benchmark | the benchmark scaled to the strategy's volatility (§16.2) |
| Room | the most a purchase may spend now, its fee aside: the cash where the broker lends nothing (§14.5) |
| Rust | the compiled language of the core: the engine, the broker, the account and the point-in-time index (§21.3) |
| Share | a unit of stock; the part of the account wanted in a security is its weight |
| Sharpe ratio | average excess return divided by its volatility, annualised |
| Short sale | a sale of units the account does not hold, lent by its broker and bought back later: it opens a lot sold short, a lot whose units are below nought, which gains as the price falls and loses as it rises (§13.5, §14.3) |
| Setting | one value a model of the broker takes, or a part of a strategy: a number with its range and its unit, a text, one name among a few, another model, or a list of models (§13.11) |
| Slot | the span of time one bar covers, bar or not, from its start up to, and not including, its end (§8) |
| Split | a company turns each share into several and the price falls in proportion: two for one makes 10 shares at 100 into 20 at 50; a reverse split does the opposite |
| Stage | a build stage, 0 to 7 (§25) |
| Start, end | when an event happened, or the period a value describes (§7) |
| Step | what a purchase trades in, and the lot it opens after it: a unit, or a thousandth of one for a purchase in fractions at a broker that trades them (§13.4) |
| Strategy file | a strategy written as a file of settings in YAML or JSON, not code (§12.1) |
| Strategy runner | the part that plays a strategy's file: it reads the declared rows through the Context, hands them to the strategy's parts, and gives the engine orders (§12.2) |
| Stretch | the days a ticker meant one security, between rename records and long silences (§23.7) |
| Subject | what a piece of information is about; for market data, one security (§7) |
| Survivorship bias | testing only on instruments that still exist today, which hides the ones that failed |
| Sweep | many runs over declared ranges and combinations of parameters and environment settings (§15.2) |
| Synthetic data | data the product writes from a short description and a seed, for tests (§9.1) |
| Test period | an optional span of a strategy file, from whose start the learner learns no more and the report shows the results apart (§11.5) |
| Time rule | a decision uses only what is known at its moment; its order reaches the broker after the latency and gets the first price made after it, never one known then; a fill takes effect when its price is known (§8.6) |
| Total-return index | prices with dividends reinvested, built forward in time (§10.12) |
| Two worlds | two sets of data the same in everything known by a moment and different in what is not, on which a part that uses nothing early does the same up to that moment (§17.2) |
| Uncertainty band | the interval around a metric or a difference that sampling noise allows (§16.2) |
| Variant | a structural choice, such as which rule closes a position, declared as a parameter (§12.6) |
| Vendor | the firm a source's data comes from; sources of one vendor count as one (§23) |
| Walk-forward | choosing or training on the past only, using the result on the following period, and rolling forward; the default for every choice (§15.3) |
| Weight | the part of the account's worth a strategy wants in one security, 0.6 for 60%, 2 for twice its worth with the rest borrowed, and minus one for its whole worth sold short, turned into orders by its execution policy (§12.4) |
| Witness | a dataset that can back a value but is never taken as the value itself, such as the minute bars for a daily high (§23) |
| Worst case, best case | the lowest and highest final worth of a run over every outcome its bars that cannot tell allow: later work (§26.7) |
| Written part | a feature builder, a rule that decides or an execution policy written for a strategy, most often by an AI, which uses only what it is handed (§12.2) |
| YAML | a plain-text format for structured settings, readable by people and programs |

