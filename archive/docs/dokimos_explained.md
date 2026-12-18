<div align="center">

# DOKIMOS

**A research lab for trading ideas.**

Say an idea in plain words. See how it really behaves.

</div>

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a", "tertiaryTextColor": "#e2e8f0"}}}%%
flowchart LR
    idea["An idea,<br/>in plain words"]
    strategy["A strategy:<br/>parts with settings"]
    sim["The past, replayed<br/>as it was known then"]
    results["Thousands of runs<br/>across every setting"]
    compare["What holds up,<br/>and why"]
    idea --> strategy --> sim --> results --> compare
    compare -. "change anything, run again" .-> idea
```

Testing a trading idea properly is slow. Most of the time goes into plumbing: getting data, writing a one-off script, and guarding against the ways a backtest fools its author. Each idea ends up in its own script, so ideas are hard to compare and every variation costs more code.

DOKIMOS makes the careful way the fast way. This document explains what it is for, how it works, and why it is designed this way.

---

## What makes it different

| Any idea | Whole ranges | Real conditions | One place |
|---|---|---|---|
| State it in a sentence. An AI assistant builds the strategy from existing parts, and writes new parts, with their tests, whenever the idea needs one. Nothing has to be bent to fit. | Every vague word becomes a setting with a range. You judge the idea across all of it, not at the one setting that happened to look best. | Only what was known at the time. Fills only at prices the data shows. Costs on. Every choice made from the past only. | The same data, broker and metrics for every idea, and every run kept. Any two results can be compared. |

---

## From a sentence to a test

> *Buy SPY when it's dropped hard for a couple of days, sell when it bounces.*

Nothing in that sentence is precise, and nothing has to be.

| The phrase | Becomes | Range tried |
|---|---|---|
| "dropped hard" | a two-day RSI below a threshold, or two down closes in a row | threshold 5 to 20; drop 1% to 5% |
| "bounces" | a close above a short average, or a fixed target and stop | 3 to 10 days; target 1% to 5% |
| how to trade it | a market order at the next price, or a limit order just below the last close | 0.1% to 1% below |
| what trading costs | slippage on every order | 0 to 10 basis points |

One short declaration then runs every combination: 1,240 backtests here.

Had the idea needed something that did not exist yet, such as a new kind of stop or a new data source, it would have been written as a new part, tested, and used like any other. Every part is a plug-in, so the trader is never limited to what is already there.

---

## What you see

Results open in a visual interface. Each view answers one question.

```mermaid
%%{init: {"theme": "base", "xyChart": {"width": 760, "height": 340}, "themeVariables": {"xyChart": {"backgroundColor": "#0f172a", "titleColor": "#e2e8f0", "xAxisLabelColor": "#cbd5e1", "xAxisTickColor": "#64748b", "xAxisLineColor": "#64748b", "yAxisLabelColor": "#cbd5e1", "yAxisTickColor": "#64748b", "yAxisLineColor": "#64748b", "yAxisTitleColor": "#cbd5e1", "plotColorPalette": "#22d3ee"}}}}%%
xychart-beta
    title "Where the edge goes: one result, as realism is added (illustrative)"
    x-axis ["best setting", "+ fees", "+ spread", "+ slippage", "+ real fills", "+ doubt", "+ honest"]
    y-axis "Sharpe ratio" 0 --> 1.2
    bar [1.10, 1.02, 0.94, 0.81, 0.72, 0.66, 0.52]
```

The first bar is the result most backtests report: the best setting, picked with hindsight, at no cost. Each bar after it adds one layer of realism. The last bar is the honest one. The numbers are illustrative.

| View | The question it answers |
|---|---|
| Realism waterfall | Which assumption does this result rest on? |
| Range view | Does the idea work across its settings, or only at a lucky one? |
| Idea map | Are these variations different bets, or the same bet twice? |
| Period triangle | Does it depend on when you started? |
| Replay | Step through a run seeing only what the strategy could see. Does it do what you meant? |

---

## Why the results can be trusted

**One rule holds everywhere: nothing is used before it was known.** Every piece of information carries when it happened and when it became known, and they are often far apart.

| Information | It happened | It was known |
|---|---|---|
| A bar's open, a bar's close | at one moment | at that moment |
| A bar's high and low | somewhere inside the bar | only when the bar ended |
| A dividend | on its ex-date | when it was declared, weeks earlier |
| An inflation figure | in the month it describes | at its release, weeks later; revised after that |

> **fill time ≥ the time the order reached the broker ≥ decision time ≥ the time everything it used was known**

```mermaid
%%{init: {"theme": "base", "themeVariables": {"actorBkg": "#0f172a", "actorBorder": "#22d3ee", "actorTextColor": "#e2e8f0", "actorLineColor": "#64748b", "signalColor": "#64748b", "signalTextColor": "#64748b", "noteBkgColor": "#f59e0b", "noteBorderColor": "#b45309", "noteTextColor": "#0f172a"}}}%%
sequenceDiagram
    participant M as Market
    participant S as Strategy
    participant B as Broker
    M->>S: 9:30 · the open is known
    Note over M: The high and the low happen at<br/>moments a daily bar does not record.
    M->>S: 16:00 · high, low and close are known
    S->>B: 16:00 · a decision, from what is known so far
    Note over B: The close has passed.<br/>The next price is tomorrow's open.
    B->>S: next day, 9:30 · filled at that open
```

A strategy has one way to read data, and that way hands out nothing known later than now. The author cannot forget the rule, because there is no way around it.

**We run a whole suite of tests and checks for every strategy, to ensure the validity of the results provided.**

| When | Check | What it catches |
|---|---|---|
| Every run | The time rule, on every fill | an order filled before it reached the broker, or at a price its decision had already seen |
| Every run | One way in to data | a strategy reading data around the gate |
| Every run | Accounting | cash and positions that do not add up |
| Every run | Doubtful fills counted | a result resting on what a price bar cannot tell |
| Every part | Look-ahead test | a feature whose past values change when later data is removed |
| The platform | Planted bugs | strategies that cheat on purpose; every one must be caught |
| The platform | Known answers | holding SPY must reproduce its published return |
| The platform | Reruns | a stored run must give identical results again |

---

## How it is built

Ten layers, three jobs. Each layer stands only on the ones before it.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "clusterBkg": "#1e293b", "clusterBorder": "#334155", "titleColor": "#f59e0b"}}}%%
flowchart LR
    subgraph know["1 · What was known"]
        direction TB
        data["<b>Data</b><br/>raw downloads, cleaned<br/>into one trusted set"]
        info["<b>Information layer</b><br/>serves data as it was<br/>known at each moment"]
        data --> info
    end
    subgraph act["2 · What was done"]
        direction TB
        feat["<b>Features and learning</b><br/>the numbers and models<br/>a strategy asks for"]
        strat["<b>Strategy</b><br/>a formula: what to read,<br/>learn, hold and order"]
        broker["<b>Broker</b><br/>fills, costs, accounts"]
        engine["<b>Engine</b><br/>one backtest, on a clock"]
        feat --> strat --> broker --> engine
    end
    subgraph judge["3 · What is learned"]
        direction TB
        metrics["<b>Metrics</b><br/>return, risk, uncertainty"]
        stores["<b>Stores</b><br/>every strategy and run, kept"]
        bt["<b>Backtester</b><br/>many runs, choices<br/>from the past only"]
        ui["<b>Interface</b><br/>chat, visuals, reports"]
        metrics --> stores --> bt --> ui
    end
    know --> act --> judge
```

The strategy is the centre. It is a short file, a formula, that names everything it uses: the data it reads, the features to compute, whether it learns and how, what to hold and how to order. The other layers carry that formula out.

| Layer | What it promises |
|---|---|
| Data | nothing is dropped, filled or fixed without a record |
| Information layer | never returns a record known later than "now" |
| Features and learning | a value at time t uses only inputs known at t |
| Strategy | every vague part of the idea is a visible setting |
| Broker | fills only where the data supports it, after the decision |
| Engine | the same inputs give the same result, every time |
| Metrics | every number comes with its uncertainty |
| Stores | any run can be rerun from its record |
| Backtester | every choice uses the past only |
| Interface | plain language in; pictures, numbers and plain language out |

The parts that run millions of times, the engine and the broker, are written in Rust. Everything else is Python.

---

## The layers, one by one

The layers built so far, from the bottom up. Each chapter says what the layer does, why it is needed, how it works, and how it is checked.

---

## Data: one trusted set

Every result rests on the data, so the data comes first. This layer turns raw downloads from several vendors into one set, which every other layer reads. Its promise: **nothing is dropped, filled or fixed without a record.**

### Why raw data cannot be used as it comes

Data straight from a vendor looks clean. It misleads, and almost always in the direction that makes a strategy look better than it was.

| The trap | What goes wrong |
|---|---|
| Only the survivors | A list of today's companies leaves out those that failed or were bought. A test on it never meets a disaster. |
| A ticker is not a company | Tickers change, and pass from one company to another. Mixed up, two companies' prices become one. |
| Events move the price | A split divides the price, and nobody loses anything. Read as a fall, it is a crash that never happened. |
| Every vendor has faults | Gaps, duplicates and wrong prices. No single source can be trusted alone. |
| Prices come out late | The official close is often published minutes after the market closes. A test that uses it at once trades on a price nobody had yet. |

### How the set is made

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a"}}}%%
flowchart LR
    raw["<b>Raw downloads</b><br/>several vendors,<br/>kept as they came"]
    std["<b>Standardise</b><br/>one common form"]
    idn["<b>Identify</b><br/>which company<br/>each ticker meant"]
    rec["<b>Reconcile</b><br/>the sources vote<br/>on each value"]
    val["<b>Validate</b><br/>count what<br/>looks wrong"]
    load["<b>Load</b><br/>write the set<br/>and its record"]
    raw --> std --> idn --> rec --> val --> load
```

- **The raw downloads are never changed.** Each build makes the whole set again from them, and the same inputs give the same set, to the last byte.
- **Each value is chosen by a vote.** Where vendors disagree, the value most of them agree on is taken, and the disagreement is noted.
- **A correction is data with its evidence,** such as a company's own filing, never a line of code.

### What every value carries

| | |
|---|---|
| When it happened | the moment it describes |
| When it was known | the moment it became public: often later, sometimes much later |
| Where it came from | the source the vote chose |
| What is doubtful | a short note, such as "only one source" or "sources disagree" |

Every row left out is kept beside the set, with its reason. A legend explains every table, column and note in one sentence. A record of each build names every raw file it read and the code that read it, so anyone can tell exactly what made the set.

### The first set

The companies of the S&P 500, an index of about 500 large US companies, from January 2021 to March 2026:
- **every company that was in the index on any day,** those that later failed or were bought included;
- **every minute and every day of their trading;**
- **every split, dividend, spin-off and merger,** and who was in the index on each day.

### How it is checked

Checks count and list. They never stop a build; a person reads them and judges.

| Check | What it asks |
|---|---|
| Impossible values | is every price above zero, and does every bar's range hold its open and close? |
| Nothing early | can any value be used before it was published? |
| Other sources | do the set's prices and returns match sources it did not use? |
| Known answers | do values looked up by hand in documents come out as stated? |
| Broken on purpose | is each part of the code, broken one change at a time, caught by a test? |

### Limits

- **Announcements.** No source gives the day an index change, a split or a merger was announced, so each counts from the day it took effect.
- **Single trades.** The set holds bars, not each trade. Where the day's official high or low is never seen in its minutes, it is kept as the official record states it, and marked.

---

## Information layer: the past as it was known

Every other layer reads data through this one, and only through this one. It answers one question: *what was known at this moment?* Its promise: **it never returns a record known later than "now".**

### One question, at one moment

A figure is often published after the period it describes, and corrected later still:

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a"}}}%%
flowchart LR
    happened["<b>March</b><br/>prices rise"] --> first["<b>Mid-April</b><br/>March's inflation<br/>is published"] --> revised["<b>May</b><br/>the figure<br/>is revised"]
```

| A strategy asking in | Is given |
|---|---|
| late March | nothing yet |
| late April | the first figure |
| June | the revised figure, and the first one if it asks |

A strategy is handed a **Context**: the data it may read, and its "now". Every read goes through it, and it hands out only what was public by then. There is no other way to the data, so the rule cannot be forgotten or bent.

### Any data, described by itself

The layer is built around no one dataset. Each dataset comes with a short description of itself: what it holds, and which column says when each value became known. A new dataset needs a new description, not new code.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a"}}}%%
flowchart LR
    prices["Market prices<br/>+ its description"] --> layer
    economy["Economic figures<br/>+ its description"] --> layer
    next["Any later dataset<br/>+ its description"] -.-> layer
    layer["<b>Information layer</b><br/>one rule for all"] --> ctx["<b>Context</b><br/>at now"] --> strategy["Strategy"]
```

| Kind of data | For example | Counts as known |
|---|---|---|
| Prices | a minute or a day of trading | when the price is published |
| Memberships | which companies are in an index | from the day each one joins |
| Events | a dividend, a split, a merger | when it is announced |
| Revised figures | inflation, jobs, growth | at each release; each revision is kept |
| Reference tables | what a series measures | always: the layer says they are not tied to time |

Two more answers are worked out from these when asked:
- **The universe:** the companies a strategy may choose from on each day, as the index stood that day, not as it stands today.
- **The total return:** what holding a share returned, every dividend and event put back in, from what was known at that moment.

### Fast by design

Each run makes its own working copy of the data it reads, laid out so that what was known at any moment is found by halving, and read where it lies, without loading it into memory. The copy is deleted when the run ends.

| A read | Time |
|---|---|
| one company's last day of minutes | under a thousandth of a second |
| the last day of minutes of 600 companies | about five thousandths of a second |

### How it is checked

| Check | What it asks |
|---|---|
| A plain query | does every read give exactly what a simple, separate query on the files gives? |
| A nanosecond before | is anything served even a nanosecond before it became known? |
| Chance | the two checks above, at moments and for companies drawn by chance |
| Broken on purpose | is each part, broken one change at a time, caught by a test? |

### Limits

- **Release times.** Economic figures are dated by day, not by hour, so each counts from the end of its release day.

---

## Broker and engine: the past, replayed as if live

The **engine** replays the past on a clock. At each moment the strategy chose, it hands the strategy what was known then, and the strategy decides. The orders go to a simulated **broker**, which fills them against the prices that followed, charges what trading costs, and keeps the account. Their promises: **orders fill only where the data supports it, after the decision; the same inputs give the same result, every time.**

### One run

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a"}}}%%
flowchart LR
    clock["<b>Clock</b><br/>the next moment"] --> ctx["<b>Context</b><br/>what is known,<br/>and the account"] --> strategy["<b>Strategy</b><br/>decides"] --> broker["<b>Broker</b><br/>fills and costs"] --> account["<b>Account</b><br/>cash, holdings,<br/>every event"] --> clock
```

The time rule above holds on every fill: an order arrives after its decision, and fills at the first price after it arrives. An order decided at the close fills at the next open, never at the close it has just seen. A limit order fills only where the price went through its limit, not where it merely touched it. A cancel arrives the same way, and ends its order only once every price made before it is known: it never undoes a fill that came first, and never tells the strategy early that none came. A fill inside a bar becomes known as the bar ends, so nothing a decision is shown depends on what comes after it. The cash never goes below zero: an order the account cannot pay for is refused whole, as a broker refuses it.

It is fast enough to run thousands of times: five years of daily trading in a hundred companies, about 130 thousand orders, replays in about a second.

### What a price bar cannot tell

A bar sums up a stretch of trading in four prices: open, high, low and close. It does not say whether the high or the low came first. Usually that does not matter. When it decides the result, such as a stop and a target both reached in one bar, the broker settles it, and says so:

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a"}}}%%
flowchart LR
    bar["A bar that cannot<br/>tell the order"] --> finer{"Finer data<br/>for its time?"}
    finer -- yes --> settled["Settled on it,<br/>known as the bar ends"]
    finer -- no --> rule["Settled by a rule:<br/>the cautious outcome,<br/>by default"]
    settled --> counted["Counted and listed<br/>with the results"]
    rule --> counted
```

### The broker you choose

Every trade pays what trading really costs: a fee, the spread, and slippage. Brokers differ, so the broker is a **profile**. Each thing brokers differ in is a **question**, such as what a trade costs, and the profile names one **model** for it: the answer that broker gives.

| A question about the broker | Its models |
|---|---|
| how fast an order arrives | a delay |
| whole shares or fractions | either |
| what a trade costs | fees by order, by share and by value; the spread; slippage |
| how a bar that cannot tell is settled | cautiously or optimistically |
| when dividends arrive | on the pay date, or at once |
| what cash earns | an interest rate, less what the broker keeps, or nothing |
| how much the broker lends | a part of every purchase that must be the account's own money, or nothing lent at all |
| what a loan costs | an interest rate and what the broker adds to it, or nothing |
| whether shares can be sold short | never, or always |
| what a share sold short costs | a percentage a year of its worth, charged by the day, or nothing |

A rate or a cost is written as a percentage, and its name says so: a slippage of 0.02 is two hundredths of a percent of the price.

A profile says itself back in words, each number with its unit: "slippage by_order_kind: 0.02% of the price at the market". A number written in the wrong unit then shows before any run: 0.0002, meant as two hundredths of a percent, reads "0.0002% of the price".

A setting is not always a number. It can be a word among a few, a text, or another model: a fee that is never more than a most holds the fee model it caps.

A profile can list several models for one question, and a sweep then runs them all, so a strategy is judged across the brokers it might meet. A new model is one small file, checked against fixed rules before it is used.

### Borrowing from the broker

A broker can lend. With 10,000 dollars, and a broker that asks for half of every purchase in the account's own money, the account can hold 20,000 dollars of shares: 10,000 its own, 10,000 borrowed. Its cash then reads minus 10,000. That is the loan.

The broker's rule is one test, made at every trade. What the account owns, its cash and its shares at their prices, must be at least the part the broker asks of what it holds. A broker that lends nothing asks for all of it, and the test then says what it always said: a purchase spends no more than the cash.

| What happens | What the account does |
|---|---|
| A purchase the account cannot carry | refused whole, or cut to what it can carry, as the profile says |
| A small account | borrows nothing below the least the broker sets: 2,000 dollars under the US rules |
| A loan | costs interest as each day starts: the rate of the day and what the broker adds |
| A run that borrows and names no interest rate | refused before it starts, unless its profile says loans cost nothing |

Before each decision the strategy is shown what it has borrowed, what its loans have cost so far, how much of its own money its holdings require, and how much it may still spend.

The US rules are a profile that comes with the lab: half of a purchase, a quarter of what is held, nothing lent below 2,000 dollars.

### Selling short

Selling short is selling shares the account does not own. The broker lends them, and the account buys them back later. It gains when the price falls and loses when it rises.

With 10,000 dollars, 100 shares sold short at 100 dollars leave 20,000 dollars of cash and 100 shares owed. Bought back at 80 dollars they cost 8,000: 2,000 gained. Bought back at 120 they cost 12,000: 2,000 lost.

The same one test holds the account. What the account owns is its cash, plus the shares it holds, less the shares it owes. After a trade that opens a position, that must be at least a part of what it holds and a part of what it owes; the profile states both parts. The cash a short sale brings in is not the account's own: the account above still owns 10,000 dollars, not 20,000.

| What happens | What the account does |
|---|---|
| A short sale the account cannot carry | refused whole, or cut to what it can carry, as the profile says |
| A small account | sells nothing short below the least the broker sets: 2,000 dollars under the US rules |
| A share sold short | costs a borrow fee as each day starts, where the broker charges one |
| A dividend, a split or a spin-off while short | the account pays the dividend, and owes the new shares |
| Buying back at a loss the cash does not pay | always done; what is missing is a loan |
| A short sale of a share the account also holds | refused, unless the profile lets the two stand side by side |

A short sale can carry a stop and a target, as a purchase can, on the other sides. Sold short at 100 dollars with a stop at 104 and a target at 96, the shares are bought back at 104 if the price rises that far, or at 96 if it falls that far. A bar that reaches both cannot tell which came first, and is settled as any such bar is: the cautious outcome is the stop.

A strategy that thinks in weights asks for a short with a weight below zero: minus one is the account's whole worth sold short.

Under the US rules half of a short sale must be the account's own money, three tenths of what it stays short of, and nothing is sold short below 2,000 dollars. Short selling is off unless the profile turns it on.

### The account follows every event

| Event | What the account does |
|---|---|
| Split | each share becomes several; the price divides, the value stays |
| Dividend | the cash is owed from the day the share goes ex-dividend, and paid on the pay date |
| Spin-off | shares of the new company join the account |
| Merger or buyout | the share is given up for what the deal paid |
| Cash | earns interest, as each day starts; a loan costs interest the same way |

Holding an index fund with every dividend put back in reproduces its published total return, day by day.

### How it is checked

| Check | When | What it catches |
|---|---|---|
| The time rule | every fill | a fill before its order arrived, or at a price its decision had already seen |
| The account | every run | cash or holdings that do not match what the run recorded |
| Chance | the tests | hundreds of runs drawn by chance, every one keeping the rules |
| Known answers | the tests | cases worked out by hand, to the cent; an index fund's published return; a fund kept at twice the account's worth for five years, and one kept sold short for its whole worth, each set against a plain loop written apart |
| A planted cheat | the tests | a strategy that tries to trade on today's close before it is known sees nothing of it |
| A changed future | the tests | two histories that agree up to a moment and part after it: every decision up to then is shown exactly the same |
| Broken on purpose | while building | each part broken one change at a time, and caught by a test |

### Limits

- **Inside a bar.** Where no finer data settles a bar, the result is the rule's choice, and it is counted.
- **Borrowing and selling short.** Nothing is sold, or bought back, for an account whose prices go too far against it: it is only kept from opening more. A short's loss is stopped only by the stop its strategy states.
