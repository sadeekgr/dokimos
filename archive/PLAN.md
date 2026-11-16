# DOKIMOS: Project Plan

**Design status.** The design is done in three phases, each reviewed before the next:

| Phase | Subject | Status |
|---|---|---|
| 1 | Information model (§6) | settled in v3 |
| 2 | Architecture (§7) | settled in v3; walk-forward choosing, strategies without SQL, and the engine and backtester as separate layers added in v5 |
| 3 | Technology (§8) | settled in v5 |

Next: stage 0 is done. The refined dataset for the S&P 500 is built first (D87, D93, §7.3, §9), with a cleaner gold set left for later (E25); then the Python prototype, if it is built at all (O20), and the stages after it.

## Contents

1. Summary
2. Goal and success criteria
3. How it works, end to end
4. Design principles
5. Scope
6. Information model (Phase 1)
7. Architecture (Phase 2)
8. Technology (Phase 3)
9. Build plan
10. After the first working version
11. Decisions taken
12. Decisions open
13. Risks and known limitations
14. Reading list
15. Glossary
16. Changes from v3

---

## 1. Summary

DOKIMOS is a research lab for trading ideas of any kind:
- You describe an idea in plain words.
- Claude implements it as a strategy built from interchangeable parts. Every ambiguity in the idea becomes a parameter you can vary; nothing is frozen.
- DOKIMOS simulates it on information exactly as it could have been known at each moment, through a broker model that only fills what the data can support.
- You vary anything by a short declaration: the strategy's own parameters and its environment (costs, slippage, latency, fill assumptions, capital, data, test period).
- You compare any backtests side by side. Every backtest is stored with everything needed to rerun it.

| | |
|---|---|
| What goes in | an idea in plain language, at any level of detail |
| What comes out | a strategy with its parameters exposed; backtests and sweeps; comparisons, summary cards and reports |
| What can be tested | anything that can be stated as "at time t, using only what was known at t, do X": rule sets, models, reactions to events, combinations of strategies, pure forecasts |
| Data | any timestamped information: prices, fundamentals, macro data with revisions, news and other text, filings, insider and congressional trades, events, relationships between companies, model outputs |
| First data | US-listed ETFs across asset classes and S&P 500 stocks, plus the large stocks of India, Hong Kong, China A, Australia, Singapore, the UK and the Netherlands: daily bars from each listing, one-minute bars from 1992 in the US and from 2004 elsewhere (D77); US macro series with every revision; synthetic data of every kind |
| Realism | decisions use only what was known; orders fill only where the data supports it; fills the data cannot settle are counted and bounded by worst and best case |
| Exploration | any parameter or environment setting swept over ranges and combinations; every choice made walk-forward, out of sample, by default; results also judged across whole ranges; every run kept |
| Comparison | the same strategy in different environments, variations of one strategy, different strategies in one environment, any two backtests, aggregates; uncertainty bands throughout |
| Extensibility | every data source, feature, model, strategy part, order type, broker profile, metric and report section is a plugin |
| User | a retail trader with a small account |
| Stack | Python on a Rust core, built after a simple Python prototype; data in Parquet files, one copy per dataset, corrected in place; records in an analysis database (DuckDB); definitions in YAML, checked by classes (§8) |
| First working version | build stages 0 to 7 (§9) |
| Expected output | a map of how ideas behave: which hold up across their ranges and environments, which depend on optimistic assumptions, and how they compare |
| Not now | trading through a broker, paper or live |

---

## 2. Goal and success criteria

### The question DOKIMOS answers

*How does this idea behave under realistic conditions, across its parameters and environments, and how does it compare with other ideas?*

A backtest can mislead in these ways:

| Way it misleads | What DOKIMOS does |
|---|---|
| It uses information before it was known (look-ahead) | every record carries `known_at`; strategies read only through the information layer; automatic look-ahead tests (§7.9) |
| It trades in ways the data cannot support | orders fill only at execution points the data provides (§7.2, §7.6) |
| It assumes what happened inside a bar | knowability rules; finer data when available, otherwise the cautious rule, with worst and best case reported beside it; always counted (§7.6) |
| It ignores what trading costs | broker profiles with fees, spreads and slippage, on by default |
| It shows one lucky setting | sweeps over whole ranges, range metrics within each environment setting, and the full record of every run |
| It reports a choice made with the same data it is judged on | every choice is made walk-forward, from the past only (§7.7) |
| It reads noise as a difference | uncertainty bands on every metric and every comparison |

### The platform succeeds when
- an idea said in chat becomes a runnable strategy with its parameters exposed, with no manual coding;
- any strategy parameter or environment setting can be swept by a short declaration, and the results line up side by side;
- any two backtests can be compared, and the comparison says what differs between them;
- buy-and-hold reproduces published returns;
- every backtest reruns exactly from its record while the data it read is unchanged;
- the self-tests catch every planted look-ahead bug (§7.9);
- adding a data source, feature, model, order type, broker profile, metric or report section means writing a new file and registering it, never editing the core;
- no idea you can state precisely has to be bent to fit the platform.

### The research succeeds when
you know, for each idea you have tried, how it behaves across its parameters and environments, which assumptions it depends on, and how it compares with the others.

---

## 3. How it works, end to end

### The loop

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
    C->>D: build from components, adding plugins if needed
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
| 3 | The strategy is built from components; anything missing is added as a plugin with its tests | Claude | the strategy (its formula, and any new component) |
| 4 | Pre-run checks: generated tests, look-ahead tests for new parts, a dry run on synthetic data, the declared data exists over the requested periods. They report problems and block nothing | DOKIMOS | check results |
| 5 | You run backtests or sweeps: any parameter, any environment setting, any period | you | every run |
| 6 | Summary card in chat; full results in reports and the viewer | DOKIMOS, Claude | |
| 7 | You iterate freely: change anything, run again, compare with anything in the store | you | everything |

### Worked example

You say: *"Buy SPY when it's dropped hard for a couple of days, sell when it bounces."*

Claude stores your note and builds strategy S-0004 with every ambiguity exposed:
- **"Dropped hard"**, variant `entry_rule`: `rsi2_below` (two-day RSI below a threshold, 5 to 20, default 10) or `down_closes` (two consecutive down closes totalling more than 1% to 5%, default 2%).
- **"Bounces"**, variant `exit_rule`: `close_above_sma` (window 3 to 10, default 5), `rsi2_above` (50 to 90, default 70), or `bracket` (target 1% to 5%, stop 2% to 8%).
- **Execution policy**: a market order at the next execution point (default), or a limit order 0.1% to 1% below the last close, valid for the day.
- **Out of the market**: cash at the T-bill rate (default).
- **Time stop**: none (default), or after 5 to 20 sessions.

Nothing needed asking: every ambiguity became a parameter. You declare a sweep (format in §8.4.1):

```yaml
sweep: s0004-first-look
strategy: S-0004
vary:
  entry_rule: [rsi2_below, down_closes]
  exit_rule: [close_above_sma, rsi2_above, bracket]
  execution: [market_next, limit_below_close]
  broker.slippage_bps.market: [0, 2, 5, 10]   # an environment setting: shown per setting, never chosen
ranges: declared            # every other parameter over the range declared in the strategy
fixed:
  period: 2000-01-01..2025-12-31
  capital: 25000
  broker: retail_us_etf
  unknowable: cautious
# choose: walk-forward with the defaults (D72): the previous 5 years (expanding from a 6-month minimum at the start), re-chosen each January, plateau centre
```

The summary card (illustrative numbers):

```text
S-0004  Short-term mean reversion in SPY · sweep, 1,240 runs
Period 2000-01 to 2025-12 · SPY daily · capital 25,000 · broker retail_us_etf (slippage 2 bps) · unknowable: cautious

Walk-forward, out of sample   2001-01 to 2025-12 · re-chosen each January from up to the previous 5 years · rule: plateau centre
                         strategy    naive    SPY    SPY risk-matched
Sharpe (±1 s.e.)       0.52 ±0.24    0.41    0.43    0.43
CAGR                      4.8%      3.9%     8.1%    4.6%
Max drawdown             -24%      -29%    -55%    -18%
Chosen over time       rsi2_below in 19 of 21 years (threshold 6 to 10); close_above_sma throughout

The range view   every setting over 2000-01 to 2025-12, at 2 bps
                         median   worst 10%   share beating risk-matched SPY
Sharpe                     0.58      0.30       68%
Max drawdown              -26%      -38%
Best overall           rsi2_below 6 to 10 with close_above_sma; by regime and period in the report

Slippage      Sharpe falls about 0.07 per 2 bps; break-even at 13 bps
Execution     limit entries: +0.06 Sharpe against market orders; 18% of limit entries unfilled
Unknowable    bracket exits: 2.4% of trades; Sharpe 0.58 worst case, 0.66 best case
              other variants: none
```

The card has two parts, followed by one-line summaries of slippage, execution and unknowable cases:
- **Walk-forward**, the headline: what choosing by the rule would have earned on data it had not seen, with the settings it chose over time (§7.7). It starts in January 2001, the first re-choice date once the training window holds its 6-month minimum; the window grows until it holds 5 years, then rolls. The rule, window and re-choice frequency are the defaults (D72), and every walk-forward result states them, as this card does.
- **The range view**: every setting declared before the sweep, over the whole period, at the broker profile's own slippage. It shows how the range does as a whole, and which settings do best overall and under which conditions. The other slippage settings are in the report, and pooling them is available on request. Every run in the range counts equally, including the one at the strategy's default values.

The report and the viewer show every run, the parameter surfaces, and any comparison you choose.

---

## 4. Design principles

1. **Exploration first.** DOKIMOS is a lab. Anything can be run, varied and compared, as often as you like. Nothing is frozen, sealed, penalised or gated. You judge results across whole ranges, and every run is kept.
2. **Realistic about time and execution.** A decision uses only information known at that moment, and a fill comes after its decision: `fill time > decision time ≥ known_at` of every input. Orders fill only where the data supports it. What the data cannot settle is counted and bounded, never silently assumed. Every choice DOKIMOS makes for you, of settings, models or variants, is made walk-forward, from the past only.
3. **Protect results from code and data errors, automatically; never restrict what you run.** Look-ahead tests, accounting checks, data-quality checks and self-tests run on their own. They report problems; you decide.
4. **Modularity and swappability everywhere.** Data sources, features, models, order types, execution policies, broker profiles, metrics and storage can each be replaced or extended without rewriting the rest.
5. **Any strategy fits.** An AI reading an idea builds it from existing components and extension points, without changing the core.
6. **Comparability.** All strategies run on the same engine, broker models and metrics. Every comparison states what differs between the backtests compared.
7. **Parameter studies.** Any parameter, the strategy's own or its environment's, can be varied across repeated runs by a short declaration. Results are shown per environment setting by default and pooled only on request.
8. **Custom metrics.** A metric defined once is computed for every backtest, old ones included.
9. **Proportional complexity.** Model only what a strategy needs. Broker profiles range from one cost number to full detail; every parameter has a default, so a model only has to learn the ones that matter.
10. **Reproducible.** Every backtest reruns exactly from its record (spec, code version, seed, and any AI outputs it used) while the data it read is unchanged. A backtest that read data edited after it ran is flagged.
11. **Design first, technology last.** Information model, then entities, then one technology stack chosen for the whole. The stack is embedded and plain: libraries and files on your machine, no servers to run.
12. **General interfaces, minimal implementations.** The core is shaped for any data and any strategy from the first commit; only what a strategy needs gets built.
13. **Plain language in; numbers and plain language out.**

---

## 5. Scope

**The common shape.** Everything DOKIMOS tests has the same shape:
1. timestamped information;
2. decisions at chosen times, using only what was known then;
3. orders, through a broker model;
4. outcomes, net of costs.

Anything that fits this shape is in scope. §7.13 shows how very different ideas fit it.

**Who it is for.** A retail trader with a small account. So market impact and volume limits are not modelled, and capital matters through per-order fees, whole shares and margin.

**Built in the first working version:**
- the information model and layer: every kind of data, revisions, point-in-time access;
- daily and one-minute bars of US-listed ETFs across asset classes (equity sectors and countries, bonds, commodities, gold, real estate), of S&P 500 stocks, and of today's members of large indices in India, Hong Kong, China A, Australia, Singapore, the UK and the Netherlands (D77);
- US macro series with their full revision history (ALFRED);
- synthetic data of every kind, including finer bars and ticks to test the broker;
- features, outcomes and learners, trained walk-forward;
- strategies as formulas of components: compositions, model-driven templates and combinations, with new components where nothing existing fits. Long, short and leverage are implemented; short and leverage are off by default;
- the broker: order types, fill rules, knowability rules, costs, accounting;
- an engine and broker that handle any bar interval, intraday included;
- real one-minute bars from the start: the refined S&P 500 and SPY set (D87, D93; 2021-01-04 to 2026-03-31, 4:00 to 20:00), every security that was ever a member kept for its whole life, so the prototype and every stage after it run on real intraday data and a point-in-time stock universe;
- backtests, sweeps, the strategy store and the backtest store;
- walk-forward choosing, the default for every choice;
- comparisons, metrics, uncertainty bands, summary cards and reports;
- automatic checks and self-tests;
- the Claude loop and an exploration interface for notebooks.

**Designed for from the first commit, built when a strategy needs it (§10):**
- real data finer than one minute for the broker: bars under one minute or individual trades (E9);
- individual stocks beyond the S&P 500, with delistings and point-in-time universes (E2);
- fundamentals as filed; insider and congressional trades; news and other text, with language models; earnings and other events;
- crypto, futures, FX and options;
- strategies that hold other strategies, and strategies created during a run by an AI overseer (§7.10);
- forward tracking on new data;
- machine learning at scale;
- the GUI (E15).

**Off for now, noted for later:** a size cap on orders relative to traded volume; market impact; order-book and queue modelling, which market making, latency arbitrage and other high-frequency ideas need; auction cut-off times; extended-hours trading.

**Out of scope:** trading through a broker, paper or live; real capital; financial advice. Strategy code never knows whether it is in a backtest, so a broker connection can be added later without redesign.

Why ETFs first:
- clean free data with long histories;
- little survivorship bias for broad funds;
- low and well-understood costs;
- many asset classes, which gives real regime variety from a small universe. Stocks and bonds fell together in 2022 and diverged in 2008.

Why ALFRED macro data in the first version: it is free, it is not market data, and every figure is revised. If the information model handles it correctly, it is not quietly built around prices.

---

## 6. Information model (Phase 1)

Interface sketches in §6 and §7 are written in Python for readability. Strategies and building blocks are written in Rust; data, features and models in Python (§8.3).

### 6.1 The record

Everything DOKIMOS studies is information, and every piece of information has these attributes:

| Attribute | Meaning |
|---|---|
| value | the content: a number, a category, a text, a structure |
| reliability | how far the value can be trusted (§6.3) |
| subject | what it is about: an instrument, a company, a country, a series, a document. Resolved as of the record's date |
| start, end | when the event happened, or the period the value describes. `start = end` for an instant |
| `known_at` | when it became known: the moment it appeared in public, including any publication delay. The delay of a trader's own data feed is not part of it; that is a setting of the broker (D94) |

A decision at time `now` sees every record with `known_at ≤ now`.

### 6.2 Rules

- **Records are only ever added.** Nothing is edited or closed.
- **A revision is a new record** with the same subject, the same start and end, and a later `known_at`. There is no `valid_until`: strategies react to the newer information, which supersedes the old. When needed, "when was this superseded" is derived from the next revision.
- **Two views**, offered to every strategy and feature:
  - *latest known revision of each fact*, the default, which almost every rule needs;
  - *all revisions*, for features built from the revisions themselves: the size and direction of a revision often moves markets.
- **A retraction** (a cancelled trade, a withdrawn article, withdrawn guidance) is a new record marking the fact withdrawn.
- **A correction is not a revision.** When a vendor fixes a value that was never real, such as a bad price that was never on the market, the corrected value replaces it in the dataset. Each dataset is kept as one copy, with no dataset versions: the correction is logged, and backtests that read the corrected data are flagged (§8.4.2). There is no per-record `ingested_at`.
- **Aggregates are information over their period.** A bar's high and low, a group of events, a fill inside a bar: start and end span the period, and `known_at` is the period's end, plus any delay.
- **Features, outcomes and predictions are information too** (§7.4):
  - a prediction is known when it is made: its inputs' `known_at` plus compute time; its start and end are the period it predicts;
  - an outcome such as "return over the 5 days after day d" has start d, end d + 5, and `known_at` d + 5, so a strategy learning at time T can use it only once d + 5 ≤ T;
  - a fitted state (a trained model, a learned rule or allocation) is information known at its training time.
- **Subjects are resolved as of the record's date.** Tagging a 2005 article with today's tickers or today's sector classification is a leak; resolving them as of the article's date is not. The mappings themselves (ticker to instrument, instrument to issuer, instrument to sector, index membership) are information with start, end and `known_at`.
- **Market data is stored under one identifier per security**, never per ticker (D78):
  - spellings of one security are one subject: CENT.A and CENTA, or QQQQ and later QQQ;
  - two securities of one company are two subjects: GOOG and GOOGL, BRK.A and BRK.B, a company's preferred shares;
  - which ticker each security traded under, and which company issued it, is a states dataset of its own;
  - each security has a permanent name you can read, given once and never changed or reused: its country, its ticker when first seen and its first day seen, as `US:FB@2012-05-18` (META, under its first ticker). The current ticker is always shown beside it. Two securities cannot get the same name, because a ticker means one security on a day; a name given twice is counted as a fault in the data or the code (D100). Companies are named the same way, from their first ticker and first day, with SEC's CIK beside them where there is one (D83);
  - names come from a registry that only grows: a rebuild reads it first, matches every security it finds to its existing name, and names only securities never seen before. Tickers, exchanges, FIGI and CIK are dated links to the name, not the name itself: a ticker with an exchange identifies a listing on a date, since tickers are renamed and reused, securities change exchange, and a US stock trades on every exchange;
  - the refined data built so far still uses provisional identifiers (`L:` and today's ticker for a security still listed, `D:` with its ticker and first day for one no longer listed, `G:` where the company could not be resolved); they become permanent names when the registry is built (stage 2);
  - strategies are numbered `S-0004`, with no colon, so a strategy and a security can never be confused.

### 6.3 Reliability

Reliability says how far a value can be trusted. It is a field of named flags (§8.4.2), set by the source's declaration and by ingest checks (§7.3):
- stale, inconsistent, disagrees with a second source, not point-in-time (a universe list chosen today);
- optionally, for the output of a pretrained model, that its input predates the model's training cutoff (§13).

Provisional and final figures need no flag: each revision is its own record. Strategies may use reliability or ignore it. A model's confidence or a prediction's distribution is part of the prediction's value (§6.4).

### 6.4 How data maps onto the model

| Information | Value | Start, end | `known_at` | Notes |
|---|---|---|---|---|
| Bar open | price | the bar's start | the end of the bar's first minute; for a daily bar, `open_known_at` | each field of a bar is its own piece of information (D12, D90, D91) |
| Bar close | price | the bar's end | bar end; for a daily bar, `close_known_at` | the day's close can be published minutes after the session ends |
| Bar high, low, volume | price, quantity | the whole bar | as the close | when inside the bar is unknown |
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
| Outcome | what happened | the horizon | the horizon's end | built from the Context when a strategy learns |
| Snapshot-only source (a page that shows current values) | value | the snapshot time | the scrape time | usable only from the day collection began |

A feed delay is never part of `known_at`. It is a setting of the broker (D94, §7.6). Where no source says when a thing became known, `known_at` stays empty: it is never made up, and the record is usable from the day it takes effect (D96).

**`known_at` defaults by domain**, and the trap each avoids:

| Domain | `known_at` default | Trap it avoids |
|---|---|---|
| Market bars | a one-minute bar at its end; a longer bar's open at the end of its first minute, the rest at its end; the day's open and close when each was published (D90, D91) | trading on a bar before it closes; using the day's close before it was public |
| Corporate actions | declaration date for decisions; ex-date for accounting | knowing about a split or dividend early |
| Fundamentals as filed (SEC EDGAR) | filing acceptance time, plus one session | dating results at quarter end; using restated values |
| Fundamentals from a vendor | the vendor's point-in-time date if it has one, otherwise the filing date plus a lag; flagged in reliability if the vendor overwrites figures with restatements | treating restated figures as what was reported |
| Analyst estimates | publication time of each revision | using the consensus as it was later revised |
| Macro | release time; each revision is its own record (ALFRED) | figures revised after the decision |
| News | publication time, or receipt time if later | headlines stamped earlier than they arrived; vendors filling in history later |
| Insider trades (Form 4) | filing acceptance time; Form 4 is due within two business days of the trade | acting on trades before they were public |
| Congressional trades | the actual disclosure date: the law allows up to 45 days after the trade, and late filings happen | dating by the trade: the largest leak in this data |
| Earnings timing | the scheduled date as known in advance; the actual time at release | defining a "delay" with information from after the fact |
| Index membership | announcement date | today's members filled back into history |
| Credit ratings | publication time | knowing a downgrade before it was published |
| Social media | post time, plus collection delay; deleted posts are missing | testing only on posts that survived |
| Model outputs | inputs' `known_at`, plus compute time | a value computed with later inputs |

The declaration validator knows these traps. When a declaration falls into one, for example an insider-trade dataset whose `known_at` is the transaction date, or a facts dataset whose `known_at` is the period end, it warns and names the risk. The dataset is used as declared, and the warning travels with it into every run and report that uses it.

### 6.5 Storage shapes

All information follows the one model. For storage and access, datasets come in six shapes, each with a canonical schema:

| Kind | Shape | Examples | Key |
|---|---|---|---|
| series | a value per subject per time | bars, macro series, rates, yields | subject, start (and interval), field |
| facts | values per subject per period, revisable | balance-sheet and income items, estimates, guidance | subject, period, item |
| events | discrete happenings with a payload | earnings, splits, dividends, insider and congressional trades, index changes, macro releases | event id, subjects |
| documents | text or binary payloads | news, filing text, transcripts, social posts | document id, subjects |
| states | something true over an interval | index membership, sector classification, ownership, supply-chain links | subjects, start, end |
| derived | the output of a feature or model | sentiment scores, embeddings, forecasts, signals | as its inputs |

Revisions add records under the same key with a later `known_at`. If a dataset ever fits none of the six, a seventh shape is added as a plugin; the information layer does not change.

**Adding a dataset** is a declaration: its kind, schema, subject type, how start, end and `known_at` are derived, its reliability defaults and its licence.

```yaml
dataset: fundamentals.us_xbrl
kind: facts
source: sec_edgar
subject: issuer                         # mapped to instruments as of the date
keys: [issuer, period, item]
start_end: fiscal_period
known_at: accepted_at + 1 session       # conservative: usable the session after acceptance
revisions: keep_all                     # restatements become new records
licence: public domain (US government)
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
licence: per vendor terms
```

### 6.6 Prices

- The store keeps raw prices and corporate actions.
- A total-return index is derived from them, accumulated forward: each day's return comes from that day's raw prices, dividend and split.
- Back-adjusted price histories are never stored as truth, because they rewrite the past with future events. A "price above 5 dollars" filter on back-adjusted prices knows about dividends paid years later.
- Return-based features use the total-return index. Rules about price levels, and every fill, use raw prices.
- A strategy that asks for back-adjusted prices gets them computed when the data is read, from raw prices and corporate actions; the run notes that it used them.

### 6.7 Answers to the Phase 1 questions

- **Is `known_at` needed as a separate field?** Yes, on every record. It differs from start and end for fundamentals, macro data, news, index changes, corporate actions and disclosures, and it alone tells a revision from the original. `valid_until` and `ingested_at` are not used (§6.2).
- **How is validity represented and assigned?** As reliability flags, assigned by source declarations and ingest checks (§6.3).

---

## 7. Architecture (Phase 2)

### 7.1 Entities

| Entity | Responsibility | Swappable parts |
|---|---|---|
| Data sources | fetch and normalise data; declare coverage, resolution, delays and licence. The "data broker" is just the sources and their delays | one adapter per vendor |
| Information layer | store information as datasets, one copy each, corrected in place with an edit log; serve it as known at any time, in the two views; the only way strategies read data | dataset kinds, alignment operators |
| Features and learning | compute derived information: features (pretrained models included), outcomes, learners and their fitted states | any number, as plugins |
| Strategy | a formula of sections (§7.5): what it reads, its features, an optional learn section, decision logic, which decides what to hold, risk limits, and an execution policy, which decides how to order. Each can be fixed, swept or learned | every component |
| Broker | turn orders into fills (when, at what price, at what cost); keep the accounts | broker profiles, order types, fill and cost models |
| Engine | run one spec on a clock; run each learn section walk-forward inside the run; return its results | |
| Backtester | run many specs: sweeps, walk-forward choosing, companion runs; compute metrics; save everything to the store | search methods, selection rules |
| Strategy store | each strategy: the original note, its formula and any new components, its parameters, its lineage | |
| Backtest store | every run: full spec, the data it read, code version, results; detailed logs regenerated on demand (§7.7) | |
| Metrics | compute numbers from run results, including comparisons, range metrics and uncertainty bands | every metric |
| Viewer | read the stores and present results, comparisons and aggregates; it never writes; later it grows into the GUI (E15) | views, report sections |
| Checks | look-ahead tests, accounting checks, data-quality checks, self-tests | every check |

**Market and sectors are data and groupings**, not entities: index levels, sector membership as states, cross-sectional operators. If a strategy needs more detail, the AI writing it adds a feature, grouping or dataset as a plugin. The same route stays open for representing other real-world parties later.

**What a strategy declares** (`requires()`, the reads section of its formula): the datasets and features it reads, at what resolutions; its universe; its schedule; and the minimum broker detail it needs (for example fills inside a bar, latency, finer data).

Further entities (a scheduler, a run log, explicit real-world parties), the full interaction diagram, and the three-strategy stress test of the design prompt (high-frequency, sector-based, year-long; outlined in §7.13) can be added later without changing the core.

**Layers.** Information flows up from sources to results; each layer depends only on those below.

```mermaid
flowchart BT
    core[core: time, calendars, subjects, hashing, registry]
    info[information: sources, dataset kinds, declarations, edit log, reliability, two views, alignment]
    feat[features and learning: features, pretrained models, outcomes, learners]
    strat[strategy: formulas and sections, intents, execution policies, components, templates, meta-strategies]
    broker[broker: execution points, orders, fills, knowability, costs, accounting]
    engine[engine: clock, single runs, walk-forward training, screening mode]
    evals[metrics: metrics, baselines, comparisons, ranges, bands, Monte Carlo, regimes]
    stores[stores: strategy store, backtest store]
    bt[backtester: sweeps, walk-forward choosing, parallel runs, companion runs]
    ui[interface: Claude skill, CLI, exploration API, reports, viewer, GUI later]
    checks[checks: look-ahead, accounting, quality, self-tests]
    core --> info --> feat --> strat --> broker --> engine --> evals --> stores --> bt --> ui
    checks -.tests.-> info
    checks -.tests.-> feat
    checks -.tests.-> strat
    checks -.tests.-> broker
```

Two rules hold everywhere:
1. A lower layer never imports a higher one.
2. A strategy reads data only through the information layer. It may import any library. Reads that bypass the layer are detected and flagged on the run (§7.9).

### 7.2 Time

**Timestamps** are stored in UTC and interpreted through each venue's calendar: sessions, holidays, early closes, markets open around the clock. Each source's timestamp conventions and time zone are set when the source is added.

**Decision grid.** Decisions happen at timestamps, on a schedule each strategy declares:
- every bar of some interval, at the moment the bar becomes known, not at the next bar's start;
- fixed clock times;
- calendar rules (the last trading day of each month);
- events (a filing arrives);
- or any mix of these.

The grid can be as fine as the strategy's finest information. Event data gets a resolution by grouping (per minute, hour, day or session); the grouping is a choice to experiment with, and each group is known at its end.

**Execution grid.** For each traded instrument, the execution points are the open and the close of each bar of the broker's price data for that instrument. Orders fill only at execution points (§7.6).

**Resolutions.** The broker's and the engine's data may come from different sources than the strategy's, but for each instrument it is at the same resolution or finer, never coarser. The strategy never sees the broker's finer data.

**The time rule**, always on: `fill time > decision time ≥ known_at` of every input. So:
- a decision that uses a bar's close cannot fill at that close; its first execution point is the next open;
- a decision at the open that uses the open fills at the next execution point after it (the close, for daily data);
- a strategy learns of a fill only at its own next decision point;
- the decision time is free (D92). The only check on it is that it is at or after the `known_at` of everything the decision uses. It can fall inside trading hours or outside them, and it is never moved to the next bar. The fill is then the first execution point after the decision. Example with daily bars: the close becomes known at 16:05; the decision is made at 16:05, or at midnight; it fills at the next session's open. It does not wait for that open to be "decided" and then fill one bar later;
- a fill at the day's open or close is a fill in that auction, so its decision must come before the session's open or close. A decision made after the session's close never fills at that close. The auctions' own cut-off times, some minutes earlier, are not simulated for now (D95);
- a one-minute bar ends at its last instant, the 59th second, just before the next minute starts. A decision made at a bar's end therefore comes before the next bar's open and fills there, not a minute later (D95).

**The time unit, answered.** The design prompt's single time unit (the finest resolution among a strategy's data) became two grids, because information finer than the traded instrument's prices (news at noon, daily prices) cannot price a trade. The decision grid is declared by the strategy; the execution grid comes from the broker's data per instrument; the broker and the time rule enforce them. Sources are aligned through `known_at` and the venue calendars.

**Mixing resolutions.** A strategy can read several resolutions at once, for example weekly or hourly data to pick the day and minute data for the entry. Slower information becomes visible only once known: a daily bar's high, low and close are invisible to a 5-minute decision until the day has closed; a quarterly figure becomes visible when it is filed.

**Intervals.**
- An interval is n × unit, where the unit is tick, second, minute, hour, day, week or month. Custom multiples such as 3 minutes or 4 hours are allowed.
- A series never mixes intervals; the interval is part of every bar's key.
- Bars are fetched natively where a source serves the interval, otherwise built from the finest stored interval that divides it. Native daily bars are preferred over daily bars built from minutes, because official opens and closes come from auctions.
- Bars are labelled by their start. A one-minute bar is known as a whole at its end. A longer bar's open is known at the end of its first minute, the rest at the bar's end. A daily bar's open and close are known when each was published (D90, D91, §7.3). A feed delay is not part of these times; it is a broker setting (D94).
- Each bar has a session (pre-market, regular, after-hours). It is worked out from the bar's time and the calendar when the data is read, not stored (D97). Strategies declare which sessions they use. For now orders fill in regular hours only.
- Annualisation uses bars per session × sessions per year.

### 7.3 Data sources and the information layer

**Sources.** Each vendor is an adapter. It fetches raw data, normalises it to a canonical schema, and reports what it can serve: dataset kinds, subjects, resolution, how far back its history goes, whether it is point-in-time or snapshot-only, its delays, and its licence. Synthetic sources generate every kind of data, at any resolution down to ticks, with planted effects and planted look-ahead bugs, for tests.

```python
class DataSource(Protocol):
    name: str
    def capabilities(self) -> SourceCapabilities: ...
    def fetch(self, request: FetchRequest) -> RawFrame: ...       # vendor-specific
    def normalise(self, raw: RawFrame) -> CanonicalFrame: ...     # to a canonical schema
```

**From raw to refined: the data pipeline (D87, D88, D89, D93).** Market data reaches the store through one pipeline of three steps, the standard extract, transform and load. What it builds now is called the refined dataset: checked as far as the downloads allow. A cleaner gold dataset, made with more data, comes later (E25).

```text
before:  download scripts → raw → refined (a build script) → gold (more checks)
now:     extract → raw → transform → load → refined          (gold: later, E25)
```

- **Extract.** A collector per source fetches its data and saves it as received. Collectors are the `fetch` half of the source adapters above and are built later (stage 2). Until then the raw files are taken as already downloaded.
- **Transform.** It turns the differently shaped sources into one trusted set, and only reads raw. It brings each source into one common form (the adapters' `normalise`), works out what each record is about, then compares the sources value by value. Sources are not equal: each has a stated trust. What it keeps follows from what the sources show; it holds no rule fixed in advance about what must have happened in any one case.
- **Load.** It writes the result in the store's layout, with each file's fingerprint (§8.4.2). Raw files are never changed.
- Every choice is kept beside the value it decided: which source it came from and which agreed. Nothing is dropped, filled or fixed without a record. A row that is uncertain says so in one readable column, `doubts` (D97).
- The code is one folder directly in `development/` (D89), in small steps that each do one thing. Its big folders are the steps; inside each there is one folder per kind of data and a general part that every kind reuses (D99). The quality checks below are added one at a time, as each is needed.
- Its structure is general, so other kinds of dataset can be added later. What is coded is one dataset: the refined S&P 500 set.
- Transform has four jobs: standardise each source, identify what each record is about, reconcile the sources, validate the result. They are a menu, not a fixed chain: each dataset has a recipe that names its sources and runs the jobs it needs. A series with one source skips reconcile; a series that is not about a security skips identify.
- Records that no download holds, such as a spin-off missing from every vendor, are entered by hand with their evidence (`raw/manual/`) and treated as one more source. The pipeline checks each against the prices on every run. Deriving them by rule was judged more complex than it is worth.
- What each job does in detail, and the refined set's layout, are in `archive/refined-dataset-plan.md`, the complete plan for this dataset; the design is summarised below.

**Bars in the refined set (D90, D91).** Settled on 2026-11-11. The numbers below were measured that day on all members and SPY, 2021-01-04 to 2026-03-31: 663,647 stock-days, Alpaca's minute bars against the daily sources.

- **Minute bars** are one row per bar: `security, start, open, high, low, close, volume, trades`. This is the standard shape, and the one most strategies read. Both minute sources give a bar one time, its minute, so nothing inside a bar can be known earlier or later than the rest. The whole bar is known at the minute's end.
- **Why not "the open is known at the start".** It is right in a busy minute, where the first trade comes at once. It is early in a quiet one, where the first trade can come 40 seconds in. 7.7% of members' regular-hours minutes have no bar at all, and 0.6% of the bars have five trades or fewer, mostly expensive, thinly traded shares (NVR, AZO, MTD). Waiting for the minute's end is never early. Its cost: the open is seen up to a minute later. That matters only to a strategy that acts inside a minute on that minute's own open; one that decides when each bar ends loses nothing. For scale, the open differs from the previous minute's close by a median 1.2 to 1.8 hundredths of a percent, about a third of what a whole minute moves the price (3.3 to 4.8; three sample months).
- **Daily bars** are the usual columns plus `open_known_at` and `close_known_at`. Prices and volume come from the daily sources, compared with each other. The two times are worked out from the minute bars: the end of the minute in which the official price shows up. High, low and volume are known at `close_known_at`.
- **The day's open and close are real trades, not labels.** Each is one auction on the share's own exchange. The closing auction is the largest trade of the day: the minute that holds it carries a median 18.9% of the day's volume. An order takes part only if it is sent before the auction (NYSE by 15:50, Nasdaq by 15:55 for an order at any price), without knowing the price it will get. The price is published when the auction is done, which can be minutes after 16:00.
- **What a trader on the day could see and do.** They saw the minute bars as they came. They could trade during the session at those prices, or send an order into the closing auction before its cut-off. After 16:00 they could trade only in thin after-hours markets. They could not know the close before it was published, and could not get it once the session had ended. A strategy that trades only during the session sees exactly this in the minute bars. One that trades in an auction also needs the auction's exact price: that trade sits inside one minute bar, mixed with others, and the daily bar states it alone.
- **Daily bars cannot be rebuilt from minute bars.** A minute bar mixes the auction trade with other trades and keeps four prices.

| Value of the day | Rebuilt exactly from minute bars | Largest gap | Days off by over 1% |
|---|---|---|---|
| Close, from the last regular minute | 24.8% | 8.3% | 564 |
| Close, from the busiest minute after the session's close (its average price, rounded to the cent) | 99.2% | 4.6% | 45 |
| Open, from the first regular minute | 89.0% (NYSE 97.9%, Nasdaq 69.2%) | 5.0% | 275 |
| High | 99.3% | 37% | 292 |
| Low | 99.3% | 393% | 270 |
| Volume | under 0.2% | 79% short | short by over 10% on 8.9% of stock-days |

- **Each kind of bar checks the other.** Neither is taken as true alone (D88). On 921 stock-days Alpaca's daily bar and Alpaca's minute bars differ by more than 1% in the open, high, low, or between the close and the last regular minute. Every one was checked against the other sources (Tiingo, TradingView, Massive, IBKR, the second minute source). The causes:
  - *Four dates on which Alpaca lost most of the day* (548 stock-days): 2021-04-19, 2021-10-25, 2022-01-24, 2022-03-08. For 286 to 372 of about 505 members it holds only the first minute, or the first 75 on 2022-01-24. Its daily bar is built from the same fragment and shows 10% to 32% of the volume the other sources show. The second minute source has the whole day: its highs and lows match IBKR's on 96% of these stock-days. No other date is like these.
  - *The official open is not the first trade* (about 270): the daily sources give the auction's price, the minute bars and IBKR give the first trade. Both are right; they are two things.
  - *A daily high or low that no minute bar reaches* (72): both minute sources and IBKR agree with each other; the daily sources mostly carry the same value, so they are not separate witnesses. Alpaca alone is wrong on a few: NVDA on 2024-06-10, a daily high of 195.95 against 123.10; MRK on 2021-06-11, a daily low of 15.32 against 75.60; TSLA on 2021-03-01 and 2021-03-04.
  - *2023-01-24* (11): the NYSE ran no opening auction for 2,824 shares. It later cancelled 4,341 trades in 251 of them and marked 1,369 more, in 84, so that they no longer count in the day's high and low. Alpaca's minute bars and IBKR agree with each other on 48 of 50 disputed highs and 49 of 53 disputed lows, so they carry the record after the cancellations. The second minute source still holds the cancelled prices, Alpaca's daily bar holds a few of them, and TradingView shows only its own exchanges' trades (T: a high 1.9% above the previous close, against 19.0% in the corrected record). Wild prices that were not cancelled stay: they were real trades.
  - *Real auction moves* (24): the close is far from the last regular minute and every daily source agrees, as for AMTM on 2024-09-30.
  - TradingView's close is nonsense for a few tickers (CTRA 1,055.00; DOW 46,315.80), so it resolved them to something else.
- **The daily sources agree with each other.** Against Alpaca's daily bar, the close is the same in Massive on 99.97% of shared stock-days, in Tiingo on 99.67% and in TradingView on 97.96%; the open on 99.99%, 99.15% and 97.55%. IBKR's daily series is adjusted and cannot be compared to the cent.
- **When the official prices show up in the minute bars.** Almost all the lateness is on the NYSE: the close is late on 23.5% of NYSE stock-days against 1.8% for Nasdaq. On a day with a late open, the share has no regular minute bar before it.

| Year | Close shows up after the session's closing minute | Open shows up after 09:30 |
|---|---|---|
| 2021 | 29.3% | 1.3% |
| 2022 | 31.0% | 1.8% |
| 2023 | 23.6% | 3.0% |
| 2024 | 2.2% | 1.7% |
| 2025 | 1.5% | 0.8% |
| 2026, to March | 3.4% | 0.8% |

- **The leak the two times close.** In March 2021, on the old refined set, a backtest that treated the close as known at 16:01, traded towards it and left at 16:10 won 94% of 2,894 trades, by 6.5 hundredths of a percent each. `close_known_at` and the time rule (§7.2) make that impossible.
- **Models and two times per value.** Other fields store when a thing happened and when it became known (hospital records, feature stores, economic releases). There the known time is a filter applied by the data layer, and the model reads the happened time. Small tests on our minute bars agree: boosted trees and a small attention model took values with both times without harm; the happened time carried the gain (error 8.04 to 5.83 for the trees, in hundredths of a percent); the known time added nothing as an input (5.88). The arrival delays in those tests were imposed, on 20 shares and one month. A form of the data built for a model to learn from these times is future work (E24).
- **Limits of these checks.** The data has no single trades, so "the minute that holds the auction" is read from volume and price. The half days were found from the data (ten in the window). The first search for the close covered 11 minutes; the method was then tested with 30 (next line).
- **The closing minute, tested.** Method: in the 30 minutes from the session's close, the busiest minute whose range holds the official close. On 661,900 stock-days a minute is found on 99.989%. The pick is sure on 99.82%: it is also the busiest minute of all and carries 1% or more of the day's volume. 677 closes show up more than 10 minutes late. On 68 of the 70 stock-days with no minute, Alpaca's daily close is not the auction's price but the last regular trade (35 of them on 2022-02-24); the other daily sources give the auction's price, and its minute is found. The last two are a trading halt (INCY 2021-09-21) and an auction that only the second minute source holds (TPL 2025-09-05).
- **What the lone highs and lows most likely are.** IBKR's daily bars side with the minute bars on them. IBKR's own documentation says its history leaves out trades that happen away from the market's current prices, such as block trades and trades priced by a formula; its volume is about half of Alpaca's. So such a high or low is most likely a real, reported trade of that kind: part of the official record, but not a price an ordinary order could have got. A second opinion from outside the downloads (Yahoo, seven cases) confirmed three values where Alpaca's daily bar alone is wrong (NVDA, MRK, VZ) and carried the official value on four (COST, CCL, GILD, META).
- **IBKR, measured.** On 619,025 stock-days its close equals Alpaca's daily close to the cent on 92.0%; the rest are off by more than 1% in 72 tickers, which is its adjustment for later splits and spin-offs, or another security under the ticker. Where no adjustment is in play, its high equals the minute bars' on 99.91%, its low on 99.89% and its open on 99.47%. Its open is the first trade, not the auction's price.
- **The two minute sources.** In June 2023, on 3.7 million shared regular-hours minutes, the second source's close equals Alpaca's exactly on 62.0%, within 0.1% on 99.4%, and never differs by over 1%. It rounds to the cent and leaves some trades out.
- **Dividends.** Of 9,322 dividends in three lists, Alpaca and Massive both report 9,014. IBKR's two daily series, one adjusted for dividends and one not, step apart on every ex-date: 8,659 steps on 549 tickers, none without a dividend in the lists except 41 that are a matter of ticker names. Prices alone cannot confirm a single dividend: a typical one is 0.52% of the price, a typical overnight move 0.44%.
- **Traps for the pipeline, found on the way.** Alpaca's month folders split at midnight UTC, so the last evening hour of a month's last day sits in the next month's folder. Minute volumes never add up to the daily volume (97% to 99% of it). Alpaca's daily open is the auction's price, not the first trade.

**The refined dataset: build plan (D93 to D99).** The complete plan is `archive/refined-dataset-plan.md`. It holds every decision, finding and open point about this dataset, each real case to look out for, the order of work and the final checks, and it is the current record. This section keeps only the design in brief.

- **What and where.** S&P 500 members and SPY, every security kept for its whole life in the window, 2021-01-04 to 2026-03-31, minute bars from 04:00 to 20:00. It is written to `archive/data/refined/sp500/` as `securities`, `ticker_history`, `sp500_membership`, `bars_1min/month=`, `bars_1day/year=`, `corporate_actions` and `legend`. The old set in `refined/us_sp500/` stays as a reference until the new one replaces it.
- **Minute bars** are `security, start, open, high, low, close, volume, trades`, then `source` and `doubts`. No average price and no session are stored (D90, D97).
- **Daily bars** are `security, day, start, end, open, high, low, close, volume, open_known_at, close_known_at`, then the source columns and `doubts`. `start` and `end` are the session's open and close (D91).
- **The two daily known times** come from the minute bars: the busiest minute in the 30 minutes from the session's close whose range holds the official close, and the first regular minute whose range holds the official open. The known time is that minute's end. Where no minute holds the close exactly, the latest minute bar that is near enough is taken; where none is, the known time stays empty and the close is not served before 20:00 that day (D96).
- **A known time is never made up** (D96). Where no source has an announcement date, as for every index change and for splits, spin-offs, exits and renames, it stays empty, and the record is usable from the day it takes effect, never before.
- **Uncertain rows say so** (D97). Each table has a `doubts` column of short readable names, each explained in the legend. They are the list of what the gold set must improve.
- **Choosing between sources** (D98) asks four things in order: are the two values the same thing; did the source see the whole day; do a daily source and the minute bars agree, exactly or within a small margin; is a daily high or low never seen in the minute bars. No dividend is dropped.
- **The pipeline** (D99). The steps are the big folders; inside each there is one folder per kind of data and a general part every kind reuses. Every read names its columns and its period, so the build survives raw data that grows or changes. Each step checks its own result, and one switch turns the checks off.
- **Order of work:** the layout; the loose ends in the hand-kept files; standardise each source, Alpaca's minute bars first; identify; coverage; reconcile minute bars, daily bars and corporate actions; membership; validate; load; then the data chapter of the explanation document.
- **Left for the gold set (E25):** single trades or auction records, a second unadjusted daily source for every ticker, announcement dates.

**Edits.** Each dataset is kept as one copy. An ingest that changes data rewrites the affected files in place and logs the edit; re-ingesting identical data changes and logs nothing. Every backtest records what it read, and a backtest that read data edited after it ran is flagged. How: §8.4.2.

**Quality checks on ingest**, by kind:
- missing sessions; non-positive prices; open, high, low and close inconsistent; jumps without a corporate action; stale repeated values; bad ticks;
- facts that break accounting identities (assets = liabilities + equity), or that jump between revisions;
- events or documents out of order, or with `known_at` earlier than their start;
- duplicates;
- disagreement with a second source on sampled series.

Errors are fixed, as corrections (§6.2), or flagged in reliability; flags travel into every report that uses the data.

**Universes.** A universe is a function of time that returns the instruments eligible at `now`. It is built from membership with its announcement dates, listing and delisting dates, and filters evaluated through the information layer (liquidity, price, age, any dataset). A static list chosen today is flagged as not point-in-time, because you know which funds survived and became popular; for broad ETFs the bias is small.

**Calendars.** Exchange calendars supply sessions, holidays, early closes and extended hours. Markets open around the clock get their own calendars.

**Licences.** Each declaration records its licence and permitted use, and reports carry them.

**The Context.** A strategy, and any value computed step by step, sees the world through a Context: the decision time, plus every dataset as it stood at that time.

```python
ctx.now                                              # the decision time
ctx.bars("close", lookback=200)                      # time x instruments, known by now
ctx.tri(lookback=252)                                # total-return index
ctx.series("macro.cpi_us", lookback="10y")           # latest known revision of each observation
ctx.series("macro.cpi_us", revisions="all")          # every revision known by now
ctx.facts("fundamentals.us_xbrl", items=["total_assets", "net_income"])
ctx.events("insider.form4", since="30d")             # events known within the window
ctx.documents("news.us_equities", since="1d", subjects=ctx.universe())
ctx.feature("rsi", period=2)                         # any feature or learner output, as known now
ctx.universe()                                       # instruments eligible now
ctx.portfolio                                        # positions, cash, open orders, fills known by now (read-only)
ctx.state                                            # the strategy's own memory between decisions
```

- Every way of reading data goes through one as-of layer, so the guarantee is tested once and trusted everywhere. Strategies do not run SQL: a question across many subjects at once, such as return on assets for every company, is a feature computed beforehand, point-in-time (§7.4).
- Results come back in natural shapes: panels for series, tables for facts, lists for events and documents.
- Every value can report its age, so strategies and reports can see stale data.
- The same Context works in a backtest, in forward tracking, inside a strategy's inner backtest (§7.10), and later with a broker connection.

**Alignment operators** turn irregular information into decision inputs:

| Operator | Turns | Into |
|---|---|---|
| `asof` | a slow or irregular series or fact | its latest known value, with its age |
| `window` | events or documents | counts, sums or means over a trailing window |
| `decay` | events | an exponentially decaying intensity |
| `group` | events or documents | groups per minute, hour, day or session, each known at its end |
| `cross_section` | values across instruments at one time | ranks, z-scores, or values neutralised within groups such as sectors |
| `resample` | a finer series | a coarser one, each bar known only when it ends |
| `event_window` | values around an event | the backward-looking part; the forward-looking part is an outcome (§7.4) |

### 7.4 Features, outcomes and learning

Everything computed from information is information too (§6.2). It is produced by a registered *component*, with declared inputs, typed parameters and a fingerprint of its code. Outputs are cached and carry their lineage: a sentiment score computed once over ten years of news is reused by every strategy that needs it. Components come in kinds, each with its own interface and the section of a strategy it serves (§7.5):

| Kind | Section | What it is | Time rule |
|---|---|---|---|
| feature | features | a deterministic function of what the strategy reads, or of other features, to any depth: returns, ratios, RSI, alignments, text cleaning, ratios from facts. A pretrained model (a sentiment model, a language model, a vendor's score) is a feature whose training cutoff may be recorded (§6.3) | the output at t uses only inputs known at t |
| outcome | learn | what actually happened over a horizon after a time: the return over the 5 sessions after t, the volatility that followed, whether an event happened. Computed looking back, from the Context | known only at the end of its horizon, like any information |
| learner | learn | anything that turns experience into a fitted state: linear models, trees, neural networks, reinforcement-learning policies, adaptive rules, an allocation across strategies, a learned execution policy | learns at T only from information known by T; a decision at t uses the latest state fitted before t |
| decision and execution parts | decide, risk, execution | the building blocks of §7.5: triggers, sizers, filters, templates, combinators, overlays, execution policies | a decision at t uses only what is known at t |

```python
@feature("rsi", inputs=["tri"], lookback=lambda p: 3 * p.period)
class RSI(Feature):
    class Params(BaseModel):
        period: int = Field(2, ge=2, le=252)
    def compute(self, tri: Panel, p: Params) -> Panel: ...    # the value at t may use tri up to t only

@outcome("return_20d", inputs=["tri"], horizon="20 sessions")
class ReturnAfter(Outcome): ...                               # the return over the 20 sessions after t; known 20 sessions after t
```

**Learning is walk-forward only, and built from the Context**: a learner is fitted on the past and used on the period after it. A strategy with a learn section learns as it runs, the way a trader would:
- At each scheduled learning time T, its samples are built from its Context at T: features at earlier times t, each paired with the outcome that followed t, using only outcomes already known by T (t plus the horizon at or before T). Nothing that looks forward exists inside a run, so a decision can never read an outcome early.
- The strategy declares the learner, its inputs and outcome, the learning schedule (once, every quarter, every bar, on new data) and the window (expanding, or a rolling three years).
- A learner can learn from the strategy's own experience instead of outcomes: its decisions, fills and results so far, each known as it happens. This is how a reinforcement-learning policy, a bandit or an adaptive rule learns, and how a strategy of strategies learns its allocation (§7.10).
- The engine runs each learning at its scheduled time, reading through the same as-of filter as decisions. No extra gap or purging is needed.
- Tuning a learner's settings is walk-forward too, inside the training window: fit on its earlier part, check on its later part.
- Hyperparameters and model choices are parameters like any other: fixed, swept or learned.
- A rule-based strategy is a strategy with no learn section: a model that never updates itself.
- Walk-forward choosing of a strategy's parameters across a sweep is not a learn section: it compares whole runs, and stays in the backtester (§7.7).

**Computed once, or at each step.** The system decides this from each component's declared inputs, not the author:
- **Independent of the run:** a component that depends only on data (features, outcomes, samples, learners trained on them, and their predictions) is computed over the whole history at once, with Polars, and served sliced at `now`. Its results are cached by the fingerprint of its code, its parameters and the fingerprints of the files it read (§8.4.2), so every strategy, run and sweep that declares the same thing reuses it, and an edit to its input data recomputes it.
- **Dependent on the run:** a component that reads the portfolio, the strategy's own fills or its own past decisions is computed step by step through the Context, inside the run: slower, and safe by construction.
- Computing over the whole history is trusted because every component passes the look-ahead test (§7.9): its values at or before a cut-off do not change when information known after the cut-off is removed or replaced. The same test proves that computing in chunks, or live, gives the same values as computing over the full history, and the same values as computing step by step.
- **The computation graph** does this. When a sweep starts, the system lists every component each run needs, finds the identical ones (same code, parameters and input data) and computes each once, as a build tool does. A sweep of 1,000 runs over 5 model depths, 20 entry thresholds and 10 slippage settings computes its features once, fits 5 walk-forward sequences of models, and steps 1,000 runs.

**Between the core and Python.** The core is in Rust because a run is millions of small dependent steps (check orders, fill, update the accounts, read the Context), and each step needs the one before, so it cannot be handed to a vectorised library; compiled code does that kind of work tens of times faster than Python's interpreter. A model's own arithmetic is already compiled code under Python, so it is not slower there; what costs is each crossing between the core and Python (converting the data, taking Python's lock, the library's input checks), about tens of microseconds each. **The trader is never limited for speed, and speed is the system's job:**
1. **One path works for everything.** A learner is written once, in Python, with any inputs its Context offers, the strategy's own positions, fills and past decisions included, and learns whenever it declares, every step if it wants. At each decision the core asks it for its prediction, and lets it learn when it asks to. This path is always correct, and may be slow.
2. **The system speeds it up on its own, only where it can prove the results identical:**
   - a learner whose declared inputs include nothing from the run itself has its predictions computed before the run, in bulk, as a feature is (above), so the run makes no call into Python for it;
   - a learner whose fitted model can be exported in the ONNX format, a standard most model libraries write (scikit-learn, LightGBM, XGBoost, PyTorch), has its predictions run inside the core; it still learns in Python;
   - calls into Python are batched where the results cannot differ, across runs that reach the same time included.
   The author never chooses or writes for these. A parity test keeps each fast path equal to the plain one, within floating-point tolerance, as for screening mode.
3. **Nothing is refused.** A strategy on the slow path runs anyway; its run reports the time spent crossing into Python, so you can decide whether it matters. The prototype measures the cost of a crossing on your PC (§8.7), and the benchmarks hold it.

**Model types:** machine learning, deep learning and AI models; hand-written rules and algorithms; ensembles of any of these, parallel or sequential.

**What models learn from** (D79):
- **Changes, not levels.** Features given to models are changes and ratios by default: returns over windows from the total-return index, moving-average ratios, volatility. Two securities that both rise 2% look the same to a model, whenever their histories began. The index level is given only when a strategy asks for it.
- **The price as written.** A model can also receive the raw price as people saw it, as text or digits, so it can learn people's biases about prices: round numbers, $99.99 against $100, shared digits. Numerically 104 and 4 are far apart; written, they share a digit.

### 7.5 Strategies

**A strategy is a formula.** Every strategy is a YAML or JSON file that names its components and their parameters, in sections that follow the decision loop (keys in §8.4.1):

| Section | Step | Holds |
|---|---|---|
| `reads` | extract | the universe, the bars and their resolutions (`resample` from finer bars), the datasets and look-backs. It builds the strategy's Context, and the strategy can read nothing else |
| `schedule` | | decision times |
| `features` | transform | features computed from what it reads |
| `learn` | load and learn | optional: the learner, its inputs, the outcome or own experience it learns from, how often and over what window (§7.4) |
| `decide` | decide | the decision logic: entry and exit triggers, sizing, templates, combinators, other strategies; it uses the features and the learned state, and returns intents |
| `risk` | | portfolio limits |
| `execution` | | the execution policy |

The loop: events arrive (new bars, releases, fills), the Context updates, the sections due run, decisions become orders, and fills become events.
- **Rules and models are the same shape.** A rule-based strategy has no `learn` section. A model-driven one has a `learn` section, and its `decide` section turns the predictions into intents. A strategy whose decision is the model itself, such as a reinforcement-learning policy, has a `decide` section that only reads the learner's output.
- **New logic is a new component.** Logic that no existing component expresses is written as a new component, in Rust for decision and execution logic and in Python for features and learners, registered, and named in the formula like any other. The formula stays the strategy's full description.
- **Identity.** A strategy is identified exactly by its formula and the fingerprints of the components it names.
- **Strategies are components.** A formula can name other strategies, in `decide` or as inputs, so strategies hold strategies (§7.10).

**The decide interface** is minimal; every decision component, and every strategy as a whole, implements it:

```python
class Strategy(Protocol):
    def schedule(self) -> Schedule: ...             # decision times: bars, clock times, calendar rules, events, or a mix
    def decide(self, ctx: Context) -> Intent: ...   # what to hold or do
```

Optional extras: `requires()` (§7.1), `warmup()`, `on_fill(fill, ctx)`, typed `Params`, and an execution policy. Nothing else is assumed: not long-only, not one frequency, not one asset class, not a panel of prices.

**Intents.** A decision covers whichever instruments of its universe it chooses, or none, and returns any of these, mixed across instruments:
- target weights;
- target quantities;
- explicit orders (§7.6), with their parameters: any number and any types, on one instrument or several;
- multi-leg orders (pairs, spreads, hedges);
- nothing.

**Hold is the default**: a position stays until an exit fires or a new target changes it. Three independent buy, sell and hold conditions with conflict resolution were rejected: a model that resolves conflicts is simply a strategy combining other strategies, which meta-strategies already cover. How long a signal holds is expressed with time stops, holding horizons, event windows, `confirm(k)`, or a slow signal opening a window in which a fast trigger fires (`all_of`).

**Execution policy.** The part of a strategy that turns intents into orders: order type, limit price or offset, stop and target distances, expiry, when to switch to a market order, how to split an order. Its choices are parameters like any other, so a model can learn which order type to use and where to place stops, targets and limits. Default: one market order at the next execution point.
- It sees the same Context as the decision, so it can choose per instrument, from that instrument's own data (volatility, spread, liquidity, any feature): different order types for different instruments, or several for one.
- Explicit orders returned by the decision pass through it unchanged, so a strategy can also set every order itself.
- In a composition, `execution` names one policy, or a list in which the first matching line picks the policy for each instrument:

```yaml
execution:
  - { when: { instruments: [XLU, XLP] }, policy: limit_offset, offset: 0.002 }
  - { when: { input: spread, above: 5 }, policy: limit_then_market, after: 2 }
  - { policy: market_next }                        # every other instrument
```

Decision logic and execution policy are separate parts, so the same decisions can also be tried with different execution.

A learned execution policy is learned against the broker model, so it will exploit any optimism in it. Check it by rerunning it under stricter broker settings (§7.6).

**Parameters.**
- Typed and validated, with ranges and choices; conditional (a trailing-stop percentage exists only when the trailing stop is chosen); constrained (fast < slow).
- Each records where it came from: you, the literature (cited), a library default, or Claude.
- Each has a default. For each strategy, every parameter is left at its default, swept, or handed to a model to learn. Defaults mean fewer knobs for a model to master.
- Structural choices are parameters too, called *variants*: which exit rule, universe, data source or model.

**From idea to strategy.** Claude implements your note literally. Every ambiguity becomes a parameter or variant with a sensible default and range ("dropped hard" becomes a drop threshold with a range); Claude asks only when that is not possible. Your original note is stored with the strategy. Nothing is frozen.

**Ways to express an idea.** Every way is written as a formula. The first five produce the same kind of object; the sixth is judged on its predictions.

| Way | For | Example |
|---|---|---|
| Composition | rule-based ideas | a YAML or JSON file assembling registered components |
| New component | anything existing components cannot express | a new Rust component the formula names: pairs logic, state machines, custom logic |
| Model-driven | ideas whose core is a prediction | a learn section, and a template turning its predictions into positions: top-k, long-short deciles, threshold, score-weighted |
| Meta | ideas about other strategies | overlays (trade X only when Y holds), ensembles, regime switching, allocation across strategies |
| Event-driven | reactions to events | decide when a filing, release or disclosure arrives; hold for a horizon |
| Forecast-only | claims that something is predictable | no orders; judged on forecast metrics (§7.8) |

A composition using a macro series, a structural variant and declared parameter ranges:

```yaml
name: sector-trend-curve-filtered
reads:
  universe: { set: us_sector_spdrs, filters: [ { min_age_days: 252 } ] }
  bars: { resolution: 1day }
  datasets: [macro.t10y2y]
schedule: { every: week, on: friday_close }
features:
  trend: { feature: sma_ratio, fast: 50, slow: 200 }
  vol:   { feature: realised_vol, window: 20 }
  curve: { feature: asof, dataset: macro.t10y2y, max_age: 10d }   # yield-curve slope, latest known value
variants:
  exit_stop:
    trailing_10: { trigger: trailing_stop, pct: 0.10 }
    time_60:     { trigger: time_stop, sessions: 60 }
decide:
  entry:
    all_of:
      - { trigger: threshold_cross, input: trend, above: 1.0 }
      - { trigger: condition, input: curve, above: 0.0 }
  exit:
    any_of:
      - { trigger: threshold_cross, input: trend, below: 1.0 }
      - { variant: exit_stop }
  sizing: { rule: inverse_vol, input: vol, target_vol: 0.10, max_weight: 0.25 }
risk:   { max_positions: 5, max_gross: 1.0 }
execution: { policy: market_next }
parameters:
  features.trend.fast: { default: 50, range: [20, 50, 100] }
  features.trend.slow: { default: 200, range: [100, 200, 300] }
  variants.exit_stop: { default: time_60, range: [trailing_10, time_60] }
constraints: [ "features.trend.fast < features.trend.slow" ]
```

A model-driven formula: the same shape, with a learn section.

```yaml
name: sp500-short-term-ranker
reads:
  universe: { set: sp500_point_in_time }
  bars: { resolution: 1min, resample: 1day }
schedule: { every: session, on: close }
features:
  r5:  { feature: return, window: 5 }
  vol: { feature: realised_vol, window: 20 }
learn:
  learner: { component: tree_regressor, depth: 4 }
  inputs: [r5, vol]
  outcome: { component: return_after, sessions: 5 }   # built from the Context at each learning time
  every: quarter
  window: { rolling: 2y }
decide:
  sizing: { template: top_k, input: learn.prediction, k: 20 }
execution: { policy: market_next }
parameters:
  learn.learner.depth: { default: 4, range: [2, 4, 6, 8] }
```

**Component catalogue: the buy and sell methods.**

| Kind | Decides | First library | Later |
|---|---|---|---|
| Universe filter | what may be traded | listing age, liquidity, raw price, regime filter, a condition on any feature | fundamental screens, sector caps |
| Signal | a number per instrument | any feature, or a feature of features | model outputs, alternative data |
| Entry trigger | when to open or add | threshold cross, crossover, breakout (n-day high or low), band re-entry (z-score, Bollinger, RSI), top-k by rank, calendar (day of month, turn of month), a condition on any feature, arrival of an event | gap triggers using the day's open |
| Exit trigger | when to close or reduce | signal reversal, stop loss (percentage or ATR multiple), take profit, trailing stop, time stop, rank drop-out, event-based exit | chandelier and break-even stops, volatility exits |
| Sizer | how much | equal weight, inverse volatility, volatility target, fixed-fractional risk, score-weighted | risk parity, capped Kelly fraction, optimisers |
| Risk overlay | portfolio limits | max positions, max weight, gross and net caps, drawdown brake | correlation caps, beta targeting, sector neutrality |
| Execution policy | how to order, per instrument if wanted | market at the next point; limit at an offset with an expiry; stop and target brackets; limit, then market after n points | learned placement, order splitting |
| Schedule | when to act | every bar, weekly, monthly, a fixed clock time, on an event, drift bands | |
| Model template | how scores become positions | top-k, long-short deciles, threshold, score-weighted | |
| Learner | what the strategy learns, and from what | one linear model and one tree model, learning from outcomes | neural networks, reinforcement-learning policies, bandits, learned allocation and execution |
| Combinator | how parts combine | `all_of`, `any_of`, `not`, `confirm(k)`, `overlay`, `ensemble`, `switch(regime)` | |

Combinators build compound triggers and combined strategies, so most new buy and sell methods are new combinations rather than new code.

**Reference strategies**, shipped for testing and as benchmarks: buy-and-hold; 60/40 rebalanced; SMA 50/200 trend on SPY; 12-1 sector momentum rotation; two-day RSI mean reversion; time-series momentum across asset-class ETFs; a trend strategy filtered by a macro series with revisions; an event strategy on synthetic events; a bracket strategy on synthetic bars and ticks, to exercise knowability; a forecast-only baseline (a simple autoregressive forecast).

**Strategy store.** Each strategy is stored with:
- your original note;
- its formula (YAML), and any new components it introduced;
- its parameters, with defaults, ranges and origins;
- its lineage: the strategies it came from.

Its backtests are found through the backtest store (§8.4.3), so the strategy keeps no list of its own. Each strategy is a folder in the repository (§7.15).

**Variations.**
- New parameter values are the same strategy; each run records its values.
- Changed logic is a new version of the strategy, linked to its parent.
- A merge of several strategies records all of them as parents.
- Families are just these links; there is no other family concept.

### 7.6 Broker: fills, knowability and costs

The broker is the environment a strategy's orders meet. It receives orders; decides whether, at which execution point and at what price they fill; charges costs; and keeps the accounts. It is configured by a *broker profile*: a named bundle of settings, from minimal (one cost number, market orders at the next point) to detailed. Every setting can be swept.

#### Execution points and fills

- An instrument's execution points are the open and the close of each bar of the broker's price data for it (§7.2).
- An order becomes active at the first execution point after it is placed.
- A fill is recorded at an execution point, at the price the order should have got: at the open, when the bar opened beyond the order's price; otherwise at the close of the bar in which the price was reached, at the order's price, whatever the close itself was.

#### Order types

- **Market.** Fills at the first execution point after the decision, at that point's price, plus costs. *Latency*, a broker setting with default 0, is counted in execution points: an order aimed at the open with one point of latency fills at the close; one aimed at the close fills at the next open.
- **Limit.**
  - If the bar opens beyond the limit (a gap in your favour), it fills at the open.
  - Otherwise, if the bar's range reaches the limit, it fills at the limit price, recorded at the bar's close.
  - *Penetration*, a switchable broker setting: the price must go through the limit by a set amount. A bare touch may not fill, because orders already waiting at that price fill first.
  - *Fill probability*, switchable, with swappable logic: for example, less likely the faster the price moves away after the touch. Limit orders tend to fill when the price keeps going against you and to miss when it touches and bounces (adverse selection), so "every touch fills" flatters limit strategies. With bars, proxies are where the close ended relative to the limit and the range; finer data shows it directly.
  - Judging the fill with the whole bar, including what came after the touch, is legitimate: the order was placed before the bar, so the strategy never used that information.
- **Stop.** Triggers when the bar's range reaches the stop. Fills at the stop, or at the open if the bar gapped through it, plus slippage, which is larger for stops because they fire into fast moves.
- **Stop-limit.** Triggers like a stop, then works as a limit.
- **Trailing stop.** A stop whose level follows the price. Inside a bar it is unknowable, and resolved like every unknowable case: in one branch the dip came first and it exits at the old level; in the other the high came first, the level rises, and it exits at the raised level or stays in.
- **Brackets** (a stop and a target; filling one cancels the other) and **orders attached to another order's fill** are settled by the knowability rules below.

**Defaults everywhere.** Order parameters, set by the execution policy (type, prices, distances, expiry), and broker settings, set by the profile (latency, penetration, fill probability, costs), all have defaults. Expiry defaults to "valid until cancelled", with "end of day" and "after n bars" as options. For each strategy, each order parameter is left at its default, swept or learned; broker settings are left or swept.

**Orders placed between execution points** (a decision triggered by finer information, such as news at noon with daily prices). The price at placement is unknown, and only the next point, the close, is known to come after it. Such an order is checked against the next point's price only (a buy limit at 95 placed at noon fills at the close if the close is at or below 95), then against full bars from the following bar on. With finer broker data, the rest of the bar is checked directly. A limit "1% below the current price" can only use the last known price.

**Other rules.**
- Orders resting across a split or dividend are adjusted in price and quantity, or cancelled, as the profile says (many brokers cancel).
- Orders placed outside trading hours fill at the next session's open; extended hours are not modelled for now.
- A data delay is a broker setting, 0 by default: how long after a value's `known_at` the strategy sees it, as on a delayed feed. It is not part of any dataset (D94).
- Trading halts are invisible in bars; they are modelled only with finer data.
- An order is tested against prices that ordinary trading reached. A daily high or low that no minute bar reaches, most likely a trade arranged away from the exchange, fills no order (D98).
- Bad ticks are removed by the ingest checks (§7.3).
- Multi-leg orders fill together or leg by leg, as the profile says.
- **Off for now:** a size cap as a share of the bar's volume, fully off and noted for thin instruments and very fine bars (E18); auction cut-off times; market impact; order-book and queue simulation (E19).

#### Knowability

A bar guarantees that the open was the first trade and the close the last, that the price touched the high and the low at least once, and that it stayed between them. It never says whether the high or the low came first, how many times any price in between was crossed, or where the price was at any moment.

**Definition.** A trade's result is *knowable* from a bar when it comes out the same for every price path that fits the bar. If two fitting paths give different results, it is *unknowable* at this resolution.

**Three rules** give everything a bar says about order:
- **A. Reached.** A price level was reached if and only if it lies between the low and the high.
- **B. Same side.** Levels on the same side of the open are first reached in order of distance: nearer first.
- **C. The close.** Once the price is at some level, it still has to travel to the close, so every level between that one and the close is crossed afterwards.

Anything not implied by A, B and C is unknowable inside one bar.

**Example.** Open 100. A buy limit at 98 is placed before the bar, so it is active from the open; once it fills, a stop at 96 and a target at 102 are attached, and filling one cancels the other.

| Bar (low, high, close) | Result | Knowable? | Why |
|---|---|---|---|
| 99, 101, 100 | no entry | yes | 98 never reached (A) |
| 97, 101, 99 | bought at 98, still held | yes | neither 96 nor 102 reached (A) |
| 95, 101, 97 | bought at 98, stopped at 96 | yes | 98 and 96 are both below the open, so 98 came first (B); 102 never reached |
| 97, 104, 103 | bought at 98, sold at 102 | yes | after 98 the price still had to reach 103, crossing 102 (C) |
| 97, 103, 100 | bought at 98; target unknown | no | the high may have come before the entry |
| 95, 103, 100 | bought at 98; stop or target | no | the stop is certain after the entry (B), but the target may come first |

Whether a single order filled is always knowable (A). Results become unknowable only when one event must be ordered against another (an exit against its entry, a stop against a target, a trailing level against a dip), both land in the same bar, and A to C do not order them.

**Finer data.** Each finer bar follows the same rules, and events in different bars are ordered by the bars. With every trade in sequence (ticks), the order of events is always known. One thing stays unknown even then: whether a limit order resting exactly at the low or high was filled, which depends on the orders waiting ahead of it. Only order-book data shows that.

**Knowability therefore depends on** the order structure (one order, or orders that depend on each other), the geometry (same side of the open or not; where the close ended), and the resolution compared with the distance between the order levels. SPY's daily range is often around 1%: a 1% stop with a 1% target on daily bars is often unknowable, a 5% stop with a 10% target rarely.

| Order | Knowable from one bar | Unknowable when | Resolved by |
|---|---|---|---|
| Market order at a point | always | never | |
| Limit or stop alone, active from the open | whether it filled (A) | the exact price right after a stop fires in a fast move | the slippage setting, or ticks |
| Limit resting exactly at the low or high | never | always: it depends on orders ahead of it | order-book data; otherwise penetration and fill probability |
| Several unrelated orders | each on its own (A) | when they compete for the same cash | finer data |
| Stop-limit | by the same rules; if it fires at the open, everything after the open counts | never, assuming no jumps inside the bar | |
| Trailing stop moving inside the bar | never | always | finer data |
| Bracket | when only one level is reached | both reached in the same bar | finer data |
| Order attached to another's fill | when B or C puts it after the fill | otherwise | finer data |
| Order placed between points | only from the next point (C) | anything depending on that bar's high or low | finer data |

**Resolving unknowable cases.** A run needs one result, settled bar by bar with nothing from after the bar, in this order:
1. the broker's finer data for that bar, when available;
2. otherwise a switchable rule: **cautious** (the default: the branch with the lower result at the bar's close), **optimistic** (the higher), or a probability (for example "the high probably came first when the open was nearer to it", calibrated on periods with finer data, E20);
3. skipping the trade is available but never the default: skipped bars are the volatile ones, so skipping biases results toward calm markets.

**Worst case and best case** are the true limits of a whole run: its lowest and highest final equity over every combination of outcomes the unknowable bars allow. The bar-by-bar rules cannot give these limits, because a branch with the lower result at one close, such as still holding against having sold, can end higher.
- A companion run finds them by branching at each unknowable bar and merging branches that reach the same positions, open orders and strategy memory, keeping the lowest and highest equity of each. With fixed sizes on one instrument, few branches stay alive at once, so this is cheap and exact.
- Each limit is replayed as an ordinary run, so it has full results. Its other metrics, such as the Sharpe ratio, are those of that run, not that metric's own extremes.
- Branches may not merge, for example when sizing depends on equity, or across many instruments. Above a set number of live branches, only the lowest and highest of each set of positions are kept, and the result is marked approximate.
- The limits use later prices to pick each outcome, so they are measurements and never inputs. The run itself, walk-forward choosing and the look-ahead tests use the bar-by-bar rule.

**Every backtest reports** how many trades hit an unknowable case, and its worst and best case. A small gap means the result is meaningful at this resolution; a large one means the strategy needs finer data.

**Cautions for results with unknowable cases.** The data cannot say what happened on these bars, so keep in mind, while building and while reading results:
- any single result for such a bar is a guess, the cautious and optimistic ones included;
- statistics over the possible paths (averages, spreads, sampled histories) assume odds for each order. Equal odds are wrong, because the real order depends on the bar's shape: in a simulation at 50/50, the real result fell inside the middle 90% of sampled results in at most 25 of 60 runs;
- worst and best case are true limits, but say nothing about how likely they are;
- cases pile up on the most volatile days, so the doubt sits in crashes, where results matter most. In a simulation of 20 years of SPY-like prices, 74 to 100% of the cases for brackets of 1% and 2% or wider fell on the 10% most volatile days;
- skipping these trades tilts results toward calm markets;
- walk-forward choosing inherits the guess: the cautious rule marks down settings that hit many cases;
- a cutoff on the number of cases is arbitrary: one case in a crash can matter more than many in calm markets.

In the same simulation, 5-minute bars settled almost every case, and splitting a run at every case cost about one run when the branches could merge, but doubled with every case when they could not.

#### Costs

| Part | Applies to | Notes |
|---|---|---|
| Fee per order, with a minimum | every order | the minimum is what makes small accounts expensive |
| Percentage fee | every order | |
| Half-spread | orders that trade at the market: market orders, triggered stops | not limit orders, which risk not filling instead |
| Slippage | one number per order type; larger for stops | optionally scaled with recent volatility: spreads widen in stress |
| Borrow fees, financing | shorts and leverage | off by default, like shorting and leverage |
| Cash interest | cash | at the T-bill rate |

Gaps are handled by the fill rules, not by costs: a stop at 95 filled at an 80 open is the fill rule at work. Slippage that grows with order size, market impact and volume limits are not modelled; they do not matter at retail size. Defaults per asset class live in configs (D73).

#### Accounting

- Cash and positions, negative when shorting is on. Whole shares by default; fractional shares as a profile setting.
- Dividends on the ex-date; splits.
- Delistings: the last price, or a conservative delisting return when it is unknown (Shumway 1997).
- Cash interest; margin and leverage limits.
- A hook for other currencies.

#### The engine loop

The engine runs event-driven over one merged clock, processing all instruments at once within each event:

```text
clock = union of: every strategy's decision times, execution points of traded instruments,
                  corporate-action dates, interest accrual times, information arrivals a strategy subscribes to
for each time t on the clock:
    apply corporate actions effective at t, to positions and open orders
    if t is an open:  fill market orders due now; fill resting orders the open has gapped through
    if t is a close:  fill market orders due now; settle resting orders over the bar ending now (knowability rules)
    accrue interest, fees and financing
    for each strategy whose schedule includes t:
        ctx    = Context(as_of = t)                      # information, portfolio and fills known by t
        intent = strategy.decide(ctx)
        orders = strategy.execution_policy(intent, ctx)   # the same Context the decision saw
        queue orders: active from the first execution point after t, plus latency
        record lineage
```

For a daily strategy this is a simple daily loop, and a 25-year daily run over a few hundred instruments takes under a second (§8.7).

**Screening mode.** For target-weight strategies with no exits that depend on the price path, a fast vectorised path computes returns directly from the weights; it is used for large sweeps. A parity test keeps it identical to the full engine on every reference strategy.

**Forecast-only strategies** skip the broker; their predictions are scored against the outcomes, once known, under the same time rules.

**Run results:** equity curve, returns, positions, orders, fills and trades; a cost breakdown and exposures; the log of unknowable cases; the lineage log; diagnostics.

### 7.7 Backtests, sweeps and the backtest store

**A backtest spec** holds everything needed to rerun the backtest and to compare it with any other:
- the strategy, its version and its parameter values;
- the data sources and datasets;
- the universe and the test period;
- capital and base currency;
- the broker profile and every setting: costs, slippage, latency, penetration, fill probability, the rule for unknowable cases, whole or fractional shares;
- the training schedule and windows of any model;
- when settings were chosen walk-forward: the rule, the training window and the re-choice frequency;
- the seed;
- the code version: the commit, plus any uncommitted changes, recorded rather than refused;
- any AI outputs the run used, for exact replay.

**A run** is a pure function of its spec and the data it reads, so rerunning gives identical results on the same machine while that data is unchanged. Each run records when it ran and what it read; a run that read data edited after it ran is flagged (§8.4.2). Across machines, results may differ in the last digits; golden tests compare those with a stated tolerance. Its id is a hash of the spec, which makes runs cacheable and parallel.

**The backtester** takes a set of specs or sweeps, runs each, computes the metrics, compares the results with each other and, optionally, with backtests already in the store, and saves everything.

**Sweeps.** A short declaration of ranges and combinations over any strategy parameter or environment setting, test period and capital included (example in §3). A sweep expands into runs, shows its size and estimated compute before running, and lines the results up side by side. By default a sweep reports the walk-forward result of choosing among its settings, beside the whole range (§7.8). Search methods other than a full grid (random, Sobol, Bayesian, successive halving, evolutionary) are optional plugins. Selection rules (best, plateau centre, robust median, parameter ensemble) are plugins too; walk-forward choosing uses one of them (D72).

**Choosing is walk-forward by default.** No result uses information from its own future:
- **in the data:** nothing is used before it was known. Ensured by `known_at`, the time rule and the look-ahead tests (§6, §7.2, §7.9);
- **in the system's choices:** whenever DOKIMOS chooses settings for you, it uses only the past. Ensured by walk-forward choosing.

**How it works.**
- Whenever DOKIMOS chooses for you (settings from a sweep, a model (§7.4), a variant), it chooses from the past only.
- At each re-choice date, a declared rule picks using the training window before it, and the choice trades until the next re-choice date.
- The result is one real run in which the settings switch at each re-choice date, not a splice of separate runs, so a trade open at a switch is handled properly.
- A backtest whose settings are fixed in advance chooses nothing and needs no walk-forward.
- Environment settings are never chosen: the market imposes them.

**A sweep therefore reports:**
- the walk-forward result: what choosing by the rule would have earned on data it had not seen;
- the settings chosen over time;
- the range view: every setting declared before the sweep, over the whole period, showing how the range does as a whole and which settings do best overall and under which conditions (§7.8).

Until the training window is full, it grows from the start of the data (an expanding window), from the moment it holds a minimum (6 months by default; fewer gives a ranking that is mostly noise); once full, it rolls. So the walk-forward record starts after the minimum, not after a full window. The re-choice frequency can be anything down to every bar: yearly, monthly, weekly and daily are all ordinary values, and sweeping it shows whether choosing more often helps. The rule, the training window, its minimum and the re-choice frequency have defaults (D72) and can be varied like any other setting. Every walk-forward result states the ones it used.

**Environment settings** are swept like strategy parameters: fees, spreads, slippage per order type, latency, penetration, fill probability, the rule for unknowable cases, data delays, capital, test period. Results show as curves with break-even points ("the edge disappears above 13 bps of slippage"). Results are shown per environment setting by default, as curves across settings and as range metrics within each setting; pooling across settings is available on request.

**Periods.** The test period is a spec field like any other: any period, any number of periods, any instruments or markets. Nothing is sealed. If you ever want a clean final test, two ways need no lock: keep a period aside by choice, or run the strategy on new data as it arrives (forward tracking, E1).

**The backtest store** keeps every run with its spec, results and metrics, and is queryable: all runs of a strategy, all runs sharing an environment, all runs of a sweep. Nothing is deleted, so the full record of what was tried is always there. Detailed logs are regenerated on demand by rerunning, which gives the same results while the data is unchanged (see **A run**, above). The store is the analysis database, with bulky parts in Parquet files (§8.4.3).

### 7.8 Comparisons, metrics and the viewer

**Comparability.** Two backtests are compared on whatever differs between their specs: if they differ only in slippage, the comparison is about slippage. The comparison lists every field that differs, and when several differ it says the comparison mixes their effects. Paired statistics, such as a difference in Sharpe ratio with its band, use the period the backtests share. This is the default definition; it can be changed later.

**Comparisons supported:**
- the same strategy in different environments: broker settings, capital, data, test period;
- variations of one strategy: parameter values, variants, execution policies;
- different strategies in the same environment;
- any two backtests;
- aggregates of backtests that share an environment, for example the average over strategies in one scenario;
- sweeps.

**Range metrics**, across a sweep's settings within each environment setting: the median, the worst 10%, the share of the range beating the benchmark, and smoothness (how much results change between neighbouring values; sharp peaks are fragile). They summarise the range view (§7.7), which also shows which settings do best overall and under which conditions: by regime, by period and by environment setting. They compare across strategies like any other metric.

**Uncertainty bands** on every metric and every difference between backtests, from a stationary block bootstrap. For scale: with 20 years of daily data a Sharpe ratio is known to about ±0.2 (one standard error); two strategies whose returns correlate around 0.7 need Sharpe ratios roughly 0.35 apart before the data separates them; a strategy that trades a few times a year has per-trade statistics resting on a few dozen trades.

**Baselines**, shown beside every strategy as information:
- its benchmark;
- the benchmark scaled to the strategy's volatility (risk-matched);
- the naive version of the same idea: the simplest form of the mechanism, for example one moving-average crossover for a trend system, equal weights for an optimiser, a linear model for a neural network;
- cash.

**Metrics.**

| Group | Metrics |
|---|---|
| Return | total return, CAGR, annual and monthly returns, excess over cash, excess over the benchmark |
| Risk | volatility, downside deviation, maximum drawdown, drawdown duration, time under water, historical VaR and CVaR, skewness, kurtosis, worst day, month and year |
| Risk-adjusted | Sharpe, Sortino, Calmar, Omega, information ratio |
| Trades | count, hit rate, average win and loss, payoff ratio, profit factor, expectancy, holding-period distribution, maximum adverse and favourable excursion |
| Activity | exposure, gross and net leverage, turnover, cost drag, cost breakdown by part |
| Execution | fill rate of limit orders, slippage paid, unknowable cases and the worst-to-best gap |
| Against the benchmark | alpha, beta, correlation, up and down capture, tracking error |
| Between backtests | return correlation; differences with their bands |
| Investor experience | outcome by start date; rolling 1, 3 and 5-year returns; time to recover from the worst drawdown |
| Monte Carlo | distributions of CAGR, Sharpe, maximum drawdown and longest drawdown from a stationary bootstrap of daily P&L; fan charts |
| Forecasts | out-of-sample R², information coefficient and rank IC, hit rate of the sign, calibration (Mincer and Zarnowitz) |
| Ranges | the range metrics above |
| Factors (later) | loadings and alpha against the Fama-French five factors plus momentum |

**Custom metrics** are registered once and computed for every backtest, old ones included: from stored results where they suffice, otherwise by rerunning from the spec. Statistical tests of any kind can be added the same way, as metrics.

**Regimes.** Labels drawn with hindsight slice results in reports and the viewer: bull and bear markets by the 20% rule, the benchmark above or below its 200-day average, volatility terciles, monetary policy, recessions, inflation above or below 3%, and named episodes (the dot-com bust, the 2008 crisis, the 2011 euro crisis, China and oil in 2015-16, late 2018, the 2020 crash, the 2022 stock and bond bear, and the recovery after each). Labels computed only from past data can also be strategy inputs ("only trade when SPY is above its 200-day average").

**The viewer** reads the stores and presents results, comparisons, graphs and aggregates; it never writes. You choose what to show alongside a backtest: other backtests, aggregates, baselines, regime slices. Sweeps show their walk-forward result and their whole range by default. The first version produces reports, summary cards and notebooks (§3, §7.11); an interactive viewer follows as part of the GUI (E15). The recording it needs is fixed now (§8.4.5); its technology is chosen when it is built (§8.4.4).

### 7.9 Validation: automatic checks

The checks protect results from code and data errors. They run on their own and report what they find; they never restrict what you run. A failed check is shown on the run with its reason, and you decide.

| Check | What it does | Runs |
|---|---|---|
| Time rule | asserts `fill time > decision time ≥ known_at` on every fill | every run; never relaxed |
| Look-ahead test | for every component (features, outcomes, learners and building blocks), strategy and walk-forward choice: values or decisions at or before sampled cut-offs (20 by default, including the start and the end) must not change when information known after the cut-off is removed, or replaced by shuffled or synthetic data. Expensive components are tested on a sample of subjects and dates | when a part is registered or changed |
| Data path | detects reads that bypass the information layer and flags the run | every run |
| Accounting | cash plus positions equals equity; value changes only through prices, income and costs | every run, and as property tests |
| Broker contracts | each order type and profile against hand-computed golden scenarios, including the knowability table | when the broker changes |
| Unknowable cases | counted and logged, with worst and best case | every run |
| Data quality | the ingest checks (§7.3) | on ingest |
| Pre-run checks | generated tests, a dry run on synthetic data, the declared data exists over the requested periods | before a strategy's first run, and after changes |
| Self-tests | the suite below | run by hand: a quick subset while writing code, all of it before a stage is called done |

**Self-tests** prove the platform itself:

| Self-test | Pass |
|---|---|
| Oracle: a strategy that trades on the next day's return | blocked by the information layer; a version disguised inside a feature is caught by the look-ahead test |
| Planted look-ahead bugs: negative shift; centred window; full-sample z-score and min-max scaling; weekly bars labelled at the start of the week; a close signal filled at the same close; a price filter on back-adjusted prices; fundamentals dated at period end; restated values used as first reported; today's index members filled back into history; today's tickers and sectors applied to the past; Form 4 dated at the trade; congressional trades dated at the trade; news stamped before it arrived; an outcome read before its horizon ended; a scaler fitted on the full sample inside a model | each caught by a named check |
| Knowability bounds: synthetic tick paths aggregated into bars | the true final equity of every run lies between its worst and best case, and equals both when no case was unknowable |
| Drill-down: the same strategy with the broker on bars and on the underlying ticks | identical results wherever the bars are knowable |
| Benchmark: buy-and-hold SPY | reproduces the published total return within tolerance |
| Replication: time-series momentum across asset-class ETFs (Moskowitz, Ooi and Pedersen 2012), over an overlapping period | positive and of the published order of magnitude |
| Engine cross-check against an independent engine (E11) | agreement on the reference strategies |

**Software tests** alongside: unit tests for every module; property-based tests for accounting, the as-of layer (every kind of data, every way of reading it) and order handling; contract tests generated from the plugin registry, so a plugin is tested the moment it is registered; golden tests that pin the reference strategies' results to exact numbers on your machine (within the stated tolerance elsewhere, §7.7), where any change must be explained in the commit; a performance budget on the reference run.

### 7.10 Strategies that run and create strategies (future)

The direction: strategies that use other strategies, to any depth; strategies that create, run and tweak new strategies during a run; and an AI overseeing a run, researching, developing and choosing which strategies to use. Built later (E13, E17). These requirements shape the design now:

1. **A strategy can hold other strategies.** It splits its capital among them as sub-accounts, by fixed weights or by a learn section (§7.4); all their orders go through the one broker; it reads each one's results so far as information known at that time.
2. **Strategies can be created during a run**, from specs. Each creation is recorded: what, when, and by whom.
3. **Research inside the run.** The engine can be called from inside a strategy, limited to information known before the run's current time: an inner backtest is a backtest with a cutoff. It is offered to the strategy through its Context, so the strategy layer never imports the engine above it.
4. **One way in to data.** Generated code reads data only through the information layer, and runs isolated from the rest of the system.
5. **Replay versus rerun.** An AI can answer differently on different calls. All its outputs are recorded, so a backtest can be replayed exactly; a rerun with fresh calls is a new experiment.
6. **Cost.** An overseer acts on a coarser schedule than the strategies it manages, for example weekly.
7. **The AI's own knowledge.** An AI working on past periods knows how they turned out, up to its training cutoff. Nothing is hidden from it (no masked dates or names): that was judged pointless. It is a known limitation of such runs (§13).

### 7.11 Interface

**Claude Code.** `CLAUDE.md` at the project root holds the standing rules. A project skill, `/test-idea`, runs the loop from idea to strategy to runs.

**Claude's working rules:**
1. Implement the note literally. Turn every ambiguity into a parameter or variant with a default and a range; ask only when that is not possible. Store the note with the strategy.
2. Record where every parameter value came from.
3. Build from existing components; add missing capabilities as plugins with their tests; never edit the core to make a strategy work.
4. Read data only through the information layer.
5. Record every run in the backtest store.
6. Report results plainly, with the baselines, uncertainty bands and unknowable-case counts.

**CLI.** Every command can answer in JSON (`--json`), so Claude reads results reliably (§8.5):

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
| `dokimos schema` | writes the JSON Schemas of the definitions, for editors and Claude (§8.4.1) |

**Exploration interface**, a plain Python API for notebooks; the project's own notebooks are marimo files (§8.4.4):

```python
import dokimos as dk
run = dk.run("S-0004", params={"entry_rule": "down_closes"}, broker={"slippage_bps.market": 5})
run.report()
sweep = dk.sweep("S-0004", vary={"capital": [5000, 25000, 100000]})
dk.compare(run, *sweep.runs)
```

**Reports.** Markdown with PNG charts, written into the strategy's folder, so they read natively in Obsidian and diff in git (§8.4.4). They contain:
- equity and drawdown against the baselines;
- the walk-forward record, with the settings chosen over time;
- Monte Carlo fan charts and drawdown distributions;
- rolling metrics and a monthly returns heatmap;
- regime slices and outcomes by start date;
- parameter surfaces and range metrics;
- environment curves with break-even points;
- unknowable-case counts with worst and best results;
- uncertainty bands;
- data limitations: reliability flags, licences, parameter origins.

**The GUI**, built later (E15): a library, a launcher, a live monitor, a results explorer, and a single-run deep dive with replay, each with its visuals, over the analysis database and the recordings (§8.4.4, §8.4.5).

### 7.12 Extension points

| To add | You write | Gets automatically |
|---|---|---|
| a data source | a source adapter | schema validation, quality checks, the edit log |
| a dataset, or a new kind of data | a declaration, plus a schema if the shape is new | as-of access through the Context; checks against the domain's traps |
| a subject mapping | a states dataset | resolution as of the date |
| a feature | a feature | look-ahead test, caching, lineage, use in formulas |
| an outcome | an outcome | known only at its horizon's end; usable for learning |
| a learner: a model, an adaptive rule, an allocation | a learner | walk-forward learning on a declared schedule, from outcomes or the strategy's own experience |
| a pretrained model | a wrapper, with its training cutoff if known | caching, look-ahead test |
| a grouping (sector, market aggregate) | a feature or a states dataset | use in cross-sectional operators and filters |
| a buy or sell trigger, sizer, filter or overlay | a component | look-ahead and determinism tests, use in specs |
| an execution policy | a component | use in specs; its parameters sweepable or learnable |
| a strategy | a formula: a YAML or JSON spec, plus any new component it needs | pre-run checks, runs and sweeps |
| a way of combining strategies | a combinator | as for strategies |
| an order type, fill rule, fill-probability model or cost part | a broker plugin | contract and accounting tests |
| a broker profile | a config | use in any spec; every setting sweepable |
| a rule for unknowable cases | a resolver | use in any spec; reported like the built-in rules |
| a search method or selection rule | a class | use in any sweep |
| a metric or statistical test | a function of run results | a row in every report; computed for old backtests too |
| a regime definition | a labeller | a slice in reports and the viewer |
| a report section or view | a renderer | available in every report and the viewer |
| an asset class | instrument fields, a calendar, broker defaults | everything above |

Building blocks (triggers, sizers, filters, overlays, execution policies, combinators), broker plugins, resolvers and any other new decision logic are written in Rust and registered with the core: a new file, never an edit to the core. Data sources, features, outcomes, learners, metrics, regimes and report sections are written in Python. Plugins are discovered from the package, and later from separate plugin packages.

### 7.13 How anything fits

| Idea | Data | Strategy shape | Notes | Available from |
|---|---|---|---|---|
| Two-day RSI mean reversion on SPY | bars | composition | | first version |
| Sector momentum rotation | bars, sector groupings | composition, top-k | sector-based: sectors are data | first version |
| Trend with a yield-curve filter | bars, macro | composition with a data condition | | first version |
| Asset rotation on inflation surprises | macro with revisions, release events | event-driven | the all-revisions view gives the surprise | first version |
| Annual rebalancing across asset classes | bars | composition, yearly schedule | year-long: a minimal broker profile; few trades, wide bands | first version |
| Cross-asset machine-learning ranker | bars, macro | model-driven, with a learn section | walk-forward training | first version |
| Pairs trading | bars | a new component for the pairs logic, multi-leg orders, shorting on | | first version |
| Turn-of-month effect | bars, calendar | composition, calendar trigger | | first version |
| Crash hedge | bars | composition, or a new component | judged on the metrics you choose, such as drawdown in stress periods | first version |
| Reinforcement-learning trader | bars, any features | a learn section whose learner is the policy, learning from the strategy's own fills; the engine is its environment | walk-forward training | first version; scaled in E7 |
| Bracket-order swing trading | bars, finer bars when available | composition with a bracket execution policy | unknowable cases reported; drill-down with finer data | first version; finer data in E9 |
| Value and quality from balance sheets | facts as filed, bars | model or composition, cross-sectional | point-in-time universe | E2, E3 |
| Post-earnings drift | earnings events, facts | event-driven | | E2, E3 |
| Following insider buying | Form 4 events at filing time | event-driven | | E2, E4 |
| Following congressional trades | disclosure events at disclosure date | event-driven | sweep the data delay | E2, E4 |
| News attention and tone | documents, pretrained model, derived values | model-driven, possibly intraday | the model's knowledge of history is a known limitation | E5 |
| A language model reading annual reports | documents, pretrained model | model-driven | as above | E5 |
| Intraday opening-range breakout | minute bars | composition | execution points every minute | first version |
| Crypto funding-rate carry | crypto bars, funding events | composition | calendar open around the clock | E8 |
| Portfolio of strategies | strategy results | meta, sub-accounts | | E13 |
| An AI overseer creating and choosing strategies | anything | meta, strategies created during the run | §7.10 | E17 |

What does not fit yet: ideas that depend on queue position in the order book, such as market making, latency arbitrage and other high-frequency strategies. They need tick and order-book data and a queue model, possible as broker plugins (E19) but not planned.

### 7.14 Room left for later

| Future need | What it asks of the build now |
|---|---|
| Any kind of data | the one information model; six storage shapes; declarations; one Context over all of them |
| Delayed, irregular and revised information | `known_at` on every record; append-only revisions; the two views |
| Many asset classes | instruments carrying asset class, currency, calendar, multiplier and tick size; broker defaults per asset class |
| Any bar interval, and markets open around the clock | the interval design (§7.2); per-venue calendars; a clock of timestamps rather than trading days |
| A broker on finer data than the strategy | execution points from the broker's data; the drill-down path; the strategy blind to the broker's data |
| Text and language models | the documents kind; pretrained models as features |
| Shorting, leverage and financing | negative positions, borrow fees, margin and financing in the accounts; off by default |
| Fitted models and retraining | the learn section; learning scheduled by the engine through the as-of filter |
| Forward tracking, and brokers later | strategies that do not know whether they are in a backtest; data and execution as interfaces |
| Strategies holding and creating strategies | sub-accounts; intents that combine; the engine callable with a cutoff; creations and AI outputs recorded (§7.10) |
| Scale: thousands of instruments, intraday history, large sweeps | pure runs; one copy of each dataset with an edit log; chunked computation certified by the look-ahead test |
| Volume limits, market impact, the order book | fill and cost models as interfaces; the size cap as a broker setting, off |
| Investors in other currencies | a currency on every instrument; a base currency for the portfolio; FX conversion as a hook |

### 7.15 Package layout

Confirmed in Phase 3.

```text
dokimos/                                  project root and git repository: one folder on your PC
  PLAN.md  README.md  CLAUDE.md
  .claude/skills/test-idea/SKILL.md       the idea-to-strategy-to-runs loop
  strategy/  research/  archive/  development/
  research/prototype/                     the Python prototype (stage 1): the reference during the port, then removed
  research/strategies/S-0004-spy-mean-reversion/
    note.md  spec.yaml (its formula)  components/ (any new component it introduced, until settled)  reports/
  research/sweeps/                        sweep definitions
  research/notebooks/                     marimo notebooks (.py files)
  archive/infrastructure/                 setup, not the product
    requirements.txt                      every library with its exact version
    .venv/                                git-ignored: the one Python environment for the whole project, installed with pip
    .env                                  git-ignored: API keys, read by every script that needs one
    .env.example                          the key names only, no values
    pyproject.toml  Cargo.toml  Cargo.lock  the build: maturin, run here, builds development/dokimos/ and development/rust/ into .venv
    rust-toolchain.toml                   the pinned Rust version
    target/                               git-ignored: Rust's build output
  archive/docs/dokimos_explained.md       what DOKIMOS is and how and why it works, for readers outside the project
  archive/data/                           git-ignored: raw downloads, datasets (market data in market/<country>/), the edit log, caches
  archive/backtests/                      git-ignored: the analysis database and bulky run results
  development/                            the product only
    pipeline/        the data pipeline: raw downloads into the refined set (§7.3, D89, D99)
      shared/        used by every step:  table.py (what a table description is), market/ with bar_tables.py, corporate_action_tables.py and security_tables.py (the market tables, their column names, what makes a row wrong and which doubts a row can carry)
      collect/       extract (later)
      standardise/   transform:           raw_dataset.py (the base class every raw dataset declares itself on), market/ with one file per source
      identify/      transform:           market/securities.py (who the securities are and which ticker each had when, D100); still to write: the general lookup that puts the security on a row, and market/ticker_meanings.py (what a ticker means in each source)
      reconcile/     transform:           sources side by side, agreement, choosing, doubts; market/ with one file per table
      validate/      transform:           problems.py (counting problems in any table), market/ (checks across several tables, later)
      load/          load:                writing, fingerprints, legend
      datasets/      the recipes:         sp500.py, its sources, window, trust order and margins

    configs/         datasets/ universes/ brokers/ regimes/
    schemas/         JSON Schemas generated from the definition classes
    rust/            the core: engine, broker, point-in-time index, strategy runner, building blocks, screening, parallel runs, recording
    dokimos/         the Python package (its compiled core, _core*.pyd, is put here by the build and git-ignored)
      core/          time, calendars, subjects, hashing, config, registry, errors
      data/          sources/, kinds/, declarations, edit log, quality checks, symbology, universes
      information/   context, asof, alignment, over the core's index
      computation/   graph, cache, features/, outcomes/, learners/, pretrained/
      strategy/      spec loading; Python access to the core's strategies and building blocks
      broker/        profiles; Python access to the core's broker
      engine/        specs, training; Python access to the core's engine
      evaluation/    metrics/, baselines/, comparisons, ranges, bands, montecarlo/, regimes/
      stores/        strategy store, analysis database
      backtester/    sweeps, walk-forward choosing, parallel runs, companion runs
      checks/        lookahead, datapath, accounting, selftests/
      reporting/     summary card, reports, charts, viewer/
      explore.py     notebook interface
      cli.py
    tests/           unit/ property/ contracts/ golden/ selftests/ benchmarks/
```

**What each folder holds.** `research/` holds what is still being researched: parts whose design is not decided or not settled, such as the prototype, strategies, sweeps and notebooks. `development/` holds what is decided and only has to be implemented, and it is implemented there. A part moves from `research/` to `development/` once its design is settled.

**Only the product goes in `development/`, and only when it is needed (D86).** Its folders are as flat as the tools allow: the Python package directly in `development/dokimos/`, the core in `development/rust/`, the tests in `development/tests/`, apart from the product's code, which never imports them. The tests are run by hand while code is written; nothing runs them on commit. Setup that is not the product (the build files, the Rust version pin) lives in `archive/infrastructure/`. Nothing is created before it holds real code: no placeholder functions, no empty folders, no library installed before code uses it. The tree above is where each part goes once it exists. The earlier data download and build scripts (`development/code/scripts/`, with `development/code/configs/universes/`) predated this layout and are no longer in the project; the information layer replaces them (stage 2).

### 7.16 Answers to the Phase 2 questions

Numbered as in the design prompt.

| # | Question | Answer |
|---|---|---|
| 3 | How does a strategy declare which entities it needs, and at what granularity? | `requires()`: datasets and features with their resolutions, universe, schedule, and the minimum broker detail; market and sectors are data and groupings (§7.1) |
| 4 | Is the data broker its own entity? | No: data sources with their declared delays (§7.1, §7.3) |
| 5 | Hold as the default, or three independent conditions? | Hold as the default; decisions are targets or orders (§7.5) |
| 6 | Execution and broker: one entity or two? | Two: the strategy owns its execution policy; the broker is the environment (§7.5, §7.6) |
| 7 | What form does a stored strategy take, and where? | The note, the formula and any new components, parameters, lineage; a folder per strategy in the repository (§7.5, §7.15) |
| 8 | Are strategy families worth their complexity? | Only as lineage links (§7.5) |
| 9 | What makes two backtests comparable? | They compare on whatever differs between their specs (§7.8) |
| 10 | Which tech stack? | Phase 3: Python on a Rust core (§8) |
| 11 | How are parameters exposed and varied; is a variation the same strategy? | Typed parameters with defaults, ranges and origins, varied by sweeps; new values are the same strategy, new logic a new version (§7.5, §7.7) |

---

## 8. Technology (Phase 3)

Phase 3 chooses one stack for the whole architecture. It weighs how well the parts fit together, how easy they are for you and for the AI agents that write strategies and specs, performance, and short-term against long-term storage.

Three facts decided it:
- **Intraday data early.** You plan to get intraday data (bars of a minute or less) early. That is about 390 times more data points per instrument per day than daily bars.
- **Windows,** on an AMD (x64) PC.
- **Fundamentals first.** Foundations we know we will need are built right the first time, not reworked later. Features still wait until a strategy needs them (§10).

The build starts with a simple Python prototype (stage 1), for the overall picture. Then comes the real system, with its speed-critical core in Rust.

### 8.1 What decides the stack

**Which decisions are expensive to change later.** Care goes where change is expensive.

| Decision | Cost of changing later | Why |
|---|---|---|
| How data is stored on disk, and how edits are tracked | very high | downloaded data and every backtest record point at it |
| The language and design of the engine and broker | very high | every strategy, test and result depends on how they behave |
| How strategies are written | high | every strategy ever written uses it |
| How a backtest is identified and recorded | high | old records must stay readable and comparable |
| How the parts plug together | medium | |
| Notebooks, the GUI, report styling, the command line, statistics libraries | low | they sit at the edges and can be swapped one at a time |

**The work, with intraday data.** These are estimates; the prototype measures the real numbers on your PC.

| | Daily | Intraday |
|---|---|---|
| Example | 25 years, 300 ETFs, decide weekly | 10 years of one-minute bars, 50 instruments, decide every minute |
| Moments the engine processes | about 13,000 | about 2,000,000 |
| Decisions | about 1,300 | about 1,000,000 |
| Data in memory for one run | about 100 MB | about 2.5 GB |
| Data on disk for the universe | a few hundred MB | 5 to 10 GB for 300 ETFs over 15 years |

| Engine written in | Daily run | Intraday run | 1,000 intraday runs on 8 cores |
|---|---|---|---|
| Python (interpreted: flexible, slow in tight loops) | under 1 s | several minutes | most of a day |
| Rust (compiled to machine code before running: fast in tight loops) | a fraction of a second | seconds | well under an hour |

**Memory points the same way.** Backtests running in parallel as separate programs each hold their own copy of the data, and 8 × 2.5 GB is more than a 16 GB PC has. Threads inside one compiled program share a single copy.

So the engine and broker must be compiled, and data must be shared rather than copied. With intraday data coming early, we know we will have to build that, so it is built now.

### 8.2 Options considered

| Option | What it is | Verdict | Main reason |
|---|---|---|---|
| A. Python only, compiled pieces later | everything in Python; slow parts rewritten later | rejected | with intraday data early, the engine and broker would be rewritten within months |
| **B. Python on a Rust core** | the parts that loop millions of times in Rust; everything else in Python | **chosen** | intraday speed and shared data from the first version; Python's ecosystem for the rest |
| C. Python with Numba | loops compiled from a restricted subset of Python | rejected | an engine full of order types and plug-in parts fits Numba badly, and it is hard to debug |
| D. Build on NautilusTrader | an existing trading engine, with a Rust core and a Python interface | rejected | market data only; its bar fills assume an order inside the bar, and orders see the bar's own close, against v3's realism rules (§7.6); its interface is still changing |
| E. A C# core with Python | Microsoft's compiled language, as in LEAN | rejected | a clumsier link to Python; two runtimes instead of one program |
| F. A time-series database at the centre | kdb+, QuestDB or ClickHouse holding the data | rejected | a server to run; overkill at minute-bar scale |
| G. One compiled language for everything | Rust only, or Julia | rejected | statistics, machine learning and notebooks are far weaker outside Python |

### 8.3 The decision: Python on a Rust core

**Rust** is a compiled language known for speed and for rejecting many mistakes before a program runs.

**The rule for what goes where:** Rust for what runs millions of times and whose meaning is settled. Python for what talks to the outside world, uses Python's ecosystem, or changes often.

| In Rust (the core) | In Python |
|---|---|
| the engine: the clock and the loop | downloading and cleaning data |
| the broker: orders, fills, knowability, costs, accounting | features, computed over the whole history with Polars |
| the point-in-time index behind the Context | |
| strategies, written as specs or as Rust code (§7.5) | models (training and predictions) |
| building blocks and other additions (§7.12) | metrics, statistics, reports |
| screening mode | |
| many runs at once, as threads sharing one copy of the data | the command line, notebooks, later the GUI |
| the recording of each run (§8.4.5) | |

**How the two halves talk.**
- PyO3 lets Python call Rust as if it were Python; maturin builds the two together.
- Data passes as Apache Arrow tables, a standard in-memory layout that both sides read without copying.
- In short: Python prepares, Rust simulates, Python analyses.

**Strategies:**
- Strategies, written as formulas (YAML or JSON), run entirely in the core, and so do the components they name, new Rust components included.
- A new Rust component means a quick rebuild of the core, from seconds to about a minute.
- Models stay in Python, because their libraries (`scikit-learn`, later LightGBM and PyTorch) exist only there. The core asks Python to train them at their scheduled times, and their predictions reach strategies as data. Any model may read anything and learn whenever it declares; the system makes it fast where it can prove the results identical, by computing predictions ahead of the run or running exported models inside the core (§7.4).

**Parallel runs:**
- Runs go in parallel as threads sharing one copy of the data.
- Calls into Python for models run one at a time, since Python runs one thing at a time. The system batches them where the results cannot differ, across runs too; a model that must be asked at every decision is asked at every decision (§7.4).
- Each run's random numbers come from the sweep's seed and the run's id, so they do not depend on which thread ran it.
- A restarted sweep skips runs already in the store, because run ids are fingerprints of their specs (§7.7).

**Prototype, then port.**
- Stage 1 builds a simple Python version of the whole loop, for the overall picture.
- When the core is written in Rust, the prototype is the reference: the same inputs go to both, and the outputs must match.
- Once they do, the prototype is retired.

**Not used:** Numba; Rust makes it unnecessary.

### 8.4 What DOKIMOS keeps, and where

DOKIMOS holds four kinds of thing, with different needs:

| Kind | Examples | How many | What they need | Where they live |
|---|---|---|---|---|
| Definitions | strategies, sweeps, broker profiles, dataset descriptions | hundreds | checked before use; a history of changes; readable; comparable setting by setting | YAML or JSON files in git, checked by classes |
| Data | bars, macro series, later fundamentals and news | gigabytes | one copy, with edits tracked; fast reading of long periods | Parquet files and an edit log |
| Records | each run's settings, metrics, trades, equity curve, recording | thousands to millions | linking, grouping, pooling, merging; fast enough for visuals | the analysis database, with bulky parts in Parquet |
| Views | summary cards, reports, notebooks, later the GUI | | always current | computed from records; reports are saved snapshots |

#### 8.4.1 Definitions

**Classes are the backbone.** Every kind of definition is a class that says what a valid one contains: every field, its type, its allowed values and its default.
- They are `pydantic` classes, a Python library that checks data against such definitions (built in stage 4).
- Each class is exported as a JSON Schema, a standard machine-readable description of a valid file.

That one description serves:
- Python, to check a file before anything runs;
- the Rust core, to read it;
- your editor and Claude, to autocomplete and catch mistakes while writing;
- later, the GUI, to build its forms.

**Definitions are YAML or JSON files in git.** Both are plain-text formats for structured settings that people and programs can read (YAML examples in §3, §6.5 and §7.5). JSON is a subset of YAML 1.2, so one reader reads both.
- **History:** git records every change.
- **Writing:** Claude writes them reliably.
- **Reading:** you can read them.
- **Comparison:** being data, not code, two definitions can be compared setting by setting, which is how backtests are compared (§7.8).
- **Logic:** logic that no component expresses is written as a new component in Rust, and the formula names it (§7.5).
- **Index:** the analysis database keeps an index of every definition with its fingerprint (a short code identifying its exact content), so queries and the GUI can see them. The files remain the source.

**A strict YAML reader.** Python's usual YAML reader follows old rules that silently convert some words and numbers. DOKIMOS's reader applies YAML 1.2's rules, in which only `true` and `false` are booleans, and refuses duplicated settings.

| Written | The usual reader gives |
|---|---|
| `on: friday_close` (§7.5) | the key becomes `True` |
| `decide_at: 15:45` | the number 945 |
| `universe: [SPY, ON, NO]` | `[SPY, True, False]` |
| the same setting written twice | the first silently dropped |

**The strategy formula**, fixed here; §7.5 shows two:

| Key | Holds |
|---|---|
| `name` | the strategy's name; its number (`S-0004`) comes from its folder |
| `reads` | the extract: universe, bars and their resolutions, datasets, look-backs (`requires()`) |
| `schedule` | decision times |
| `features` | the transform: each feature a component with its parameters |
| `learn` | optional: the learner, its inputs, the outcome or own experience it learns from, how often, over what window |
| `decide` | the decision logic: triggers, sizing, templates, combinators, other strategies |
| `risk` | portfolio limits |
| `execution` | the execution policy |
| `variants`, `parameters`, `constraints` | structural choices; defaults, ranges and origins; rules between parameters |

**The sweep format**, fixed here; §3 shows one:

| Key | Holds |
|---|---|
| `sweep` | the sweep's name |
| `strategy` | the strategy |
| `vary` | settings with the values to try: the strategy's own, and environment settings such as slippage. DOKIMOS knows which are which |
| `ranges` | `declared`, to vary every other parameter over its declared range, or `defaults` |
| `fixed` | everything held constant: period, universe, capital, broker profile, the rule for unknowable cases |
| `choose` | how walk-forward choosing works: the rule, the training window and its minimum, how often to re-choose, down to every bar (defaults: D72); `none` draws only the range view |
| `search` | the search method (a full grid by default), budget, seed |
| `compare_with` | earlier backtests from the store to line up beside the results |

#### 8.4.2 Data

**Files.** Parquet is the standard compressed file format for large tables, readable by every data tool. Each dataset is a folder of Parquet files, kept as one copy, with no dataset versions (D61). Market data sits under `archive/data/market/<country>/` (D78):

```text
archive/data/market/us/
  bars_1min/month=2025-06.parquet     every security, sorted by security, then time
  bars_1day/year=2025.parquet
  securities.parquet                  which ticker each security traded under, and which company issued it
  corporate_actions.parquet           splits and dividends, with their dates and announcement dates
archive/data/edits.parquet            the edit log
```

- **Minute bars:** one file per month holds every security, sorted by security and then by time.
  - One security's bars sit together, so a backtest on a few securities reads small parts of each file.
  - A question across the whole market reads whole files from start to end.
  - A correction rewrites one month.
- **Daily bars:** one file per year.
- **Sources:** the source of each bar is a column, not a folder.
- **New data** goes into the file of its month or year.
- **A correction** (§6.2) rewrites the file that holds it. The new file is written beside the old one and swapped in in one step, so a half-written file never appears.
- **The edit log** gets one row per change: the dataset, the part changed, and when. How finely the part is named is open (O19).
- **File identifiers:** every dataset folder holds `file_identifiers.parquet`, one row per file: the dataset, the file, its rows and size, its fingerprint (SHA-256), and when and by which script it was built. The analysis database keeps a copy (§8.4.3).
- **Each backtest records** when it ran and what it read: one row per file read, with that file's fingerprint, in the analysis database's `data read` table, in the prototype too. Finding the runs that read data changed since is one query: their fingerprints against today's file identifiers. A backtest that read data edited after it ran is flagged; it no longer reruns exactly.
- **Re-ingesting** identical data changes nothing and logs nothing.

**Names.** Files and folders get meaningful names in the `key=value` form data tools use, such as `month=2024-06` or `year=2025`.
- That reads well, and it avoids the names Windows reserves (`PRN`, `CON`, `NUL` and others).
- A small rule escapes the characters Windows forbids in names (`/ \ : * ? " < > |`, as in some vendors' `BRK/B`).
- The same rule allows for Windows treating upper and lower case as the same.

**Inside the files.** Every record (§6.1) has:
- `subject`;
- `start`, `end` and `known_at`, as timestamps in UTC to the nanosecond;
- its value columns;
- `reliability`, a 64-bit field of named flags: stale, inconsistent, disagrees with a second source, not point-in-time, and others plugins may add.

This is the format of reliability (§6.3). The refined S&P 500 set stores it as plain readable columns instead, `source` and `doubts`, with a legend (D97).

**Raw downloads are kept as received**, compressed, under `archive/data/raw/<source>/<date>/`, before they are cleaned.
- A cleaning step can then be fixed and rerun without downloading again.
- History a vendor later changes or withdraws is not lost.

**Reading.** Python reads the files a run needs with Polars, sorted explicitly by key and `known_at`, and hands them to the core as Arrow tables. The core builds the point-in-time index from them.

#### 8.4.3 Records

**The analysis database.** Records live in a DuckDB file. DuckDB is a database engine that runs inside the program, with no server, and answers SQL, a standard language for asking questions of tables. Bulky parts sit in Parquet files beside it. Strategies never query it (§7.3); it serves analysis and the GUI.

| Table | Holds |
|---|---|
| definitions | every definition's fingerprint, kind and file |
| data edits | a copy of the edit log (§8.4.2), so flagging runs is one query |
| file identifiers | a copy of every dataset's `file_identifiers.parquet` (§8.4.2) |
| data read | one row per file a run read: the run, the dataset, the file and its fingerprint |
| sweeps | each sweep, its definition, when it ran |
| runs | one row per run: its id; links to its strategy, broker profile and the data it read; when it ran; its code version and seed; every setting as a column; its worst- and best-case results |
| metrics | every metric of every run |
| equity curves, trades, recordings | per run, in Parquet files |

**What each run keeps:**
- **Always:** its settings, metrics, a daily equity curve and its trades.
- **On demand:** the full moment-by-moment recording, made by rerunning that run with recording on.

Runs rerun exactly while their data is unchanged (§7.7), so detail is one fast rerun away, and storage stays small even with millions of runs.

**Linking, grouping, pooling and merging are queries.** Every setting is a column and every run links to exactly what it used. So grouping by slippage, pooling across strategies, or comparing two sweeps is one query each. A filter in the GUI becomes a query.

**Where it lives.** The database and its Parquet files are not in git. They are outputs, rebuilt from definitions, data and code if ever needed.

#### 8.4.4 Views

**Summary cards** are plain text, written by one function for chat and for the top of each report.

**Reports** are Markdown with PNG charts made by `matplotlib`, written into the strategy's folder, so they read in Obsidian and diff in git. PNG because Obsidian shows images reliably, and its plugins for live charts are no longer maintained.

**Notebooks** are marimo files: plain Python files that always show what running them top to bottom would show. Jupyter can show results of cells that no longer exist. The exploration API also works in Jupyter.

**The GUI** is built later (E15). It would contain:
- a library of strategies, sweeps and datasets;
- a launcher, with forms built from the JSON Schemas;
- a live monitor;
- a results explorer;
- a single-run deep dive;
- a replay screen.

Its technology is chosen when it is built. The options:
- a Python dashboard framework (Streamlit, Panel, marimo): quickest, least custom;
- a local web app with a TypeScript front end, running in your browser;
- the same web front end packaged as a Windows app with Tauri, whose Rust back end can call the core directly. This is the early lean;
- a native toolkit (Qt, or egui).

**The visuals.** Each shows something the reports (§7.11) do not, and beats the simpler chart that could replace it. Rank is its value across all screens, best first; an addition to a visual shares its rank. Within E15, visuals are built in rank order, each when a strategy needs it (§10), and any part that uses noise runs waits for E22. Each is a view, added like any other (§7.12). What they show is information, never a verdict (D1).

On every screen:
- **Colour.** Amber for loss and cyan for gain, on near-black. One perceptually even colour map, such as `viridis` or `magma`, for scales that run one way.
- **Focus.** One lit element over faint context: everything stays dim except what is being asked about.
- **Crowds.** Crowded regions are drawn as colour and thin regions as single dots, so outliers stay visible at large run counts.
- **Environment.** Visuals of a range stay within one environment setting, with a switch between settings; pooling is on request (D54).
- **Regimes.** Named episodes (§7.8) sit as faint bands behind every time chart, so a drawdown reads against what the market was doing.
- **Trace stamp.** Every chart carries its run or sweep id, period, broker, rule, datasets read and what its numbers include, in small print, so it can be traced to its record.
- **Tiles.** A large number beside its tiny bootstrap distribution, with baselines as ticks and a one-line meaning below (principle 13), so the number cannot be read apart from its uncertainty. A planned figure sits under a realised one where both exist, such as payoff 1:2.00 planned and 1:1.82 achieved (illustrative), which shows what execution costs a bracket.
- **Links.** Selecting part of a chart lists those settings in a table underneath, as one query (§8.4.3). A cell in a coverage timeline or stripes chart opens the layered trade chart for that period.
- **Switches.** Charts recolour by outcome, variant or regime, and redraw without costs.
- **Sums.** Every breakdown prints its sum beside it, so nothing goes missing unnoticed.

**Library: strategies.** The strategy ledger as a list on the left, the chosen strategy's detail on the right, headed by its annotated note (see Launcher). The idea map (see Results explorer) also draws the whole store here: "a map of how ideas behave" (§1), drawn literally.

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 15 | Strategy ledger | One row per strategy in a fixed layout: the idea in a few words; range median Sharpe and the share beating the risk-matched benchmark; a strip of regime episodes, coloured by return against the benchmark; a strip of the stress tests; a small stacked bar of cost drag by part; the noise percentile and effective bets; a mark for any failed check | The research success criterion (§2) on one page. Reading down a regime column shows which ideas fail together; reading across shows one idea's whole character | The metrics tables and the stress set. Every row uses the same period and environment, stated in the header. Regime cells a strategy never lived through stay blank. Every cell in a strip has one fixed meaning. Below about ten strategies, a plain table of numbers is enough |
| 15 | Base-rate row | Counts above the ledger: ideas tried, ideas beating the risk-matched benchmark out of sample, and ideas that still do at 10 bps of slippage, each beside the same count for the strategies' noise runs | Roughly how many would pass by chance | Noise runs. A description read afterwards, not a sieve: nothing is blocked (D1) |
| 15 | Yearly league table | Years across, strategies ranked within each year, one colour per strategy, with the benchmark and cash included | Whether any idea stays near the top, or leadership rotates | Yearly returns, from the stored equity curves |
| 16 | Assumption matrix | Strategies down, fixed stress tests across. Each cell is the change in Sharpe from the default; cells inside the uncertainty band are muted. For one strategy, the rows can be metrics instead | Which assumption each idea rests on, for every idea in one view (§2) | The stress set. One setting moves at a time, so it misses interactions; the realism waterfall shows the combined effect. For one strategy and one metric, a tornado chart is better |
| 25 | Research tree | Every strategy version as a node, linked by lineage (§7.5), with your notes as roots. Brightness shows one fixed range metric in one fixed environment; a lit path traces the line of descent to the chosen strategy | How a result was reached: how many attempts, which branches died, where the effort went. With no trial penalties (D1), this is how you see how hard you searched | Lineage links and metrics. Merges have several parents, so it is really a graph. Below a few dozen strategies, the store listing is enough |

**Library: datasets.** Each dataset's page also lists its edits and the runs each edit flagged, as one query (§8.4.3).

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 6 | Known-at map | One dataset on two time axes: when something happened (`end`) across, when it became known (`known_at`) up. A horizontal line at `now` splits what a strategy sees, below it, from what it cannot | The information model in one chart, and a check by eye of a new dataset's `known_at` rule. Height above the diagonal is the publication lag; vertical stacks are revisions (§6.2); a horizontal streak is a bulk release or a snapshot source's first collection; a band that changes height is a delay that changed. A dot below the diagonal is a leak | `end` and `known_at` on every record (§6.1), in hexagonal bins for large datasets. One field per chart, since a bar's open and close are known at different times. Predictions and scheduled events sit below the diagonal legitimately. When lags run from minutes to months, plot the lag itself on a log axis |
| 6 | Coverage timeline | One row per instrument or series, with a bar across the time its data exists, coloured by reliability flags (§6.3): month cells for 25-year histories, day cells for short intraday data | When a universe really starts, since a backtest from 2000 may hold few funds until later listings arrive, and where gaps and flags fall | The datasets. It backs the pre-run check that declared data exists (§7.9) |
| 6 | Vintage fan | One macro series with every vintage as a faint line, the first release in bold and the latest on top | How far history moved after the fact, and what a chart of today's figures hides | The all-revisions view (§6.2) |
| 7 | Knowability map | Stop distance across, target distance up. Each cell is the share of brackets the bars cannot settle, because both levels were reached in the same bar. One panel per instrument and resolution, such as daily and hourly | Which questions the data can answer, before any run: the boundary §7.6 describes. Comparing resolutions shows what finer data would buy (E9). On a bracket sweep's surface, it can hatch the cells that rest on the cautious rule | Bars only, with an entry tried at every bar. That is a stand-in: real entries often cluster after sharp moves, when bars are wider, so the true share can be higher. A strategy's own entries give the exact figure after a run |
| 14 | Instrument map | The idea map's method on instruments: each a point placed by how its returns correlate with the others, linked to its nearest neighbours by a minimum spanning tree (Mantegna 1999) and coloured by asset class. A slider moves through the years | How many real bets a universe holds, as effective bets. Near-duplicate funds, and funds far from their label. Diversification failing, as clusters collapse together in a crash (the 2008 and 2022 contrast, §5). Candidates for pairs trading (§7.13) | Bars and the total-return index (§6.6). Use returns over the market, or everything sorts by beta; several years of data, since one year across 300 funds is mostly noise; weekly returns for funds holding foreign shares. Clusters computed from the past can later feed a grouping (§7.12), as a node with its own `known_at`; clustering over the whole history is look-ahead. Below about 30 instruments, a clustered correlation heatmap is the better view |

**Library: parts.** A vocabulary page lists every registered feature, trigger and event kind, grouped by family, each with a plain definition and its count. It is generated from the plugin registry, and each entry opens its concept card.

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 12 | Concept card | One short page per new feature, trigger or term: the definition in plain language; a real example on price, stepped bar by bar, with its parts labelled and the bar where it becomes known marked; the exact rule in one line for both directions, then the few lines of code; how often it occurs in the data; how many of your own hand-picked examples it finds, such as "12 of 12" | Whether Claude's version of a term matches yours, before any backtest rests on it. "Dropped hard" can be coded many ways, and a wrong definition passes every automatic check | The node's code and outputs, plus dates you supply, kept with the plugin as tests. Also show a random sample of what it finds, since finding your examples does not rule out false alarms. Its statistics describe the term, not an edge. A swing high sits at its peak but is confirmed bars later, so mark when a term is known, not only where it is drawn. Your answer comes in chat, since the viewer never writes; a card's status is a note, not a gate (D1) |
| 12 | Event profile | On the concept card: the average path after each occurrence, with its band, beside the same path from random dates | A standard event study: whether anything follows the event before a strategy, broker or cost enters | Features and targets, through `event_window` (§7.3); no runs |
| 13 | Signal ladder | On the concept card, for continuous signals: signal deciles down, forward horizons such as 1, 5, 20 and 60 days across. Each cell is the mean forward return | Whether the signal really orders outcomes or is a tail effect, and which horizon it lives at, so which holding period fits and how fast it fades. An information coefficient (§7.8) gives one number per horizon and hides this | A feature and a target (§7.4); no broker and no runs. Overlapping horizons make samples dependent, so bands must allow for that. A dozen sector funds cannot fill ten deciles: use terciles, or rank each fund against its own history |

**Launcher.** The form is headed by the annotated note: your original note with each ambiguous phrase marked and tied to the parameter it became (§3). Beside the sweep's size and compute (§7.7) it shows the coverage timeline of the declared data and, for brackets, the knowability map.

**Live monitor.** A unit field: one cell per run, arranged by setting and coloured by its result, so the surface fills in as runs finish (§8.4.5). The fan can fill in the same way, one curve at a time. A status line gives runs done, time left and failures. It suits long intraday sweeps; daily sweeps may finish too fast to watch.

**Results explorer.** Opens on a sweep, or on any runs you choose, with the walk-forward result and the whole range by default (§7.8). Three tiles add what the card lacks: effective bets, from the correlation eigenvalues (`(Σλ)² / Σλ²`), such as "1,240 runs, about 14 independent bets"; the noise percentile, such as "beats 96% of noise runs"; and what choosing added, the walk-forward result minus the range's median over the same period (examples illustrative). A choice strip gives the settings chosen over time (§7.7) their plain form: one row per parameter, one column per re-choice year, coloured by the chosen value.

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 1 | Idea map | Every run or strategy as a point, placed by PCA or classical MDS on the correlations of daily returns over a shared period (§7.8), so nearby points are the same bet. Colour shows Sharpe; the benchmark, the risk-matched benchmark, cash and noise runs are fixed markers; callouts name what defines each island. The walk-forward path is a line through each year's chosen setting. A switch colours points by declared kind, such as trend or mean reversion | A tight cloud: the parameters barely change the bet. Separate islands: truly different bets. Distance from the benchmark: how much of the idea is just the market. A path that stays on one island changed parameter values, not the bet. A strategy on another kind's island is mislabelled, or more interesting than it sounds | Daily equity curves. Print the variance explained, since a 2D projection loses information. No UMAP or t-SNE, which can invent clusters and distort distances. Mark strategies that rarely trade, whose correlations rest on few days. A clustered correlation heatmap stays useful as a check, up to about 50 series |
| 2 | Noise and range fan | The walk-forward equity curve as one bright line over a faint density of other curves: the sweep's settings in one tone, noise runs in another. All start together at the start of the walk-forward record, on a log scale | Inside the noise fan, the result cannot be told from luck for that trading pattern. Leaving it shows when the edge appeared: one good year differs from a steady climb. It also shows where the chosen path sits in the range over time, and families of settings splitting apart after a crisis | Daily equity curves, drawn as a histogram per day for thousands of curves; a median with a 10 to 90% band is the fallback for noise runs. The top edge of the sweep's cloud is hindsight, so sitting below it is expected. The curves are heavily correlated, so the cloud's width is not a confidence interval. Noise runs test only against random signals with the same trading pattern. Monte Carlo fan charts (§7.8) answer a different question: how the strategy's own P&L might have varied |
| 3 | Pinned fan | Every setting's equity curve rebased to 1 at one re-choice date, on a log scale: the training window to the left, what followed to the right. Colour is rank in the training window; the chosen setting is the one bright line. A slider moves the pin through every re-choice date | Whether past winners kept winning. Colours stay in order on the right: rank persists, so choosing from the past can work. Colours mix at once: the training ranking meant nothing. The chosen line sinks into the pack: the choice was luck | Daily equity curves and the walk-forward dates (D72). Use returns over the benchmark, so a market move after the date does not lift everything together. The left side is ordered by construction, so all the information is on the right. Above a few hundred curves, draw a density with the chosen line on top. Keep it a description: rejecting settings on what happens after the pin stops that period being out of sample |
| 4 | Realism waterfall | Bars from the most flattering version of a result, adding realism a layer at a time, each step a real run: best setting in hindsight with no costs → fees → spread → slippage → limit-fill realism (penetration, fill probability) → the cautious rule for unknowable fills → walk-forward choosing, ending at the card's headline Sharpe. For revised data it starts one step earlier, from today's revised figures | Where the edge goes, and whether it dies from one assumption or many: "which depend on optimistic assumptions" (§1) in one picture. The last step is how much of the result was hindsight; the data step is the size of the look-ahead avoided | The realism ladder, all on the walk-forward period, so the last bar matches the card. Step sizes depend on the order, because effects interact: fix one order, print it, and use it everywhere. Show the band on each step |
| 5 | Period triangle | Start year across, end year up. Each cell is the annual return over the benchmark for that exact start and end. Every possible test period appears once | Whether a result depends on when you started: mostly one colour means it holds in most periods, and a patch sharing one start or end means one episode carries it. Rolling 1, 3 and 5-year returns are its diagonals | Daily equity curves. Mute cells under about three years, or inside their band. Cells overlap heavily, so a large patch is not many independent results |
| 8 | Parameter corner plot | A triangular grid of heatmaps, one per pair of a variant's numeric parameters, with a one-parameter curve on the diagonal. A crosshair sits on one setting and every heatmap cuts through that point; a switch shows each panel's median over the other parameters. Walk-forward choices are marks on each panel | Whether a plateau holds in every direction: a setting can look safe in two parameters and sit on a ridge in a third. Which parameters trade off (diagonal stripes) and which do nothing (flat panels). The region the plateau-centre rule picks (D72), past two parameters | The runs and metrics tables, one grouped query per panel (§8.4.3). One plot per variant, since parameters are conditional on it. Medians can hide a sharp ridge. Past about five parameters, keep the ones that explain the most. For two parameters, one heatmap is enough |
| 9 | Range curve | All of a sweep's settings sorted worst to best: percentile of settings across, the metric up. A band from resampling days jointly across settings (stationary block bootstrap), graded from strong at the core to faint at the edges. Noise runs form a second sorted curve; the benchmark is a horizontal line. One curve per slippage setting, or per strategy, compares whole ranges | Every range metric is a point on it: the median at 50, the worst 10% at 10, the share beating the benchmark where it crosses. Flat: the parameters hardly matter. A hockey stick: only a small tail does well. Above the noise curve everywhere: the whole range has an edge. Above it only at the top: the best settings look like the luckiest of many tries | Metrics per run; daily returns for the band, with about 200 resamples. Sorting flatters the right tail, because the top is picked from the same data it is judged on; the noise curve is the correction. The band belongs to the curve at each percentile, not to any single setting |
| 9 | What limits the range | One bar per plain criterion you set, showing the share of settings that fall short: too few trades, drawdown deeper than the benchmark's, negative after costs, losing out of sample | Whether a weak range has a sample problem, a risk problem or a cost problem | Metrics per run. Each criterion counts separately, so the bars do not add up. Nothing is dropped (D1) |
| 17 | Rank persistence grid | A 10×10 grid: rows are a setting's rank decile in the training window, columns its decile in the period that followed, pooled over all re-choice dates, with the average rank correlation beside it. A slope chart with one line per setting is the interactive form | Whether the past ranking of settings says anything about the future, which the walk-forward headline depends on. A bright diagonal: ranks persist. A flat grid: a chosen setting is about as good as a random one | Yearly returns per run. Settings are heavily correlated, so the real sample is far below the run count: use noise runs or a shuffle as the reference. Close ranks within one variant are mostly noise, so also check the ranking between variants |
| 20 | Comparison sheet | What `dokimos compare` answers, in three parts: every spec field that differs (§7.8); a forest plot, one row per metric, showing the difference and its band around a zero line; paired panels on shared scales for what cannot be overlaid, such as monthly heatmaps, parameter surfaces and drawdown distributions. Equity curves are overlaid. The evidence clock adds the running difference over time, with its band narrowing as data accumulates | What changed, and which differences are real: a band crossing zero is noise (§2). The clock shows when the data separated two backtests, whether that came from one stretch, and roughly how long a forward test (E1) would need | Metrics and paired bands. Paired statistics use the shared period, so state it. Rows have different units: show each difference in units of its own standard error, or give each row its own scale |
| 21 | Edge map | Win rate across, payoff ratio up, with a break-even curve (payoff = (1 − win rate) / win rate) and nested curves of equal expectancy. Each point is a setting or strategy, net of costs, sized by its trade count | Distance above the curve is the edge. A bracket sweep that only slides along the curves changed the trade's shape, not its edge. Noise runs should sit just under the curve, by the amount costs take. A high win rate below the curve stands out at once | Stored trades (§7.8). It suits strategies with distinct trades, not target-weight portfolios. Few trades make a point unreliable, so add bands |
| 23 | Sweep tree | An icicle chart of a sweep's settings: each level one decision, each leaf a group of runs. Width is how many runs sit under a branch; brightness is their median Sharpe. A lit path marks the settings walk-forward chose most often | Sweeps are trees, not grids: a variant's parameters exist only when that variant is chosen (§7.5). A bright limb is a plateau; one bright twig on a dim limb is a fragile peak; the level where brightness separates is the decision that matters. A shallow regression tree finds these groups, which gives the card's "Best overall" line (§3) a method | The runs and metrics tables (§8.4.3); `scikit-learn`. It describes the whole period with hindsight, so label it a description, not a choice. Regression trees shift with small changes in the data: limit them to 3 or 4 levels, with a minimum leaf size. For a few variants, a sorted table is clearer |
| 24 | Range ridgeline | One ridge per year or regime: the spread across settings of that period's return over the benchmark, split by colour per variant, with noise runs in grey | Which settings do best under which conditions (§7.8): whether the whole range worked in a period or only part of it. Two humps: the variants diverged. A ridge that shifts as a block: the market moved it, not the parameters | Yearly returns per run, one query over the stored equity curves. Use return, not yearly Sharpe, which is mostly noise over one year. Settings are heavily correlated, so ridge width is not statistical uncertainty. Below about 100 runs, draw dots instead of a density |
| 24 | Setting stripes | A heatmap with one row per setting, grouped by variant and sorted within it, and one column per year, coloured by return over the benchmark | Which setting did well when, which the ridgeline loses. A vertical band is a year every setting shared; a horizontal band is a setting that stays good; blocks are variants taking turns | As the ridgeline |

**Single-run deep dive.** Opens from any point or row that stands for one run. Picking a trade on the equity curve wires callouts to side panels: what the strategy knew, its orders, and why the fill happened. Under the curve sits a tick strip, one tick per trade with unknowable cases marked; with many instruments it becomes a holdings timeline, one row per instrument and one dash per holding period. A switch plots equity against trade count instead of date, which removes the long flat stretches of strategies that rarely trade. Exit paths are a table of count, mean and total P&L. Failed checks are listed with their reasons (§7.9).

| Rank | Visual | What it draws | What it shows | Needs, and what to watch |
|---|---|---|---|---|
| 10 | Payoff smile | A scatter of the strategy's monthly returns against the benchmark's, with a smooth curve through the points | Its shape against the market, which Sharpe hides. A smile: gains in big up and big down months, as trend following often shows. A frown: steady gains that turn into losses in crashes, as mean reversion and selling volatility often show. A straight line: mostly the market, whatever its slope | Monthly returns. The left edge rests on a few crash months, so label them as points, such as 2008-10 and 2020-03, and do not trust the fitted curve there |
| 11 | Layered trade chart | Price bars for one instrument and period, with switchable layers: signals, orders, fills, stops and targets, unknowable cases, trades not taken, and news or macro releases at their `known_at`. Clicking any mark opens its record: the decision, its inputs with their `known_at`, the fill rule that applied, and the costs. Arrow keys step from trade to trade. Two layers only DOKIMOS can draw: ghost exits on an unknowable bar, both branches side by side (§7.6), and ghost trades for setups not taken | Whether the strategy does what your note meant. The automatic checks catch look-ahead and accounting errors, but not a rule that runs correctly and means the wrong thing | Bars, stored trades and the recording. Ghost trades come from the condition-removal runs. Layers come from the plugin registry, so a new feature or event kind adds a layer with no chart code (§7.12). Draw raw prices, or fills will not line up with the bars (§6.6). Start decluttered: all layers at once are a mess |
| 11 | Trade chain lines | One plain line per trade: the conditions that fired in order, with their values, then the entry, exit and result, such as `2024-03-12 SPY long: rsi2 7.3 < 10 → fill 512.40 at open → close above sma5 → exit 518.10, +1.1%` (illustrative) | The inspector's text form: it diffs in git, reads in Obsidian, and Claude can read it directly | The lineage log (§7.6) |
| 18 | Refusal book | One row per condition in the entry rule, such as the yield-curve filter inside `all_of` (§7.5): how many trades it refused, and what the refused trades earned minus what the kept trades earned, with its band around a zero line | Whether each filter earns its place. Refused trades do worse: it works. About the same: it only shrinks the sample. Better: it is throwing away the edge. Comparing Sharpe with and without a filter cannot say this, since a filter can change Sharpe just by holding less often | The condition-removal runs: the trades found only in that run are the ones refused. Removing a condition changes capital and later trades, so the two lists are not a clean subset. Conditions overlap, so the rows do not add up. Few refused trades mean wide bands |
| 19 | Filled versus missed | Two average price paths after a limit order is placed, with bands: orders that filled, and orders that did not | Whether limit orders fill the bad trades and miss the good ones (§7.6). If filled orders keep falling and missed ones bounce, "every touch fills" is flattering the strategy | Orders from the recording, paths from bars. On daily bars the touch and what followed fall in one bar, so the picture is coarse; finer data shows it far better (E9) |
| 22 | Knock-out curve | The result as the best trades or days are removed one by one: number removed across, total return or Sharpe up. The benchmark and noise runs get the same curve | Concentration: a strategy that falls below its benchmark after losing five trades rests on those five, however good its headline looks | Stored trades or daily returns. It is a stress, not a forecast, and every curve falls, so read it only against the reference curves |
| 26 | Knowability gap band | The worst-case and best-case equity curves with the area between them shaded, and a thin strip below showing the gap over time. Sampled histories draw about 50 runs of the `probability` rule (§7.6) as faint lines inside the band | When the unknowable cases happened. A gap that builds up in 2008 and 2020 means the result is least certain on the bars that matter most. With many cases both extremes are unlikely, so the sampled lines show where results cluster | The companion runs give both curves (§7.6). An uncalibrated 50/50 rule is a placeholder until E20 |

**Replay.** The layered trade chart over an event scrubber: ticks for decisions, dots for fills, a playhead, and nothing drawn after the playhead, so the screen cannot show the future (§8.4.5). Slower information appears only once known (§7.2), and the known-at map's `now` line moves with the playhead. An indented trace shows why each fill happened.

**With later items.** Forward tracking (E1) adds daily study pages: one auto-written page per day with event counts and each decision's chain, listed by date. An AI overseer (E17) adds an overseer panel: a ticker of what the AI is doing, its spending against a budget, a morning digest of what came in, and a queue of items waiting for your answer, each with its evidence in one plain sentence.

**Runs the visuals need.** Most visuals read what every run already keeps (§8.4.3). These need runs of their own. They are ordinary runs in the store, started from the launcher or the command line; the viewer only reads them (§7.1). The same goes for a run's full recording, which a rerun makes on demand (§8.4.3).

| Runs | How many | What they are | For |
|---|---|---|---|
| Noise runs (E22) | a set per strategy or sweep | the strategy with its signals replaced by random ones that keep its trading pattern | every visual that draws them; the noise percentile; the base-rate row |
| Realism ladder | about 7 per strategy | one fixed order of environment settings | realism waterfall |
| Stress set | about a dozen per strategy | slippage +5 bps, one point of latency, penetration on, fill probability on, double fees, capital 5,000, a later start date, settings moved ±20%, a sibling instrument such as QQQ; defined once in a config, with the same sizes for every strategy | assumption matrix, strategy ledger |
| Condition removals | about 1 per entry condition | the strategy with that condition removed | refusal book, ghost trades |
| Sampled histories | about 50 per run shown | the `probability` rule (§7.6) over different seeds | knowability gap band |

Two visuals need a small addition to the strategy store: the annotated note needs the phrase each parameter came from, kept with its origin (§7.5), and the idea map's declared kind needs a kind on each strategy. The recording does not change.

**Not used:**

| Form | Why | Use instead |
|---|---|---|
| 3D rings, wireframes and morphing surfaces | they hide themselves, have no readable scale, and add nothing to seeing change across a setting | heatmaps with contour lines; small multiples or a slider across slippage or regime |
| Vector fields and polar plots | on a parameter grid a vector field is only the surface's gradient; polar plots fit only cyclical data, and angles compare badly | contour lines and the smoothness metric (§7.8); bars by month or weekday |
| Live-operations tiles, pipeline steppers, growth counters | they answer "what is running now", but runs finish in seconds and the question is what you learned | the live monitor's status line |
| Pass-or-fail funnels, single match scores, approve buttons | gates and verdicts, which D1 rules out; a match score hides which part differs; the viewer never writes | the base-rate row; the comparison sheet's forest plot |
| Ring gauges, verification cell grids | a lot of space for one number; a wall of passes hides the one failure | the number; a list of only what failed, with the reason (§7.9) |
| Rainbow colour bands | they invent steps the data does not have, and are hard on colour-blind readers | one perceptually even colour map |
| Decoration: starfields, spheres, animated hubs, mascots, agent offices, anatomical metaphors, unlabelled glyphs, radial layouts, organic curves, star maps with arbitrary positions | the shape encodes nothing | a plain table, list or map where distance means something |

#### 8.4.5 The recording

This is the one part of the GUI built in the floor, because the core produces it: one stream of events for every run.

The events:
- decisions that change something;
- orders, fills and cancellations;
- position and cash changes;
- corporate actions;
- unknowable cases;
- periodic equity.

The same stream feeds three things:
- **Live views:** events go to the screen while a run is going. For a sweep you watch progress and results filling in as runs finish; a single fast run is over in seconds.
- **Saved records:** the events are written to Parquet.
- **Replay:** you scrub through a finished run at your own pace. At any moment it shows exactly what the strategy could see, its signals, its decision, the orders, and why each fill happened. `known_at` lets this be reconstructed exactly while the run's data is unchanged.

### 8.5 The rest of the stack

Cheap to change later; chosen sensibly now.

| Need | Choice | In plain words |
|---|---|---|
| Python version | 3.14 | 3.15 is too new for some libraries (`arch` has no build for it yet); 3.13 now gets security fixes only |
| Installing Python and libraries | Python 3.14 from python.org; one virtual environment, `archive/infrastructure/.venv`, for the whole project; `pip install -r archive/infrastructure/requirements.txt` | `archive/infrastructure/.venv` is a private folder holding this project's libraries, so nothing clashes with the rest of your PC; no other environment is used anywhere in the project. `archive/infrastructure/requirements.txt` lists every library with its exact version and is committed with the code |
| Building the Rust core | PyO3 and maturin; Microsoft's C++ build tools on Windows | a one-time install of several gigabytes |
| Tables in Python | Polars; pandas only where a library requires it | Polars has no hidden index that can line up rows by the wrong date. Polars 2 does not keep row order through joins, so DOKIMOS sorts explicitly before anything depends on order |
| Shared memory format | Apache Arrow | tables pass between Python and Rust without copying |
| Analysis database | DuckDB | records and GUI queries; never used inside strategies |
| Time | integer nanoseconds in UTC; `zoneinfo` with the `tzdata` package | Windows has no time-zone database of its own |
| Market calendars | `exchange_calendars`, behind DOKIMOS's own interface | sessions, holidays, early closes |
| Downloads | `httpx` | |
| Statistics and models | `scipy`, `arch` (bootstrap), `scikit-learn`; LightGBM, PyTorch and `optuna` when a strategy needs them | |
| Charts and report text | `matplotlib` (PNG); Markdown from Jinja2 templates | |
| Notebooks | marimo | |
| Command line | `typer`; every command can answer in JSON (`--json`) | so Claude reads results reliably |
| Claude's interface | a short `CLAUDE.md`, the `/test-idea` skill, the command line | an MCP server later, if needed (E23) |
| Tests | `pytest` and `hypothesis` in Python; `cargo test` in Rust | `hypothesis` generates thousands of random cases |
| AI calls inside runs (later) | the Anthropic Python SDK, through a recorder | every response stored, so replays are exact (§7.10) |
| Generated code (later) | a separate process per generated strategy; a container where available | §7.10 |
| Not used | linters and type checkers (D57); Numba; database servers | |

### 8.6 Windows

- DOKIMOS runs natively on Windows, not inside WSL (Windows' built-in Linux), so that it and your Obsidian vault read the same files directly.
- Everything lives in one project folder on your PC: a git repository, not hosted online. Data, records and `archive/infrastructure/.venv` sit in git-ignored subfolders.
- Your PC is AMD (x64), which every library in the stack supports.
- The only setup steps are those above: Microsoft's C++ build tools for Rust, the `tzdata` package, and the naming rule (§8.4.2).

### 8.7 Performance budget

What the stack must reach.
- **How it is checked:** the prototype checks the assumptions on your PC, and benchmarks hold the numbers on every change to the core afterwards.
- **Assumed machine:** 8 cores and 16 GB of memory, until measured.

| Case | Budget |
|---|---|
| Daily reference run: 25 years, 300 ETFs, weekly decisions, spec strategy, one core | under 0.5 s |
| Intraday reference run: 10 years of one-minute bars, 50 instruments, a decision every minute, spec strategy, one core | under 20 s |
| A 1,000-run intraday sweep of a spec strategy | under 1 hour |
| One Context read | microseconds |
| Loading 25 years of daily bars for 300 ETFs, and 10 ALFRED series with every revision | under 1 s |

### 8.8 Versions at the time of the decision

As of late October 2026. `requirements.txt` and `Cargo.lock` pin the exact versions. Upgrades are made on purpose, and golden tests show any result that moves.

| Package | Version | Note |
|---|---|---|
| Python | 3.14.9 | 3.15 out since 9 October; 3.14.2 is the version installed |
| Rust | the current stable release | pinned in the project |
| PyO3, maturin | 0.30.1, 1.15.0 | |
| `numpy` | 2.5.4 | |
| Polars | 2.1.0 | 2.0 released 6 October |
| DuckDB | 2.0.0 | a long-term-support release |
| `pyarrow` | 26.0.0 | |
| pandas (edges only) | 3.1.0 | |
| `scipy` | 1.18.1 | |
| `scikit-learn` | 1.9.1 | |
| `arch` | 8.0.0 | |
| `pydantic` | 2.14.1 | |
| PyYAML | 6.0.3 | inside DOKIMOS's strict reader |
| `exchange_calendars` | 4.13.2 | |
| `matplotlib` | 3.11.2 | |
| marimo | 0.25.2 | before 1.0 |
| `typer` | 0.27.3 | |

### 8.9 Risks, and when to revisit

| Risk | Sign | Response |
|---|---|---|
| The port to Rust takes longer than planned | stage 3 runs over by half | the prototype keeps working meanwhile; port the broker first, then the engine |
| Polars 2 or DuckDB 2 change behaviour (both had major releases in October 2026) | an upgrade moves golden-test results | upgrades on purpose and alone; explicit sorting (§8.5) |
| The analysis database is damaged | DuckDB cannot open it | rebuilt by rerunning from definitions, data and code; bulky parts are plain Parquet |
| marimo stalls before 1.0 | releases stop | notebooks are plain Python; the API works in Jupyter |
| A single-maintainer dependency stops | no releases for a year | each sits behind a DOKIMOS interface: YAML reading, calendars, the command line |

### 8.10 Answers to the Phase 3 questions

| Weigh | Answer |
|---|---|
| How well the parts integrate | Python and Rust in one project and one install; Arrow passes tables between them, and to Polars and DuckDB, without copying; no servers |
| Ease of use for you and for AI agents | Python for everything you or Claude touch day to day; definitions as YAML with JSON Schemas; a command line that answers in JSON; notebooks as plain files |
| Performance | a compiled core for the millions of steps; threads sharing data; a budget with numbers, held by benchmarks |
| Short-term against long-term storage | long term: definitions in git, data in Parquet with one copy per dataset and an edit log, records in the analysis database; short term: caches and memory, all rebuilt when needed |

| What the design asked of the stack (v3 §8) | Answered by |
|---|---|
| Append-only information with as-of queries on `known_at`, in two views | the point-in-time index (§8.3) over the data (§8.4.2); the SQL part was dropped (D55) |
| Dataset versions referenced by every backtest; unchanged data stored once | replaced by one copy per dataset with an edit log; backtests that read edited data are flagged (§8.4.2) |
| Sweeps of thousands of runs | threads in the core (§8.3), screening mode, the budget (§8.7) |
| A broker that drills down to finer data | the core (§8.3) |
| Intraday data volumes | §8.1, §8.3, §8.4.2 |
| Queryable strategy and backtest stores | §8.4.1, §8.4.3 |
| An interactive viewer | §8.4.4, §8.4.5 |
| Specs and code that AI agents read and write | §8.4.1, §8.5 |
| Exact replay, including recorded AI outputs | §7.7, §8.4.5, §8.5 |
| Isolated execution of generated code | §8.5 |

---

## 9. Build plan

Build *stages* 0 to 7, not to be confused with the design phases. Foundations first; each stage closes with a test that passes or fails.

Stage 1 is a simple Python prototype of the whole loop, for the overall picture. The stages after it build the real system, with the speed-critical core in Rust. The prototype is the reference the core is checked against; then it is retired.

Stages 0 to 7 are the **floor**: the smallest complete system, general in its interfaces and minimal in what it implements, taking an idea in chat to runs and comparisons. Nothing outside the floor is built until the floor works end to end. Each stage builds the self-tests for the parts it delivers.

Sizes assume Claude writes most of the code and you review it. They are provisional.

| Stage | Delivers | Size (weekends) | Done when |
|---|---|---|---|
| 0 Groundwork | repository; Python 3.14, the project's one environment `archive/infrastructure/.venv` and `archive/infrastructure/requirements.txt`; the Rust toolchain; `CLAUDE.md`; secrets handling | 1 | see below |
| 1 Prototype | a simple Python version of the whole loop: data, a Context, an engine and broker, a YAML strategy, a walk-forward sweep, a summary card | 2–3 | see below |
| 2 Information layer | the information model; dataset kinds and declarations; the one-minute bars first; ETF bars; ALFRED macro; synthetic data down to ticks; raw downloads; the edit log; the two views; the point-in-time index in Rust; quality checks; subjects; total return | 3–4 | see below |
| 3 Engine and broker, in Rust | clock, execution points, time rule; order types and fill rules; knowability rules, resolution and the case log; drill-down to finer data; costs and profiles; accounting; the spec runner; screening mode; parallel runs; the recording | 4–6 | see below |
| 4 Features, models and strategy parts | the computation graph, features, alignment operators; outcomes; learners and walk-forward learning; pretrained-model interface; the strategy formula and its sections; strategy interface, execution policies, components, combinators; definition classes and JSON Schemas; reference strategies | 3–4 | see below |
| 5 Backtests, sweeps and comparisons | specs and run ids; the strategy store and the analysis database; sweeps; walk-forward choosing; comparability and aggregates; metrics, range metrics, bands, baselines, Monte Carlo, regimes; reports and summary cards | 3–4 | see below |
| 6 Self-tests | the full self-test suite, quick and full, run by hand | 1–2 | every self-test passes |
| 7 The Claude loop | CLI, skill, exploration interface, first strategies | 1–2 | an idea in chat becomes a strategy, a walk-forward sweep and a comparison, with no manual coding |

About 18 to 26 weekends in total, provisionally. Order: 0 → 1 → 2 → 3 → 4 → 5 → 6 → 7. Stages 3 and 4 can overlap, and the stores of stage 5 can start during stage 4.

**Order changed, November 2026 (D87).** Stage 0 is done. Before stage 1, the gold dataset is built: S&P 500 members and SPY, one-minute and daily bars, 2021-01-04 to 2026-03-31, rebuilt from `archive/data/raw/` by a data pipeline written and reviewed step by step. This is the market-data part of stage 2 that everything else is tested on, brought forward; the rest of stage 2 stays where it is. Stage 1, if it is built (O20), and every later stage read this gold set where the text below says refined.

Before each stage is built, the part of the last build's review that concerns it is read first (`archive/plan-review.md` in that build's backup folder): it lists what this plan missed or got wrong.

### Stage 0: Groundwork
- Git repository at the project root. `archive/infrastructure/.venv` is the one environment for the whole project, its libraries installed with pip from `archive/infrastructure/requirements.txt`.
- The Rust toolchain on your PC, with Microsoft's C++ build tools.
- No package, Rust core or tests yet: they are created in stage 2, when there is real code for them (D86).
- Secrets: keys live in a git-ignored `archive/infrastructure/.env`; `archive/infrastructure/.env.example` lists names only (Alpaca key and secret, Massive key, Tiingo key, FRED key, the contact address SEC requires in its user-agent; IBKR needs none, since it goes through your logged-in TWS); run records hold config hashes, never secrets.
- `.gitignore`: `.env`, `archive/infrastructure/.venv/`, Rust's `target/` build folder, `archive/data/`, `archive/backtests/`, caches, `.idea`. The strategy store, sweep definitions, notebooks and reports are committed.
- `CLAUDE.md`: where things live, coding conventions, Claude's working rules (§7.11). Kept short, with detail in the skill.
- No open decision blocks stages 0 to 3: all are resolved (§11, §12).

**Done when:**
- the environment installs from `requirements.txt` on your PC, and `rustc` and `cargo` run;
- `archive/infrastructure/.env` holds every key `.env.example` names;
- `CLAUDE.md` is in place.

### Stage 1: Prototype
Simple and in Python only, to see the whole loop working before the real build. It lives in `research/prototype/`, since its design is still being worked out. Deliberately rough:
- the refined S&P 500 and SPY data (`archive/data/refined/us_sp500/`, 2021-01-04 to 2026-03-31; D80: work uses refined until gold exists), with every security that was ever a member kept for its whole life, so survivorship is handled from the start;
- both its daily bars and its one-minute bars (`bars_1min`, with pre-market and after-hours), read with their `known_at` rule: a minute bar known at its end, the day's open and close when each was published (§6.4, D90, D91);
- a simple Context that serves only what was known at each moment, with `resample` from one-minute bars to daily bars, each known only when it ends;
- a simple engine and broker: market orders at the next execution point, limit and stop orders filled when a bar's range reaches them, basic costs. Execution points come from the one-minute bars, so a strategy that decides on daily bars is filled minute by minute, and a limit or stop is settled by the minute bars rather than the day's range;
- a few components and one strategy written in YAML;
- a sweep with walk-forward choosing and the range view (§7.7), on the previous 2 years as the training window, expanding from a 6-month minimum at the start, so the walk-forward record begins in mid-2021; the re-choice frequency is swept (yearly, monthly, weekly, daily). The refined data starts in 2021, and D72's 5 years is a default with no reason behind its length;
- a rough summary card.

The details (the edit log, the strict reader and definition classes, the knowability rules with worst and best case, and the rest of §6 and §7) are added in the real build. The prototype also measures speed on your PC, to check the performance budget's assumptions (§8.7), on the real one-minute bars as well as daily bars. Its results are the reference the Rust core is checked against, for everything it covers, in stages 2 and 3.

**Done when** an idea stated in chat becomes a strategy, a walk-forward sweep and a summary card, end to end, however rough.

### Stage 2: Information layer
- The package starts here, with its first real code: the Python package in `development/dokimos/` and the Rust core in `development/rust/`, built with maturin from the build files in `archive/infrastructure/` and installed into `archive/infrastructure/.venv` (§7.15, D86). The tests, Python (`pytest`) and Rust (`cargo test`) alike, are files of their own in `development/tests/`, never inside the product's code, and are run by hand as code is written. The compiled core the build puts in `development/dokimos/` (`*.pyd`, `*.pdb`) is added to `.gitignore`.
- `core`: time types, calendars, subjects, hashing, config, plugin registry.
- The information model; the six kinds with schemas and declarations; the declaration validator and its domain traps.
- Sources (D77): the Hugging Face minute set and Alpaca for US one-minute bars; IBKR, through TWS in read-only mode, for daily bars and for one-minute bars outside the US; TradingView for raw daily prices, with splits and dividends worked out from its raw and adjusted series; Tiingo as the cross-check, for prices, dividends and splits; ALFRED for the starter macro series with every revision; a synthetic source for every kind, down to ticks, with planted effects, planted look-ahead bugs, revisions, retractions, late events and dying instruments.
- Raw downloads kept as received; the market data layout and the edit log, with corrections in place (§8.4.2); quality checks; subjects (one per security) and mappings, with the registry of permanent security names (D83) and the refined data's provisional identifiers converted to them; raw prices with corporate actions; the forward total-return index.
- Market data tiers (D80, D87, D93): raw, refined, and gold later. The refined S&P 500 set is built first, by the data pipeline (§7.3), into `archive/data/refined/sp500/`; the old set in `refined/us_sp500/` is a reference only.
- The one-minute series is declared and served first, since the prototype already runs on it; then ETF bars and ALFRED.
- Finish downloading complete, cross-checked US market data: Alpaca one-minute bars for every listed ticker-month back to 2016; Massive's OTC minutes; daily bars and corporate actions from every free source (Alpaca, Massive, Tiingo, IBKR), so every daily value and every corporate action has at least two sources.
- The point-in-time index in Rust, and the Context over it, with both views and the `asof`, `window` and `group` operators.
- Universes v1: static lists with listing dates. An instrument becomes eligible only after listing plus warm-up.
- Self-tests built: the data look-ahead bugs (a price filter on back-adjusted prices, fundamentals dated at period end, restated values used as first reported, today's members filled back, today's tickers applied to the past, news stamped before it arrived).

**Done when:**
- SPY's total return computed from the store matches its published total return within tolerance;
- property tests show that no way of reading data returns a record whose `known_at` is later than the Context's time;
- for a past date, ALFRED queries return each value as known then, and the all-revisions view returns every earlier revision;
- re-ingesting the same data changes and logs nothing, and an edit flags exactly the backtests that read the edited data;
- the Rust index returns the same records as the prototype's Context on the same data;
- every stage 2 self-test passes.

### Stage 3: Engine and broker, in Rust
- The clock; execution points from the broker's data; the time rule asserted on every fill.
- Intents; order types (market, limit, stop, stop-limit, trailing, brackets, attached orders); expiry; latency; penetration and fill probability as switchable plugins.
- Knowability rules A to C; resolution by finer data, the cautious or optimistic rule, or probability; the log of unknowable cases; the whole-run worst and best case, as companion runs.
- Costs by part; broker profiles; accounting with whole or fractional shares, dividends, splits, delistings, interest and margin.
- The strategy runner, for every formula and the components it names, entirely in the core; calls into Python for learners at their scheduled times.
- Screening mode, with its parity test.
- Many runs at once, as threads sharing one copy of the data.
- The recording (§8.4.5).
- Benchmarks of the reference runs, held to the performance budget from here on.
- Self-tests built: the oracle; a close signal filled at the same close; knowability bounds on synthetic ticks; drill-down agreement, on synthetic ticks and on the real one-minute bars.

**Done when:**
- accounting invariants hold under property tests;
- hand-computed golden scenarios match to the cent, including every row of the knowability table, a trailing stop, a gap through a stop, and a multi-leg pair;
- buy-and-hold SPY at zero cost reproduces the stage 2 total-return series exactly;
- on synthetic ticks, the true final equity of every run lies between its worst and best case;
- on the real one-minute bars, a daily strategy whose fills are settled by drill-down gives the same fills as the same strategy run with minute execution points;
- screening mode and the full engine agree to floating-point precision on the reference strategies;
- the core gives the prototype's results on every scenario the prototype covers, and the prototype is retired;
- the reference runs meet the performance budget (§8.7).

### Stage 4: Features, models and strategy parts
- Computation graph: registry, lineage, content-addressed cache. Components that depend only on data are computed over the whole history with Polars and handed to the core; components that depend on the run are computed step by step (§7.4).
- Features v1: n-day returns; simple and exponential moving averages and their ratios; momentum (12-1 and n-day); RSI; z-score and Bollinger position; realised volatility; ATR; n-day highs and lows; drawdown from peak; volume z-score; cross-sectional rank and z-score; the remaining alignment operators; macro levels, changes and the surprise against the previous release.
- Outcomes; the learn section; the learner interface with one linear model and one tree model, learning walk-forward on a declared schedule from samples built from the Context; learning from the strategy's own experience, exercised by a simple adaptive rule; the pretrained-model interface, exercised by a stub model on synthetic documents.
- The strategy formula and its sections; strategy interface and schedules; the definition classes for every spec, with their JSON Schemas and the strict YAML reader; defaults, ranges, variants, conditional parameters and constraints; components v1, execution policies, templates and combinators, including overlay and ensemble, written in Rust; the reference strategies.
- Generated tests: look-ahead tests for every component and strategy; determinism tests; the data-path check.
- Self-tests built: the feature look-ahead bugs (negative shift, centred window, full-sample z-score and min-max scaling, weekly bars labelled at the start of the week); an outcome read before its horizon ended; a scaler fitted on the full sample inside a model.

**Done when** every reference strategy runs from its formula, every registered part passes its generated tests, and every stage 4 self-test passes.

### Stage 5: Backtests, sweeps and comparisons
- Backtest specs and run ids; the strategy store; the analysis database with its tables and Parquet files (§8.4.3); the code version, the data read and when it ran in every record; recorded AI outputs.
- Sweeps: definitions, expansion, size and compute shown in advance, parallel runs; environment settings shown per setting, with break-even points.
- Walk-forward choosing, the default (§7.7):
  - the out-of-sample run, with settings switching at each re-choice date;
  - the settings chosen over time;
  - the range view, with which settings do best overall and under which conditions.
- Comparability, comparisons and aggregates; range metrics within each environment setting; uncertainty bands; baselines; the metrics registry, with recomputation for old backtests; Monte Carlo; regimes; the summary card and reports.

**Done when:**
- any stored run reruns to identical results;
- a sweep over strategy and environment settings gives aligned results and correct range metrics within each environment setting;
- walk-forward choices pass the look-ahead test: no choice changes when data after its date is removed;
- a sample of metrics matches an independent implementation (for example `quantstats` or `empyrical`) to rounding;
- bootstrap bands cover the true value at their nominal rate on synthetic data;
- reports and summary cards generate for every reference strategy.

### Stage 6: Self-tests
The full suite of §7.9 becomes a permanent regression suite, run by hand: a quick subset while writing code, everything before a stage is called done.

**Done when** every self-test passes. If a planted look-ahead bug still passes after one structural fix, the build rule in §13 applies.

### Stage 7: The Claude loop
- The CLI (§7.11); `.claude/skills/test-idea/`; `CLAUDE.md` completed; the exploration interface and the first marimo notebooks.
- First strategies: industry momentum on sector ETFs; a 200-day trend filter on SPY; a macro-release idea using ALFRED revisions; an intraday strategy on the one-minute bars, for example an opening-range breakout on SPY; one idea of yours, stated cold.

**Done when** an idea stated in chat becomes a strategy with its parameters exposed, a walk-forward sweep and a comparison, with no manual coding. **This is the floor.**

---

## 10. After the first working version

Use, don't extend: a feature is built when a strategy needs it. There is one exception: data that can only be collected as it happens, because its history cannot be bought back later.

Sizes: S about a weekend, M two to three weekends, L four or more.

| Item | Pulled in when | Size |
|---|---|---|
| E0 Snapshot archiver: a small daily job that stores sources showing only current values, raw and append-only | as soon as you name such a source (O11) | S |
| E1 Forward tracking: run strategies on new data as it arrives and log their decisions; no broker | when you want a test on data that did not exist when a strategy was built | M |
| E2 Individual US stocks: security master, delistings with delisting returns, point-in-time membership | the first stock-level strategy | L |
| E3 Fundamentals as filed: SEC EDGAR XBRL facts with acceptance times, restatements as revisions | the first fundamentals strategy | L |
| E4 Insider and congressional trades: Form 4 at filing time; House and Senate disclosures at disclosure date | the first such strategy | M |
| E5 News and text: a news source; documents at scale; subjects resolved as of publication; text features; language models | the first text strategy | L |
| E6 More macro and release calendars: more ALFRED series, release-time events, other countries' official sources | the first macro strategy beyond the starter set | M |
| E7 Machine learning at scale: Bayesian and successive-halving search, more model types, retraining schedules | the first model beyond linear models and trees | L |
| E8 Crypto: a calendar open around the clock, exchange data, funding rates | the first crypto strategy | M |
| E9 Data finer than one minute: bars under one minute or individual trades, for the broker's drill-down. Real one-minute bars are already in the first version, from the prototype on (D77, D80); IBKR keeps bars under 30 seconds for six months only | the first strategy whose unknowable cases need data finer than one minute | M |
| E10 Cost calibration: spreads from quotes or estimated from daily prices (Corwin and Schultz; Abdi and Ranaldo), volatility-scaled slippage, borrow availability | the first high-turnover or short-selling strategy | M |
| E11 Engine cross-check against `vectorbt` on the reference strategies | before relying on a result for a real decision | S |
| E12 Factor attribution (Fama-French five factors plus momentum, free data) | when you want it | S |
| E13 Strategies holding strategies: sub-accounts, capital split, combined orders | the first strategy built from others | M |
| E14 Futures (continuous contracts and rolls), FX, options | the first such strategy | L each |
| E15 The GUI: a library, a launcher, a live monitor, a results explorer, a single-run deep dive and replay, with their visuals, over the analysis database and the recordings (§8.4.4, §8.4.5) | when reports and notebooks are no longer enough | L |
| E16 Distributed compute | sweeps no longer finish overnight | M |
| E17 Strategies created during a run; an AI overseer (§7.10) | after E13 | L |
| E18 Size cap and volume limits | the first thin instrument or very fine bars | S |
| E19 Order-book and queue modelling; tick-level execution | the first strategy that depends on queue position | L |
| E20 A calibrated probability rule for unknowable cases, from periods with finer data | when worst-to-best gaps matter and finer data is scarce | S |
| E21 Extended-hours trading; trading halts from finer data | the first strategy trading outside regular hours | S |
| E22 Noise runs: the strategy rerun with its signals replaced by random ones that keep its trading pattern (instruments, schedule, number of trades, holding lengths, costs). At default settings they are a baseline; across a sweep, a reference for the range view. One generator per strategy shape: random entries for rule sets, shuffled scores for rankings, shifted events for event strategies | the first strategy you want checked against noise; you rated it high priority | S |
| E23 An MCP server (a standard way to give Claude structured tools) over the same functions as the command line | the command line becomes awkward for Claude | S |
| E24 A form of the data that shows a model which time belongs to which value: every value with its own "happened" and "known" time, as a stream of single values or as one row per decision moment with each value's age. Bars convert to a stream and back without loss (one month: 2.2 s there, 3.4 s back). First tests and what is known: §7.3 | the first strategy that should learn from when things became known; you rated it valuable | M |
| E25 The gold dataset: the refined set made cleaner with more data, written to `archive/data/gold/`. What it needs is listed at the end of the build plan in §7.3: single trades or auction records, a second unadjusted daily source for every ticker, announcement dates for index changes | a result depends on a value the refined set could only mark | L |
| E26 A source that states who held a ticker on a given day, in place of reading it from silence in the bars (D100). Massive's ticker list can be asked by date, and the SEC's Form 25 dates every removal from an exchange; both need a collector. No free source lists every US symbol change, listing and delisting in one place (Nasdaq's daily list costs 3,500 dollars a month) | the collectors are written, or the set grows to smaller, thinly traded companies, where a long silence is common | M |

Not planned for now: execution through a broker, paper or live. Strategies, the Context and the information layer do not depend on how orders are executed, so a broker connection can be added later without redesign.

---

## 11. Decisions taken

### Approach

| # | Decision | Why |
|---|---|---|
| D1 | A lab, exploration first: no frozen cards, sealed periods, trial-count penalties, verdicts, gates, evidence grades or reporting contract | they guard against the researcher and hinder exploration; you judge whole ranges, and every run is kept |
| D2 | Design in three reviewed phases: information model, architecture, technology; technology last | a tool that looks best for one part can fit the whole badly |
| D3 | Protect results from code and data errors automatically; never restrict what you run; failed checks are shown and you decide | realism without gatekeeping |
| D4 | The user is a retail trader with a small account | it sets what is modelled: no market impact or volume limits |

### Information (Phase 1)

| # | Decision | Why |
|---|---|---|
| D5 | Every record has value, reliability, subject, start, end and `known_at` | one model for every kind of information (§6.1) |
| D6 | `known_at` on every record, including publication and feed delays. Amended by D94: a feed delay is a broker setting, not part of `known_at`, and by D96: it is empty where no source gives it | it differs from start and end for most data, and it alone tells revisions apart |
| D7 | Records are only added; a revision is a new record with the same subject, start and end and a later `known_at`; no `valid_until` | strategies react to newer information; supersession can be derived when needed |
| D8 | Two views: latest known revision (the default) and all revisions | rules need the first; revision-based features need the second |
| D9 | A retraction is a new record marking the fact withdrawn | keeps records append-only |
| D10 | No `ingested_at`; corrections of values that were never real replace them in the one copy of the dataset and are logged; backtests that read corrected data are flagged (D61) | one dataset, no near-identical copies |
| D11 | Reliability: named flags, assigned by source declarations and ingest checks; no uncertainty columns | §6.3 |
| D12 | Each field of a bar is its own information: the open known at the bar's start; high, low, close and volume at its end; plus feed delay. Amended by D90 and D91: the open is known at the end of the bar's first minute, and a daily bar's open and close when each was published. D94 removes the feed delay from these times | the open is usable as soon as it exists |
| D13 | Features, outcomes, predictions and fitted states are information under the same rules | one time rule for everything |
| D14 | Subjects and mappings resolved as of the record's date | today's tickers on old data is a leak |
| D15 | Six storage shapes (series, facts, events, documents, states, derived) for the one model | natural schemas and access per shape |
| D16 | Raw prices and corporate actions stored; total return built forward; back-adjusted history never stored, computed at read for a strategy that asks for it | back-adjustment rewrites the past with future events |

### Time and the broker (Phase 2)

| # | Decision | Why |
|---|---|---|
| D17 | A decision grid, as fine as the strategy's finest information (events grouped to a chosen resolution), and an execution grid per instrument from the broker's data | replaces the single time unit: news finer than prices cannot price a trade |
| D18 | The time rule `fill time > decision time ≥ known_at`, always on | the realism principle as one rule |
| D19 | The broker's and engine's data per instrument at the strategy's resolution or finer; the strategy never sees it, and learns of a fill at its next decision point | finer data settles unknowable cases without reaching the strategy |
| D20 | Fills recorded at execution points (an open or a close), at the price the order should have got | no invented times inside bars |
| D21 | The order rules of §7.6: market orders with latency in execution points; limits filled at the open on a gap, otherwise at the limit price when the range reaches it, with switchable penetration and fill probability; stops at the stop or the gapped open, plus slippage; stop-limits; trailing stops; brackets; attached orders; orders placed between points | your rules, made precise |
| D22 | Knowability rules A to C: a result is knowable when every price path fitting the bar gives it | separates what a bar can and cannot tell |
| D23 | Unknowable cases: finer data, otherwise a switchable rule, cautious by default; skipping never the default; trailing stops included; every backtest reports the count and its worst and best case, using companion runs (D76) | makes the meaning of each result visible |
| D24 | Every order parameter and broker setting has a default (expiry: valid until cancelled); order parameters are left, swept or learned, broker settings left or swept | fewer knobs for a model to master |
| D25 | Costs by part: fee per order with a minimum, percentage fee, half-spread for orders trading at the market, slippage per order type optionally scaled with volatility; gaps through fill rules; no size-dependent slippage, impact or volume limits | retail scale |
| D26 | Size cap fully off, noted for later (E18); auction cut-off times ignored | irrelevant at retail size with decisions at the open or close |
| D27 | Capital in every run; whole shares by default, fractional shares as a profile setting | at retail scale capital matters through minimum fees and whole shares |

### Strategies and entities (Phase 2)

| # | Decision | Why |
|---|---|---|
| D28 | Two entities: the strategy (decision logic and execution policy, both learnable; the policy sees the Context and can differ per instrument) and the broker (the environment) | choices versus the market's response; a learned policy must be checkable under stricter broker settings |
| D29 | Intents are targets or orders, any number and mix across instruments, or none; hold is the default; three independent buy, sell and hold conditions rejected | a conflict resolver is a meta-strategy |
| D30 | Market and sectors are data and groupings; the AI adds detail as plugins when needed | no market or sector entity earns its place yet |
| D31 | The data broker is just the data sources with their declared delays | no distinct behaviour |
| D32 | Ambiguities in an idea become parameters or variants with defaults and ranges; Claude asks only when it cannot; the note is stored | exploration instead of freezing |
| D33 | Strategy store: note, formula and any new components, parameters, lineage; runs found through the backtest store's index | no two-way links to keep in sync |
| D34 | New parameter values are the same strategy; changed logic is a new version linked to its parent; merges record several parents; no other family concept | lineage without bookkeeping |
| D35 | Learning walk-forward only, tuning included; samples built from the Context at learning time, so outcomes are usable once known; no gaps or purging beyond that | the as-of rule covers it |

### Backtests and comparisons (Phase 2)

| # | Decision | Why |
|---|---|---|
| D36 | A backtest spec holds everything needed to rerun it, including capital, broker profile and settings, datasets, code version, seed and AI outputs; it reruns exactly while the data it read is unchanged | self-contained and comparable |
| D37 | Sweeps over any strategy parameter or environment setting by a short declaration; results judged across whole ranges, beside the walk-forward result (D53) | parameter and environment studies |
| D38 | Backtests compare on whatever differs between their specs; mixed comparisons are flagged; paired statistics use the shared period | the default definition; changeable later |
| D39 | Range metrics, uncertainty bands, baselines (benchmark, risk-matched benchmark, naive version, cash) and Monte Carlo, all as information | fair comparisons without gates |
| D40 | Custom metrics computed for every backtest, old ones included | metrics comparable across all strategies |
| D41 | The viewer is separate and only reads; you choose what to show; sweeps show their walk-forward result and their whole range by default; an interactive viewer comes later, as part of the GUI (E15) | |
| D42 | No sealed periods; a clean test, if wanted, by keeping a period aside or by forward tracking | exploration first |

### Future (Phase 2)

| # | Decision | Why |
|---|---|---|
| D43 | Strategies can hold and create strategies; the requirements of §7.10 shape the design now | the AI-overseer direction |
| D44 | Nothing is hidden from AI or pretrained models (no masked dates or names); their knowledge of history is a known limitation | hiding judged pointless |

### Kept from v2

| # | Decision | Why |
|---|---|---|
| D45 | Own engine core rather than building on `vectorbt`, `backtesting.py`, NautilusTrader or LEAN (§8.2); `vectorbt` as a cross-check (E11) | the information layer, the knowability rules and the run records must live inside the loop; engines disagree on high-turnover strategies, and undocumented defects have been reported across open-source engines (Yin and others 2026) |
| D46 | Event-driven over a merged clock; vectorised across instruments | any schedule, any data arrival; a daily run stays fast |
| D47 | Components computed over the whole history when they depend only on data, step by step when they depend on the run; the system decides from their declared inputs; trusted through look-ahead tests (§7.4) | speed with the same guarantee |
| D48 | Compositions, model-driven templates, meta-strategies, event-driven and forecast-only strategies, all written as formulas; logic no component expresses becomes a new component the formula names (D81) | any idea in its shortest form; if the spec format starts growing a programming language inside it, write a component instead |
| D49 | First data: US ETFs and stocks with large stocks of other markets, daily and one-minute (D77), ALFRED macro, synthetic data of every kind | free and clean; one real revised dataset proves the model early |
| D50 | Intraday designed for from the first commit | it will come |
| D51 | No broker execution, paper or live, for now | not wanted now |
| D52 | Technology chosen in Phase 3, after the design (§8; D58 to D72) | design first |

### Agreed in v5

| # | Decision | Why |
|---|---|---|
| D53 | Every choice of settings, models or variants is made walk-forward, from the past only; a sweep reports the walk-forward result, the settings chosen over time, and the range view | no future information in the system's choices, by default |
| D54 | Results are shown per environment setting by default and pooled on request; walk-forward never chooses an environment setting | your choices and the market's conditions are different questions |
| D55 | Strategies do not run SQL; questions across many subjects are features computed beforehand; DuckDB serves analysis and the GUI | one way to read data; keeps the core simple and fast |
| D56 | The engine (one run) and the backtester (many runs) are separate layers; inner backtests reach strategies through the Context | v3's layers put the backtester below the metrics and stores it calls |
| D57 | No linters or type checkers, including v3's static look-ahead lint | your decision; look-ahead is caught by the information layer, the time rule and the look-ahead tests |

### Technology (Phase 3)

| # | Decision | Why |
|---|---|---|
| D58 | Python on a Rust core, built after a simple Python prototype; the prototype is the reference during the port, then retired | intraday speed and shared data from the first version; the prototype gives the overall picture first |
| D59 | The core, in Rust, holds the engine, broker, point-in-time index, the strategy runner, building blocks and other additions, screening mode, parallel runs and the recording; Python holds data, features, models, metrics, reports, the command line and notebooks; Arrow passes tables between them | you build on Rust, so strategies and additions are Rust too; Python for its ecosystem |
| D60 | Python 3.14 from python.org; one environment for the whole project, `archive/infrastructure/.venv`, with libraries installed by pip from `archive/infrastructure/requirements.txt`, at exact versions | supported by every library in the stack; 3.15 is too new for some |
| D61 | Data in Parquet files, one copy per dataset, corrected in place; no dataset versions; every edit logged; a backtest that read data edited after it ran is flagged; meaningful names | one dataset instead of near-identical copies, at the cost of exact reruns after an edit (§8.4.2) |
| D62 | Raw downloads kept as received | cleaning can be fixed and rerun; vendors change history |
| D63 | Reliability as a 64-bit field of named flags, `reliability` | resolves O13 |
| D64 | Definitions as YAML or JSON files in git, checked by classes exported as JSON Schema; a strict YAML reader | readable, comparable and checked, with no silent conversions (§8.4.1) |
| D65 | Records in an analysis database (DuckDB) with bulky parts in Parquet; settings, metrics, a daily curve and trades kept for every run, the full recording on demand by rerun, exact while the data is unchanged; not in git | linking, grouping and pooling as queries; small storage |
| D66 | One recording format: the event stream feeds live views, saved records and replay; the GUI's technology is chosen when it is built | the part of the GUI the core must produce, fixed early |
| D67 | Runs go in parallel as threads sharing one copy of the data; calls into Python for models are batched where the results cannot differ, across runs too; seeds by run id | speed and memory, especially on Windows |
| D68 | Reports in Markdown with PNG charts; notebooks in marimo; a `typer` command line answering in JSON; a short `CLAUDE.md` and the skill | what Obsidian shows reliably; reproducible notebooks; reliable for Claude |
| D69 | Native on Windows, in one project folder: a git repository on your PC, not hosted; `tzdata`; the file-naming rule | your setup |
| D70 | A performance budget with numbers, held by benchmarks (§8.7) | speed is a requirement only if it is measured |
| D71 | No database servers; no Numba | nothing to run; Rust covers the hot loops |
| D72 | Walk-forward defaults: the previous 5 years as the training window, expanding from the start of the data once it holds a 6-month minimum, then rolling; re-chosen each January, and at any frequency down to every bar when varied; choosing the centre of the best-performing region (plateau centre); every walk-forward result states its rule, window and re-choice frequency | a sensible start, always visible |

### Defaults confirmed in v5

| # | Decision | Why |
|---|---|---|
| D73 | Default retail broker profile for US ETFs: deliberately pessimistic, calibrated later: a per-order fee with a minimum; half-spread of 1 basis point for the most liquid funds, 3 to 5 for sector funds, 10 or more for thin ones; slippage of 2 basis points for market orders at the open and more for stops (start at 5); whole shares | formerly O4; pessimistic so results are not flattered |
| D74 | Default penetration and fill-probability logic for limit orders: penetration of one tick; fill probability off | formerly O5; a bare touch rarely fills a waiting order |
| D75 | Starter macro series: CPI, core CPI, payrolls, unemployment rate, GDP, industrial production, fed funds rate, 10-year and 2-year Treasury yields | formerly O12; a starting set, extended at any time |

### Knowability, refined

| # | Decision | Why |
|---|---|---|
| D76 | Worst and best case are the true limits of a whole run, found by branching and merging; the run itself, walk-forward choosing and the look-ahead tests use a bar-by-bar rule, cautious by default | a bar-by-bar rule gives no limit across a run, and a rule that looks across the run would use the future |

### Data sources

| # | Decision | Why |
|---|---|---|
| D77 | US one-minute bars: the Hugging Face set `mito0o852/OHLCV-1m` (Finnhub; every US ticker, 1992 to March 2026, raw prices, extended hours, delisted companies included), then Alpaca (SIP, from April 2026 on; from 2016 as a cross-check). Other markets: IBKR through TWS in read-only mode (India, Hong Kong, China A, Australia, Singapore, the UK and the Netherlands, as far as the account's data covers), which also cross-checks the US. TradingView for raw daily prices, with splits and dividends from its raw and adjusted series; Tiingo as a further cross-check; Stooq dropped. Raw downloads in `archive/data/raw/<source>/` | free; decades of minute bars in hours instead of weeks |
| D78 | Market data under `archive/data/market/<country>/`, stored under one identifier per security, never per ticker; ticker history and security-to-company links in `securities`; splits and dividends in `corporate_actions`; minute bars one file per month with every security, sorted by security then time; daily bars one file per year; the source of each bar a column | tickers are reused and renamed; reads of a few securities and of the whole market are both fast; a correction rewrites one month (§6.2, §8.4.2) |
| D80 | Market data in three tiers. **Raw:** downloads as received (`archive/data/raw/`). **Refined** (`archive/data/refined/<country>/`): built from raw by a recorded script, in the D78 layout; point-in-time universe, every security that was ever in it kept for its whole life; every value checked against every independent source available, with each check's result stored per bar and per day; nothing dropped, filled or fixed without a record. **Gold** (`archive/data/market/<country>/`): refined, and also every daily value agreed by at least two independent sources; every minute bar checked against a second minute source; every corporate action confirmed by two sources or by the price change; the total-return index matching vendors' adjusted series within 0.1%; a third-source spot sample passed; every traded day present or its absence explained; every failed check resolved or kept flagged after review. A dataset enters a tier only when it passes that tier's checks. Changed for the S&P 500 set by D87: gold is built from raw directly, and the refined tier is not rebuilt | one name for "checked as far as we can now", another for "trusted", so research never mistakes one for the other |

### Models

| # | Decision | Why |
|---|---|---|
| D79 | Models learn from changes and ratios by default, not index levels; a model can also receive the raw price as written, as text or digits | 2% is 2% whenever a history began; people's biases about prices live in the digits (§7.4) |

### Strategies as formulas, November 2026

| # | Decision | Why |
|---|---|---|
| D81 | Every strategy is a formula: a YAML or JSON file naming its components in sections that follow the decision loop: `reads` (the extract, which builds its Context), `schedule`, `features` (the transform), an optional `learn` section, `decide`, `risk` and `execution`. A rule-based strategy has no `learn` section. A strategy is itself a component, so formulas hold strategies. Logic no component expresses becomes a new component the formula names; the formula and its components' fingerprints identify the strategy exactly | one shape for rules, models and combinations; every part swappable; strategies compared setting by setting |
| D82 | Learning is built from the Context: at learning time T, samples pair past features with outcomes already known by T, or use the strategy's own experience as it happens. Nothing that looks forward exists inside a run. One learner interface covers models, adaptive rules, allocation across strategies and learned execution; walk-forward choosing of parameters across a sweep stays in the backtester | learning as a trader would, with nothing that could leak; one interface for every kind of learning |
| D83 | Securities have permanent names you can read: country, ticker when first seen, first day seen (`US:FB@2012-05-18`), given once from a registry that only grows; a name given twice is counted as a fault (amended by D100; it was "`.2` on a clash"); companies named the same way, with SEC's CIK beside them; tickers, exchanges, FIGI and CIK are dated links to the name | stable like CRSP's PERMNO, and readable; ticker and exchange identify only a listing on a date |
| D84 | Each dataset folder holds `file_identifiers.parquet`, one row per file with its fingerprint; the analysis database keeps a copy, and a `data read` table per run | the runs that read changed data are one query |
| D85 | The trader is never limited for speed: a learner is written once in Python, may read anything its Context offers (its own positions, fills and decisions included) and learns whenever it declares; the core asks it at every decision. The system speeds this up on its own only where it can prove the results identical (predictions computed before the run when no input comes from the run; ONNX exports run inside the core; batched calls), keeps each fast path equal to the plain one by a parity test, and reports the time a slow path costs | swappability and expansion come first; speed is the system's job, never the strategy's |

### Layout, November 2026

| # | Decision | Why |
|---|---|---|
| D86 | `development/` holds only the product, as flat as the tools allow (`development/dokimos/`, `development/rust/`, `development/tests/`), and nothing before it holds real code: no placeholders, no empty folders, no unused libraries. Setup that is not the product (build files, the Rust version pin) lives in `archive/infrastructure/`. Tests sit apart from the product's code and are run by hand; nothing runs them on commit. The package, the core and the tests start in stage 2 | only what is needed, where it belongs; a build from `archive/infrastructure/` into `development/` was tried and works |

### Order of work and the gold dataset, November 2026

| # | Decision | Why |
|---|---|---|
| D87 | The gold dataset is built first, before the prototype: S&P 500 members and SPY, one-minute and daily bars, 2021-01-04 to 2026-03-31. It is rebuilt from the raw downloads by a data pipeline (one file, or a few small ones), structured so other kinds of dataset can be added later, but coded only for this one. The refined set is not repaired: it stays as a reference until gold replaces it, so gold no longer passes through refined (D80). A minute with no bar counts as no trade. The data folders hold only data (the data pipeline's code lives in `development/`: D89): no logs, run outputs or folders of check results; checks are added one at a time, and only those needed | the refined set was built by scripts that are gone, carries flags with no written meaning, and was never reviewed; everything else is judged on this data, so it comes first and is built in the open |
| D88 | How the data pipeline decides. It compares the raw sources value by value and weighs them by a stated trust. It holds no fixed belief about any one case: whether a value is real or an artefact is judged from what the sources show, and the answer can differ from one dataset or period to the next. Every choice is kept beside its value. It keeps apart when a thing happened and when it became known, and each field keeps its own nature (D12) | the truth cannot be checked beyond the sources, so the dataset states what each source said and how it chose; a rule written for one case would not carry over to other kinds of data |
| D89 | The data pipeline's code lives directly in `development/`: one file, or one folder when it has several. `development/` holds the final program and nothing else. Its folder, `development/pipeline/`, was laid out with empty files on 2026-11-10, ahead of the code, at your request: the one exception to D86 | your decision; resolves O21 |
| D90 | A one-minute bar is one row with one time: `security, start, open, high, low, close, volume, trades`. The whole bar is known at the minute's end. A longer bar's open is known at the end of its first minute. This amends D12 | the sources give a minute bar one time; "known at the start" is early whenever the first trade comes late in the minute (7.7% of regular-hours minutes have no bar at all); agreed on 2026-11-11 (§7.3) |
| D91 | Daily bars keep the official open, high, low, close and volume from the daily sources and add `open_known_at` and `close_known_at`, worked out from the minute bars. They are not rebuilt from minute bars; each kind of bar checks the other | the official open and close are single auction trades that a minute bar does not isolate: minute bars give the close exactly on 24.8% of stock-days from the last regular minute and the open on 89.0%; the close was published late on about 30% of stock-days until 2023 (§7.3) |
| D92 | The decision time is free: any moment at or after the `known_at` of what the decision uses, inside trading hours or not. The fill is the first execution point after it. A decision is never moved to the next bar's start | your rule; otherwise a decision made after the close waits for the next open and fills one bar late (§7.2) |
| D93 | The set built now is called the refined dataset and goes to `archive/data/refined/sp500/`: checked as far as the downloads allow, every choice recorded. Wherever D87 to D92 say "gold", read "refined". The gold dataset is a later, cleaner set made with more data, in `archive/data/gold/` (E25). TradingView's daily bars are kept as a source | your decision on 2026-11-11: the downloads cannot settle everything (lone highs and lows, the exact time of an auction), so the honest name is the tier D80 already defines. TradingView is the only second daily source with unadjusted prices on a third of stock-days |
| D94 | A feed delay is a setting of the broker, not part of a dataset's known time. A dataset states when a value appeared in public and assumes nothing about a trader's delay. Amends D6 and D12, §6.1 and §6.4 | your decision on 2026-11-11: the delay belongs to the trader's feed, not to the data |
| D95 | A one-minute bar ends at its last instant, the 59th second, just before the next minute starts, so a decision made at a bar's end fills at the next bar's open. A fill at the day's open or close needs a decision made before the session's open or close; the auctions' own cut-off times are not simulated for now | your decisions on 2026-11-11; they settle the same-instant fill the last build left open, and O23 |
| D96 | A known time is never made up. Where no source gives one it stays empty, and the record is usable from the day it takes effect, never before. A date without a clock time counts as known at the end of that date in the market's own time zone. The daily known times are found from the minute bars with a 30-minute search; where no minute is exact, the latest near-enough minute is taken; a close with none is not served before 20:00 that day | your decisions on 2026-11-11; the old set stored a guessed "close plus ten minutes" on 15,308 rows as if it were a time |
| D97 | In the refined set, sources and doubts are plain readable columns: `source`, and `doubts`, a list of short names explained in a legend. This replaces the single field of numbered flags (D11, §8.4.2) for this set. Minute bars carry only the standard columns besides, and a bar's session is worked out when read | your decisions on 2026-11-11: nobody could read the old set's flags, and the doubts show what the gold set must improve |
| D98 | How a value is chosen between sources. Two values that are different things are both kept. A source that holds a fraction of a day is not heard that day. A value is accepted when a daily source and the minute bars agree, exactly first, then within a small margin (one cent or 0.01% of the price; 0.1% between the two minute sources). A daily high or low never seen in the minute bars keeps the official value with a doubt, and a gap over 1% gets a second opinion from outside the downloads; no order ever fills at such a price. No dividend is dropped: each is counted by source and checked against IBKR's two series | you asked for a clear rule and accepted a small margin; measured on the whole window (§7.3) |
| D99 | The pipeline's layout: the steps are the big folders (`collect`, `standardise`, `identify`, `reconcile`, `validate`, `load`, `datasets`); inside each, one folder per kind of data (`market`, later `news`) and a general part every kind reuses. A file is created when it is written. Every read names its columns and its period, files are found by pattern, and each refined file records the raw files it came from. Each step checks its own result; one switch turns the checks off. This replaces the layout created empty under D89 | your design and requirements of 2026-11-11: nothing written twice, and a build that survives raw data that grows or changes |
| D100 | How the pipeline tells securities apart (the identify step). It works only on the tickers a recipe asks for and the tickers their rename records lead to. A ticker's traded days are divided into stretches where a rename record says the ticker changed hands, and where the ticker is silent for a long time (63 sessions proposed, about the exchanges' own 90 calendar days); rename records join stretches into securities. Silence is a sign, not a proof, so every first or last day that rests on the bars alone carries a doubt. A when-issued line is not part of a security. A first or last day outside what the bars show stays empty. Each table description lists the doubts its rows can carry, with their meaning. Amends D83: a name given twice is a fault, not a reason for `.2` | checked on 2026-11-14 in the bars and against public sources: a ticker can pass to another company with no pause (CB 2016, IAC 2020), one company can be silent for 30 sessions (LK 2020) and two unrelated ones follow each other in 31 (AI 2020). Details: `archive/refined-dataset-plan.md`, part 7, step 6 |

---

## 12. Decisions open

Each has a recommended default so work can proceed; change it before the stage it blocks.

| # | Decision | Recommended default | Blocks |
|---|---|---|---|
| O2 | Data for individual stocks (delisted names, historical index membership, fundamentals with filing dates; all paid) | check whether your university gives WRDS access (CRSP and Compustat), and whether its licence allows personal research, which academic licences often don't; otherwise Norgate Data (Windows; includes delisted securities and historical constituents); alternatives Sharadar, EODHD | E2 |
| O6 | Probability rule for unknowable cases and its calibration | the cautious rule until calibrated on finer data (E20) | E20 |
| O7 | Regime catalogue | the labels in §7.8: the 20% bear rule, the 200-day trend, realised-volatility terciles, the 3% inflation line, the named episodes | Stage 5 |
| O8 | Base currency, taxes, access | research in USD, before tax. In the EU, and to a varying degree the UK, retail investors usually cannot buy US-domiciled ETFs (KID requirements), so implementation may mean UCITS equivalents with different costs | E1 |
| O9 | Forward tracking mechanics | an end-of-day job after the close, logging decisions | E1 |
| O10 | First news source | Alpaca news (Benzinga, from 2015) if you have an Alpaca account; GDELT as a free alternative | E5 |
| O11 | Start archiving sources that only show current values | yes, as soon as you have one in mind (for example finviz or tradingeconomics): their history cannot be bought back later | E0 |
| O18 | How to treat runs with many unknowable cases: exact splitting with merging (D76), a cautious and an optimistic run, or marking a run unknowable above a set number of cases | D76 as written, until you decide (cautions in §7.6) | Stage 3 |
| O19 | How finely the edit log names what changed: per month file, or per security and month | per security and month, so fixing one security flags only backtests that read it | Stage 2 |
| O20 | Whether to build the Python prototype (stage 1) at all | decide once the gold set exists; a small one, as the independent reference the Rust core is checked against | Stage 1 |
| O22 | What is still open in the refined set's design | settled by D90 to D99, except the few smaller points `archive/refined-dataset-plan.md` lists as open | the step that needs each |

Resolved: O23, auction timing in the engine (the daily bar stores when its open and close became known, D91; the decision time is free, D92; a decision after the session's close never gets that close, and the cut-off times are not simulated, D95); O21, where the data pipeline's code lives (directly in `development/`: D89); O1, the first data sources, and O17, intraday data (IBKR and TradingView, with Tiingo as the cross-check: D77; the design takes any source as an adapter, so this only decides what is built first, §9); O3, the technology stack (§8); O13, the format of reliability (§8.4.2); O14, automatic tests (they run on your PC; the repository is not hosted); O15, backups (none); O16, walk-forward defaults (D72); O4, O5 and O12, confirmed as D73 to D75.

---

## 13. Risks and known limitations

### Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| The build never reaches the floor: breadth before depth | high | high | the floor (stages 0 to 7) with pass or fail tests; use, don't extend; backlog items pulled in only by strategies |
| Over-generalising: a framework for everything that finishes nothing | medium | high | generality only in interfaces and schemas; every abstraction exercised by a real or synthetic case in the floor |
| A look-ahead bug passes the checks | medium | high | structural defences (the information layer, the time rule); planted bugs as permanent self-tests |
| Engine or broker bugs | medium | high | accounting invariants; golden scenarios; knowability bounds on synthetic ticks; the `vectorbt` cross-check |
| Errors in free data | medium | medium | ingest checks; a second source; flags in reliability and reports |
| Claude drifts from its working rules across sessions | medium | medium | `CLAUDE.md` and the skill; the rules that matter enforced in code |
| Large sweeps are slow | medium | medium | screening mode, caching, parallel runs; size and compute shown before running |
| Time competes with other commitments | high | medium | stages sized and independently useful; the floor can pause between stages without decay |

### Known limitations (accepted)

- **AI knowledge of history.** Claude writing strategies, pretrained models used as features, and a future AI overseer all know how history went up to their training cutoffs. Nothing is hidden from them; results on periods they know carry that knowledge.
- **What bars hide.** The order of events inside a bar, trading halts, and queue position. Unknowable cases are bounded by worst and best case; queue position needs order-book data.
- **Statistical precision.** Twenty years of daily data pins a Sharpe ratio only to about ±0.2; the uncertainty bands show it. The first gold set spans 5.2 years, which gives about ±0.44.
- **Retail scale.** No market impact or volume limits, so results do not hold for large capital.
- **Learned execution.** A policy learned against the broker model exploits its optimism; check it under stricter broker settings.
- **Data loading.** Timestamp conventions, time zones and session definitions are set per source when it is added; a mistake there propagates.
- **Index membership dates.** The free histories give the day a change took effect, not the day it was announced. Membership is therefore known from its effective day, and the gap between announcement and effect cannot be studied.
- **Licences.** The Hugging Face minute set states no licence. Its data stays on this PC and is never published with the project.

### Build rules

- **Look-ahead:** if a planted look-ahead bug still passes after one structural fix, stop feature work and redesign the failing foundation.
- **Scope:** feature work past the floor that no strategy asked for is stopped on sight.
- **Abstraction:** any interface that no case in the floor uses is removed before stage 7 ends.

---

## 14. Reading list

Reference as needed:
- Ledoit and Wolf (2008), a robust test of Sharpe-ratio differences; Politis and Romano (1994), the stationary bootstrap; Politis and White (2004), choosing the block length.
- Grinold (1989), *The Fundamental Law of Active Management*.
- Pardo (2008), *The Evaluation and Optimization of Trading Strategies*: walk-forward analysis.
- Mincer and Zarnowitz (1969), forecast calibration; Clark and West (2007), comparing nested forecasts.
- Corwin and Schultz (2012); Abdi and Ranaldo (2017): estimating spreads from daily prices.
- Moskowitz, Ooi and Pedersen (2012), *Time Series Momentum*: the replication target.
- Shumway (1997), delisting bias.
- Glasserman and Lin (2023): look-ahead bias in language-model return predictions (the known limitation in §13).

Cited in v1 and not yet verified (check before relying on them):
- Gençay (2026), arXiv 2608.27734: a leaky oracle that passed the statistics, which is why look-ahead must be caught by structure.
- Zhang, Li, Peng and Chen (2026), arXiv 2605.23959: decision-time leakage.
- Yin, Miki, Lesnichenko and Gural (2026), arXiv 2603.20319: implementation risk across backtesting engines.

---

## 15. Glossary

| Term | Meaning |
|---|---|
| Information | anything DOKIMOS studies: a record with value, reliability, subject, start, end and `known_at` |
| `known_at` | when a piece of information became known: the earliest moment a trader could have used it |
| Start, end | when an event happened, or the period a value describes |
| Subject | what a piece of information is about; for market data, one security |
| Reliability | how far a value can be trusted: a field of named flags |
| Revision | a new record for the same fact with a later `known_at`; the old record stays |
| Retraction | a new record marking a fact withdrawn |
| Correction | a fix to a value that was never real; it replaces the value in the dataset and is logged |
| Edit log | one row per change to a dataset: what changed, and when; it flags the backtests that read edited data (§8.4.2) |
| Back-adjusted prices | past prices rewritten for later splits and dividends; never stored (§6.6) |
| Look-ahead | using information before its `known_at` |
| Point-in-time | as it was known at that moment |
| Survivorship bias | testing only on instruments that still exist today, which hides the ones that failed |
| Context | a strategy's view of all information as known at the decision time |
| Component | a registered building block with declared inputs, typed parameters and a fingerprint of its code: a feature, outcome, learner, decision part or execution policy |
| Formula | a strategy's YAML or JSON file, naming its components in sections (§7.5); with its components' fingerprints it identifies the strategy exactly |
| Learner | the component of a learn section that turns outcomes, or the strategy's own experience, into a fitted state |
| Outcome | what actually happened over a horizon after a time; known only at the horizon's end, built from the Context when a strategy learns, and used to score forecasts |
| Walk-forward | choose or train using only the past, use the result on the following period, roll forward; the default for every choice (§7.7) |
| Range view | every setting declared before a sweep, run over the whole period: how the range does as a whole, and which settings do best overall and under which conditions |
| Decision grid | the times at which a strategy can decide |
| Execution point | the open or the close of a bar of the broker's data for an instrument, where orders can fill |
| Time rule | `fill time > decision time ≥ known_at` of every input |
| Execution policy | the part of a strategy that turns decisions into orders |
| Broker profile | a named bundle of broker settings: fees, spreads, slippage, latency, fill assumptions |
| Latency | the delay between a decision and its fill, counted in execution points |
| Penetration | how far the price must go through a limit for the limit order to fill |
| Fill probability | the chance a reached limit order actually fills; switchable logic |
| Knowable | a result that every price path fitting the bar would give |
| Unknowable case | a result that differs across fitting paths; settled by finer data or a switchable rule |
| Cautious rule | settling each unknowable bar by the branch with the lower result at its close; the default for the run itself |
| Worst case, best case | the lowest and highest final equity of a run over every combination of outcomes its unknowable bars allow (§7.6) |
| Bracket | a stop and a target where filling one cancels the other |
| Total-return index | prices with dividends reinvested, built forward in time |
| Sweep | many runs over declared ranges and combinations of parameters and environment settings |
| Variant | a structural choice (exit rule, universe, model) declared as a parameter |
| Lineage | the links from a strategy to the strategies it came from |
| Range metrics | statistics across a sweep: median, worst 10%, share beating the benchmark, smoothness |
| Uncertainty band | the interval around a metric or a difference that sampling noise allows |
| Comparability | backtests compare on whatever differs between their specs |
| Naive version | the simplest form of the same idea, shown beside the strategy |
| Risk-matched benchmark | the benchmark scaled to the strategy's volatility |
| Regime | a market condition used to slice results |
| Floor | the smallest complete system: build stages 0 to 7 |
| Prototype | the simple Python version of the whole loop built in stage 1; the reference for the Rust core, then retired |
| Engine | runs one backtest spec on a clock |
| Backtester | runs many: sweeps, walk-forward choosing, companion runs |
| Rust | a compiled language, fast and strict, used for the core and its decision and execution components (§8.3) |
| PyO3, maturin | the tools that let Python call Rust and build the two together |
| Arrow | a standard in-memory layout for tables, shared without copying between Python and Rust |
| Parquet | the standard compressed file format for large tables |
| YAML | a plain-text format for structured settings, readable by people and programs |
| JSON Schema | a standard machine-readable description of what a valid settings file contains |
| Fingerprint | a short code identifying a definition's exact content |
| Analysis database | the DuckDB file holding the records of runs, with bulky parts in Parquet (§8.4.3) |
| Recording | the stream of events a run produces, for live views, saved records and replay (§8.4.5) |
| Performance budget | the speeds the stack must reach, held by benchmarks (§8.7) |
| Phase | a design phase: 1 information model, 2 architecture, 3 technology |
| Stage | a build stage, 0 to 7 |
| CAGR | compound annual growth rate |
| Maximum drawdown | the largest fall from a peak to a later trough |
| Sharpe ratio | average excess return divided by its volatility, annualised |
| Basis point | one hundredth of a percent |

---

## 16. Changes from v3

v4 was a draft and is not carried forward. v5 starts again from v3 and applies only what was agreed in discussion.

**Fixes**
- The design-status line at the top is completed.
- Results are shown per environment setting by default and pooled on request. The §3 card no longer pools zero-slippage runs with realistic ones (D54).
- The backtester is split into the engine (one run) and the backtester (many runs), because v3's layers put it below the metrics and stores it calls. Inner backtests reach strategies through the Context (D56).

**Agreed changes**
- Walk-forward choosing is the default for every choice. Sweeps report the walk-forward result, the settings chosen over time, and the range view (D53). The §3 example and card are redrawn.
- v3's "exploration bias" limitation is removed: the plan does not treat your judgement as something to guard against.
- Strategies no longer run SQL: `ctx.sql` is removed, and questions across many subjects become features (D55).
- No linters or type checkers, including v3's static look-ahead lint (D57). The layer rule stays, without an automated check.
- Noise runs are added to the backlog as high-priority future work (E22).

**Technology: Phase 3 done (§8)**
- Python on a Rust core, after a simple Python prototype (D58, D59).
- Data in Parquet files with a version list per dataset; raw downloads kept; the validity format fixed, resolving O13 (D61 to D63).
- Definitions as YAML, checked by classes exported as JSON Schema; records in an analysis database; one recording format for live views, saved records and replay; GUI technology chosen later (D64 to D66). The sweep format is fixed (§8.4.1).
- Parallel runs, reports and the command line, Windows, the performance budget, no servers (D67 to D71).

**Build and backlog (§9, §10)**
- Stage 1 is now the Python prototype. The engine and broker are built in Rust in stage 3 and checked against it. Eight stages, about 18 to 26 weekends.
- The engine handles intraday data from the first version. E9 is now the intraday data source, E15 is now the GUI, and E22 (noise runs) and E23 (an MCP server) are added.
- Open decisions: O1, O3 and O13 resolved; O14 (automatic tests), O15 (backups) and O16 (walk-forward defaults) raised and resolved; O17 (intraday data) added.

**Later in v5**
- O4 (cost defaults), O5 (limit-order fills) and O12 (starter macro series) confirmed as D73 to D75.
- No `uv`: Python from python.org, one environment, `archive/infrastructure/.venv`, and `pip install -r archive/infrastructure/requirements.txt` (D60).
- Strategies and additions are written in Rust, like the core; Python keeps data, features, models, metrics and reports (D59, D67).
- Definitions can be YAML or JSON (D64).
- Walk-forward defaults decided, and stated on every walk-forward result (D72).
- The project is a git repository in a folder on your Windows PC, not hosted (D69).
- The GUI's screens now carry their visuals, with the runs those visuals need (§8.4.4). The floor, the recording and the reports are unchanged.
- Worst and best case are now the true limits of a whole run, found by branching and merging. The run itself keeps a bar-by-bar rule, renamed cautious, because a rule that looks across the run would use the future (D76).

**Data storage, November 2026**
- No dataset versions: one copy per dataset, corrected in place, with an edit log; backtests that read edited data are flagged and rerun exactly only while their data is unchanged (D10, D36, D61). The fact-revision views are renamed latest known revision and all revisions (D8).
- Market data stored under one identifier per security, in `archive/data/market/<country>/`, with its layout fixed (D78). Edit-log granularity open (O19).
- Validity renamed reliability, a field of flags only; no uncertainty columns (D11, D63).
- Back-adjusted prices computed at read on request (D16). Models learn from changes, and can receive the price as written (D79).

**Intraday earlier, November 2026**
- Real one-minute bars arrived early, so they come in from the prototype on: the prototype reads the refined S&P 500 and SPY minute bars, fills on minute execution points and measures intraday speed; stage 2 declares the minute series first; stage 3's drill-down is also checked on real minute bars; stage 7 adds an intraday first strategy. Nothing was removed; E9 now covers only data finer than one minute, and S&P 500 stocks move from later to the first version.
- The prototype lives in `research/prototype/` and trains walk-forward on 2 years; folders: `research/` for what is being researched, `development/` for what is decided (§7.15).
- File identifiers: `file_identifiers.parquet` per dataset, with a copy and a `data read` table in the analysis database, so the runs on changed data are one query (D84, §8.4.2, §8.4.3).
- Securities get permanent names you can read, such as `US:FB@2012-05-18`, from a registry that only grows (D83, §6.2); strategies stay `S-0004`.

**Strategies as formulas, November 2026**
- A strategy is a formula of sections following the decision loop: reads, schedule, features, an optional learn section, decide, risk, execution (D81, §7.5, §8.4.1). Rules and models are the same shape; new logic is a new component the formula names; code strategies without a formula are gone.
- Nodes are split into kinds with their own interfaces: features (pretrained models included), outcomes, learners, and the decision and execution parts (§7.4). Targets become outcomes, built from the Context when a strategy learns, so nothing forward-looking exists inside a run (D82).
- One learner interface covers models, adaptive rules, allocation across strategies and learned execution; walk-forward choosing of parameters stays in the backtester (D82).
- "Vectorised or step by step" becomes a rule the system applies: computed once when a component depends only on data, step by step when it depends on the run (D47, §7.4).
- Package folder `nodes/` renamed `computation/`; a strategy's folder holds its formula and any new components it introduced (§7.15).
- Walk-forward: the training window expands from a 6-month minimum until full, then rolls; the re-choice frequency can be anything down to every bar, and is swept in the prototype (D72, §7.7).
- The trader is never limited for speed: one plain path that works for any learner, and speed-ups the system applies on its own only where the results are provably identical, each held by a parity test; slow paths are reported, never refused (D85, §7.4).

**Layout, November 2026**
- `development/` holds only the product, flat: `development/dokimos/` (was `development/code/src/dokimos/`), `development/rust/`, `development/tests/`, `development/configs/`, `development/schemas/`. The build files and the Rust version pin move to `archive/infrastructure/` (D86, §7.15).
- No commit hook: the tests are run by hand while code is written, and the self-tests' quick subset and full suite likewise, instead of on every commit and nightly (§7.9, stage 6).
- Stage 0 no longer builds a package calling an empty Rust core; it starts in stage 2 with the first real code. Stage 0's done-when list is the environment, the keys and `CLAUDE.md` (§9).
- The "read first" papers are removed (Arnott, Harvey and Markowitz 2019; López de Prado 2018; Lo 2002), with Stage 0's reading item: their ideas are already in the design, and nothing built depends on them (§14).

**Order of work, November 2026**
- The gold dataset for the S&P 500 (2021-01-04 to 2026-03-31) is built first, from raw, before the prototype; the refined set stays only as a reference (D87, §9). Nothing else in the design changes.
- Whether the prototype is built at all is open (O20).
- The old check outputs and logs were removed from `archive/data/`; the data folders hold only data (D87).
- The flow of market data changes from raw → refined → gold to extract → raw → transform → load → gold, one data pipeline (§7.3, D80, D88, stage 2). The data pipeline compares sources and records every choice, with no rule fixed in advance about single cases. It lives directly in `development/` (D89). Its extract step, the collectors, is built later; until then raw is taken as downloaded. The gold set's design is open (O22).
- Found while reviewing: auction timing matters to the engine (O23, against D26); membership has no announcement dates and the Hugging Face set has no licence (§13); the last build's review is read before each stage (§9).
- The explanation of the project for outside readers is `archive/docs/dokimos_explained.md` (§7.15).

**Bars and the time rule, November 2026**
- A one-minute bar is known as a whole at its end; the open is no longer known at the bar's start (D90, amending D12; §6.4, §7.2).
- Daily bars keep the official values from the daily sources and gain `open_known_at` and `close_known_at`, worked out from the minute bars; the measurements behind this are in §7.3 (D91).
- The decision time is free, checked only against `known_at`, and the fill is the next execution point after it (D92, §7.2).
- A form of the data that lets a model learn from when things became known is future work (E24).
- The set built now is named the refined dataset; gold is a later, cleaner set (D93, E25). Its complete plan is `archive/refined-dataset-plan.md`; §7.3 keeps the design in brief.
- A feed delay is a broker setting and no longer part of `known_at` (D94; §6.1, §6.4, §7.2, §7.6).
- A minute ends at its last instant, so a decision at a bar's end fills at the next bar's open; auction cut-off times are not simulated (D95, §7.2; O23 resolved).
- A known time is never made up: empty where no source gives it, and the record is usable from the day it takes effect (D96, §6.4).
- The refined set stores sources and doubts as readable columns, not numbered flags (D97, §8.4.2).
- The rule for choosing between sources, with a small margin, and the dividend check (D98, §7.3).
- The pipeline's layout by step and kind of data, and code that names its columns and periods (D99, §7.3, §7.15).
- How securities are told apart: rename records and long silences divide a ticker's days, silence only as a marked sign; a name given twice is a fault, no `.2` (D100, §6.2, §7.15; E26 for a sturdier source).
